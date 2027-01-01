import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import main
from app.agents_def import AgentConfigurationError
from app.auth import get_current_user
from app.context import (
    ClarificationAnswer,
    ClarificationExchange,
    ClarificationQuestion,
    PlanResponse,
    PlanStepState,
    QuotaResponse,
    TravelContext,
    TripSpec,
    TripSummary,
)
from app.jobs import (
    InvalidClarificationAnswersError,
    JobNotAwaitingAnswersError,
    JobNotFoundError,
    PlanJobManager,
    PlanJobResponse,
)
from app.store import QuotaExceededError
from app.usage import UsageTracker
from app.workflow import ClarificationRequired
from tests.fakes import FakePlanStore

client = TestClient(main.app)


def _plan_response(*, cost: float | None = 0.0012) -> PlanResponse:
    return PlanResponse(
        status="success",
        spec=TripSpec(
            origin="Karachi",
            destination="Lisbon",
            dates="2027-09-12 to 2027-09-17",
            budget_tier="mid-range",
            interests=["food"],
            search_plan=["attractions"],
        ),
        itinerary_markdown="# Lisbon Travel Brief",
        search_status={"attractions": "completed"},
        search_notes=[],
    )


class FakeSession:
    def __init__(
        self,
        *,
        tracker: UsageTracker | None = None,
        on_progress: Any = None,
        script: list[Any] | None = None,
    ) -> None:
        self.tracker = tracker or UsageTracker()
        self.on_progress = on_progress
        self.context = TravelContext(user_query="")
        self.script = list(script or [])

    def _emit(self, key: str, status: str, detail: str | None = None) -> None:
        if self.on_progress is not None:
            self.on_progress(key, status, detail)

    async def start(self) -> PlanResponse:
        if not self.script:
            return _plan_response()
        action = self.script.pop(0)
        if isinstance(action, BaseException):
            raise action
        if callable(action):
            return await action()
        return action

    async def submit_answers(self, answers: list[ClarificationAnswer]) -> PlanResponse:
        if self.context.clarification_history:
            self.context.clarification_history[-1].answers = answers
        if not self.script:
            return _plan_response()
        action = self.script.pop(0)
        if isinstance(action, BaseException):
            raise action
        if callable(action):
            return await action()
        return action


def _session_factory(session: FakeSession):
    def factory(
        query: str,
        *,
        on_progress: Any = None,
        clarification_enabled: bool = False,
        tracker: UsageTracker | None = None,
    ) -> FakeSession:
        session.on_progress = on_progress
        if tracker is not None:
            session.tracker = tracker
        return session

    return factory


async def _wait_for_status(
    manager: PlanJobManager,
    job_id: str,
    statuses: set[str],
    *,
    user_id: str = "user_1",
) -> PlanJobResponse:
    for _ in range(300):
        snapshot = await manager.get(job_id, user_id=user_id)
        if snapshot is not None and snapshot.status in statuses:
            return snapshot
        await asyncio.sleep(0.01)
    raise AssertionError(f"job did not reach {statuses}")


