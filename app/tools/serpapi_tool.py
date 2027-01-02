from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from agents import RunContextWrapper, function_tool

from app.config import get_settings
from app.context import SearchType, TravelContext
from app.providers.base import FlightSearchParams, HotelSearchParams
from app.providers.serpapi_search import SerpApiSearchProvider
from app.tools.common import (
    ProviderError,
    claim_search,
    record_search_note,
    resolve_travel_dates,
)


def _complete_search(
    context: TravelContext,
    key: str,
    data: list[dict[str, Any]],
) -> str:
    context.search_status[key] = "completed"
    return json.dumps(
        {
            "status": "completed",
            "source": "SerpAPI",
            "fetched_at": datetime.now(UTC).isoformat(),
            "results": data,
        }
    )


@function_tool(timeout=25.0)
async def search_flights(ctx: RunContextWrapper[TravelContext]) -> str:
    """Search SerpAPI for flight options using only explicit trip dates in the parsed spec."""
    context = ctx.context
    spec = context.spec
    if spec is None or SearchType.FLIGHTS not in spec.search_plan:
        return json.dumps(
            {"status": "skipped", "reason": "Flights are not in the search plan."}
        )
    if not claim_search(context, "flights"):
        return json.dumps(
            {"status": "skipped", "reason": "Flight search was already attempted."}
        )

    dates = resolve_travel_dates(spec.dates)
    if not dates:
        context.search_status["flights"] = "skipped"
        message = "Flight search skipped because the request did not include a recognizable travel date (use YYYY-MM-DD, e.g. 2027-01-07)."
        record_search_note(context, message)
        return json.dumps({"status": "skipped", "reason": message})

    settings = get_settings()
    if settings.serpapi_api_key is None:
        context.search_status["flights"] = "unavailable"
        message = "Flight search unavailable because SerpAPI is not configured."
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    provider = SerpApiSearchProvider(settings)
    try:
        offers = await provider.search_flights(
            FlightSearchParams(
                origin=spec.origin,
                destination=spec.destination,
                departure_date=dates[0],
                return_date=dates[1] if len(dates) > 1 else None,
            )
        )
    except ProviderError:
        context.search_status["flights"] = "failed"
        message = "Flight search failed; other parts of the plan can still be prepared."
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    options = []
    for offer in offers[:3]:
        # preserve granular airport IDs when available in raw provider parsing by
        # reusing normalized snapshot values; fallback to spec endpoints.
        origin_airport = None
        destination_airport = None
        # best-effort: extract from stored departure/arrival strings not possible; keep None when unknown
        # The provider normalizer can expose IDs in future; for now keep spec values only when explicit IDs were absent.
        options.append(
            {
                "offer_id": offer.offer_id,
                "airlines": offer.airlines,
                "flight_numbers": offer.flight_numbers,
                "departure": offer.departure,
                "arrival": offer.arrival,
                "origin_airport": origin_airport or spec.origin,
                "destination_airport": destination_airport or spec.destination,
                "duration_minutes": offer.duration_minutes,
                "layovers": offer.layovers,
                "price": float(offer.price) if offer.price is not None else None,
                "currency": offer.currency,
                "travel_class": offer.travel_class,
                "departure_date": offer.departure_date,
                "return_date": offer.return_date,
            }
        )
    context.flights_data = options
    if not options:
        context.search_status["flights"] = "no_results"
        record_search_note(
            context, "SerpAPI returned no flight options for the requested trip."
        )
        return json.dumps({"status": "no_results", "source": "SerpAPI", "results": []})
    return _complete_search(context, "flights", options)


@function_tool(timeout=25.0)
async def search_hotels(ctx: RunContextWrapper[TravelContext]) -> str:
    """Search SerpAPI for up to three hotel options using explicit check-in and check-out dates."""
    context = ctx.context
    spec = context.spec
    if spec is None or SearchType.HOTELS not in spec.search_plan:
        return json.dumps(
            {"status": "skipped", "reason": "Hotels are not in the search plan."}
        )
    if not claim_search(context, "hotels"):
        return json.dumps(
            {"status": "skipped", "reason": "Hotel search was already attempted."}
        )

    dates = resolve_travel_dates(spec.dates)
    if len(dates) < 2:
        context.search_status["hotels"] = "skipped"
        message = "Hotel search skipped because recognizable check-in and check-out dates were not supplied (use YYYY-MM-DD)."
        record_search_note(context, message)
        return json.dumps({"status": "skipped", "reason": message})

    settings = get_settings()
    if settings.serpapi_api_key is None:
        context.search_status["hotels"] = "unavailable"
        message = "Hotel search unavailable because SerpAPI is not configured."
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    record_search_note(
        context,
        "Hotel results use the provider's default party size because traveler count is not in TripSpec.",
    )

    provider = SerpApiSearchProvider(settings)
    try:
        offers = await provider.search_hotels(
            HotelSearchParams(
                destination=spec.destination,
                check_in_date=dates[0],
                check_out_date=dates[1],
            )
        )
    except ProviderError:
        context.search_status["hotels"] = "failed"
        message = "Hotel search failed; other parts of the plan can still be prepared."
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    options = [
        {
            "offer_id": offer.offer_id,
            "name": offer.name,
            "rating": offer.rating,
            "review_count": offer.review_count,
            "price_per_night": float(offer.price_per_night)
            if offer.price_per_night is not None
            else None,
            "total_rate": float(offer.total_price)
            if offer.total_price is not None
            else None,
            "currency": offer.currency,
            "check_in_date": offer.check_in_date,
            "check_out_date": offer.check_out_date,
            "link": offer.link,
        }
        for offer in offers[:3]
    ]
    context.hotels_data = options
    if not options:
        context.search_status["hotels"] = "no_results"
        record_search_note(
            context, "SerpAPI returned no hotel options for the requested trip."
        )
        return json.dumps({"status": "no_results", "source": "SerpAPI", "results": []})
    return _complete_search(context, "hotels", options)
