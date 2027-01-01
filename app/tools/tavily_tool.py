from __future__ import annotations

import json
from datetime import UTC, datetime

from agents import RunContextWrapper, function_tool

from app.config import get_settings
from app.context import SearchType, TravelContext
from app.tools.common import ProviderError, claim_search, post_json, record_search_note

TAVILY_ENDPOINT = "https://api.tavily.com/search"


async def _search_tavily(
    context: TravelContext,
    search_key: str,
    query: str,
) -> str:
    settings = get_settings()
    if settings.tavily_api_key is None:
        context.search_status[search_key] = "unavailable"
        message = (
            f"{search_key.title()} search unavailable because Tavily is not configured."
        )
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    try:
        payload = await post_json(
            url=TAVILY_ENDPOINT,
            headers={
                "Authorization": f"Bearer {settings.tavily_api_key.get_secret_value()}",
                "Content-Type": "application/json",
            },
            body={
                "query": query,
                "search_depth": "basic",
                "max_results": 6,
                "include_answer": False,
                "include_raw_content": False,
            },
            timeout=settings.provider_timeout_seconds,
        )
    except ProviderError:
        context.search_status[search_key] = "failed"
        message = f"{search_key.title()} search failed; other parts of the plan can still be prepared."
        record_search_note(context, message)
        return json.dumps({"status": "unavailable", "reason": message})

    raw_results = payload.get("results")
    if not isinstance(raw_results, list):
        raw_results = []
    results = [
        {
            "title": item.get("title"),
            "url": item.get("url"),
            "content": item.get("content"),
            "score": item.get("score"),
            "published_date": item.get("published_date"),
        }
        for item in raw_results[:6]
        if isinstance(item, dict)
    ]
    if search_key == "attractions":
        context.attractions_data = results
    else:
        context.logistics_data = results

    context.search_status[search_key] = "completed" if results else "no_results"
    return json.dumps(
        {
            "status": context.search_status[search_key],
            "source": "Tavily",
            "fetched_at": datetime.now(UTC).isoformat(),
            "results": results,
        }
    )


@function_tool(timeout=25.0)
async def search_attractions(ctx: RunContextWrapper[TravelContext]) -> str:
    """Find sights, dining, and local experiences that match the trip's destination and interests."""
    context = ctx.context
    spec = context.spec
    if spec is None or SearchType.ATTRACTIONS not in spec.search_plan:
        return json.dumps(
            {"status": "skipped", "reason": "Attractions are not in the search plan."}
        )
    if not claim_search(context, "attractions"):
        return json.dumps(
            {"status": "skipped", "reason": "Attractions were already searched."}
        )

    interests = (
        ", ".join(spec.interests) if spec.interests else "popular local experiences"
    )
    query = f"Best sights, dining, and local experiences in {spec.destination} for {interests}."
    return await _search_tavily(context, "attractions", query)


@function_tool(timeout=25.0)
async def search_logistics(ctx: RunContextWrapper[TravelContext]) -> str:
    """Find practical local logistics, transit, neighborhood, and seasonal weather guidance."""
    context = ctx.context
    spec = context.spec
    if spec is None or SearchType.LOGISTICS not in spec.search_plan:
        return json.dumps(
            {"status": "skipped", "reason": "Logistics are not in the search plan."}
        )
    if not claim_search(context, "logistics"):
        return json.dumps(
            {"status": "skipped", "reason": "Logistics were already searched."}
        )

    query = (
        f"Current travel logistics, public transit, recommended neighborhoods, and seasonal "
        f"weather for {spec.destination} around {spec.dates}."
    )
    return await _search_tavily(context, "logistics", query)
