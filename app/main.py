import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from app.agents_def import AgentConfigurationError
from app.auth import get_current_user
from app.config import get_settings
from app.context import (
    ClarificationAnswersRequest,
    HealthResponse,
    PlanJobResponse,
    PlanRequest,
    PlanResponse,
    QuotaResponse,
    TripSummary,
)
from app.jobs import (
    InvalidClarificationAnswersError,
    JobNotAwaitingAnswersError,
    JobNotFoundError,
    PlanJobManager,
)
from app.routers.bookings import router as bookings_router
from app.store import (
    PostgresPlanStore,
    QuotaExceededError,
    StorageError,
    StorageNotConfiguredError,
    quota_reset_at,
)

logger = logging.getLogger(__name__)
settings = get_settings()
job_manager = PlanJobManager(store=PostgresPlanStore())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        await job_manager.startup()
    except StorageNotConfiguredError as exc:
        logger.warning("Planning storage is not configured: %s", exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("Planning storage startup failed (%s).", type(exc).__name__)
    try:
        yield
    finally:
        try:
            await job_manager.shutdown()
        except Exception as exc:  # noqa: BLE001
            logger.error("Planning storage shutdown failed (%s).", type(exc).__name__)


app = FastAPI(
    title="TravelDesk API",
    description="API for authenticated, agent-powered travel planning.",
    version="0.1.0",
    lifespan=lifespan,
)
app.include_router(bookings_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    expose_headers=[
        "Retry-After",
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "X-RateLimit-Reset",
    ],
)


@app.get("/health", response_model=HealthResponse, tags=["health"])
async def health_check() -> HealthResponse:
    return HealthResponse()


def _quota_http_error(exc: QuotaExceededError) -> HTTPException:
    now = datetime.now(UTC)
    reset_at = exc.reset_at or quota_reset_at(now.date())
    retry_after = max(int((reset_at - now).total_seconds()), 1)
    headers = {
        "Retry-After": str(retry_after),
        "X-RateLimit-Limit": str(exc.limit),
        "X-RateLimit-Remaining": "0",
        "X-RateLimit-Reset": str(int(reset_at.timestamp())),
    }
    detail = (
        f"Daily plan limit reached ({exc.limit} plans per UTC day). "
        f"Your quota resets at {reset_at.strftime('%Y-%m-%d %H:%M UTC')}."
    )
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=detail,
        headers=headers,
    )


def _storage_http_error(exc: StorageError) -> HTTPException:
    if isinstance(exc, StorageNotConfiguredError):
        detail = str(exc)
    else:
        detail = "Planning storage is temporarily unavailable. Please try again."
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=detail,
    )


@app.post(
    "/plan",
    response_model=PlanResponse,
    tags=["planning"],
    responses={
        401: {"description": "A valid Clerk session token is required."},
        429: {"description": "Daily plan limit reached for this account."},
        502: {
            "description": "Travel planning failed because an upstream service was unavailable."
        },
        503: {
            "description": "Authentication, storage, or model configuration is unavailable."
        },
    },
)
async def create_plan(
    request: PlanRequest,
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanResponse:
    try:
        return await job_manager.run_sync(user_id=user["sub"], query=request.query)
    except QuotaExceededError as exc:
        raise _quota_http_error(exc) from exc
    except StorageError as exc:
        raise _storage_http_error(exc) from exc
    except AgentConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        name = type(exc).__name__
        text = str(exc).lower()
        logger.error("Travel planning request failed (%s).", name)
        if "ratelimit" in name.lower() or "rate limit" in text or "429" in text:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The AI model is temporarily rate-limited. Please wait a moment and try again.",
            ) from exc
        if "timeout" in name.lower() or "timeout" in text:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="The AI model took too long to respond. Please try again.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Travel planning failed because an upstream service was unavailable.",
        ) from exc


