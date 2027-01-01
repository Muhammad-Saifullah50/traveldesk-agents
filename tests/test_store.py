import asyncio
import os
import uuid
from datetime import UTC, date, datetime

import pytest

from app.context import (
    BudgetTier,
    PlanResponse,
    PlanStepState,
    TripSpec,
    UsageSummary,
)
from app.store import (
    PlanRecord,
    PostgresPlanStore,
    QuotaExceededError,
)
from app.usage import UsageEvent

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to a disposable Neon/Postgres database to run.",
)
def test_postgres_store_quota_persistence_and_history() -> None:
    async def scenario() -> None:
        store = PostgresPlanStore(database_url=TEST_DATABASE_URL)
        await store.startup()
        try:
            user_id = f"user_{uuid.uuid4().hex}"
            day = date(2026, 12, 30)
            plan_id = uuid.uuid4().hex
            now = datetime.now(UTC)
            spec = TripSpec(
                origin="Karachi",
                destination="Lisbon",
                dates="2027-09-12 to 2027-09-17",
                budget_tier=BudgetTier.MID_RANGE,
                interests=["food"],
                search_plan=[],
            )
            result = PlanResponse(
                status="success",
                spec=spec,
                itinerary_markdown="# Lisbon",
                usage=UsageSummary(
                    requests=1,
                    priced_requests=1,
                    input_tokens=10,
                    output_tokens=5,
                    total_tokens=15,
                    cost_usd=0.0005,
                    cost_source="openrouter",
                ),
            )
            record = PlanRecord(
                id=plan_id,
                user_id=user_id,
                query="Plan Lisbon",
                status="pending",
                steps=[PlanStepState(key="parse", label="Understanding")],
                created_at=now,
                updated_at=now,
            )

            first = await store.create_plan_with_quota(record, usage_date=day, limit=2)
            assert first.used == 1
            assert first.remaining == 1

            record.status = "succeeded"
            record.steps[0].status = "completed"
            record.result = result
            record.usage = result.usage
            record.completed_at = now
            event = UsageEvent(
                id=uuid.uuid4().hex,
                plan_id=plan_id,
                user_id=user_id,
                agent="Travel Orchestrator",
                model="openrouter/example/model",
                input_tokens=10,
                output_tokens=5,
                total_tokens=15,
                provider_cost_usd=0.0005,
            )
            await store.save_plan(record, usage_events=[event])
            await store.save_plan(record, usage_events=[event])

            saved = await store.get_plan(plan_id, user_id=user_id)
            assert saved is not None
            assert saved.result is not None
            assert saved.result.itinerary_markdown == "# Lisbon"
            assert saved.usage is not None
            assert saved.usage.cost_usd == 0.0005
            assert saved.steps[0].status == "completed"
            assert await store.get_plan(plan_id, user_id="other") is None

            history = await store.list_trips(user_id, limit=10)
            assert [item.id for item in history] == [plan_id]

            second_plan = PlanRecord(
                id=uuid.uuid4().hex,
                user_id=user_id,
                query="Second",
                status="pending",
                created_at=now,
                updated_at=now,
            )
            second = await store.create_plan_with_quota(
                second_plan, usage_date=day, limit=2
            )
            assert second.used == 2
            with pytest.raises(QuotaExceededError) as raised:
                await store.create_plan_with_quota(
                    PlanRecord(
                        id=uuid.uuid4().hex,
                        user_id=user_id,
                        query="Third",
                        status="pending",
                        created_at=now,
                        updated_at=now,
                    ),
                    usage_date=day,
                    limit=2,
                )
            assert raised.value.used == 2
            quota = await store.get_quota(user_id, usage_date=day, limit=2)
            assert quota.used == 2
            assert quota.remaining == 0
        finally:
            await store.shutdown()

    asyncio.run(scenario())
