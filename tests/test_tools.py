import asyncio
import json
from typing import Self

from agents import RunContextWrapper

from app.config import Settings
from app.context import BudgetTier, SearchType, TravelContext, TripSpec
from app.tools.common import ProviderError
from app.tools.serpapi_tool import search_flights, search_hotels
from app.tools.tavily_tool import search_attractions, search_logistics


class MockResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self.payload


class MockAsyncClient:
    def __init__(
        self, *, payload: dict, capture: dict | None = None, timeout: float
    ) -> None:
        self.payload = payload
        self.capture = capture if capture is not None else {}
        self.capture["timeout"] = timeout

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    async def get(self, url: str, *, params: dict) -> MockResponse:
        self.capture.update({"url": url, "params": params})
        return MockResponse(self.payload)

    async def post(self, url: str, *, headers: dict, json: dict) -> MockResponse:
        self.capture.update({"url": url, "headers": headers, "body": json})
        return MockResponse(self.payload)


def _context(*, dates: str, searches: list[SearchType]) -> TravelContext:
    return TravelContext(
        user_query="Plan a trip",
        spec=TripSpec(
            origin="Karachi",
            destination="Istanbul",
            dates=dates,
            budget_tier=BudgetTier.MID_RANGE,
            interests=["food"],
            search_plan=searches,
        ),
    )


def test_flight_tool_uses_explicit_dates_and_normalizes_results(monkeypatch) -> None:
    captured: dict = {}
    settings = Settings(serpapi_api_key="test-serpapi-key")
    payload = {
        "best_flights": [
            {
                "flights": [
                    {
                        "airline": "Example Air",
                        "flight_number": "EA 123",
                        "departure_airport": {"id": "KHI", "time": "2027-01-10 08:00"},
                        "arrival_airport": {"id": "IST", "time": "2027-01-10 12:00"},
                    }
                ],
                "total_duration": 240,
                "layovers": [],
                "price": 500,
            }
        ],
        "other_flights": [],
    }

    monkeypatch.setattr("app.tools.serpapi_tool.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.tools.common.httpx.AsyncClient",
        lambda *, timeout: MockAsyncClient(
            payload=payload, capture=captured, timeout=timeout
        ),
    )
    context = _context(
        dates="2027-01-10 to 2027-01-15",
        searches=[SearchType.FLIGHTS],
    )

    output = asyncio.run(search_flights.__wrapped__(RunContextWrapper(context)))

    result = json.loads(output)
    assert result["status"] == "completed"
    assert result["results"][0]["airlines"] == ["Example Air"]
    assert result["results"][0]["price"] == 500
    assert captured["params"]["outbound_date"] == "2027-01-10"
    assert captured["params"]["return_date"] == "2027-01-15"
    assert context.search_status["flights"] == "completed"


def test_hotel_tool_skips_when_check_out_date_is_not_explicit(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.tools.serpapi_tool.get_settings",
        lambda: Settings(serpapi_api_key="test-serpapi-key"),
    )
    context = _context(dates="2027-01-10", searches=[SearchType.HOTELS])

    output = asyncio.run(search_hotels.__wrapped__(RunContextWrapper(context)))

    assert json.loads(output)["status"] == "skipped"
    assert context.search_status["hotels"] == "skipped"


def test_tavily_tool_sends_authenticated_query_and_keeps_source_url(
    monkeypatch,
) -> None:
    captured: dict = {}
    payload = {
        "results": [
            {
                "title": "Historic district",
                "url": "https://example.test/istanbul",
                "content": "A source-backed description.",
                "score": 0.91,
                "published_date": "2026-12-01",
            }
        ]
    }
    monkeypatch.setattr(
        "app.tools.tavily_tool.get_settings",
        lambda: Settings(tavily_api_key="test-tavily-key"),
    )
    monkeypatch.setattr(
        "app.tools.common.httpx.AsyncClient",
        lambda *, timeout: MockAsyncClient(
            payload=payload, capture=captured, timeout=timeout
        ),
    )
    context = _context(dates="2027-01-10", searches=[SearchType.ATTRACTIONS])

    output = asyncio.run(search_attractions.__wrapped__(RunContextWrapper(context)))

    result = json.loads(output)
    assert captured["headers"]["Authorization"] == "Bearer test-tavily-key"
    assert "Istanbul" in captured["body"]["query"]
    assert result["results"][0]["url"] == "https://example.test/istanbul"
    assert context.attractions_data == result["results"]


