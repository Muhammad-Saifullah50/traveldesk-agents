from __future__ import annotations

import json
from typing import Any

from agents import RunContextWrapper, function_tool

from app.context import TravelContext
from app.services.booking_service import deterministic_idempotency_key


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _has_explicit_confirmation(confirmation: str, *, expected_name: str, expected_email: str, offer_ref: str) -> bool:
    text = " ".join(confirmation.lower().split())
    if not text.startswith("yes"):
        return False
    return expected_name.lower() in text and expected_email.lower() in text and offer_ref.lower() in text


def _booking_tool_context(ctx: RunContextWrapper[TravelContext]) -> dict[str, Any] | None:
    # Booking tools are only safe when invoked by a trusted server-side flow that
    # injects auth/session context. Planning agents do not have this context.
    ctx_obj = ctx.context
    extra = getattr(ctx_obj, "booking_context", None)
    if isinstance(extra, dict):
        return extra
    return None


@function_tool
async def book_flight_demo(
    ctx: RunContextWrapper[TravelContext],
    session_id: str,
    offer_id: str,
    traveler_name: str,
    traveler_email: str,
    explicit_confirmation: str,
) -> str:
    """Book a demo flight only after explicit user confirmation. Never call during itinerary drafting."""
    booking_ctx = _booking_tool_context(ctx)
    if booking_ctx is None:
        return _json({
            "status": "refused",
            "reason": "Booking tools are disabled during planning. Collect explicit confirmation and use the booking API endpoint.",
        })
    if not all([session_id.strip(), offer_id.strip(), traveler_name.strip(), traveler_email.strip()]):
        return _json({"status": "needs_confirmation", "reason": "Missing session, offer, traveler name, or email."})
    if not _has_explicit_confirmation(explicit_confirmation, expected_name=traveler_name, expected_email=traveler_email, offer_ref=offer_id):
        return _json({
            "status": "needs_confirmation",
            "reason": "Explicit confirmation required. Ask the user to reply with: 'Yes, book flight <offer_id> for <full name> at <email>'.",
        })
    key = deterministic_idempotency_key(session_id=session_id, booking_type="flight", offer_id=offer_id)
    return _json({
        "status": "ready",
        "action": "call_api",
        "endpoint": "/api/flights/bookings/demo",
        "idempotency_key": key,
        "body": {
            "session_id": session_id,
            "offer_id": offer_id,
            "passenger": {"full_name": traveler_name, "email": traveler_email},
            "contact_email": traveler_email,
            "offer_snapshot": {},
        },
        "note": "Server must execute this deterministically with authenticated user context.",
    })


@function_tool
async def book_hotel_demo(
    ctx: RunContextWrapper[TravelContext],
    session_id: str,
    offer_id: str,
    guest_name: str,
    guest_email: str,
    explicit_confirmation: str,
) -> str:
    """Book a demo hotel only after explicit user confirmation. Never call during itinerary drafting."""
    booking_ctx = _booking_tool_context(ctx)
    if booking_ctx is None:
        return _json({
            "status": "refused",
            "reason": "Booking tools are disabled during planning. Collect explicit confirmation and use the booking API endpoint.",
        })
    if not all([session_id.strip(), offer_id.strip(), guest_name.strip(), guest_email.strip()]):
        return _json({"status": "needs_confirmation", "reason": "Missing session, offer, guest name, or email."})
    if not _has_explicit_confirmation(explicit_confirmation, expected_name=guest_name, expected_email=guest_email, offer_ref=offer_id):
        return _json({
            "status": "needs_confirmation",
            "reason": "Explicit confirmation required. Ask the user to reply with: 'Yes, book hotel <offer_id> for <full name> at <email>'.",
        })
    key = deterministic_idempotency_key(session_id=session_id, booking_type="hotel", offer_id=offer_id)
    return _json({
        "status": "ready",
        "action": "call_api",
        "endpoint": "/api/hotels/bookings/demo",
        "idempotency_key": key,
        "body": {
            "session_id": session_id,
            "offer_id": offer_id,
            "guest": {"full_name": guest_name, "email": guest_email},
            "contact_email": guest_email,
            "offer_snapshot": {},
        },
        "note": "Server must execute this deterministically with authenticated user context.",
    })


@function_tool
async def get_booking_status(ctx: RunContextWrapper[TravelContext], reference_code: str) -> str:
    """Get demo booking status. Disabled during planning; use authenticated API."""
    _ = ctx
    return _json({
        "status": "refused",
        "reason": "Use GET /api/bookings/{reference_code} with an authenticated request.",
        "reference_code": reference_code,
    })


@function_tool
async def cancel_booking(ctx: RunContextWrapper[TravelContext], reference_code: str, explicit_confirmation: str) -> str:
    """Cancel a demo booking only after explicit confirmation."""
    _ = ctx
    if not explicit_confirmation.lower().strip().startswith("yes"):
        return _json({"status": "needs_confirmation", "reason": "Explicit confirmation required before cancellation."})
    return _json({
        "status": "refused",
        "reason": "Use POST /api/bookings/{reference_code}/cancel with an authenticated request.",
        "reference_code": reference_code,
    })
