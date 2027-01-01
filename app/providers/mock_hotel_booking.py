from __future__ import annotations

import hashlib
from typing import Any

from app.providers.base import ProviderBookingResult


class MockHotelBookingProvider:
    async def create_booking(
        self,
        *,
        offer_snapshot: dict[str, Any],
        guest: dict[str, Any],
        idempotency_key: str,
    ) -> ProviderBookingResult:
        _ = (offer_snapshot, guest)
        ref = "mht_" + hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:16]
        return ProviderBookingResult(
            status="CONFIRMED_DEMO",
            provider="mock_hotel",
            provider_booking_ref=ref,
            raw={"mode": "deterministic_mock"},
        )

    async def get_booking(self, ref: str) -> ProviderBookingResult | None:
        return ProviderBookingResult(
            status="CONFIRMED_DEMO",
            provider="mock_hotel",
            provider_booking_ref=ref,
            raw={"mode": "deterministic_mock"},
        )

    async def cancel_booking(self, ref: str) -> ProviderBookingResult:
        return ProviderBookingResult(
            status="CANCELLED",
            provider="mock_hotel",
            provider_booking_ref=ref,
            raw={"mode": "deterministic_mock"},
        )


class LocalSeededFlightMockProvider:
    async def create_booking(
        self,
        *,
        offer_snapshot: dict[str, Any],
        passenger: dict[str, Any],
        idempotency_key: str,
    ) -> ProviderBookingResult:
        _ = (offer_snapshot, passenger)
        ref = "mfl_" + hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:16]
        return ProviderBookingResult(
            status="CONFIRMED_DEMO",
            provider="local_mock_fallback",
            provider_booking_ref=ref,
            raw={"mode": "local_seeded_mock"},
        )

    async def get_booking(self, ref: str) -> ProviderBookingResult | None:
        return ProviderBookingResult(
            status="CONFIRMED_DEMO",
            provider="local_mock_fallback",
            provider_booking_ref=ref,
            raw={"mode": "local_seeded_mock"},
        )

    async def cancel_booking(self, ref: str) -> ProviderBookingResult:
        return ProviderBookingResult(
            status="CANCELLED",
            provider="local_mock_fallback",
            provider_booking_ref=ref,
            raw={"mode": "local_seeded_mock"},
        )
