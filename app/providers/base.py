from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol


@dataclass(slots=True)
class FlightSearchParams:
    origin: str
    destination: str
    departure_date: str
    return_date: str | None = None
    currency: str = "USD"


@dataclass(slots=True)
class HotelSearchParams:
    destination: str
    check_in_date: str
    check_out_date: str
    currency: str = "USD"


@dataclass(slots=True)
class FlightOffer:
    offer_id: str
    provider: str
    origin: str
    destination: str
    departure_date: str
    return_date: str | None
    airlines: list[str] = field(default_factory=list)
    flight_numbers: list[str] = field(default_factory=list)
    departure: str | None = None
    arrival: str | None = None
    duration_minutes: int | None = None
    layovers: list[str] = field(default_factory=list)
    price: Decimal | None = None
    currency: str = "USD"
    travel_class: str | None = None
    booking_link: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_snapshot(self) -> dict[str, Any]:
        return {
            "offer_id": self.offer_id,
            "provider": self.provider,
            "kind": "flight",
            "origin": self.origin,
            "destination": self.destination,
            "departure_date": self.departure_date,
            "return_date": self.return_date,
            "airlines": self.airlines,
            "flight_numbers": self.flight_numbers,
            "departure": self.departure,
            "arrival": self.arrival,
            "duration_minutes": self.duration_minutes,
            "layovers": self.layovers,
            "price": str(self.price) if self.price is not None else None,
            "currency": self.currency,
            "travel_class": self.travel_class,
            "booking_link": self.booking_link,
        }


@dataclass(slots=True)
class HotelOffer:
    offer_id: str
    provider: str
    destination: str
    name: str
    check_in_date: str
    check_out_date: str
    rating: float | None = None
    review_count: int | None = None
    price_per_night: Decimal | None = None
    total_price: Decimal | None = None
    currency: str = "USD"
    link: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_snapshot(self) -> dict[str, Any]:
        return {
            "offer_id": self.offer_id,
            "provider": self.provider,
            "kind": "hotel",
            "destination": self.destination,
            "name": self.name,
            "check_in_date": self.check_in_date,
            "check_out_date": self.check_out_date,
            "rating": self.rating,
            "review_count": self.review_count,
            "price_per_night": str(self.price_per_night)
            if self.price_per_night is not None
            else None,
            "total_price": str(self.total_price)
            if self.total_price is not None
            else None,
            "currency": self.currency,
            "link": self.link,
        }


@dataclass(slots=True)
class ProviderBookingResult:
    status: str
    provider: str
    provider_booking_ref: str | None
    reference_code: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class FlightProvider(Protocol):
    async def search(self, params: FlightSearchParams) -> list[FlightOffer]: ...

    async def create_booking(
        self,
        *,
        offer_snapshot: dict[str, Any],
        passenger: dict[str, Any],
        idempotency_key: str,
    ) -> ProviderBookingResult: ...

    async def get_booking(self, ref: str) -> ProviderBookingResult | None: ...

    async def cancel_booking(self, ref: str) -> ProviderBookingResult: ...


class HotelProvider(Protocol):
    async def search(self, params: HotelSearchParams) -> list[HotelOffer]: ...

    async def create_booking(
        self,
        *,
        offer_snapshot: dict[str, Any],
        guest: dict[str, Any],
        idempotency_key: str,
    ) -> ProviderBookingResult: ...

    async def get_booking(self, ref: str) -> ProviderBookingResult | None: ...

    async def cancel_booking(self, ref: str) -> ProviderBookingResult: ...
