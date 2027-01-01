from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.bookings_models import Booking
from app.db import get_session
from app.main import app
from app.routers.bookings import get_booking_deps
from app.services.booking_service import BookingDeps, deterministic_idempotency_key


class FakeScalarResult:
    def __init__(self, item):
        self._item = item

    def first(self):
        return self._item


class FakeSession:
    def __init__(self, items: list[Booking] | None = None):
        self.items = items or []
        self.committed = 0
        self.refreshed = 0

    async def exec(self, stmt):
        # crude but effective: match by any known value present in compiled statement
        try:
            compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        except Exception:
            compiled = str(stmt)
        for item in self.items:
            if item.idempotency_key and item.idempotency_key in compiled:
                return FakeScalarResult(item)
            if item.reference_code and item.reference_code in compiled:
                return FakeScalarResult(item)
        return FakeScalarResult(None)

    def add(self, obj):
        if obj not in self.items:
            self.items.append(obj)

    async def commit(self):
        self.committed += 1

    async def rollback(self):
        return None

    async def refresh(self, obj):
        self.refreshed += 1
        if not getattr(obj, "created_at", None):
            obj.created_at = datetime.now(UTC)
        if not getattr(obj, "updated_at", None):
            obj.updated_at = datetime.now(UTC)


class FakePlanStore:
    def __init__(self, record):
        self.record = record

    async def get_plan(self, plan_id: str, *, user_id: str):
        if self.record and self.record.id == plan_id and self.record.user_id == user_id:
            return self.record
        return None


class FakeFlightProvider:
    def __init__(self):
        self.calls = []

    async def create_booking(self, *, offer_snapshot, passenger, idempotency_key):
        self.calls.append({"offer_snapshot": offer_snapshot, "passenger": passenger, "idempotency_key": idempotency_key})
        return SimpleNamespace(status="CONFIRMED_DEMO", provider="iata_sandbox", provider_booking_ref="iata_1", raw={})

    async def cancel_booking(self, ref):
        return SimpleNamespace(status="CANCELLED", provider="iata_sandbox", provider_booking_ref=ref, raw={})


class FailingFlightProvider:
    async def create_booking(self, **kwargs):
        raise RuntimeError("iata down")

    async def cancel_booking(self, ref):
        raise RuntimeError("iata down")


class FakeHotelProvider:
    def __init__(self):
        self.calls = []

    async def create_booking(self, *, offer_snapshot, guest, idempotency_key):
        self.calls.append({"offer_snapshot": offer_snapshot, "guest": guest, "idempotency_key": idempotency_key})
        return SimpleNamespace(status="CONFIRMED_DEMO", provider="mock_hotel", provider_booking_ref="htl_1", raw={})

    async def cancel_booking(self, ref):
        return SimpleNamespace(status="CANCELLED", provider="mock_hotel", provider_booking_ref=ref, raw={})


class FakeEmail:
    def __init__(self):
        self.calls = []

    async def __call__(self, booking, *, settings=None):
        self.calls.append(booking)
        return SimpleNamespace(status="sent", provider="console")


@pytest.fixture
def auth_user():
    app.dependency_overrides[get_current_user] = lambda: {"sub": "user_1"}
    yield
    app.dependency_overrides.pop(get_current_user, None)


def _plan_record():
    from app.context import PlanResponse, TripSpec
    result = PlanResponse(
        status="success",
        spec=TripSpec(
            origin="KHI",
            destination="IST",
            dates="2027-01-10 to 2027-01-15",
            budget_tier="mid-range",
            interests=["food"],
            search_plan=["flights", "hotels"],
        ),
        itinerary_markdown="# Plan",
        flight_offers=[{
            "offer_id": "flt_1",
            "kind": "flight",
            "origin": "KHI",
            "destination": "IST",
            "departure_date": "2027-01-10",
            "return_date": "2027-01-15",
            "price": "500",
            "currency": "USD",
            "airlines": ["Example Air"],
        }],
        hotel_offers=[{
            "offer_id": "htl_1",
            "kind": "hotel",
            "name": "Hotel Demo",
            "destination": "IST",
            "check_in_date": "2027-01-10",
            "check_out_date": "2027-01-15",
            "total_price": "700",
            "currency": "USD",
        }],
    )
    return SimpleNamespace(id="plan_1", user_id="user_1", result=result)


