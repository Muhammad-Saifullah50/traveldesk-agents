from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from sqlalchemy.exc import IntegrityError
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.bookings_models import Booking
from app.config import Settings, get_settings
from app.providers.iata_sandbox import IATASandboxFlightProvider
from app.providers.mock_hotel_booking import LocalSeededFlightMockProvider, MockHotelBookingProvider
from app.services.email_service import send_demo_booking_confirmation
from app.store import PostgresPlanStore

logger = logging.getLogger(__name__)

BookingType = Literal["flight", "hotel"]


class BookingError(ValueError):
    pass


class BookingNotFoundError(LookupError):
    pass


class BookingConflictError(RuntimeError):
    pass


@dataclass(slots=True)
class BookingDeps:
    flight_provider: Any
    flight_fallback_provider: Any
    hotel_provider: Any
    plan_store: PostgresPlanStore
    settings: Settings


def get_default_deps() -> BookingDeps:
    settings = get_settings()
    return BookingDeps(
        flight_provider=IATASandboxFlightProvider(settings),
        flight_fallback_provider=LocalSeededFlightMockProvider(),
        hotel_provider=MockHotelBookingProvider(),
        plan_store=PostgresPlanStore(),
        settings=settings,
    )


def deterministic_idempotency_key(*, session_id: str, booking_type: BookingType, offer_id: str) -> str:
    raw = f"{session_id}:{booking_type}:{offer_id}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _money(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    if isinstance(value, str) and value.strip():
        try:
            return Decimal(value.strip())
        except InvalidOperation as exc:
            raise BookingError("Invalid offer price.") from exc
    raise BookingError("Offer price is required.")


def _normalize_currency(value: Any) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip().upper()[:8]
    return "USD"


def _reference_prefix(booking_type: BookingType) -> str:
    return "FLT" if booking_type == "flight" else "HTL"


def _reference_code(*, booking_type: BookingType, idempotency_key: str, attempt: int = 0) -> str:
    raw = f"{booking_type}:{idempotency_key}:{attempt}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest().upper()
    return f"{_reference_prefix(booking_type)}-{digest[:6]}"


def _booking_to_dict(booking: Booking) -> dict[str, Any]:
    return {
        "id": booking.id,
        "reference_code": booking.reference_code,
        "booking_type": booking.booking_type,
        "status": booking.status,
        "idempotency_key": booking.idempotency_key,
        "user_id": booking.user_id,
        "user_email": booking.user_email,
        "traveler_name": booking.traveler_name,
        "offer_snapshot": booking.offer_snapshot,
        "total_price": booking.total_price,
        "currency": booking.currency,
        "provider": booking.provider,
        "provider_booking_ref": booking.provider_booking_ref,
        "email_status": booking.email_status,
        "created_at": booking.created_at,
        "updated_at": booking.updated_at,
    }


async def _find_offer_snapshot(*, deps: BookingDeps, user_id: str, session_id: str, booking_type: BookingType, offer_id: str) -> dict[str, Any] | None:
    record = await deps.plan_store.get_plan(session_id, user_id=user_id)
    if record is None or record.result is None:
        return None
    # Prefer structured result offers when present (future), else inspect draft/search data isn't enough.
    result = record.result.model_dump(mode="json")
    for key in ("flight_offers", "hotel_offers", "offers"):
        items = result.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict) and item.get("offer_id") == offer_id:
                    return item
    # Fallback: look in steps/details by loading context isn't persisted; use result-embedded data if absent.
    # Also support snapshots that may be embedded in clarifications? No.
    # As a pragmatic fallback for current plan payloads, check top-level search-like fields.
    for key in ("flights_data", "hotels_data"):
        items = result.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict) and item.get("offer_id") == offer_id:
                    item = dict(item)
                    item.setdefault("kind", "flight" if booking_type == "flight" else "hotel")
                    return item
    return None


def _validate_snapshot(booking_type: BookingType, snapshot: dict[str, Any]) -> tuple[Decimal, str]:
    if not isinstance(snapshot, dict) or not snapshot:
        raise BookingError("offer_snapshot is required.")
    kind = snapshot.get("kind")
    if kind not in {None, booking_type}:
        raise BookingError("offer_snapshot kind does not match booking type.")
    currency = _normalize_currency(snapshot.get("currency"))
    if booking_type == "flight":
        required = ["origin", "destination", "departure_date"]
        for field in required:
            if not snapshot.get(field):
                raise BookingError(f"Flight snapshot missing {field}.")
        price = _money(snapshot.get("price") if snapshot.get("price") is not None else snapshot.get("total_price"))
    else:
        required = ["name", "destination", "check_in_date", "check_out_date"]
        for field in required:
            if not snapshot.get(field):
                raise BookingError(f"Hotel snapshot missing {field}.")
        raw = snapshot.get("total_price")
        if raw is None:
            raw = snapshot.get("total_rate")
        if raw is None:
            raw = snapshot.get("price_per_night")
        price = _money(raw)
    if price < 0:
        raise BookingError("Offer price must not be negative.")
    return (price, currency)


async def _get_by_idempotency_key(session: AsyncSession, *, idempotency_key: str, user_id: str) -> Booking | None:
    stmt = select(Booking).where(Booking.idempotency_key == idempotency_key)
    result = await session.exec(stmt)
    booking = result.first()
    if booking is None:
        return None
    if booking.user_id != user_id:
        raise BookingConflictError("Idempotency key already used.")
    return booking


