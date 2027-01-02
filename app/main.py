import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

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
from app.observability import (
    RequestContextMiddleware,
    configure_logging,
    configure_tracing,
    metrics,
)
from app.store import (
    PostgresPlanStore,
    QuotaExceededError,
    StorageError,
    StorageNotConfiguredError,
    quota_reset_at,
)

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)
job_manager = PlanJobManager(store=PostgresPlanStore())


class _RateLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def check(
        self, key: str, *, limit: int, window_seconds: int = 60
    ) -> tuple[bool, int]:
        now = time.monotonic()
        window_start = now - window_seconds
        bucket = self._events[key]
        while bucket and bucket[0] < window_start:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(int(bucket[0] + window_seconds - now), 1)
            return False, retry_after
        bucket.append(now)
        return True, 0


rate_limiter = _RateLimiter()
_idempotency_cache: dict[tuple[str, str], PlanJobResponse] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    for warning in settings.production_warnings():
        logger.warning("production_config_warning", extra={"warning": warning})
    try:
        await job_manager.startup()
    except StorageNotConfiguredError as exc:
        logger.warning("storage_not_configured", extra={"detail": str(exc)})
    except Exception:
        logger.exception("storage_startup_failed")
    try:
        yield
    finally:
        try:
            await job_manager.shutdown()
        except Exception:
            logger.exception("storage_shutdown_failed")


app = FastAPI(
    title="TravelDesk API",
    description="API for authenticated, agent-powered travel planning.",
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    RequestContextMiddleware, max_body_bytes=settings.max_request_body_bytes
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Idempotency-Key"],
    expose_headers=[
        "Retry-After",
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "X-RateLimit-Reset",
        "X-Request-ID",
        "Idempotency-Key",
    ],
)
configure_tracing(
    app,
    enabled=settings.enable_tracing,
    endpoint=settings.otel_exporter_otlp_endpoint,
    service_name=settings.otel_service_name,
)


def _enforce_rate_limit(request: Request, user: dict) -> None:
    subject = str(user.get("sub") or "anonymous")
    ip = request.client.host if request.client else "unknown"
    allowed, retry_after = rate_limiter.check(
        f"{subject}:{ip}", limit=settings.rate_limit_requests_per_minute
    )
    if not allowed:
        metrics.plan_failures_total["rate_limited"] += 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please slow down and try again.",
            headers={"Retry-After": str(retry_after)},
        )


@app.get("/health", response_model=HealthResponse, tags=["health"])
async def health_check() -> HealthResponse:
    return HealthResponse()


@app.get("/ready", tags=["health"])
async def readiness_check() -> dict[str, str]:
    # Lightweight readiness: storage must be configured/reachable for planning.
    try:
        quota = await job_manager.get_quota(user_id="__healthcheck__")
        _ = quota.limit
    except StorageNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Planning storage is not ready.",
        ) from exc
    return {"status": "ready"}