def test_job_manager_reports_progress_result_and_owner_scope(monkeypatch) -> None:
    events: list[tuple[str, str, str | None]] = []

    async def fake_start() -> PlanResponse:
        def emit(key: str, status: str, detail: str | None = None) -> None:
            events.append((key, status, detail))
            if session.on_progress is not None:
                session.on_progress(key, status, detail)

        emit("parse", "running", "Reading your request…")
        emit("parse", "completed", "Lisbon · September")
        emit("hotels", "skipped", "Dates were not explicit")
        emit("synthesize", "completed", "Travel brief ready")
        session.tracker.record(
            agent="Travel Orchestrator",
            model="openrouter/example/test-model",
            input_tokens=100,
            output_tokens=25,
            total_tokens=125,
            provider_cost_usd=0.0012,
        )
        return _plan_response()

    session = FakeSession(script=[fake_start])

    def factory(
        query: str, *, on_progress=None, clarification_enabled=False, tracker=None
    ):
        session.on_progress = on_progress
        if tracker is not None:
            session.tracker = tracker
        return session

    monkeypatch.setattr("app.jobs.create_planning_session", factory)

    async def scenario() -> tuple[PlanJobResponse, PlanJobManager]:
        manager = PlanJobManager(store=FakePlanStore())
        created = await manager.start(user_id="user_1", query="Plan Lisbon")
        assert created.status == "pending"
        assert len(created.steps) == 7
        assert await manager.get(created.id, user_id="other_user") is None
        snapshot = await _wait_for_status(manager, created.id, {"succeeded", "failed"})
        return snapshot, manager

    snapshot, _manager = asyncio.run(scenario())

    assert snapshot.status == "succeeded"
    assert snapshot.result is not None
    assert snapshot.result.itinerary_markdown == "# Lisbon Travel Brief"
    assert snapshot.usage is not None
    assert snapshot.usage.cost_usd == 0.0012
    assert snapshot.usage.total_tokens == 125
    steps = {step.key: step for step in snapshot.steps}
    assert steps["parse"].status == "completed"
    assert steps["hotels"].status == "skipped"
    assert steps["hotels"].detail == "Dates were not explicit"
    assert steps["synthesize"].status == "completed"
    assert events[-1] == ("synthesize", "completed", "Travel brief ready")


def test_job_manager_hides_upstream_error_details(monkeypatch) -> None:
    session = FakeSession(
        script=[RuntimeError("secret upstream detail sk_test_do_not_leak")]
    )

    async def failing_start() -> PlanResponse:
        assert session.on_progress is not None
        session.on_progress("plan", "running", "Drafting")
        raise RuntimeError("secret upstream detail sk_test_do_not_leak")

    session.script = [failing_start]
    monkeypatch.setattr(
        "app.jobs.create_planning_session",
        _session_factory(session),
    )

    async def scenario() -> PlanJobResponse:
        manager = PlanJobManager(store=FakePlanStore())
        created = await manager.start(user_id="user_1", query="Plan Lisbon")
        return await _wait_for_status(manager, created.id, {"succeeded", "failed"})

    snapshot = asyncio.run(scenario())

    assert snapshot.status == "failed"
    assert snapshot.error == (
        "Travel planning failed because an upstream service was unavailable."
    )
    assert "secret" not in snapshot.error.lower()
    assert {step.key: step.status for step in snapshot.steps}["plan"] == "failed"


def test_job_manager_surfaces_configuration_errors(monkeypatch) -> None:
    async def unconfigured_start() -> PlanResponse:
        raise AgentConfigurationError(
            "Set OPENROUTER_API_KEY and OPENROUTER_MODEL to enable trip planning."
        )

    session = FakeSession(script=[unconfigured_start])
    monkeypatch.setattr(
        "app.jobs.create_planning_session",
        _session_factory(session),
    )

    async def scenario() -> PlanJobResponse:
        manager = PlanJobManager(store=FakePlanStore())
        created = await manager.start(user_id="user_1", query="Plan Lisbon")
        return await _wait_for_status(manager, created.id, {"succeeded", "failed"})

    snapshot = asyncio.run(scenario())

    assert snapshot.status == "failed"
    assert snapshot.error is not None
    assert "OPENROUTER_API_KEY" in snapshot.error


