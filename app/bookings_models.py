from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import JSON
from sqlmodel import Field as SQLField
from sqlmodel import SQLModel

BookingType = Literal["flight", "hotel"]
BookingStatus = Literal["CONFIRMED_DEMO", "CANCELLED"]


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _json_column():
    # JSONB on Postgres; generic JSON fallback keeps model portable in tests.
    return Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)


class Booking(SQLModel, table=True):
    __tablename__ = "bookings"

    id: UUID = SQLField(default_factory=uuid4, primary_key=True, index=True)
    reference_code: str = SQLField(index=True, unique=True)
    booking_type: str = SQLField(index=True)
    status: str = SQLField(index=True)
    idempotency_key: str = SQLField(index=True, unique=True)
    user_id: str = SQLField(index=True)
    user_email: str
    traveler_name: str
    offer_snapshot: dict[str, Any] = SQLField(default_factory=dict, sa_column=_json_column())
    total_price: Decimal = SQLField(default=Decimal("0.00"), max_digits=12, decimal_places=2)
    currency: str = SQLField(default="USD", max_length=8)
    provider: str
    provider_booking_ref: str | None = None
    email_status: str = SQLField(default="not_sent")
    created_at: datetime = SQLField(default_factory=_utcnow)
    updated_at: datetime = SQLField(default_factory=_utcnow)


class PassengerDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=320)
    phone: str | None = Field(default=None, max_length=40)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        v = value.strip()
        if "@" not in v or v.startswith("@") or v.endswith("@"):
            raise ValueError("Invalid email address.")
        return v


class GuestDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=320)
    phone: str | None = Field(default=None, max_length=40)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        v = value.strip()
        if "@" not in v or v.startswith("@") or v.endswith("@"):
            raise ValueError("Invalid email address.")
        return v


class FlightBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=128)
    offer_id: str = Field(min_length=1, max_length=256)
    passenger: PassengerDetails
    contact_email: str | None = Field(default=None, min_length=3, max_length=320)
    offer_snapshot: dict[str, Any] = Field(default_factory=dict)

    @field_validator("session_id", "offer_id")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("value must not be blank")
        return normalized


class HotelBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=128)
    offer_id: str = Field(min_length=1, max_length=256)
    guest: GuestDetails
    contact_email: str | None = Field(default=None, min_length=3, max_length=320)
    offer_snapshot: dict[str, Any] = Field(default_factory=dict)

    @field_validator("session_id", "offer_id")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("value must not be blank")
        return normalized


class BookingResponse(BaseModel):
    id: UUID
    reference_code: str
    booking_type: BookingType
    status: BookingStatus
    idempotency_key: str
    user_email: str
    traveler_name: str
    offer_snapshot: dict[str, Any]
    total_price: Decimal
    currency: str
    provider: str
    provider_booking_ref: str | None = None
    email_status: str
    created_at: datetime
    updated_at: datetime


class BookingStatusResponse(BookingResponse):
    pass


class CancelBookingResponse(BookingResponse):
    cancelled: bool = True
