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
        logger.warning(
            "Provider request failed for %s params=%s (%s)",
            url,
            safe_params,
            type(exc).__name__,
        )
        raise ProviderError("Search provider request failed.") from None

    if not isinstance(payload, dict):
        logger.warning(
            "Provider returned non-object payload for %s params=%s", url, safe_params
        )
        raise ProviderError("Search provider returned an unsuccessful response.")
    if payload.get("error"):
        logger.warning(
            "Provider error for %s params=%s: %s",
            url,
            safe_params,
            payload.get("error"),
        )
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


_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


def _safe_date(year: int, month: int, day: int):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _infer_year(month: int, day: int, *, default_year: int) -> int:
    candidate = _safe_date(default_year, month, day)
    today = date.today()
    if candidate is None:
        return default_year
    if candidate < today.replace(day=1) and (today - candidate).days > 60:
        return default_year + 1
    return default_year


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


def resolve_travel_dates(value: str) -> list[str]:
    """Extract travel dates as ISO YYYY-MM-DD.

    Accepts explicit ISO dates and common natural formats (e.g. "7 Jan 2027",
    "Jan 7 to Jan 14 2027", "7 jan to 14 jan"). Missing years are inferred
    relative to today to support practical travel requests.
    """
    iso = explicit_iso_dates(value)
    if iso:
        return iso

    text = " ".join(value.strip().split())
    found = []
    default_year = date.today().year

    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", text)]
    explicit_year = years[0] if years else None

    patterns = [
        re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2})\b"),
        re.compile(r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(20\d{2})\b"),
    ]
    for pattern in patterns:
        for match in pattern.finditer(text):
            a, b, y = match.groups()
            year = int(y)
            if a.isdigit():
                day = int(a)
                month = _MONTHS.get(b.lower())
            else:
                month = _MONTHS.get(a.lower())
                day = int(b)
            if month is None:
                continue
            dt = _safe_date(year, month, day)
            if dt and dt.isoformat() not in [d.isoformat() for d in found]:
                found.append(dt)

    # Also pick up month/day pairs without year (use explicit year if present).
    patterns_no_year = [
        re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\b"),
        re.compile(r"\b([A-Za-z]{3,9})\s+(\d{1,2})\b"),
    ]
    for pattern in patterns_no_year:
        for match in pattern.finditer(text):
            a, b = match.groups()
            if a.isdigit():
                day = int(a)
                month = _MONTHS.get(b.lower())
            else:
                month = _MONTHS.get(a.lower())
                day = int(b)
            if month is None:
                continue
            year = (
                explicit_year
                if explicit_year is not None
                else _infer_year(month, day, default_year=default_year)
            )
            dt = _safe_date(year, month, day)
            if dt and dt.isoformat() not in [d.isoformat() for d in found]:
                found.append(dt)
        # don't break just because year-pass already found dates

    unique = []
    for dt in sorted(found):
        iso = dt.isoformat()
        if iso not in unique:
            unique.append(iso)
    found_dates = [date.fromisoformat(x) for x in unique[:2]]

    if len(found_dates) >= 2 and found_dates[1] < found_dates[0]:
        rolled = _safe_date(
            found_dates[1].year + 1, found_dates[1].month, found_dates[1].day
        )
        if rolled:
            found_dates[1] = rolled
    return [d.isoformat() for d in found_dates[:2]]


def record_search_note(context: Any, message: str) -> None:
    if message not in context.search_notes:
        context.search_notes.append(message)


def claim_search(context: Any, name: str) -> bool:
    """Prevent duplicate calls to a paid provider within one request."""
    if name in context.search_status:
        return False
    context.search_status[name] = "running"
    return True