def test_job_manager_pauses_for_answers_and_resumes_same_session(monkeypatch) -> None:
    questions = [
        ClarificationQuestion(
            id="dates",
            prompt="Which exact dates should we use?",
            options=["2027-09-12 to 2027-09-17"],
        )
    ]

    async def clarifying_start() -> PlanResponse:
        session.context.clarification_rounds = 1
        session.context.clarification_history.append(
            ClarificationExchange(
                round=1, questions=questions, asked_at=datetime.now(UTC)
            )
        )
        session.tracker.record(
            agent="Travel Orchestrator",
            model="openrouter/example/test-model",
            input_tokens=80,
            output_tokens=20,
            total_tokens=100,
            provider_cost_usd=0.0005,
        )
        raise ClarificationRequired(questions)

    async def resumed() -> PlanResponse:
        assert session.context.clarification_history[-1].answers[0].answer == (
            "2027-09-12 to 2027-09-17"
        )
        session.tracker.record(
            agent="Travel Brief Synthesizer",
            model="openrouter/example/test-model",
            input_tokens=200,
            output_tokens=100,
            total_tokens=300,
            provider_cost_usd=0.001,
        )
        result = _plan_response()
        result.usage = session.tracker.summary()
        return result

    session = FakeSession(script=[clarifying_start, resumed])
    monkeypatch.setattr(
        "app.jobs.create_planning_session",
        _session_factory(session),
    )
    store = FakePlanStore()

    async def scenario() -> None:
        manager = PlanJobManager(store=store)
        created = await manager.start(user_id="user_1", query="Plan Lisbon")
        paused = await _wait_for_status(manager, created.id, {"needs_input"})
        assert paused.questions == questions
        assert paused.usage is not None
        assert paused.usage.requests == 1
        assert {step.key: step.status for step in paused.steps}[
            "parse"
        ] == "needs_input"

        with_answers = [
            ClarificationAnswer(question_id="dates", answer="2027-09-12 to 2027-09-17")
        ]
        with pytest.raises(InvalidClarificationAnswersError):
            await manager.submit_answers(
                created.id,
                user_id="user_1",
                answers=[ClarificationAnswer(question_id="wrong", answer="x")],
            )
        accepted = await manager.submit_answers(
            created.id, user_id="user_1", answers=with_answers
        )
        assert accepted.status == "running"
        assert accepted.questions == []
        with pytest.raises(JobNotAwaitingAnswersError):
            await manager.submit_answers(
                created.id, user_id="user_1", answers=with_answers
            )

        finished = await _wait_for_status(manager, created.id, {"succeeded", "failed"})
        assert finished.status == "succeeded"
        assert finished.usage is not None
        assert finished.usage.requests == 2
        assert finished.usage.cost_usd == 0.0015
        assert finished.result is not None
        assert finished.result.usage is not None
        assert finished.result.usage.cost_usd == 0.0015

        record = await store.get_plan(created.id, user_id="user_1")
        assert record is not None
        assert len(record.clarifications) == 1
        assert record.clarifications[0].answers[0].answer == "2027-09-12 to 2027-09-17"
        assert len(store.usage_events) == 2
        assert store.daily[("user_1", paused.created_at.astimezone(UTC).date())] == 1
        quota = await manager.get_quota(user_id="user_1")
        assert quota.used == 1

    asyncio.run(scenario())


def test_job_manager_saves_failed_plan_usage_and_trip_history(monkeypatch) -> None:
    async def failing_after_usage() -> PlanResponse:
        session.tracker.record(
            agent="Travel Orchestrator",
            model="openrouter/example/test-model",
            input_tokens=10,
            output_tokens=5,
            total_tokens=15,
            provider_cost_usd=None,
        )
        raise RuntimeError("upstream failure")

    session = FakeSession(script=[failing_after_usage])
    monkeypatch.setattr(
        "app.jobs.create_planning_session",
        _session_factory(session),
    )
    store = FakePlanStore()

    async def scenario() -> None:
        manager = PlanJobManager(store=store)
        created = await manager.start(user_id="user_1", query="Plan Lisbon")
        failed = await _wait_for_status(manager, created.id, {"succeeded", "failed"})
        assert failed.status == "failed"
        assert failed.usage is not None
        assert failed.usage.cost_usd is None
        assert failed.usage.priced_requests == 0
        record = await store.get_plan(created.id, user_id="user_1")
        assert record is not None
        assert record.usage is not None
        assert record.usage.cost_usd is None
        assert len(store.usage_events) == 1
        assert await manager.list_trips(user_id="user_1") == []

    asyncio.run(scenario())


