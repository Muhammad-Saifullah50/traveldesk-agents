import asyncio

from app.context import TravelContext
from app.tools.booking_tools import book_flight_demo, book_hotel_demo


def test_booking_tool_refuses_without_confirmation_context():
    ctx = type("W", (), {"context": TravelContext(user_query="plan")})()
    result = asyncio.run(
        book_flight_demo.__wrapped__(
            ctx,
            session_id="plan_1",
            offer_id="flt_1",
            traveler_name="John Doe",
            traveler_email="john@example.com",
            explicit_confirmation="Yes book flight flt_1 for John Doe at john@example.com",
        )
    )
    assert '"status": "refused"' in result


def test_booking_tool_requires_explicit_confirmation():
    context = TravelContext(user_query="plan")
    context.booking_context = {"user_id": "user_1"}
    ctx = type("W", (), {"context": context})()
    result = asyncio.run(
        book_hotel_demo.__wrapped__(
            ctx,
            session_id="plan_1",
            offer_id="htl_1",
            guest_name="Jane Doe",
            guest_email="jane@example.com",
            explicit_confirmation="book it",
        )
    )
    assert '"status": "needs_confirmation"' in result
