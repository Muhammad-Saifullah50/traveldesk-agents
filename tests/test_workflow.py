import asyncio
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.agents_def import TravelAgents
from app.config import Settings
from app.context import BudgetTier, SearchType, TripSpec
from app.workflow import TravelPlanningError, plan_trip


def _agents() -> TravelAgents:
    return TravelAgents(
        orchestrator=object(),  # type: ignore[arg-type]
        flights_search=object(),  # type: ignore[arg-type]
        hotels_search=object(),  # type: ignore[arg-type]
        attractions_search=object(),  # type: ignore[arg-type]
        logistics_search=object(),  # type: ignore[arg-type]
        itinerary_planner=object(),  # type: ignore[arg-type]
        synthesizer=object(),  # type: ignore[arg-type]
        clarifier=object(),  # type: ignore[arg-type]
    )


def _settings() -> Settings:
    return Settings(
        openrouter_api_key=SecretStr("test-key"),
        openrouter_model="openrouter/example/test-model",
        serpapi_api_key=SecretStr("test-serpapi-key"),
        tavily_api_key=SecretStr("test-tavily-key"),
    )


def test_plan_trip_runs_independent_searches_concurrently(
    monkeypatch,
) -> None:
    agents = _agents()
    spec = TripSpec(
        origin="Karachi",
        destination="Istanbul",
        dates="2026-10-10 to 2026-10-15",
        budget_tier=BudgetTier.MID_RANGE,
        interests=["food", "history"],
        search_plan=[
            SearchType.FLIGHTS,
            SearchType.HOTELS,
            SearchType.ATTRACTIONS,
            SearchType.LOGISTICS,
        ],
    )
    search_agents = {
        agents.flights_search,
        agents.hotels_search,
        agents.attractions_search,
        agents.logistics_search,
    }
    active_searches = 0
    max_active_searches = 0

    async def fake_run(*, starting_agent, input, context):
        nonlocal active_searches, max_active_searches
        if starting_agent is agents.orchestrator:
            return SimpleNamespace(final_output=spec)
        if starting_agent in search_agents:
            active_searches += 1
            max_active_searches = max(max_active_searches, active_searches)
            await asyncio.sleep(0.01)
            active_searches -= 1
            return SimpleNamespace(final_output="Search complete.")
        if starting_agent is agents.itinerary_planner:
            return SimpleNamespace(final_output="Day 1: Explore the old city.")
        if starting_agent is agents.synthesizer:
            return SimpleNamespace(final_output="# Istanbul Travel Brief")
        raise AssertionError("Unexpected agent")

    monkeypatch.setattr("app.workflow.Runner.run", fake_run)

    result = asyncio.run(
        plan_trip(
            "Plan a mid-range trip from Karachi to Istanbul",
            settings=_settings(),
            agents=agents,
        )
    )

    assert result.status == "success"
    assert result.spec.destination == "Istanbul"
    assert result.itinerary_markdown == "# Istanbul Travel Brief"
    assert max_active_searches == 4


def test_plan_trip_skips_dated_provider_searches_when_dates_are_ambiguous(
    monkeypatch,
) -> None:
    agents = _agents()
    spec = TripSpec(
        origin="Karachi",
        destination="Istanbul",
        dates="five days in October",
        budget_tier=BudgetTier.BUDGET,
        interests=[],
        search_plan=[
            SearchType.FLIGHTS,
            SearchType.HOTELS,
            SearchType.ATTRACTIONS,
            SearchType.LOGISTICS,
        ],
    )
    called_searches: list[object] = []
    search_agents = {
        agents.flights_search,
        agents.hotels_search,
        agents.attractions_search,
        agents.logistics_search,
    }

    async def fake_run(*, starting_agent, input, context):
        if starting_agent is agents.orchestrator:
            return SimpleNamespace(final_output=spec)
        if starting_agent in search_agents:
            called_searches.append(starting_agent)
            return SimpleNamespace(final_output="Search complete.")
        if starting_agent is agents.itinerary_planner:
            assert any("explicit travel date" in note for note in context.search_notes)
            assert any(
                "check-in and check-out" in note for note in context.search_notes
            )
            return SimpleNamespace(final_output="A general itinerary.")
        if starting_agent is agents.synthesizer:
            return SimpleNamespace(final_output="# General Travel Brief")
        raise AssertionError("Unexpected agent")

    monkeypatch.setattr("app.workflow.Runner.run", fake_run)

    asyncio.run(
        plan_trip("Plan a five-day October trip", settings=_settings(), agents=agents)
    )

    assert agents.flights_search not in called_searches
    assert agents.hotels_search not in called_searches
    assert agents.attractions_search in called_searches
    assert agents.logistics_search in called_searches


