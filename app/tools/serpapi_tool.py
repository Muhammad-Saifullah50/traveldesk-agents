from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from agents import RunContextWrapper, function_tool

from app.config import get_settings
from app.context import SearchType, TravelContext
from app.tools.common import (
    ProviderError,
    claim_search,
    explicit_iso_dates,
    get_json,
    record_search_note,
)

SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _flight_summary(result: dict[str, Any]) -> dict[str, Any]:
    segments = [
        segment
        for segment in _as_list(result.get("flights"))
        if isinstance(segment, dict)
    ]
    first_segment = segments[0] if segments else {}
    last_segment = segments[-1] if segments else {}
    departure = _as_dict(first_segment.get("departure_airport"))
    arrival = _as_dict(last_segment.get("arrival_airport"))
    return {
        "airlines": list(
            dict.fromkeys(
                segment.get("airline", "")
                for segment in segments
                if isinstance(segment.get("airline"), str) and segment.get("airline")
            )
        ),
        "flight_numbers": [
            segment["flight_number"]
            for segment in segments
            if isinstance(segment.get("flight_number"), str)
            and segment.get("flight_number")
        ],
        "departure": departure.get("time"),
        "arrival": arrival.get("time"),
        "origin_airport": departure.get("id"),
        "destination_airport": arrival.get("id"),
        "duration_minutes": result.get("total_duration"),
        "layovers": [
            layover.get("name")
            for layover in _as_list(result.get("layovers"))
            if isinstance(layover, dict) and isinstance(layover.get("name"), str)
        ],
        "price": result.get("price"),
        "travel_class": first_segment.get("travel_class"),
    }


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

    dates = explicit_iso_dates(spec.dates)
    if not dates:
        context.search_status["flights"] = "skipped"
        message = "Flight search skipped because the request did not include an explicit ISO travel date."
        record_search_note(context, message)
        return json.dumps({"status": "skipped", "reason": message})

    settings = get_settings()
    if settings.serpapi_api_key is None:
        context.search_status["flights"] = "unavailable"
        message = "Flight search unavailable because SerpAPI is not configured."
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    params: dict[str, str | int] = {
        "engine": "google_flights",
        "departure_id": spec.origin,
        "arrival_id": spec.destination,
        "outbound_date": dates[0],
        "type": "1" if len(dates) > 1 else "2",
        "api_key": settings.serpapi_api_key.get_secret_value(),
        "currency": "USD",
        "hl": "en",
    }
    if len(dates) > 1:
        params["return_date"] = dates[1]

    try:
        payload = await get_json(
            url=SERPAPI_ENDPOINT,
            params=params,
            timeout=settings.provider_timeout_seconds,
        )
    except ProviderError:
        context.search_status["flights"] = "failed"
        message = "Flight search failed; other parts of the plan can still be prepared."
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    options = [
        _flight_summary(option)
        for option in [
            *_as_list(payload.get("best_flights")),
            *_as_list(payload.get("other_flights")),
        ][:3]
        if isinstance(option, dict)
    ]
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

    dates = explicit_iso_dates(spec.dates)
    if len(dates) < 2:
        context.search_status["hotels"] = "skipped"
        message = "Hotel search skipped because explicit check-in and check-out dates were not supplied."
        record_search_note(context, message)
        return json.dumps({"status": "skipped", "reason": message})

    settings = get_settings()
    if settings.serpapi_api_key is None:
        context.search_status["hotels"] = "unavailable"
        message = "Hotel search unavailable because SerpAPI is not configured."
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    params: dict[str, str | int] = {
        "engine": "google_hotels",
        "q": spec.destination,
        "check_in_date": dates[0],
        "check_out_date": dates[1],
        "api_key": settings.serpapi_api_key.get_secret_value(),
        "currency": "USD",
        "hl": "en",
    }
    record_search_note(
        context,
        "Hotel results use the provider's default party size because traveler count is not in TripSpec.",
    )

    try:
        payload = await get_json(
            url=SERPAPI_ENDPOINT,
            params=params,
            timeout=settings.provider_timeout_seconds,
        )
    except ProviderError:
        context.search_status["hotels"] = "failed"
        message = "Hotel search failed; other parts of the plan can still be prepared."
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    properties = _as_list(payload.get("properties")) or _as_list(payload.get("ads"))
    options = [
        {
            "name": item.get("name"),
            "rating": item.get("overall_rating"),
            "review_count": item.get("reviews"),
            "price_per_night": item.get("rate_per_night"),
            "total_rate": item.get("total_rate"),
            "hotel_class": item.get("hotel_class"),
            "free_cancellation": item.get("free_cancellation"),
            "link": item.get("link"),
        }
        for item in properties[:3]
        if isinstance(item, dict)
    ]
    context.hotels_data = options
    if not options:
        context.search_status["hotels"] = "no_results"
        record_search_note(
            context, "SerpAPI returned no hotel options for the requested trip."
        )
        return json.dumps({"status": "no_results", "source": "SerpAPI", "results": []})
    return _complete_search(context, "hotels", options)