@app.post(
    "/plan/jobs",
    response_model=PlanJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["planning"],
    responses={
        401: {"description": "A valid Clerk session token is required."},
        429: {"description": "Daily plan limit reached for this account."},
        503: {"description": "Planning storage is unavailable."},
    },
)
async def create_plan_job(
    request: PlanRequest,
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanJobResponse:
    """Start a background trip-planning job and return its progress state."""
    try:
        return await job_manager.start(user_id=user["sub"], query=request.query)
    except QuotaExceededError as exc:
        raise _quota_http_error(exc) from exc
    except StorageError as exc:
        raise _storage_http_error(exc) from exc


@app.get(
    "/plan/jobs/{job_id}",
    response_model=PlanJobResponse,
    tags=["planning"],
    responses={
        401: {"description": "A valid Clerk session token is required."},
        404: {"description": "Planning job was not found."},
        503: {"description": "Planning storage is unavailable."},
    },
)
async def get_plan_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanJobResponse:
    """Return the current progress and result for a planning job."""
    try:
        job = await job_manager.get(job_id, user_id=user["sub"])
    except StorageError as exc:
        raise _storage_http_error(exc) from exc
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Planning job was not found.",
        )
    return job


@app.post(
    "/plan/jobs/{job_id}/answers",
    response_model=PlanJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["planning"],
    responses={
        401: {"description": "A valid Clerk session token is required."},
        404: {"description": "Planning job was not found."},
        409: {"description": "Planning job is not waiting for clarification answers."},
        422: {"description": "Answers do not match the pending questions."},
        503: {"description": "Planning storage is unavailable."},
    },
)
async def submit_plan_answers(
    job_id: str,
    request: ClarificationAnswersRequest,
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanJobResponse:
    """Submit clarification answers and resume a paused planning job."""
    try:
        return await job_manager.submit_answers(
            job_id,
            user_id=user["sub"],
            answers=request.answers,
        )
    except JobNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Planning job was not found.",
        ) from exc
    except JobNotAwaitingAnswersError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This planning job is no longer waiting for answers.",
        ) from exc
    except InvalidClarificationAnswersError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except StorageError as exc:
        raise _storage_http_error(exc) from exc


@app.get(
    "/plan/quota",
    response_model=QuotaResponse,
    tags=["planning"],
    responses={
        401: {"description": "A valid Clerk session token is required."},
        503: {"description": "Planning storage is unavailable."},
    },
)
async def get_plan_quota(
    user: Annotated[dict, Depends(get_current_user)],
) -> QuotaResponse:
    """Return the authenticated account's daily plan allowance."""
    try:
        return await job_manager.get_quota(user_id=user["sub"])
    except StorageError as exc:
        raise _storage_http_error(exc) from exc


@app.get(
    "/plan/trips",
    response_model=list[TripSummary],
    tags=["planning"],
    responses={
        401: {"description": "A valid Clerk session token is required."},
        503: {"description": "Planning storage is unavailable."},
    },
)
async def list_plan_trips(
    user: Annotated[dict, Depends(get_current_user)],
) -> list[TripSummary]:
    """Return recent completed plans for the authenticated account."""
    try:
        return await job_manager.list_trips(user_id=user["sub"], limit=10)
    except StorageError as exc:
        raise _storage_http_error(exc) from exc


@app.get(
    "/plan/trips/{plan_id}",
    response_model=PlanJobResponse,
    tags=["planning"],
    responses={
        401: {"description": "A valid Clerk session token is required."},
        404: {"description": "Saved trip was not found."},
        503: {"description": "Planning storage is unavailable."},
    },
)
async def get_plan_trip(
    plan_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanJobResponse:
    """Return one saved, completed trip plan owned by the authenticated user."""
    try:
        trip = await job_manager.get_trip(plan_id, user_id=user["sub"])
    except StorageError as exc:
        raise _storage_http_error(exc) from exc
    if trip is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Saved trip was not found.",
        )
    return trip