def test_search_agent_failure_does_not_stop_synthesis(monkeypatch) -> None:
    agents = _agents()
    spec = TripSpec(
        origin="Karachi",
        destination="Istanbul",
        dates="2026-10-10 to 2026-10-15",
        budget_tier=BudgetTier.MID_RANGE,
        interests=["history"],
        search_plan=[SearchType.ATTRACTIONS, SearchType.LOGISTICS],
    )
    synthesis_ran = False

    async def fake_run(*, starting_agent, input, context):
        nonlocal synthesis_ran
        if starting_agent is agents.orchestrator:
            return SimpleNamespace(final_output=spec)
        if starting_agent is agents.attractions_search:
            raise RuntimeError("simulated provider failure")
        if starting_agent is agents.logistics_search:
            return SimpleNamespace(final_output="Search complete.")
        if starting_agent is agents.itinerary_planner:
            assert any(
                "Attractions search failed" in note for note in context.search_notes
            )
            return SimpleNamespace(final_output="Day 1: Explore.")
        if starting_agent is agents.synthesizer:
            synthesis_ran = True
            return SimpleNamespace(final_output="# Istanbul Brief")
        raise AssertionError("Unexpected agent")

    monkeypatch.setattr("app.workflow.Runner.run", fake_run)

    result = asyncio.run(
        plan_trip("Plan a trip to Istanbul", settings=_settings(), agents=agents)
    )

    assert synthesis_ran
    assert result.itinerary_markdown == "# Istanbul Brief"


def test_only_planned_searches_run_and_booked_flights_are_skipped(monkeypatch) -> None:
    agents = _agents()
    spec = TripSpec(
        origin="Karachi",
        destination="Istanbul",
        dates="2026-10-10 to 2026-10-15",
        budget_tier=BudgetTier.MID_RANGE,
        interests=["food"],
        search_plan=[SearchType.ATTRACTIONS, SearchType.LOGISTICS],
    )
    called_searches: list[object] = []
    search_agents = {
        agents.flights_search,
        agents.hotels_search,
        agents.attractions_search,
        agents.logistics_search,
    }

    async def fake_run(*, starting_agent, input, context):
        if starting_agent is agents.orchestrator:
            return SimpleNamespace(final_output=spec)
        if starting_agent in search_agents:
            called_searches.append(starting_agent)
            return SimpleNamespace(final_output="Search complete.")
        if starting_agent is agents.itinerary_planner:
            return SimpleNamespace(final_output="Day 1: Explore.")
        if starting_agent is agents.synthesizer:
            return SimpleNamespace(final_output="# Brief")
        raise AssertionError("Unexpected agent")

    monkeypatch.setattr("app.workflow.Runner.run", fake_run)

    asyncio.run(
        plan_trip(
            "Flights are already booked. Plan attractions for Istanbul.",
            settings=_settings(),
            agents=agents,
        )
    )

    assert agents.attractions_search in called_searches
    assert agents.logistics_search in called_searches
    assert agents.flights_search not in called_searches
    assert agents.hotels_search not in called_searches


def test_unconfigured_providers_are_not_called_and_are_reported(monkeypatch) -> None:
    agents = _agents()
    spec = TripSpec(
        origin="Karachi",
        destination="Istanbul",
        dates="2026-10-10 to 2026-10-15",
        budget_tier=BudgetTier.MID_RANGE,
        interests=[],
        search_plan=[
            SearchType.FLIGHTS,
            SearchType.HOTELS,
            SearchType.ATTRACTIONS,
            SearchType.LOGISTICS,
        ],
    )
    search_agents = {
        agents.flights_search,
        agents.hotels_search,
        agents.attractions_search,
        agents.logistics_search,
    }
    called_searches: list[object] = []

    async def fake_run(*, starting_agent, input, context):
        if starting_agent is agents.orchestrator:
            return SimpleNamespace(final_output=spec)
        if starting_agent in search_agents:
            called_searches.append(starting_agent)
            return SimpleNamespace(final_output="Search complete.")
        if starting_agent is agents.itinerary_planner:
            assert context.search_status["flights"] == "unavailable"
            assert context.search_status["hotels"] == "unavailable"
            assert any(
                "SerpAPI is not configured" in note for note in context.search_notes
            )
            assert any(
                "Tavily is not configured" in note for note in context.search_notes
            )
            return SimpleNamespace(final_output="Day 1: Explore.")
        if starting_agent is agents.synthesizer:
            return SimpleNamespace(final_output="# Brief")
        raise AssertionError("Unexpected agent")

    monkeypatch.setattr("app.workflow.Runner.run", fake_run)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    settings = Settings(
        _env_file=None,
        openrouter_api_key=SecretStr("test-key"),
        openrouter_model="openrouter/example/test-model",
    )
    asyncio.run(plan_trip("Plan a trip to Istanbul", settings=settings, agents=agents))

    assert called_searches == []


def test_invalid_orchestrator_output_raises_travel_planning_error(monkeypatch) -> None:
    agents = _agents()

    async def fake_run(*, starting_agent, input, context):
        if starting_agent is agents.orchestrator:
            return SimpleNamespace(final_output={"destination": "Istanbul"})
        raise AssertionError("Later agents should not run")

    monkeypatch.setattr("app.workflow.Runner.run", fake_run)

    with pytest.raises(TravelPlanningError):
        asyncio.run(plan_trip("Plan a trip", settings=_settings(), agents=agents))