async def create_demo_booking(
    *,
    session: AsyncSession,
    deps: BookingDeps,
    user_id: str,
    booking_type: BookingType,
    session_id: str,
    offer_id: str,
    traveler_name: str,
    user_email: str,
    offer_snapshot: dict[str, Any],
    idempotency_key: str,
) -> tuple[Booking, bool]:
    expected = deterministic_idempotency_key(
        session_id=session_id, booking_type=booking_type, offer_id=offer_id
    )
    if idempotency_key != expected:
        raise BookingError("Idempotency-Key does not match the session/offer.")

    existing = await _get_by_idempotency_key(session, idempotency_key=idempotency_key, user_id=user_id)
    if existing is not None:
        return existing, False

    stored_offer = await _find_offer_snapshot(
        deps=deps,
        user_id=user_id,
        session_id=session_id,
        booking_type=booking_type,
        offer_id=offer_id,
    )
    # Fail closed unless the client snapshot matches the stored offer (or stored offer exists and snapshot omitted).
    if stored_offer is None:
        raise BookingError("The selected offer could not be verified for this session.")

    snapshot = dict(stored_offer)
    # If caller provided snapshot, it must match key fields of stored offer.
    if offer_snapshot:
        # compare stable subset
        for key in ("offer_id", "kind", "origin", "destination", "departure_date", "return_date", "name", "check_in_date", "check_out_date", "total_price", "price", "currency"):
            if key in offer_snapshot and key in snapshot and str(offer_snapshot[key]) != str(snapshot[key]):
                raise BookingError("Offer snapshot does not match the verified offer.")
    snapshot.setdefault("offer_id", offer_id)
    snapshot.setdefault("kind", booking_type)
    snapshot.setdefault("session_id", session_id)

    total_price, currency = _validate_snapshot(booking_type, snapshot)

    if booking_type == "flight":
        provider_result = None
        try:
            provider_result = await deps.flight_provider.create_booking(
                offer_snapshot=snapshot,
                passenger={"full_name": traveler_name, "email": user_email},
                idempotency_key=idempotency_key,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("IATA sandbox unavailable, using local mock fallback (%s).", type(exc).__name__)
            provider_result = await deps.flight_fallback_provider.create_booking(
                offer_snapshot=snapshot,
                passenger={"full_name": traveler_name, "email": user_email},
                idempotency_key=idempotency_key,
            )
    else:
        provider_result = await deps.hotel_provider.create_booking(
            offer_snapshot=snapshot,
            guest={"full_name": traveler_name, "email": user_email},
            idempotency_key=idempotency_key,
        )

    booking = Booking(
        reference_code=_reference_code(booking_type=booking_type, idempotency_key=idempotency_key),
        booking_type=booking_type,
        status="CONFIRMED_DEMO",
        idempotency_key=idempotency_key,
        user_id=user_id,
        user_email=user_email,
        traveler_name=traveler_name,
        offer_snapshot=snapshot,
        total_price=total_price,
        currency=currency,
        provider=provider_result.provider,
        provider_booking_ref=provider_result.provider_booking_ref,
        email_status="pending",
    )
    session.add(booking)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await _get_by_idempotency_key(session, idempotency_key=idempotency_key, user_id=user_id)
        if existing is not None:
            return existing, False
        # reference collision: retry once
        booking.reference_code = _reference_code(booking_type=booking_type, idempotency_key=idempotency_key, attempt=1)
        session.add(booking)
        await session.commit()
    await session.refresh(booking)

    email_result = await send_demo_booking_confirmation(_booking_to_dict(booking), settings=deps.settings)
    booking.email_status = email_result.status
    session.add(booking)
    await session.commit()
    await session.refresh(booking)
    return booking, True


async def get_booking_by_reference(*, session: AsyncSession, user_id: str, reference_code: str) -> Booking:
    stmt = select(Booking).where(Booking.reference_code == reference_code)
    result = await session.exec(stmt)
    booking = result.first()
    if booking is None or booking.user_id != user_id:
        raise BookingNotFoundError("Booking not found.")
    return booking


async def cancel_booking(*, session: AsyncSession, deps: BookingDeps, user_id: str, reference_code: str) -> Booking:
    booking = await get_booking_by_reference(session=session, user_id=user_id, reference_code=reference_code)
    if booking.status == "CANCELLED":
        return booking

    # best-effort provider cancellation; local/mock always ok
    try:
        if booking.booking_type == "flight":
            if booking.provider == "iata_sandbox":
                await deps.flight_provider.cancel_booking(booking.provider_booking_ref or booking.reference_code)
            else:
                await deps.flight_fallback_provider.cancel_booking(booking.provider_booking_ref or booking.reference_code)
        else:
            await deps.hotel_provider.cancel_booking(booking.provider_booking_ref or booking.reference_code)
    except Exception:  # noqa: BLE001
        logger.warning("Provider cancellation failed; marking demo booking cancelled locally.")

    booking.status = "CANCELLED"
    from datetime import UTC, datetime
    booking.updated_at = datetime.now(UTC)
    session.add(booking)
    await session.commit()
    await session.refresh(booking)
    return booking