def _configure_deps(monkeypatch, *, flight_provider=None, hotel_provider=None, email=None):
    store = FakePlanStore(_plan_record())
    deps = BookingDeps(
        flight_provider=flight_provider or FakeFlightProvider(),
        flight_fallback_provider=flight_provider or FakeFlightProvider(),
        hotel_provider=hotel_provider or FakeHotelProvider(),
        plan_store=store,
        settings=SimpleNamespace(app_public_base_url="http://localhost:8000"),
    )
    app.dependency_overrides[get_booking_deps] = lambda: deps
    session = FakeSession()

    async def fake_get_session():
        yield session

    app.dependency_overrides[get_session] = fake_get_session

    # patch email sender used by service
    email = email or FakeEmail()
    monkeypatch.setattr("app.services.booking_service.send_demo_booking_confirmation", email)

    # make session.exec able to find by key/ref we care about
    original_exec = session.exec

    async def smart_exec(stmt):
        s = str(stmt)
        for item in session.items:
            if getattr(item, "idempotency_key", None) and item.idempotency_key in s:
                return FakeScalarResult(item)
            if getattr(item, "reference_code", None) and item.reference_code in s:
                return FakeScalarResult(item)
        return await original_exec(stmt)

    session.exec = smart_exec  # type: ignore[assignment]
    return deps, session, email


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    app.dependency_overrides.clear()


def test_flight_demo_booking_create_and_idempotent(auth_user, monkeypatch):
    deps, session, email = _configure_deps(monkeypatch)
    key = deterministic_idempotency_key(session_id="plan_1", booking_type="flight", offer_id="flt_1")
    payload = {
        "session_id": "plan_1",
        "offer_id": "flt_1",
        "passenger": {"full_name": "John Doe", "email": "john@example.com"},
        "offer_snapshot": {"offer_id": "flt_1", "kind": "flight", "origin": "KHI", "destination": "IST", "departure_date": "2027-01-10", "return_date": "2027-01-15", "price": "500", "currency": "USD"},
    }
    client = TestClient(app)

    r1 = client.post("/api/flights/bookings/demo", json=payload, headers={"Idempotency-Key": key})
    assert r1.status_code == 201
    body1 = r1.json()
    assert body1["reference_code"].startswith("FLT-")
    assert body1["status"] == "CONFIRMED_DEMO"
    assert body1["offer_snapshot"]["origin"] == "KHI"
    assert len(session.items) == 1
    assert len(deps.flight_provider.calls) == 1
    assert len(email.calls) == 1

    r2 = client.post("/api/flights/bookings/demo", json=payload, headers={"Idempotency-Key": key})
    assert r2.status_code == 201
    body2 = r2.json()
    assert body2["reference_code"] == body1["reference_code"]
    assert len(session.items) == 1
    assert len(deps.flight_provider.calls) == 1
    assert len(email.calls) == 1


def test_hotel_demo_booking_create(auth_user, monkeypatch):
    deps, session, email = _configure_deps(monkeypatch)
    key = deterministic_idempotency_key(session_id="plan_1", booking_type="hotel", offer_id="htl_1")
    payload = {
        "session_id": "plan_1",
        "offer_id": "htl_1",
        "guest": {"full_name": "Jane Doe", "email": "jane@example.com"},
        "offer_snapshot": {"offer_id": "htl_1", "kind": "hotel", "name": "Hotel Demo", "destination": "IST", "check_in_date": "2027-01-10", "check_out_date": "2027-01-15", "total_price": "700", "currency": "USD"},
    }
    client = TestClient(app)

    r = client.post("/api/hotels/bookings/demo", json=payload, headers={"Idempotency-Key": key})
    assert r.status_code == 201
    body = r.json()
    assert body["reference_code"].startswith("HTL-")
    assert body["status"] == "CONFIRMED_DEMO"
    assert body["offer_snapshot"]["name"] == "Hotel Demo"
    assert len(deps.hotel_provider.calls) == 1
    assert len(email.calls) == 1


def test_get_and_cancel_booking(auth_user, monkeypatch):
    deps, session, email = _configure_deps(monkeypatch)
    key = deterministic_idempotency_key(session_id="plan_1", booking_type="hotel", offer_id="htl_1")
    payload = {
        "session_id": "plan_1",
        "offer_id": "htl_1",
        "guest": {"full_name": "Jane Doe", "email": "jane@example.com"},
        "offer_snapshot": {},
    }
    client = TestClient(app)
    created = client.post("/api/hotels/bookings/demo", json=payload, headers={"Idempotency-Key": key})
    assert created.status_code == 201
    ref = created.json()["reference_code"]

    got = client.get(f"/api/bookings/{ref}")
    assert got.status_code == 200
    assert got.json()["reference_code"] == ref

    cancelled = client.post(f"/api/bookings/{ref}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"


def test_booking_requires_idempotency_key(auth_user, monkeypatch):
    _configure_deps(monkeypatch)
    client = TestClient(app)
    payload = {
        "session_id": "plan_1",
        "offer_id": "htl_1",
        "guest": {"full_name": "Jane Doe", "email": "jane@example.com"},
        "offer_snapshot": {},
    }
    r = client.post("/api/hotels/bookings/demo", json=payload)
    assert r.status_code == 422
