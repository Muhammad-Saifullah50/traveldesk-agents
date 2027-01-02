"""Lightweight MLOps evals: golden routing/grounding cases.

These tests run with fake agents (no network/model calls) and act as a
regression gate for prompt/config-sensitive workflow behavior.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from pydantic import SecretStr

from app.agents_def import TravelAgents
from app.config import Settings
from app.context import BudgetTier, SearchType, TripSpec
from app.workflow import plan_trip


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


def _run(spec: TripSpec, query: str) -> tuple[object, list[object], dict[str, str]]:
    agents = _agents()
    called: list[object] = []
    search_agents = {
        agents.flights_search: SearchType.FLIGHTS,
        agents.hotels_search: SearchType.HOTELS,
        agents.attractions_search: SearchType.ATTRACTIONS,
        agents.logistics_search: SearchType.LOGISTICS,
    }

    async def fake_run(*, starting_agent, input, context):
        if starting_agent is agents.orchestrator:
            return SimpleNamespace(final_output=spec)
        if starting_agent in search_agents:
            called.append(starting_agent)
            return SimpleNamespace(final_output="Search complete.")
        if starting_agent is agents.itinerary_planner:
            return SimpleNamespace(final_output="Draft itinerary")
        if starting_agent is agents.synthesizer:
            return SimpleNamespace(final_output="# Brief\n\nNo live data invented.")
        raise AssertionError("Unexpected agent")

    # Monkeypatch locally by importing workflow module.
    from app import workflow

    original = workflow.Runner.run
    workflow.Runner.run = fake_run  # type: ignore[assignment]
    try:
        result = asyncio.run(plan_trip(query, settings=_settings(), agents=agents))
    finally:
        workflow.Runner.run = original  # type: ignore[assignment]
    return result, called, result.search_status


def test_golden_booked_flights_skips_flight_search() -> None:
    spec = TripSpec(
        origin="Karachi",
        destination="Dubai",
        dates="2026-12-03 to 2026-12-07",
        budget_tier=BudgetTier.LUXURY,
        interests=["shopping"],
        search_plan=[SearchType.HOTELS, SearchType.ATTRACTIONS, SearchType.LOGISTICS],
    )
    result, called, _ = _run(spec, "Flights already booked. Plan Dubai.")
    assert result.spec.search_plan == spec.search_plan
    assert len(called) == 3


def test_golden_ambiguous_dates_skips_dated_providers() -> None:
    spec = TripSpec(
        origin="Karachi",
        destination="Istanbul",
        dates="next spring for about a week",
        budget_tier=BudgetTier.MID_RANGE,
        interests=["food"],
        search_plan=[
            SearchType.FLIGHTS,
            SearchType.HOTELS,
            SearchType.ATTRACTIONS,
            SearchType.LOGISTICS,
        ],
    )
    result, called, status = _run(spec, "Plan Istanbul next spring")
    assert len(called) == 2  # attractions + logistics only
    assert status["flights"] == "skipped"
    assert status["hotels"] == "skipped"
    assert any("date" in note.lower() for note in result.search_notes)


def test_golden_response_has_no_fabricated_claim_when_unavailable() -> None:
    # No SerpAPI key: flight search should be marked unavailable, not called.
    agents = _agents()
    spec = TripSpec(
        origin="Karachi",
        destination="Istanbul",
        dates="2026-10-10 to 2026-10-15",
        budget_tier=BudgetTier.MID_RANGE,
        interests=["history"],
        search_plan=[SearchType.FLIGHTS, SearchType.ATTRACTIONS],
    )
    called: list[object] = []

    async def fake_run(*, starting_agent, input, context):
        if starting_agent is agents.orchestrator:
            return SimpleNamespace(final_output=spec)
        if starting_agent is agents.flights_search:
            called.append("flights")
            return SimpleNamespace(final_output="should not run")
        if starting_agent is agents.attractions_search:
            called.append("attractions")
            context.attractions_data = [
                {"name": "Hagia Sophia", "url": "https://example.com"}
            ]
            context.search_status["attractions"] = "completed"
            return SimpleNamespace(final_output="ok")
        if starting_agent is agents.itinerary_planner:
            return SimpleNamespace(final_output="Draft")
        if starting_agent is agents.synthesizer:
            return SimpleNamespace(final_output="# Brief\n\nFlights were not searched.")
        raise AssertionError("Unexpected agent")

    from app import workflow

    original = workflow.Runner.run
    workflow.Runner.run = fake_run  # type: ignore[assignment]
    try:
        result = asyncio.run(
            plan_trip(
                "Plan Istanbul",
                settings=Settings(
                    openrouter_api_key=SecretStr("test-key"),
                    openrouter_model="openrouter/example/test-model",
                    tavily_api_key=SecretStr("test-tavily-key"),
                    serpapi_api_key=None,
                ),
                agents=agents,
            )
        )
    finally:
        workflow.Runner.run = original  # type: ignore[assignment]

    assert "flights" not in called
    assert result.search_status["flights"] == "unavailable"
    assert "not searched" in result.itinerary_markdown.lower() or result.search_notes
