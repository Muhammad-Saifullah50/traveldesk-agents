from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Protocol

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.config import get_settings
from app.context import (
    ClarificationExchange,
    ClarificationQuestion,
    JobStatus,
    PlanJobResponse,
    PlanResponse,
    PlanStepState,
    UsageSummary,
)
from app.usage import UsageEvent

logger = logging.getLogger(__name__)

_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _load_schema_sql() -> str:
    parts: list[str] = []
    for path in sorted(_MIGRATIONS_DIR.glob("*.sql")):
        parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


_SCHEMA_SQL = _load_schema_sql()


class StorageError(RuntimeError):
    """Base error for planning storage failures."""


class StorageNotConfiguredError(StorageError):
    """Raised when DATABASE_URL is missing."""


class StorageUnavailableError(StorageError):
    """Raised when the database cannot be reached or a query fails."""


class QuotaExceededError(Exception):
    """Raised when an account has used all daily plan requests."""

    def __init__(
        self,
        *,
        used: int,
        limit: int,
        reset_at: datetime | None = None,
    ) -> None:
        super().__init__("Daily plan limit reached.")
        self.used = used
        self.limit = limit
        self.reset_at = reset_at


@dataclass(frozen=True, slots=True)
class QuotaStatus:
    limit: int
    used: int
    remaining: int
    reset_at: datetime


@dataclass(slots=True)
class PlanRecord:
    id: str
    user_id: str
    query: str
    status: JobStatus
    steps: list[PlanStepState] = field(default_factory=list)
    questions: list[ClarificationQuestion] = field(default_factory=list)
    result: PlanResponse | None = None
    usage: UsageSummary | None = None
    clarifications: list[ClarificationExchange] = field(default_factory=list)
    error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None


class PlanStore(Protocol):
    """Durable storage contract used by the planning job manager."""

    async def startup(self) -> None: ...

    async def shutdown(self) -> None: ...

    async def create_plan_with_quota(
        self,
        record: PlanRecord,
        *,
        usage_date: date,
        limit: int,
    ) -> QuotaStatus: ...

    async def save_plan(
        self,
        record: PlanRecord,
        *,
        usage_events: Sequence[UsageEvent] = (),
    ) -> None: ...

    async def get_plan(self, plan_id: str, *, user_id: str) -> PlanRecord | None: ...

    async def list_trips(
        self, user_id: str, *, limit: int = 10
    ) -> list[PlanRecord]: ...

    async def get_quota(
        self, user_id: str, *, usage_date: date, limit: int
    ) -> QuotaStatus: ...


def quota_reset_at(usage_date: date) -> datetime:
    return datetime.combine(usage_date + timedelta(days=1), time.min, tzinfo=UTC)


def _json(value: object | None) -> Jsonb | None:
    return Jsonb(value) if value is not None else None


def _plan_params(record: PlanRecord) -> tuple[object, ...]:
    return (
        record.id,
        record.user_id,
        record.query,
        record.status,
        _json([step.model_dump(mode="json") for step in record.steps]),
        _json([question.model_dump(mode="json") for question in record.questions]),
        _json(record.result.model_dump(mode="json") if record.result else None),
        _json(record.usage.model_dump(mode="json") if record.usage else None),
        _json([exchange.model_dump(mode="json") for exchange in record.clarifications]),
        record.error,
        record.created_at,
        record.updated_at,
        record.completed_at,
    )


def _record_from_row(row: dict[str, object]) -> PlanRecord:
    return PlanRecord(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        query=str(row["query"]),
        status=row["status"],  # type: ignore[arg-type]
        steps=[
            PlanStepState.model_validate(step)
            for step in (row["steps"] or [])  # type: ignore[union-attr]
        ],
        questions=[
            ClarificationQuestion.model_validate(question)
            for question in (row["questions"] or [])  # type: ignore[union-attr]
        ],
        result=(
            PlanResponse.model_validate(row["result"])
            if row["result"] is not None
            else None
        ),
        usage=(
            UsageSummary.model_validate(row["usage"])
            if row["usage"] is not None
            else None
        ),
        clarifications=[
            ClarificationExchange.model_validate(exchange)
            for exchange in (row["clarifications"] or [])  # type: ignore[union-attr]
        ],
        error=str(row["error"]) if row["error"] is not None else None,
        created_at=row["created_at"],  # type: ignore[arg-type]
        updated_at=row["updated_at"],  # type: ignore[arg-type]
        completed_at=row["completed_at"],  # type: ignore[arg-type]
    )