class _StubJobManager:
    def __init__(self) -> None:
        now = datetime.now(UTC)
        self.now = now
        self.submitted: list[ClarificationAnswer] = []
        self.job = PlanJobResponse(
            id="job_ok",
            status="pending",
            steps=[
                PlanStepState(
                    key="parse",
                    label="Understanding your trip",
                )
            ],
            created_at=now,
            updated_at=now,
        )

    async def start(self, *, user_id: str, query: str) -> PlanJobResponse:
        assert user_id == "user_test_123"
        assert query == "Plan Lisbon"
        return self.job

    async def get(self, job_id: str, *, user_id: str) -> PlanJobResponse | None:
        if job_id == "job_ok" and user_id == "user_test_123":
            return self.job
        return None

    async def submit_answers(
        self,
        job_id: str,
        *,
        user_id: str,
        answers: list[ClarificationAnswer],
    ) -> PlanJobResponse:
        assert user_id == "user_test_123"
        if job_id == "job_missing":
            raise JobNotFoundError
        if job_id == "job_done":
            raise JobNotAwaitingAnswersError
        if job_id != "job_ok" or answers[0].question_id != "dates":
            raise InvalidClarificationAnswersError("Mismatch")
        self.submitted = list(answers)
        return self.job.model_copy(update={"status": "running"})

    async def get_quota(self, *, user_id: str) -> QuotaResponse:
        assert user_id == "user_test_123"
        return QuotaResponse(
            limit=10,
            used=2,
            remaining=8,
            reset_at=self.now,
        )

    async def list_trips(self, *, user_id: str, limit: int = 10) -> list[TripSummary]:
        assert user_id == "user_test_123"
        assert limit == 10
        return [
            TripSummary(
                id="trip_1",
                query="Plan Lisbon",
                origin="Karachi",
                destination="Lisbon",
                dates="September 2027",
                created_at=self.now,
                total_tokens=120,
                cost_usd=0.0004,
            )
        ]

    async def get_trip(self, plan_id: str, *, user_id: str) -> PlanJobResponse | None:
        if plan_id == "trip_1" and user_id == "user_test_123":
            return self.job
        return None


def test_job_endpoints_start_and_read_owned_job(monkeypatch) -> None:
    assert client.post("/plan/jobs", json={"query": "Plan Lisbon"}).status_code == 401

    monkeypatch.setattr(main, "job_manager", _StubJobManager())
    main.app.dependency_overrides[get_current_user] = lambda: {"sub": "user_test_123"}
    try:
        created = client.post("/plan/jobs", json={"query": "Plan Lisbon"})
        fetched = client.get("/plan/jobs/job_ok")
        missing = client.get("/plan/jobs/job_missing")
    finally:
        main.app.dependency_overrides.pop(get_current_user, None)

    assert created.status_code == 202
    assert created.json()["id"] == "job_ok"
    assert created.json()["status"] == "pending"
    assert fetched.status_code == 200
    assert fetched.json()["steps"][0]["label"] == "Understanding your trip"
    assert missing.status_code == 404


def test_job_start_returns_429_when_daily_limit_is_reached(monkeypatch) -> None:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(
        "app.jobs.create_planning_session", lambda *a, **k: FakeSession()
    )
    store = FakePlanStore()

    async def scenario() -> None:
        manager = PlanJobManager(store=store, daily_limit=1, now_fn=lambda: now)
        first = await manager.start(user_id="user_1", query="Plan Lisbon")
        assert await manager.get(first.id, user_id="user_1") is not None
        try:
            await manager.start(user_id="user_1", query="Second plan")
        except QuotaExceededError as exc:
            assert exc.used == 1
            assert exc.limit == 1
            assert exc.reset_at == datetime(2026, 12, 31, 0, 0, tzinfo=UTC)
        else:
            raise AssertionError("expected QuotaExceededError")
        # A different account has its own quota.
        other = await manager.start(user_id="user_2", query="Plan Porto")
        assert other.id != first.id

    asyncio.run(scenario())


