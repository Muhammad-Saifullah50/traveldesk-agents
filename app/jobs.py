from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.agents_def import AgentConfigurationError
from app.config import get_settings
from app.context import (
    ClarificationAnswer,
    JobStatus,
    PlanJobResponse,
    PlanResponse,
    PlanStepState,
    QuotaResponse,
    TripSummary,
)
from app.observability import metrics
from app.store import (
    PlanRecord,
    PlanStore,
    QuotaExceededError,
    QuotaStatus,
    StorageError,
    quota_reset_at,
)
from app.usage import UsageSummary, UsageTracker
from app.workflow import (
    ClarificationRequired,
    PlanningSession,
    TravelPlanningError,
    create_planning_session,
)

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = {"succeeded", "failed"}
GENERIC_FAILURE = "Travel planning failed because an upstream service was unavailable."

STEP_DEFINITIONS: tuple[tuple[str, str], ...] = (
    ("parse", "Understanding your trip"),
    ("flights", "Searching flights"),
    ("hotels", "Searching hotels"),
    ("attractions", "Finding attractions & experiences"),
    ("logistics", "Checking local logistics & weather"),
    ("plan", "Drafting your itinerary"),
    ("synthesize", "Writing your travel brief"),
)


class JobNotFoundError(Exception):
    """Raised when a planning job does not exist for this user."""


class JobNotAwaitingAnswersError(Exception):
    """Raised when answers are submitted to a job that is not paused."""


class InvalidClarificationAnswersError(Exception):
    """Raised when submitted answers do not match pending questions."""


@dataclass(slots=True)
class _Job:
    id: str
    user_id: str
    query: str
    status: JobStatus
    steps: list[PlanStepState]
    created_at: datetime
    updated_at: datetime
    questions: list = field(default_factory=list)
    result: PlanResponse | None = None
    usage: UsageSummary | None = None
    error: str | None = None
    completed_at: datetime | None = None
    session: PlanningSession | None = None
    task: asyncio.Task[None] | None = None