@app.get("/metrics", tags=["ops"])
async def metrics_endpoint() -> PlainTextResponse:
    if not settings.enable_metrics:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    return PlainTextResponse(
        metrics.render_prometheus(), media_type="text/plain; version=0.0.4"
    )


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
    http_request: Request,
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanResponse:
    _enforce_rate_limit(http_request, user)
    if not settings.model_is_allowed(settings.openrouter_model):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The configured model is not allowed.",
        )
    metrics.plan_jobs_total["sync_requested"] += 1
    try:
        result = await job_manager.run_sync(user_id=user["sub"], query=request.query)
        metrics.plan_jobs_total["succeeded"] += 1
        return result
    except QuotaExceededError as exc:
        metrics.plan_failures_total["quota"] += 1
        raise _quota_http_error(exc) from exc
    except StorageError as exc:
        metrics.plan_failures_total["storage"] += 1
        raise _storage_http_error(exc) from exc
    except AgentConfigurationError as exc:
        metrics.plan_failures_total["config"] += 1
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except Exception as exc:
        name = type(exc).__name__
        text = str(exc).lower()
        logger.error("plan_request_failed", extra={"error_type": name})
        if "ratelimit" in name.lower() or "rate limit" in text or "429" in text:
            metrics.plan_failures_total["model_rate_limited"] += 1
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The AI model is temporarily rate-limited. Please wait a moment and try again.",
            ) from exc
        if "timeout" in name.lower() or "timeout" in text:
            metrics.plan_failures_total["timeout"] += 1
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="The AI model took too long to respond. Please try again.",
            ) from exc
        metrics.plan_failures_total["upstream"] += 1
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
    http_request: Request,
    user: Annotated[dict, Depends(get_current_user)],
    idempotency_key: Annotated[str | None, Header()] = None,
) -> PlanJobResponse:
    """Start a background trip-planning job and return its progress state."""
    _enforce_rate_limit(http_request, user)
    if not settings.model_is_allowed(settings.openrouter_model):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The configured model is not allowed.",
        )
    if idempotency_key:
        key = (user["sub"], idempotency_key.strip()[:128])
        cached = _idempotency_cache.get(key)
        if cached is not None:
            return cached
    try:
        job = await job_manager.start(user_id=user["sub"], query=request.query)
        metrics.plan_jobs_total["accepted"] += 1
        if idempotency_key:
            _idempotency_cache[(user["sub"], idempotency_key.strip()[:128])] = job
            # bound memory
            if len(_idempotency_cache) > 1000:
                for stale_key in list(_idempotency_cache.keys())[:200]:
                    _idempotency_cache.pop(stale_key, None)
        return job
    except QuotaExceededError as exc:
        metrics.plan_failures_total["quota"] += 1
        raise _quota_http_error(exc) from exc
    except StorageError as exc:
        metrics.plan_failures_total["storage"] += 1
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
    http_request: Request,
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanJobResponse:
    """Return the current progress and result for a planning job."""
    _enforce_rate_limit(http_request, user)
    try:
        job = await job_manager.get(job_id, user_id=user["sub"])
    except StorageError as exc:
        raise _storage_http_error(exc) from exc
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Planning job was not found."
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
    http_request: Request,
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanJobResponse:
    """Submit clarification answers and resume a paused planning job."""
    _enforce_rate_limit(http_request, user)
    try:
        return await job_manager.submit_answers(
            job_id, user_id=user["sub"], answers=request.answers
        )
    except JobNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Planning job was not found."
        ) from exc
    except JobNotAwaitingAnswersError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This planning job is no longer waiting for answers.",
        ) from exc
    except InvalidClarificationAnswersError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except StorageError as exc:
        raise _storage_http_error(exc) from exc


@app.get("/plan/quota", response_model=QuotaResponse, tags=["planning"])
async def get_plan_quota(
    http_request: Request,
    user: Annotated[dict, Depends(get_current_user)],
) -> QuotaResponse:
    _enforce_rate_limit(http_request, user)
    try:
        return await job_manager.get_quota(user_id=user["sub"])
    except StorageError as exc:
        raise _storage_http_error(exc) from exc


@app.get("/plan/trips", response_model=list[TripSummary], tags=["planning"])
async def list_plan_trips(
    http_request: Request,
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = 10,
) -> list[TripSummary]:
    _enforce_rate_limit(http_request, user)
    limit = max(1, min(limit, 50))
    try:
        return await job_manager.list_trips(user_id=user["sub"], limit=limit)
    except StorageError as exc:
        raise _storage_http_error(exc) from exc


@app.get("/plan/trips/{plan_id}", response_model=PlanJobResponse, tags=["planning"])
async def get_plan_trip(
    plan_id: str,
    http_request: Request,
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanJobResponse:
    _enforce_rate_limit(http_request, user)
    try:
        trip = await job_manager.get_trip(plan_id, user_id=user["sub"])
    except StorageError as exc:
        raise _storage_http_error(exc) from exc
    if trip is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Plan was not found."
        )
    return trip