class PostgresPlanStore:
    """Neon/Postgres implementation of the planning store."""

    def __init__(self, database_url: str | None = None) -> None:
        self._explicit_url = database_url
        self._pool: AsyncConnectionPool | None = None
        self._lock = asyncio.Lock()

    def _database_url(self) -> str:
        if self._explicit_url:
            return self._explicit_url
        settings = get_settings()
        if settings.database_url is None:
            raise StorageNotConfiguredError(
                "Set DATABASE_URL to a Neon Postgres connection string."
            )
        return settings.database_url.get_secret_value()

    async def _ensure_pool(self) -> AsyncConnectionPool:
        if self._pool is not None:
            return self._pool
        async with self._lock:
            if self._pool is not None:
                return self._pool
            url = self._database_url()
            pool: AsyncConnectionPool | None = None
            try:
                pool = AsyncConnectionPool(
                    conninfo=url,
                    min_size=1,
                    max_size=5,
                    open=False,
                    kwargs={"autocommit": True, "connect_timeout": 10},
                )
                await pool.open(wait=True, timeout=15)
                async with pool.connection() as conn:
                    for statement in _SCHEMA_SQL.split(";"):
                        if statement.strip():
                            await conn.execute(statement)
            except Exception as exc:
                if pool is not None:
                    await pool.close()
                logger.error(
                    "Planning database initialization failed (%s).",
                    type(exc).__name__,
                )
                raise StorageUnavailableError(
                    "Planning storage is temporarily unavailable."
                ) from exc
            self._pool = pool
            return pool

    async def startup(self) -> None:
        pool = await self._ensure_pool()
        now = datetime.now(UTC)
        message = (
            "Planning was interrupted by a service restart. Please start a new plan."
        )
        try:
            async with pool.connection() as conn:
                await conn.execute(
                    """
                    UPDATE plans
                    SET status = 'failed',
                        error = %s,
                        updated_at = %s,
                        completed_at = COALESCE(completed_at, %s)
                    WHERE status IN ('pending', 'running', 'needs_input')
                    """,
                    (message, now, now),
                )
        except psycopg.Error as exc:
            logger.error(
                "Planning database startup cleanup failed (%s).",
                type(exc).__name__,
            )

    async def shutdown(self) -> None:
        if self._pool is not None:
            pool = self._pool
            self._pool = None
            await pool.close()

    async def create_plan_with_quota(
        self,
        record: PlanRecord,
        *,
        usage_date: date,
        limit: int,
    ) -> QuotaStatus:
        pool = await self._ensure_pool()
        try:
            async with pool.connection() as conn, conn.transaction():
                cursor = await conn.execute(
                    """
                        INSERT INTO plan_usage_daily (user_id, usage_date, used)
                        VALUES (%s, %s, 1)
                        ON CONFLICT (user_id, usage_date)
                        DO UPDATE SET used = plan_usage_daily.used + 1
                        WHERE plan_usage_daily.used < %s
                        RETURNING used
                        """,
                    (record.user_id, usage_date, limit),
                )
                row = await cursor.fetchone()
                if row is None:
                    cursor = await conn.execute(
                        """
                            SELECT used FROM plan_usage_daily
                            WHERE user_id = %s AND usage_date = %s
                            """,
                        (record.user_id, usage_date),
                    )
                    used_row = await cursor.fetchone()
                    used = int(used_row[0]) if used_row else limit
                    raise QuotaExceededError(used=used, limit=limit)
                used = int(row[0])
                await conn.execute(
                    """
                        INSERT INTO plans (
                            id, user_id, query, status, steps, questions,
                            result, usage, clarifications, error,
                            created_at, updated_at, completed_at
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s
                        )
                        """,
                    _plan_params(record),
                )
        except QuotaExceededError:
            raise
        except psycopg.Error as exc:
            logger.error(
                "Planning database quota reservation failed (%s).",
                type(exc).__name__,
            )
            raise StorageUnavailableError(
                "Planning storage is temporarily unavailable."
            ) from exc
        return QuotaStatus(
            limit=limit,
            used=used,
            remaining=max(limit - used, 0),
            reset_at=quota_reset_at(usage_date),
        )

    async def save_plan(
        self,
        record: PlanRecord,
        *,
        usage_events: Sequence[UsageEvent] = (),
    ) -> None:
        pool = await self._ensure_pool()
        try:
            async with pool.connection() as conn, conn.transaction():
                await conn.execute(
                    """
                        INSERT INTO plans (
                            id, user_id, query, status, steps, questions,
                            result, usage, clarifications, error,
                            created_at, updated_at, completed_at
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s
                        )
                        ON CONFLICT (id) DO UPDATE SET
                            status = EXCLUDED.status,
                            steps = EXCLUDED.steps,
                            questions = EXCLUDED.questions,
                            result = EXCLUDED.result,
                            usage = EXCLUDED.usage,
                            clarifications = EXCLUDED.clarifications,
                            error = EXCLUDED.error,
                            updated_at = EXCLUDED.updated_at,
                            completed_at = EXCLUDED.completed_at
                        """,
                    _plan_params(record),
                )
                if usage_events:
                    async with conn.cursor() as cursor:
                        await cursor.executemany(
                            """
                                INSERT INTO llm_usage_events (
                                    id, plan_id, user_id, agent, model, requests,
                                    input_tokens, output_tokens, total_tokens,
                                    cached_tokens, reasoning_tokens,
                                    provider_cost_usd, created_at
                                )
                                VALUES (
                                    %s, %s, %s, %s, %s, %s,
                                    %s, %s, %s,
                                    %s, %s,
                                    %s, %s
                                )
                                ON CONFLICT (id) DO NOTHING
                                """,
                            [
                                (
                                    event.id,
                                    event.plan_id or record.id,
                                    event.user_id or record.user_id,
                                    event.agent,
                                    event.model,
                                    event.requests,
                                    event.input_tokens,
                                    event.output_tokens,
                                    event.total_tokens,
                                    event.cached_tokens,
                                    event.reasoning_tokens,
                                    event.provider_cost_usd,
                                    event.created_at,
                                )
                                for event in usage_events
                            ],
                        )
        except psycopg.Error as exc:
            logger.error(
                "Planning database save failed (%s).",
                type(exc).__name__,
            )
            raise StorageUnavailableError(
                "Planning storage is temporarily unavailable."
            ) from exc

    async def get_plan(self, plan_id: str, *, user_id: str) -> PlanRecord | None:
        pool = await self._ensure_pool()
        try:
            async with (
                pool.connection() as conn,
                conn.cursor(row_factory=dict_row) as cursor,
            ):
                await cursor.execute(
                    "SELECT * FROM plans WHERE id = %s AND user_id = %s",
                    (plan_id, user_id),
                )
                row = await cursor.fetchone()
        except psycopg.Error as exc:
            logger.error(
                "Planning database read failed (%s).",
                type(exc).__name__,
            )
            raise StorageUnavailableError(
                "Planning storage is temporarily unavailable."
            ) from exc
        return _record_from_row(row) if row is not None else None

    async def list_trips(self, user_id: str, *, limit: int = 10) -> list[PlanRecord]:
        pool = await self._ensure_pool()
        try:
            async with (
                pool.connection() as conn,
                conn.cursor(row_factory=dict_row) as cursor,
            ):
                await cursor.execute(
                    """
                    SELECT * FROM plans
                    WHERE user_id = %s AND status = 'succeeded'
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (user_id, limit),
                )
                rows = await cursor.fetchall()
        except psycopg.Error as exc:
            logger.error(
                "Planning database history read failed (%s).",
                type(exc).__name__,
            )
            raise StorageUnavailableError(
                "Planning storage is temporarily unavailable."
            ) from exc
        return [_record_from_row(row) for row in rows]

    async def get_quota(
        self, user_id: str, *, usage_date: date, limit: int
    ) -> QuotaStatus:
        pool = await self._ensure_pool()
        try:
            async with pool.connection() as conn:
                cursor = await conn.execute(
                    """
                    SELECT used FROM plan_usage_daily
                    WHERE user_id = %s AND usage_date = %s
                    """,
                    (user_id, usage_date),
                )
                row = await cursor.fetchone()
        except psycopg.Error as exc:
            logger.error(
                "Planning database quota read failed (%s).",
                type(exc).__name__,
            )
            raise StorageUnavailableError(
                "Planning storage is temporarily unavailable."
            ) from exc
        used = int(row[0]) if row else 0
        return QuotaStatus(
            limit=limit,
            used=used,
            remaining=max(limit - used, 0),
            reset_at=quota_reset_at(usage_date),
        )


__all__ = [
    "PlanJobResponse",
    "PlanRecord",
    "PlanStore",
    "PostgresPlanStore",
    "QuotaExceededError",
    "QuotaStatus",
    "StorageError",
    "StorageNotConfiguredError",
    "StorageUnavailableError",
    "quota_reset_at",
]
