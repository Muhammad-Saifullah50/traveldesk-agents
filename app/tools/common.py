from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class ProviderError(Exception):
    """A safe, provider-agnostic search failure."""


async def get_json(
    *,
    url: str,
    params: dict[str, str | int],
    timeout: float,
) -> dict[str, Any]:
    safe_params = {k: v for k, v in params.items() if k != "api_key"}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "Provider HTTP error (%s) for %s params=%s",
            exc.response.status_code,
            url,
            safe_params,
        )
        raise ProviderError("Search provider request failed.") from None
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Provider request failed for %s params=%s (%s)", url, safe_params, type(exc).__name__)
        raise ProviderError("Search provider request failed.") from None

    if not isinstance(payload, dict):
        logger.warning("Provider returned non-object payload for %s params=%s", url, safe_params)
        raise ProviderError("Search provider returned an unsuccessful response.")
    if payload.get("error"):
        logger.warning("Provider error for %s params=%s: %s", url, safe_params, payload.get("error"))
        raise ProviderError("Search provider returned an unsuccessful response.")
    return payload


async def post_json(
    *,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout: float,
) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=body)
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError):
        raise ProviderError("Search provider request failed.") from None

    if not isinstance(payload, dict) or payload.get("error"):
        raise ProviderError("Search provider returned an unsuccessful response.")
    return payload


def explicit_iso_dates(value: str) -> list[str]:
    """Return valid ISO dates explicitly present in text; do not infer missing dates."""
    dates: list[str] = []
    for candidate in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", value):
        try:
            date.fromisoformat(candidate)
        except ValueError:
            continue
        if candidate not in dates:
            dates.append(candidate)
    return dates


def record_search_note(context: Any, message: str) -> None:
    if message not in context.search_notes:
        context.search_notes.append(message)


def claim_search(context: Any, name: str) -> bool:
    """Prevent duplicate calls to a paid provider within one request."""
    if name in context.search_status:
        return False
    context.search_status[name] = "running"
    return True
