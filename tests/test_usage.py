from types import SimpleNamespace

from app.usage import (
    UsageTracker,
    UsageTrackingLitellmModel,
    extract_provider_cost,
    usage_scope,
)


def test_usage_tracker_aggregates_provider_reported_cost_and_tokens() -> None:
    tracker = UsageTracker(plan_id="plan_1", user_id="user_1")
    tracker.record(
        agent="Travel Orchestrator",
        model="openrouter/example/model",
        input_tokens=1_000,
        output_tokens=200,
        total_tokens=1_200,
        cached_tokens=100,
        reasoning_tokens=50,
        provider_cost_usd=0.0012,
    )
    tracker.record(
        agent="Travel Orchestrator",
        model="openrouter/example/model",
        input_tokens=500,
        output_tokens=100,
        total_tokens=600,
        provider_cost_usd=0.0008,
    )
    tracker.record(
        agent="Itinerary Planner",
        model="openrouter/example/model",
        input_tokens=2_000,
        output_tokens=500,
        total_tokens=2_500,
        provider_cost_usd=0.003,
    )

    summary = tracker.summary()

    assert summary.requests == 3
    assert summary.priced_requests == 3
    assert summary.input_tokens == 3_500
    assert summary.output_tokens == 800
    assert summary.total_tokens == 4_300
    assert summary.cached_tokens == 100
    assert summary.reasoning_tokens == 50
    assert summary.cost_usd == 0.005
    assert summary.cost_source == "openrouter"
    by_agent = {item.agent: item for item in summary.by_agent}
    assert by_agent["Travel Orchestrator"].requests == 2
    assert by_agent["Travel Orchestrator"].cost_usd == 0.002
    assert by_agent["Itinerary Planner"].cost_usd == 0.003
    assert tracker.events[0].plan_id == "plan_1"
    assert tracker.events[0].user_id == "user_1"


def test_missing_provider_cost_does_not_produce_partial_total() -> None:
    tracker = UsageTracker()
    tracker.record(
        agent="Travel Orchestrator",
        model="openrouter/example/model",
        input_tokens=10,
        output_tokens=5,
        total_tokens=15,
        provider_cost_usd=0.001,
    )
    tracker.record(
        agent="Itinerary Planner",
        model="openrouter/example/model",
        input_tokens=20,
        output_tokens=10,
        total_tokens=30,
        provider_cost_usd=None,
    )

    summary = tracker.summary()

    assert summary.requests == 2
    assert summary.priced_requests == 1
    assert summary.cost_usd is None
    assert summary.cost_source is None
    by_agent = {item.agent: item for item in summary.by_agent}
    assert by_agent["Travel Orchestrator"].cost_usd == 0.001
    assert by_agent["Itinerary Planner"].cost_usd is None


def test_zero_cost_is_preserved_for_free_models() -> None:
    tracker = UsageTracker()
    tracker.record(
        agent="Travel Orchestrator",
        model="openrouter/example/model:free",
        input_tokens=10,
        output_tokens=5,
        total_tokens=15,
        provider_cost_usd=0.0,
    )

    summary = tracker.summary()

    assert summary.cost_usd == 0.0
    assert summary.cost_source == "openrouter"
    assert summary.priced_requests == 1


def test_extract_provider_cost_reads_openrouter_hidden_headers() -> None:
    response = SimpleNamespace(
        _hidden_params={
            "additional_headers": {"llm_provider-x-litellm-response-cost": 0.00042}
        }
    )
    assert extract_provider_cost(response) == 0.00042
    assert (
        extract_provider_cost(SimpleNamespace(_hidden_params={"response_cost": 0.1}))
        == 0.1
    )
    assert extract_provider_cost(SimpleNamespace()) is None
    assert (
        extract_provider_cost(
            SimpleNamespace(_hidden_params={"response_cost": float("nan")})
        )
        is None
    )


def test_tracking_model_records_tokens_and_cost_in_agent_scope() -> None:
    tracker = UsageTracker()
    model = object.__new__(UsageTrackingLitellmModel)
    model._usage_tracker = tracker
    model.model = "openrouter/example/model"
    response = SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=120,
            completion_tokens=30,
            total_tokens=150,
            prompt_tokens_details=SimpleNamespace(cached_tokens=12),
            completion_tokens_details=SimpleNamespace(reasoning_tokens=8),
        ),
        _hidden_params={
            "additional_headers": {"llm_provider-x-litellm-response-cost": 0.0007}
        },
    )

    with usage_scope("Travel Orchestrator"):
        model._record_usage(response)

    event = tracker.events[0]
    assert event.agent == "Travel Orchestrator"
    assert event.model == "openrouter/example/model"
    assert event.input_tokens == 120
    assert event.output_tokens == 30
    assert event.total_tokens == 150
    assert event.cached_tokens == 12
    assert event.reasoning_tokens == 8
    assert event.provider_cost_usd == 0.0007
