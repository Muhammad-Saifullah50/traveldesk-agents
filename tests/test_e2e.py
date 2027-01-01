import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
from agents import RunContextWrapper
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import auth
from app.config import Settings, get_settings
from app.context import BudgetTier, SearchType, TripSpec
from app.jobs import PlanJobManager
from app.main import app
from app.tools.tavily_tool import search_attractions
from tests.fakes import FakePlanStore

client = TestClient(app)


def _test_settings() -> Settings:
    return Settings(
        openrouter_api_key="test-openrouter-key",
        openrouter_model="openrouter/example/test-model",
        serpapi_api_key="test-serpapi-key",
        tavily_api_key="test-tavily-key",
        clerk_jwks_url="https://clerk.example/.well-known/jwks.json",
        clerk_issuer="https://clerk.example",
        clerk_authorized_parties=["http://localhost:3000"],
    )


def _token(private_key: object) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "iss": "https://clerk.example",
            "sub": "user_e2e",
            "azp": "http://localhost:3000",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )


def test_plan_request_end_to_end_with_controlled_model_and_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        auth,
        "_jwks_client",
        lambda _url: SimpleNamespace(
            get_signing_key_from_jwt=lambda _token: SimpleNamespace(
                key=private_key.public_key()
            )
        ),
    )
    app.dependency_overrides[get_settings] = _test_settings
    search_calls: list[str] = []
    captured_brief_input: dict[str, object] = {}

    async def fake_post_json(**kwargs: object) -> dict:
        search_calls.append("tavily")
        return {
            "results": [
                {
                    "title": "Historic walking route",
                    "url": "https://example.test/walk",
                    "content": "A source-backed suggestion.",
                    "score": 0.9,
                }
            ]
        }

    async def fake_run(*, starting_agent, input, context):
        if starting_agent.name == "Travel Orchestrator":
            return SimpleNamespace(
                final_output=TripSpec(
                    origin="Karachi",
                    destination="Istanbul",
                    dates="2027-01-10 to 2027-01-15",
                    budget_tier=BudgetTier.MID_RANGE,
                    interests=["history"],
                    search_plan=[SearchType.ATTRACTIONS],
                )
            )
        if starting_agent.name == "Attractions Search Agent":
            tool_output = await search_attractions.__wrapped__(
                RunContextWrapper(context)
            )
            assert json.loads(tool_output)["status"] == "completed"
            return SimpleNamespace(final_output=tool_output)
        if starting_agent.name == "Itinerary Planner":
            assert context.attractions_data[0]["url"] == "https://example.test/walk"
            return SimpleNamespace(final_output="Day 1: Historic walking route.")
        if starting_agent.name == "Travel Brief Synthesizer":
            captured_brief_input.update(json.loads(input))
            return SimpleNamespace(
                final_output=(
                    "# Istanbul Travel Brief\n\nSource: https://example.test/walk"
                )
            )
        raise AssertionError(f"Unexpected agent: {starting_agent.name}")

    monkeypatch.setattr("app.tools.tavily_tool.get_settings", _test_settings)
    monkeypatch.setattr("app.tools.tavily_tool.post_json", fake_post_json)
    monkeypatch.setattr("app.workflow.get_settings", _test_settings)
    monkeypatch.setattr("app.workflow.Runner.run", fake_run)
    monkeypatch.setattr(
        "app.main.job_manager",
        PlanJobManager(store=FakePlanStore()),
    )
    try:
        response = client.post(
            "/plan",
            json={
                "query": "Plan a history trip to Istanbul for 2027-01-10 to 2027-01-15"
            },
            headers={"Authorization": f"Bearer {_token(private_key)}"},
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["spec"]["destination"] == "Istanbul"
    assert "https://example.test/walk" in body["itinerary_markdown"]
    assert search_calls == ["tavily"]
    assert captured_brief_input["draft_itinerary"] == "Day 1: Historic walking route."
