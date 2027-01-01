from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth import get_current_user
from app.bookings_models import BookingResponse, BookingStatusResponse, CancelBookingResponse, FlightBookingRequest, HotelBookingRequest
from app.db import get_session
from app.services.booking_service import (
    BookingConflictError,
    BookingError,
    BookingNotFoundError,
    BookingDeps,
    cancel_booking,
    create_demo_booking,
    deterministic_idempotency_key,
    get_booking_by_reference,
    get_default_deps,
)

router = APIRouter(prefix="/api", tags=["bookings"])


def get_booking_deps() -> BookingDeps:
    return get_default_deps()


def _booking_response(booking: Any) -> BookingResponse:
    return BookingResponse(
        id=booking.id,
        reference_code=booking.reference_code,
        booking_type=booking.booking_type,  # type: ignore[arg-type]
        status=booking.status,  # type: ignore[arg-type]
        idempotency_key=booking.idempotency_key,
        user_email=booking.user_email,
        traveler_name=booking.traveler_name,
        offer_snapshot=booking.offer_snapshot,
        total_price=booking.total_price,
        currency=booking.currency,
        provider=booking.provider,
        provider_booking_ref=booking.provider_booking_ref,
        email_status=booking.email_status,
        created_at=booking.created_at,
        updated_at=booking.updated_at,
    )


def _require_idempotency_key(idempotency_key: str | None) -> str:
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key header is required.",
        )
    key = idempotency_key.strip()
    if len(key) > 128:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key header is too long.",
        )
    return key


class _ErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    detail: str


@router.post(
    "/flights/bookings/demo",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    responses={401: {"description": "Authentication required."}, 409: {"description": "Conflict."}},
)
async def create_flight_booking_demo(
    request: FlightBookingRequest,
    user: Annotated[dict, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    deps: Annotated[BookingDeps, Depends(get_booking_deps)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> BookingResponse:
    key = _require_idempotency_key(idempotency_key)
    expected = deterministic_idempotency_key(
        session_id=request.session_id,
        booking_type="flight",
        offer_id=request.offer_id,
    )
    if key != expected:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key must be the deterministic key for this session, booking type, and offer.",
        )
    try:
        booking, created = await create_demo_booking(
            session=session,
            deps=deps,
            user_id=user["sub"],
            booking_type="flight",
            session_id=request.session_id,
            offer_id=request.offer_id,
            traveler_name=request.passenger.full_name,
            user_email=str(request.contact_email or request.passenger.email),
            offer_snapshot=request.offer_snapshot,
            idempotency_key=key,
        )
    except BookingError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except BookingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Idempotency key conflict.") from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Booking could not be completed.") from exc

    response = _booking_response(booking)
    # FastAPI will still return 201; callers can use created flag in future. Keep simple.
    _ = created
    return response


@router.post(
    "/hotels/bookings/demo",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    responses={401: {"description": "Authentication required."}, 409: {"description": "Conflict."}},
)
async def create_hotel_booking_demo(
    request: HotelBookingRequest,
    user: Annotated[dict, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    deps: Annotated[BookingDeps, Depends(get_booking_deps)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> BookingResponse:
    key = _require_idempotency_key(idempotency_key)
    expected = deterministic_idempotency_key(
        session_id=request.session_id,
        booking_type="hotel",
        offer_id=request.offer_id,
    )
    if key != expected:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key must be the deterministic key for this session, booking type, and offer.",
        )
    try:
        booking, created = await create_demo_booking(
            session=session,
            deps=deps,
            user_id=user["sub"],
            booking_type="hotel",
            session_id=request.session_id,
            offer_id=request.offer_id,
            traveler_name=request.guest.full_name,
            user_email=str(request.contact_email or request.guest.email),
            offer_snapshot=request.offer_snapshot,
            idempotency_key=key,
        )
    except BookingError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except BookingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Idempotency key conflict.") from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Booking could not be completed.") from exc

    _ = created
    return _booking_response(booking)


@router.get("/bookings/{reference_code}", response_model=BookingStatusResponse)
async def get_booking(
    reference_code: str,
    user: Annotated[dict, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> BookingStatusResponse:
    try:
        booking = await get_booking_by_reference(
            session=session, user_id=user["sub"], reference_code=reference_code
        )
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.") from exc
    return BookingStatusResponse(**_booking_response(booking).model_dump())


@router.post("/bookings/{reference_code}/cancel", response_model=CancelBookingResponse)
async def cancel_booking_endpoint(
    reference_code: str,
    user: Annotated[dict, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    deps: Annotated[BookingDeps, Depends(get_booking_deps)],
) -> CancelBookingResponse:
    try:
        booking = await cancel_booking(
            session=session,
            deps=deps,
            user_id=user["sub"],
            reference_code=reference_code,
        )
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.") from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Booking could not be cancelled.") from exc
    return CancelBookingResponse(**_booking_response(booking).model_dump(), cancelled=True)