def test_flight_tool_tolerates_malformed_provider_results(monkeypatch) -> None:
    captured: dict = {}
    settings = Settings(serpapi_api_key="test-serpapi-key")
    payload = {
        "best_flights": [
            {
                "flights": [
                    None,
                    "not-a-segment",
                    {
                        "airline": "Example Air",
                        "flight_number": "EA 123",
                        "departure_airport": "bad-airport",
                        "arrival_airport": {"id": "IST", "time": "2027-01-10 12:00"},
                    },
                ],
                "layovers": [None, {"name": "Istanbul"}, "bad"],
                "total_duration": 240,
                "price": 500,
            },
            "not-a-flight",
        ],
        "other_flights": None,
    }
    monkeypatch.setattr("app.tools.serpapi_tool.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.tools.common.httpx.AsyncClient",
        lambda *, timeout: MockAsyncClient(
            payload=payload, capture=captured, timeout=timeout
        ),
    )
    context = _context(dates="2027-01-10 to 2027-01-15", searches=[SearchType.FLIGHTS])

    output = asyncio.run(search_flights.__wrapped__(RunContextWrapper(context)))

    result = json.loads(output)
    assert result["status"] == "completed"
    assert result["results"][0]["airlines"] == ["Example Air"]
    # Malformed airport objects are not extractable; tool falls back to spec endpoints.
    assert result["results"][0]["origin_airport"] == "Karachi"
    assert result["results"][0]["destination_airport"] == "Istanbul"
    assert result["results"][0]["layovers"] == ["Istanbul"]


def test_hotel_tool_treats_missing_properties_as_no_results(monkeypatch) -> None:
    captured: dict = {}
    monkeypatch.setattr(
        "app.tools.serpapi_tool.get_settings",
        lambda: Settings(serpapi_api_key="test-serpapi-key"),
    )
    monkeypatch.setattr(
        "app.tools.common.httpx.AsyncClient",
        lambda *, timeout: MockAsyncClient(
            payload={"properties": "not-a-list", "ads": {"bad": "shape"}},
            capture=captured,
            timeout=timeout,
        ),
    )
    context = _context(dates="2027-01-10 to 2027-01-15", searches=[SearchType.HOTELS])

    output = asyncio.run(search_hotels.__wrapped__(RunContextWrapper(context)))

    assert json.loads(output)["status"] == "no_results"
    assert context.hotels_data == []
    assert context.search_status["hotels"] == "no_results"


def test_tavily_tool_tolerates_malformed_results(monkeypatch) -> None:
    captured: dict = {}
    monkeypatch.setattr(
        "app.tools.tavily_tool.get_settings",
        lambda: Settings(tavily_api_key="test-tavily-key"),
    )
    monkeypatch.setattr(
        "app.tools.common.httpx.AsyncClient",
        lambda *, timeout: MockAsyncClient(
            payload={"results": None},
            capture=captured,
            timeout=timeout,
        ),
    )
    context = _context(dates="2027-01-10", searches=[SearchType.LOGISTICS])

    output = asyncio.run(search_logistics.__wrapped__(RunContextWrapper(context)))

    assert json.loads(output)["status"] == "no_results"
    assert context.logistics_data == []


def test_provider_errors_are_isolated_as_unavailable(monkeypatch) -> None:
    async def failing_get_json(**_kwargs) -> dict:
        raise ProviderError("Search provider request failed.")

    async def failing_post_json(**_kwargs) -> dict:
        raise ProviderError("Search provider request failed.")

    monkeypatch.setattr(
        "app.tools.serpapi_tool.get_settings",
        lambda: Settings(serpapi_api_key="test-serpapi-key"),
    )
    monkeypatch.setattr(
        "app.tools.tavily_tool.get_settings",
        lambda: Settings(tavily_api_key="test-tavily-key"),
    )
    monkeypatch.setattr("app.providers.serpapi_search.get_json", failing_get_json)
    monkeypatch.setattr("app.tools.tavily_tool.post_json", failing_post_json)

    flight_context = _context(
        dates="2027-01-10 to 2027-01-15", searches=[SearchType.FLIGHTS]
    )
    attraction_context = _context(dates="2027-01-10", searches=[SearchType.ATTRACTIONS])
    flight_output = asyncio.run(
        search_flights.__wrapped__(RunContextWrapper(flight_context))
    )
    attraction_output = asyncio.run(
        search_attractions.__wrapped__(RunContextWrapper(attraction_context))
    )

    assert json.loads(flight_output)["status"] == "unavailable"
    assert flight_context.search_status["flights"] == "failed"
    assert flight_context.flights_data == []
    assert json.loads(attraction_output)["status"] == "unavailable"
    assert attraction_context.search_status["attractions"] == "failed"
    assert attraction_context.attractions_data == []
    assert all(
        "test-" not in note
        for note in [*flight_context.search_notes, *attraction_context.search_notes]
    )
