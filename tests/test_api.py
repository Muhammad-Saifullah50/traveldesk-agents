from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import auth, main
from app.agents_def import AgentConfigurationError
from app.auth import get_current_user
from app.config import Settings, get_settings
from app.context import (
    BudgetTier,
    PlanRequest,
    PlanResponse,
    SearchType,
    TravelContext,
    TripSpec,
)
from app.main import app

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_plan_request_rejects_blank_query() -> None:
    with pytest.raises(ValidationError):
        PlanRequest(query="   ")


def test_plan_requires_authentication() -> None:
    response = client.post("/plan", json={"query": "Plan a weekend in Istanbul"})

    assert response.status_code == 401


def _clerk_test_settings() -> Settings:
    return Settings(
        clerk_jwks_url="https://clerk.example/.well-known/jwks.json",
        clerk_issuer="https://clerk.example",
        clerk_authorized_parties=["http://localhost:3000"],
    )


def _clerk_test_token(
    private_key: object,
    *,
    issuer: str = "https://clerk.example",
    authorized_party: str | None = "http://localhost:3000",
    expires_in: timedelta = timedelta(minutes=5),
) -> str:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "iss": issuer,
        "sub": "user_test_123",
        "iat": now,
        "exp": now + expires_in,
    }
    if authorized_party is not None:
        claims["azp"] = authorized_party
    return jwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )


def _stub_jwks(monkeypatch: pytest.MonkeyPatch, private_key: object) -> None:
    monkeypatch.setattr(
        auth,
        "_jwks_client",
        lambda _url: SimpleNamespace(
            get_signing_key_from_jwt=lambda _token: SimpleNamespace(
                key=private_key.public_key()
            )
        ),
    )