class PlanJobManager:
    """Neon-backed planning jobs scoped to the authenticated user."""

    def __init__(
        self,
        store: PlanStore,
        *,
        ttl: timedelta = timedelta(hours=1),
        max_jobs: int = 200,
        daily_limit: int | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._jobs: dict[str, _Job] = {}
        self._ttl = ttl
        self._max_jobs = max_jobs
        self._daily_limit = daily_limit
        self._now = now_fn or (lambda: datetime.now(UTC))

    async def startup(self) -> None:
        await self._store.startup()

    async def shutdown(self) -> None:
        await self._store.shutdown()

    def _limit(self) -> int:
        if self._daily_limit is not None:
            return self._daily_limit
        return get_settings().daily_plan_limit

    async def start(self, *, user_id: str, query: str) -> PlanJobResponse:
        await self._prune()
        job = await self._create_job(user_id=user_id, query=query)
        self._jobs[job.id] = job
        job.task = asyncio.create_task(self._run(job))
        return self._to_response(job)

    async def run_sync(self, *, user_id: str, query: str) -> PlanResponse:
        """Create a persisted plan and run it to completion inline."""
        await self._prune()
        job = await self._create_job(user_id=user_id, query=query)
        self._jobs[job.id] = job
        job.status = "running"
        job.updated_at = self._now()
        await self._persist(job)
        session = create_planning_session(
            job.query,
            clarification_enabled=False,
            tracker=UsageTracker(plan_id=job.id, user_id=job.user_id),
        )
        job.session = session
        try:
            result = await session.start()
        except ClarificationRequired as exc:
            message = "Clarification was requested for a non-interactive plan."
            await self._fail(job, message)
            raise TravelPlanningError(message) from exc
        except AgentConfigurationError as exc:
            await self._fail(job, str(exc))
            raise
        except TravelPlanningError as exc:
            await self._fail(job, str(exc))
            raise
        except asyncio.CancelledError:
            await self._fail(job, "Planning was cancelled.")
            raise
        except Exception as exc:  # noqa: BLE001
            name = type(exc).__name__
            text = str(exc).lower()
            logger.error("Travel planning request failed (%s).", name)
            if "ratelimit" in name.lower() or "rate limit" in text or "429" in text:
                message = "The AI model is temporarily rate-limited. Please wait a moment and try again."
                await self._fail(job, message)
                raise TravelPlanningError(message) from None
            if "timeout" in name.lower() or "timeout" in text:
                message = "The AI model took too long to respond. Please try again."
                await self._fail(job, message)
                raise TravelPlanningError(message) from None
            await self._fail(job, GENERIC_FAILURE)
            raise RuntimeError(GENERIC_FAILURE) from None
        else:
            job.result = result
            job.usage = result.usage
            job.status = "succeeded"
            job.updated_at = self._now()
            job.completed_at = job.updated_at
            await self._persist(job)
            return result

    async def _create_job(self, *, user_id: str, query: str) -> _Job:
        now = self._now()
        job = _Job(
            id=uuid.uuid4().hex,
            user_id=user_id,
            query=query,
            status="pending",
            steps=[
                PlanStepState(key=key, label=label) for key, label in STEP_DEFINITIONS
            ],
            created_at=now,
            updated_at=now,
        )
        usage_date = now.astimezone(UTC).date()
        try:
            await self._store.create_plan_with_quota(
                self._to_record(job),
                usage_date=usage_date,
                limit=self._limit(),
            )
        except QuotaExceededError as exc:
            if exc.reset_at is None:
                exc.reset_at = quota_reset_at(usage_date)
            raise
        return job

    async def get(self, job_id: str, *, user_id: str) -> PlanJobResponse | None:
        await self._prune()
        job = self._jobs.get(job_id)
        if job is not None:
            if job.user_id != user_id:
                return None
            return self._to_response(job)
        record = await self._store.get_plan(job_id, user_id=user_id)
        return self._record_to_response(record) if record is not None else None

    async def submit_answers(
        self,
        job_id: str,
        *,
        user_id: str,
        answers: Sequence[ClarificationAnswer],
    ) -> PlanJobResponse:
        await self._prune()
        job = self._jobs.get(job_id)
        if job is None or job.user_id != user_id:
            record = await self._store.get_plan(job_id, user_id=user_id)
            if record is None:
                raise JobNotFoundError
            raise JobNotAwaitingAnswersError
        if job.status != "needs_input" or job.session is None:
            raise JobNotAwaitingAnswersError
        expected_ids = {question.id for question in job.questions}
        provided_ids = {answer.question_id for answer in answers}
        if expected_ids != provided_ids:
            raise InvalidClarificationAnswersError(
                "Answer every pending question using its question_id."
            )

        job.status = "running"
        job.questions = []
        job.updated_at = self._now()
        for step in job.steps:
            if step.key == "parse":
                step.status = "running"
                step.detail = "Applying your answers…"
                break
        await self._persist(job)
        job.task = asyncio.create_task(self._resume(job, list(answers)))
        return self._to_response(job)

    async def _run(self, job: _Job) -> None:
        job.status = "running"
        job.updated_at = self._now()
        session = create_planning_session(
            job.query,
            on_progress=self._progress_callback(job),
            clarification_enabled=True,
            tracker=UsageTracker(plan_id=job.id, user_id=job.user_id),
        )
        job.session = session
        await self._persist(job)
        await self._drive(job, session.start())

    async def _resume(self, job: _Job, answers: list[ClarificationAnswer]) -> None:
        if job.session is None:
            await self._fail(job, "This planning session can no longer be resumed.")
            return
        await self._drive(job, job.session.submit_answers(answers))

    async def _drive(self, job: _Job, operation: Awaitable[PlanResponse]) -> None:
        try:
            result = await operation
        except ClarificationRequired as exc:
            job.status = "needs_input"
            job.questions = list(exc.questions)
            job.updated_at = self._now()
            for step in job.steps:
                if step.key == "parse":
                    step.status = "needs_input"
                    step.detail = "Waiting for your answers"
                    break
            await self._persist(job)
        except AgentConfigurationError as exc:
            await self._fail(job, str(exc))
        except TravelPlanningError as exc:
            await self._fail(job, str(exc))
        except asyncio.CancelledError:
            await self._fail(job, "Planning was cancelled.")
            raise
        except Exception as exc:  # noqa: BLE001
            name = type(exc).__name__
            text = str(exc).lower()
            logger.error("Travel planning job failed (%s).", name)
            if "ratelimit" in name.lower() or "rate limit" in text or "429" in text:
                await self._fail(
                    job,
                    "The AI model is temporarily rate-limited. Please wait a moment and try again.",
                )
            elif "timeout" in name.lower() or "timeout" in text:
                await self._fail(
                    job,
                    "The AI model took too long to respond. Please try again.",
                )
            else:
                await self._fail(job, GENERIC_FAILURE)
        else:
            job.result = result
            job.usage = result.usage
            job.questions = []
            job.status = "succeeded"
            job.updated_at = self._now()
            job.completed_at = job.updated_at
            metrics.plan_jobs_total["succeeded"] += 1
            if job.usage is not None:
                metrics.llm_tokens_total += job.usage.total_tokens
                if job.usage.cost_usd is not None:
                    metrics.llm_cost_usd_total += job.usage.cost_usd
            await self._persist(job)

    def _progress_callback(self, job: _Job) -> Callable[[str, str, str | None], None]:
        def on_progress(key: str, status: str, detail: str | None = None) -> None:
            for step in job.steps:
                if step.key == key:
                    step.status = status  # type: ignore[assignment]
                    if detail is not None:
                        step.detail = detail
                    break
            job.updated_at = self._now()

        return on_progress

    async def _fail(self, job: _Job, message: str) -> None:
        job.status = "failed"
        job.error = message
        job.questions = []
        job.updated_at = self._now()
        job.completed_at = job.updated_at
        metrics.plan_jobs_total["failed"] += 1
        for step in job.steps:
            if step.status in {"running", "needs_input"}:
                step.status = "failed"
        await self._persist(job)

    async def _persist(self, job: _Job) -> None:
        try:
            await self._store.save_plan(
                self._to_record(job),
                usage_events=(
                    job.session.tracker.events if job.session is not None else ()
                ),
            )
        except StorageError as exc:
            logger.error(
                "Could not persist planning job state (%s).", type(exc).__name__
            )
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "Unexpected error persisting planning job state (%s).",
                type(exc).__name__,
            )

    async def _prune(self) -> None:
        now = self._now()
        cutoff = now - self._ttl
        for job in list(self._jobs.values()):
            if job.status == "needs_input" and job.updated_at < cutoff:
                if job.session is not None:
                    job.usage = job.session.tracker.summary()
                await self._fail(
                    job,
                    "This planning session expired before answers were received.",
                )
                job.session = None
        expired = [
            job_id
            for job_id, job in self._jobs.items()
            if job.updated_at < cutoff and job.status in TERMINAL_STATUSES
        ]
        for job_id in expired:
            self._jobs.pop(job_id, None)
        if len(self._jobs) > self._max_jobs:
            removable = sorted(
                (job for job in self._jobs.values() if job.status in TERMINAL_STATUSES),
                key=lambda job: job.updated_at,
            )
            for job in removable[: len(self._jobs) - self._max_jobs]:
                self._jobs.pop(job.id, None)

    def _current_usage(self, job: _Job) -> UsageSummary | None:
        if job.result is not None and job.result.usage is not None:
            return job.result.usage
        if job.session is not None:
            return job.session.tracker.summary()
        return job.usage

    def _to_record(self, job: _Job) -> PlanRecord:
        clarifications = (
            list(job.session.context.clarification_history)
            if job.session is not None
            else []
        )
        return PlanRecord(
            id=job.id,
            user_id=job.user_id,
            query=job.query,
            status=job.status,  # type: ignore[arg-type]
            steps=[step.model_copy(deep=True) for step in job.steps],
            questions=[question.model_copy(deep=True) for question in job.questions],
            result=job.result,
            usage=self._current_usage(job),
            clarifications=clarifications,
            error=job.error,
            created_at=job.created_at,
            updated_at=job.updated_at,
            completed_at=job.completed_at,
        )

    def _to_response(self, job: _Job) -> PlanJobResponse:
        return PlanJobResponse(
            id=job.id,
            status=job.status,  # type: ignore[arg-type]
            steps=[step.model_copy(deep=True) for step in job.steps],
            questions=[question.model_copy(deep=True) for question in job.questions],
            result=job.result,
            usage=self._current_usage(job),
            error=job.error,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )

    @staticmethod
    def _record_to_response(record: PlanRecord) -> PlanJobResponse:
        return PlanJobResponse(
            id=record.id,
            status=record.status,
            steps=[step.model_copy(deep=True) for step in record.steps],
            questions=[question.model_copy(deep=True) for question in record.questions],
            result=record.result,
            usage=record.usage,
            error=record.error,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def get_quota(self, *, user_id: str) -> QuotaResponse:
        now = self._now()
        status: QuotaStatus = await self._store.get_quota(
            user_id,
            usage_date=now.astimezone(UTC).date(),
            limit=self._limit(),
        )
        return QuotaResponse(
            limit=status.limit,
            used=status.used,
            remaining=status.remaining,
            reset_at=status.reset_at,
        )

    async def list_trips(self, *, user_id: str, limit: int = 10) -> list[TripSummary]:
        records = await self._store.list_trips(user_id, limit=limit)
        summaries: list[TripSummary] = []
        for record in records:
            if record.result is None:
                continue
            spec = record.result.spec
            usage = record.usage or UsageSummary()
            summaries.append(
                TripSummary(
                    id=record.id,
                    query=record.query,
                    origin=spec.origin,
                    destination=spec.destination,
                    dates=spec.dates,
                    created_at=record.created_at,
                    total_tokens=usage.total_tokens,
                    cost_usd=usage.cost_usd,
                )
            )
        return summaries

    async def get_trip(self, plan_id: str, *, user_id: str) -> PlanJobResponse | None:
        record = await self._store.get_plan(plan_id, user_id=user_id)
        if record is None or record.status != "succeeded" or record.result is None:
            return None
        return self._record_to_response(record)


__all__ = [
    "STEP_DEFINITIONS",
    "InvalidClarificationAnswersError",
    "JobNotAwaitingAnswersError",
    "JobNotFoundError",
    "PlanJobManager",
    "PlanJobResponse",
    "PlanStepState",
]
