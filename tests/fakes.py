from __future__ import annotations

from copy import deepcopy
from datetime import UTC, date, datetime
from typing import Any

from app.store import (
    PlanRecord,
    QuotaExceededError,
    QuotaStatus,
    quota_reset_at,
)
from app.usage import UsageEvent


class FakePlanStore:
    """In-memory test double with the same quota and persistence semantics as Neon."""

    def __init__(self) -> None:
        self.plans: dict[str, PlanRecord] = {}
        self.daily: dict[tuple[str, date], int] = {}
        self.usage_events: list[UsageEvent] = []
        self.fail_on_save = False

    async def startup(self) -> None:
        return None

    async def shutdown(self) -> None:
        return None

    async def create_plan_with_quota(
        self,
        record: PlanRecord,
        *,
        usage_date: date,
        limit: int,
    ) -> QuotaStatus:
        key = (record.user_id, usage_date)
        used = self.daily.get(key, 0)
        if used >= limit:
            raise QuotaExceededError(used=used, limit=limit)
        used += 1
        self.daily[key] = used
        self.plans[record.id] = deepcopy(record)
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
        usage_events: tuple[UsageEvent, ...] | list[UsageEvent] = (),
    ) -> None:
        if self.fail_on_save:
            raise RuntimeError("simulated storage failure")
        existing = self.plans.get(record.id)
        if existing is not None:
            record = deepcopy(record)
            record.created_at = existing.created_at
            record.user_id = existing.user_id
            record.query = existing.query
        self.plans[record.id] = deepcopy(record)
        known = {event.id for event in self.usage_events}
        for event in usage_events:
            if event.id not in known:
                self.usage_events.append(deepcopy(event))
                known.add(event.id)

    async def get_plan(self, plan_id: str, *, user_id: str) -> PlanRecord | None:
        record = self.plans.get(plan_id)
        if record is None or record.user_id != user_id:
            return None
        return deepcopy(record)

    async def list_trips(self, user_id: str, *, limit: int = 10) -> list[PlanRecord]:
        records = [
            deepcopy(record)
            for record in self.plans.values()
            if record.user_id == user_id and record.status == "succeeded"
        ]
        records.sort(key=lambda record: record.created_at, reverse=True)
        return records[:limit]

    async def get_quota(
        self, user_id: str, *, usage_date: date, limit: int
    ) -> QuotaStatus:
        used = self.daily.get((user_id, usage_date), 0)
        return QuotaStatus(
            limit=limit,
            used=used,
            remaining=max(limit - used, 0),
            reset_at=quota_reset_at(usage_date),
        )


def make_plan_record(
    *,
    plan_id: str = "plan_1",
    user_id: str = "user_1",
    query: str = "Plan Lisbon",
    status: str = "pending",
    **overrides: Any,
) -> PlanRecord:
    now = datetime.now(UTC)
    values: dict[str, Any] = {
        "id": plan_id,
        "user_id": user_id,
        "query": query,
        "status": status,
        "created_at": now,
        "updated_at": now,
    }
    values.update(overrides)
    return PlanRecord(**values)
