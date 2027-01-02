from __future__ import annotations

import hashlib
import json
import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.config import Settings, get_settings
from app.providers.base import (
    FlightOffer,
    FlightSearchParams,
    HotelOffer,
    HotelSearchParams,
)
from app.tools.common import ProviderError, get_json

logger = logging.getLogger(__name__)

SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _money(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    if isinstance(value, str):
        cleaned = value.replace(",", "").strip()
        # keep digits and dot/minus
        filtered = "".join(ch for ch in cleaned if ch.isdigit() or ch in ".-")
        if not filtered:
            return None
        try:
            return Decimal(filtered)
        except InvalidOperation:
            return None
    if isinstance(value, dict):
        for key in ("amount", "value", "lowest", "extracted_value", "price"):
            if key in value:
                parsed = _money(value.get(key))
                if parsed is not None:
                    return parsed
    return None


def _stable_offer_id(prefix: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
    return f"{prefix}_{digest}"


class SerpApiSearchProvider:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def _resolve_flights_location(self, value: str) -> str:
        """Resolve a city/name to a google_flights location id when needed."""
        candidate = value.strip()
        if not candidate:
            return candidate
        # Already an IATA code.
        if re.fullmatch(r"[A-Za-z]{3}", candidate):
            return candidate.upper()
        # Already looks like a location id / code with slashes (kgmid-style) or has airport code in parens.
        paren = re.search(r"\(([A-Za-z]{3})\)", candidate)
        if paren:
            return paren.group(1).upper()

        if self.settings.serpapi_api_key is None:
            return candidate
        try:
            payload = await get_json(
                url=SERPAPI_ENDPOINT,
                params={
                    "engine": "google_flights_autocomplete",
                    "q": candidate,
                    "api_key": self.settings.serpapi_api_key.get_secret_value(),
                    "hl": "en",
                },
                timeout=self.settings.provider_timeout_seconds,
            )
        except ProviderError:
            return candidate

        suggestions = _as_list(payload.get("suggestions"))
        # Prefer airport, then city, then anything with an id.
        for preferred in ("airport", "city"):
            for item in suggestions:
                if not isinstance(item, dict):
                    continue
                if (
                    item.get("type") == preferred
                    and isinstance(item.get("id"), str)
                    and item["id"].strip()
                ):
                    return item["id"].strip()
        for item in suggestions:
            if (
                isinstance(item, dict)
                and isinstance(item.get("id"), str)
                and item["id"].strip()
            ):
                return item["id"].strip()
        return candidate

    async def search_flights(self, params: FlightSearchParams) -> list[FlightOffer]:
        if self.settings.serpapi_api_key is None:
            raise ProviderError("SerpAPI is not configured.")

        departure_id = await self._resolve_flights_location(params.origin)
        arrival_id = await self._resolve_flights_location(params.destination)
        logger.info(
            "Flight location resolve: %r -> %r, %r -> %r",
            params.origin,
            departure_id,
            params.destination,
            arrival_id,
        )

        async def _run(query: dict[str, str | int]) -> dict[str, Any]:
            return await get_json(
                url=SERPAPI_ENDPOINT,
                params=query,
                timeout=self.settings.provider_timeout_seconds,
            )

        base_query: dict[str, str | int] = {
            "engine": "google_flights",
            "departure_id": departure_id,
            "arrival_id": arrival_id,
            "outbound_date": params.departure_date,
            "type": "1" if params.return_date else "2",
            "api_key": self.settings.serpapi_api_key.get_secret_value(),
            "currency": params.currency,
            "hl": "en",
            "gl": "us",
            "deep_search": "true",
        }
        if params.return_date:
            base_query["return_date"] = params.return_date

        try:
            payload = await _run(base_query)
        except ProviderError:
            # Retry once without deep_search/gl quirks; some routes fail with these.
            retry = dict(base_query)
            retry.pop("deep_search", None)
            retry.pop("gl", None)
            payload = await _run(retry)
        options = [
            *_as_list(payload.get("best_flights")),
            *_as_list(payload.get("other_flights")),
        ]
        offers: list[FlightOffer] = []
        for option in options[:5]:
            if not isinstance(option, dict):
                continue
            segments = [
                s for s in _as_list(option.get("flights")) if isinstance(s, dict)
            ]
            first = segments[0] if segments else {}
            last = segments[-1] if segments else {}
            dep = _as_dict(first.get("departure_airport"))
            arr = _as_dict(last.get("arrival_airport"))
            airlines = list(
                dict.fromkeys(
                    s.get("airline", "")
                    for s in segments
                    if isinstance(s.get("airline"), str) and s.get("airline")
                )
            )
            flight_numbers = [
                s["flight_number"]
                for s in segments
                if isinstance(s.get("flight_number"), str) and s.get("flight_number")
            ]
            layovers = [
                layover.get("name")
                for layover in _as_list(option.get("layovers"))
                if isinstance(layover, dict) and isinstance(layover.get("name"), str)
            ]
            price = _money(option.get("price"))
            identity = {
                "provider": "serpapi_google_flights",
                "origin": params.origin,
                "destination": params.destination,
                "departure_date": params.departure_date,
                "return_date": params.return_date,
                "airlines": airlines,
                "flight_numbers": flight_numbers,
                "departure": dep.get("time"),
                "arrival": arr.get("time"),
                "duration_minutes": option.get("total_duration"),
                "price": str(price) if price is not None else None,
                "currency": params.currency,
            }
            offers.append(
                FlightOffer(
                    offer_id=_stable_offer_id("flt", identity),
                    provider="serpapi_google_flights",
                    origin=params.origin,
                    destination=params.destination,
                    departure_date=params.departure_date,
                    return_date=params.return_date,
                    airlines=airlines,
                    flight_numbers=flight_numbers,
                    departure=dep.get("time")
                    if isinstance(dep.get("time"), str)
                    else None,
                    arrival=arr.get("time")
                    if isinstance(arr.get("time"), str)
                    else None,
                    duration_minutes=option.get("total_duration")
                    if isinstance(option.get("total_duration"), int)
                    else None,
                    layovers=layovers,
                    price=price,
                    currency=params.currency,
                    travel_class=first.get("travel_class")
                    if isinstance(first.get("travel_class"), str)
                    else None,
                    booking_link=option.get("booking_token")
                    if isinstance(option.get("booking_token"), str)
                    else None,
                    raw={},
                )
            )
        return offers

    async def search_hotels(self, params: HotelSearchParams) -> list[HotelOffer]:
        if self.settings.serpapi_api_key is None:
            raise ProviderError("SerpAPI is not configured.")
        query: dict[str, str | int] = {
            "engine": "google_hotels",
            "q": params.destination,
            "check_in_date": params.check_in_date,
            "check_out_date": params.check_out_date,
            "api_key": self.settings.serpapi_api_key.get_secret_value(),
            "currency": params.currency,
            "hl": "en",
        }
        payload = await get_json(
            url=SERPAPI_ENDPOINT,
            params=query,
            timeout=self.settings.provider_timeout_seconds,
        )
        properties = _as_list(payload.get("properties")) or _as_list(payload.get("ads"))
        offers: list[HotelOffer] = []
        for item in properties[:5]:
            if not isinstance(item, dict):
                continue
            name = (
                item.get("name")
                if isinstance(item.get("name"), str)
                else "Unknown hotel"
            )
            total_price = _money(item.get("total_rate"))
            nightly = _money(item.get("rate_per_night"))
            identity = {
                "provider": "serpapi_google_hotels",
                "destination": params.destination,
                "name": name,
                "check_in_date": params.check_in_date,
                "check_out_date": params.check_out_date,
                "total_price": str(total_price) if total_price is not None else None,
                "nightly": str(nightly) if nightly is not None else None,
                "link": item.get("link"),
                "currency": params.currency,
            }
            offers.append(
                HotelOffer(
                    offer_id=_stable_offer_id("htl", identity),
                    provider="serpapi_google_hotels",
                    destination=params.destination,
                    name=name,
                    check_in_date=params.check_in_date,
                    check_out_date=params.check_out_date,
                    rating=float(item["overall_rating"])
                    if isinstance(item.get("overall_rating"), (int, float))
                    else None,
                    review_count=int(item["reviews"])
                    if isinstance(item.get("reviews"), int)
                    else None,
                    price_per_night=nightly,
                    total_price=total_price,
                    currency=params.currency,
                    link=item.get("link")
                    if isinstance(item.get("link"), str)
                    else None,
                    raw={},
                )
            )
        return offers