def test_answers_quota_and_history_endpoints(monkeypatch) -> None:
    assert client.get("/plan/quota").status_code == 401
    assert client.get("/plan/trips").status_code == 401
    assert (
        client.post(
            "/plan/jobs/job_ok/answers",
            json={
                "answers": [
                    {"question_id": "dates", "answer": "September", "skipped": False}
                ]
            },
        ).status_code
        == 401
    )

    stub = _StubJobManager()
    monkeypatch.setattr(main, "job_manager", stub)
    main.app.dependency_overrides[get_current_user] = lambda: {"sub": "user_test_123"}
    try:
        quota = client.get("/plan/quota")
        trips = client.get("/plan/trips")
        trip = client.get("/plan/trips/trip_1")
        missing_trip = client.get("/plan/trips/missing")
        accepted = client.post(
            "/plan/jobs/job_ok/answers",
            json={
                "answers": [
                    {"question_id": "dates", "answer": "September", "skipped": False}
                ]
            },
        )
        mismatch = client.post(
            "/plan/jobs/job_ok/answers",
            json={
                "answers": [{"question_id": "wrong", "answer": "x", "skipped": False}]
            },
        )
        done = client.post(
            "/plan/jobs/job_done/answers",
            json={
                "answers": [
                    {"question_id": "dates", "answer": "September", "skipped": False}
                ]
            },
        )
        missing_job = client.post(
            "/plan/jobs/job_missing/answers",
            json={
                "answers": [
                    {"question_id": "dates", "answer": "September", "skipped": False}
                ]
            },
        )
        invalid_body = client.post(
            "/plan/jobs/job_ok/answers",
            json={"answers": []},
        )
    finally:
        main.app.dependency_overrides.pop(get_current_user, None)

    assert quota.status_code == 200
    assert quota.json()["remaining"] == 8
    assert trips.status_code == 200
    assert trips.json()[0]["destination"] == "Lisbon"
    assert trip.status_code == 200
    assert trip.json()["id"] == "job_ok"
    assert missing_trip.status_code == 404
    assert accepted.status_code == 202
    assert accepted.json()["status"] == "running"
    assert stub.submitted[0].question_id == "dates"
    assert mismatch.status_code == 422
    assert done.status_code == 409
    assert missing_job.status_code == 404
    assert invalid_body.status_code == 422


def test_daily_quota_429_includes_retry_and_rate_limit_headers(monkeypatch) -> None:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    store = FakePlanStore()
    session = FakeSession()
    monkeypatch.setattr(
        "app.jobs.create_planning_session",
        _session_factory(session),
    )
    manager = PlanJobManager(store=store, daily_limit=1, now_fn=lambda: now)
    monkeypatch.setattr(main, "job_manager", manager)
    main.app.dependency_overrides[get_current_user] = lambda: {"sub": "user_1"}
    try:
        first = client.post("/plan", json={"query": "Plan Lisbon"})
        second = client.post("/plan", json={"query": "Plan Porto"})
        job_blocked = client.post("/plan/jobs", json={"query": "Plan Porto"})
        blank = client.post("/plan", json={"query": "   "})
    finally:
        main.app.dependency_overrides.pop(get_current_user, None)

    assert first.status_code == 200
    assert first.json()["status"] == "success"
    assert second.status_code == 429
    assert 0 < int(second.headers["retry-after"]) <= 86_400
    assert second.headers["x-ratelimit-limit"] == "1"
    assert second.headers["x-ratelimit-remaining"] == "0"
    assert second.headers["x-ratelimit-reset"] == str(
        int(datetime(2026, 12, 31, 0, 0, tzinfo=UTC).timestamp())
    )
    assert "Daily plan limit reached" in second.json()["detail"]
    assert job_blocked.status_code == 429
    assert blank.status_code == 422
    assert store.daily[("user_1", now.date())] == 1
