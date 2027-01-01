from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.providers.base import ProviderBookingResult

logger = logging.getLogger(__name__)


class IATASandboxFlightProvider:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _configured(self) -> bool:
        return bool(self.settings.iata_api_key and self.settings.iata_api_base_url)

    def _headers(self) -> dict[str, str]:
        assert self.settings.iata_api_key is not None
        return {
            "Authorization": f"Bearer {self.settings.iata_api_key.get_secret_value()}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def create_booking(
        self,
        *,
        offer_snapshot: dict[str, Any],
        passenger: dict[str, Any],
        idempotency_key: str,
    ) -> ProviderBookingResult:
        if not self._configured():
            raise RuntimeError("IATA sandbox is not configured.")

        url = f"{self.settings.iata_api_base_url.rstrip('/')}/bookings"
        payload = {
            "offer": offer_snapshot,
            "passenger": passenger,
            "idempotency_key": idempotency_key,
            "mode": "demo",
        }
        try:
            async with httpx.AsyncClient(timeout=self.settings.provider_timeout_seconds) as client:
                response = await client.post(url, headers=self._headers(), json=payload)
            if response.status_code in {401, 403, 404, 429}:
                raise RuntimeError(f"iata_unavailable:{response.status_code}")
            response.raise_for_status()
            data = response.json() if response.content else {}
        except (httpx.HTTPError, ValueError, RuntimeError) as exc:
            raise RuntimeError("IATA sandbox booking unavailable.") from exc

        ref = None
        if isinstance(data, dict):
            ref = data.get("id") or data.get("reference") or data.get("booking_id")
        return ProviderBookingResult(
            status="CONFIRMED_DEMO",
            provider="iata_sandbox",
            provider_booking_ref=str(ref) if ref is not None else None,
            raw=data if isinstance(data, dict) else {},
        )

    async def get_booking(self, ref: str) -> ProviderBookingResult | None:
        if not self._configured():
            return None
        url = f"{self.settings.iata_api_base_url.rstrip('/')}/bookings/{ref}"
        try:
            async with httpx.AsyncClient(timeout=self.settings.provider_timeout_seconds) as client:
                response = await client.get(url, headers=self._headers())
            if response.status_code == 404:
                return None
            if response.status_code in {401, 403, 429}:
                return None
            response.raise_for_status()
            data = response.json() if response.content else {}
        except (httpx.HTTPError, ValueError):
            return None
        return ProviderBookingResult(
            status=str(data.get("status", "CONFIRMED_DEMO")) if isinstance(data, dict) else "CONFIRMED_DEMO",
            provider="iata_sandbox",
            provider_booking_ref=ref,
            raw=data if isinstance(data, dict) else {},
        )

    async def cancel_booking(self, ref: str) -> ProviderBookingResult:
        if not self._configured():
            raise RuntimeError("IATA sandbox is not configured.")
        url = f"{self.settings.iata_api_base_url.rstrip('/')}/bookings/{ref}/cancel"
        try:
            async with httpx.AsyncClient(timeout=self.settings.provider_timeout_seconds) as client:
                response = await client.post(url, headers=self._headers())
            if response.status_code in {401, 403, 404, 429}:
                raise RuntimeError(f"iata_unavailable:{response.status_code}")
            response.raise_for_status()
            data = response.json() if response.content else {}
        except (httpx.HTTPError, ValueError, RuntimeError) as exc:
            raise RuntimeError("IATA sandbox cancellation unavailable.") from exc
        return ProviderBookingResult(
            status="CANCELLED",
            provider="iata_sandbox",
            provider_booking_ref=ref,
            raw=data if isinstance(data, dict) else {},
        )