def test_plan_rejects_invalid_clerk_token(monkeypatch: pytest.MonkeyPatch) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _stub_jwks(monkeypatch, private_key)
    app.dependency_overrides[get_settings] = _clerk_test_settings
    try:
        response = client.post(
            "/plan",
            json={"query": "Plan a weekend in Istanbul"},
            headers={"Authorization": "Bearer not-a-jwt"},
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 401


def test_plan_rejects_expired_clerk_token(monkeypatch: pytest.MonkeyPatch) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _stub_jwks(monkeypatch, private_key)
    app.dependency_overrides[get_settings] = _clerk_test_settings
    try:
        response = client.post(
            "/plan",
            json={"query": "Plan a weekend in Istanbul"},
            headers={
                "Authorization": (
                    "Bearer "
                    + _clerk_test_token(private_key, expires_in=timedelta(minutes=-2))
                )
            },
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 401


@pytest.mark.parametrize(
    "token_kwargs",
    [
        {"issuer": "https://other.example"},
        {"authorized_party": "https://untrusted.example"},
    ],
)
def test_plan_rejects_badly_issued_clerk_token(
    monkeypatch: pytest.MonkeyPatch, token_kwargs: dict[str, object]
) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _stub_jwks(monkeypatch, private_key)
    app.dependency_overrides[get_settings] = _clerk_test_settings
    try:
        response = client.post(
            "/plan",
            json={"query": "Plan a weekend in Istanbul"},
            headers={
                "Authorization": (
                    f"Bearer {_clerk_test_token(private_key, **token_kwargs)}"
                )
            },
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 401


def test_plan_returns_503_when_clerk_verification_is_not_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "CLERK_JWKS_URL",
        "CLERK_ISSUER",
        "CLERK_AUDIENCE",
        "CLERK_AUTHORIZED_PARTIES",
    ):
        monkeypatch.delenv(name, raising=False)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _stub_jwks(monkeypatch, private_key)
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    try:
        response = client.post(
            "/plan",
            json={"query": "Plan a weekend in Istanbul"},
            headers={"Authorization": f"Bearer {_clerk_test_token(private_key)}"},
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 503


def test_valid_clerk_session_reaches_planning_workflow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _stub_jwks(monkeypatch, private_key)
    app.dependency_overrides[get_settings] = _clerk_test_settings

    async def fake_run_sync(*, user_id: str, query: str) -> PlanResponse:
        assert user_id == "user_test_123"
        assert query == "Plan a weekend in Istanbul"
        return PlanResponse(
            status="success",
            spec=TripSpec(
                origin="Karachi",
                destination="Istanbul",
                dates="5 days",
                budget_tier="mid-range",
                interests=["food"],
                search_plan=["attractions"],
            ),
            itinerary_markdown="# Istanbul",
        )

    monkeypatch.setattr(main.job_manager, "run_sync", fake_run_sync)
    try:
        response = client.post(
            "/plan",
            json={"query": "Plan a weekend in Istanbul"},
            headers={"Authorization": f"Bearer {_clerk_test_token(private_key)}"},
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["itinerary_markdown"] == "# Istanbul"


def test_plan_endpoint_rejects_invalid_requests_before_workflow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unexpected_plan_trip(**_kwargs: object) -> PlanResponse:
        raise AssertionError("workflow should not run for invalid input")

    monkeypatch.setattr(main.job_manager, "run_sync", unexpected_plan_trip)
    app.dependency_overrides[get_current_user] = lambda: {"sub": "user_test_123"}
    try:
        blank = client.post("/plan", json={"query": "   "})
        too_long = client.post("/plan", json={"query": "x" * 5_001})
        extra_field = client.post("/plan", json={"query": "Trip", "extra": "nope"})
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert blank.status_code == 422
    assert too_long.status_code == 422
    assert extra_field.status_code == 422


def test_plan_returns_safe_error_for_configuration_and_provider_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.dependency_overrides[get_current_user] = lambda: {"sub": "user_test_123"}
    try:

        async def unconfigured(**_kwargs: object) -> PlanResponse:
            raise AgentConfigurationError(
                "Set OPENROUTER_API_KEY and OPENROUTER_MODEL to enable trip planning."
            )

        monkeypatch.setattr(main.job_manager, "run_sync", unconfigured)
        config_response = client.post("/plan", json={"query": "Trip to Lisbon"})

        async def provider_failure(**_kwargs: object) -> PlanResponse:
            raise RuntimeError("upstream-secret-detail sk_test_do_not_leak")

        monkeypatch.setattr(main.job_manager, "run_sync", provider_failure)
        provider_response = client.post("/plan", json={"query": "Trip to Lisbon"})
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert config_response.status_code == 503
    assert "OPENROUTER_API_KEY" in config_response.json()["detail"]
    assert provider_response.status_code == 502
    assert "secret" not in provider_response.json()["detail"].lower()
    assert "sk_test" not in provider_response.text


def test_cors_allows_configured_origin_and_rejects_untrusted_origin() -> None:
    allowed = client.options(
        "/plan",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )
    simple_allowed = client.get("/health", headers={"Origin": "http://localhost:3000"})
    simple_disallowed = client.get(
        "/health", headers={"Origin": "https://untrusted.example"}
    )
    preflight_disallowed = client.options(
        "/plan",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert (
        simple_allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    )
    assert "access-control-allow-origin" not in simple_disallowed.headers
    assert preflight_disallowed.status_code == 400


def test_trip_spec_validates_budget_and_search_plan() -> None:
    spec = TripSpec(
        origin="Karachi",
        destination="Istanbul",
        dates="5 days in October",
        budget_tier="mid-range",
        interests=["food", "history"],
        search_plan=["hotels", "attractions"],
    )

    assert spec.budget_tier is BudgetTier.MID_RANGE
    assert spec.search_plan == [SearchType.HOTELS, SearchType.ATTRACTIONS]


@pytest.mark.parametrize(
    "overrides",
    [
        {"budget_tier": "ultra-luxury"},
        {"search_plan": ["flights", "shopping"]},
        {"origin": ""},
        {"destination": ""},
        {"dates": ""},
    ],
)
def test_trip_spec_rejects_invalid_values(overrides: dict[str, object]) -> None:
    payload: dict[str, object] = {
        "origin": "Karachi",
        "destination": "Istanbul",
        "dates": "5 days in October",
        "budget_tier": "mid-range",
        "interests": ["food"],
        "search_plan": ["flights"],
    }
    payload.update(overrides)

    with pytest.raises(ValidationError):
        TripSpec.model_validate(payload)


def test_travel_context_collections_are_request_scoped() -> None:
    first = TravelContext(user_query="Trip one")
    second = TravelContext(user_query="Trip two")

    first.flights_data.append({"airline": "Example Air"})

    assert second.flights_data == []
