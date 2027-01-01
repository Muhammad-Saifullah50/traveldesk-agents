from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from agents import Runner
from pydantic import ValidationError

from app.agents_def import (
    TravelAgents,
    create_agents,
)
from app.config import Settings, get_settings
from app.context import (
    ClarificationAnswer,
    ClarificationExchange,
    ClarificationQuestion,
    PlanResponse,
    SearchType,
    TravelContext,
    TripSpec,
)
from app.tools.clarification_tool import (
    MAX_CLARIFICATION_ROUNDS,
    MAX_QUESTIONS_PER_ROUND,
)
from app.tools.common import explicit_iso_dates, record_search_note
from app.usage import UsageTracker, usage_scope

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, str, "str | None"], None]


class TravelPlanningError(RuntimeError):
    """Raised when an agent returns output that cannot form a travel plan."""


class ClarificationRequired(Exception):
    """Raised when the orchestrator pauses for traveler answers."""

    def __init__(self, questions: list[ClarificationQuestion]) -> None:
        super().__init__("Traveler clarification is required.")
        self.questions = questions


def _emit(
    on_progress: ProgressCallback | None,
    key: str,
    status: str,
    detail: str | None = None,
) -> None:
    if on_progress is None:
        return
    try:
        on_progress(key, status, detail)
    except Exception:  # noqa: BLE001, S110
        # Progress reporting must never break the planning workflow.
        pass


def _json_context(context: TravelContext, *, include_draft: bool = False) -> str:
    payload: dict[str, Any] = {
        "original_request": context.user_query,
        "trip_spec": context.spec.model_dump(mode="json") if context.spec else None,
        "search_results": {
            "flights": context.flights_data,
            "hotels": context.hotels_data,
            "attractions": context.attractions_data,
            "logistics": context.logistics_data,
        },
        "search_status": context.search_status,
        "search_notes": context.search_notes,
    }
    if context.clarification_history:
        payload["clarifications"] = [
            exchange.model_dump(mode="json")
            for exchange in context.clarification_history
        ]
    if include_draft:
        payload["draft_itinerary"] = context.draft_itinerary
    return json.dumps(payload, ensure_ascii=False)


def _search_is_runnable(
    search_type: SearchType,
    context: TravelContext,
    settings: Settings,
) -> bool:
    spec = context.spec
    if spec is None or search_type not in spec.search_plan:
        return False

    if search_type in {SearchType.FLIGHTS, SearchType.HOTELS}:
        dates = explicit_iso_dates(spec.dates)
        minimum_dates = 1 if search_type is SearchType.FLIGHTS else 2
        if len(dates) < minimum_dates:
            context.search_status[search_type.value] = "skipped"
            record_search_note(
                context,
                (
                    "Flight search skipped because no explicit travel date was provided."
                    if search_type is SearchType.FLIGHTS
                    else "Hotel search skipped because explicit check-in and check-out dates were not provided."
                ),
            )
            return False
        if settings.serpapi_api_key is None:
            context.search_status[search_type.value] = "unavailable"
            record_search_note(
                context,
                f"{search_type.value.title()} search unavailable because SerpAPI is not configured.",
            )
            return False
    elif settings.tavily_api_key is None:
        context.search_status[search_type.value] = "unavailable"
        record_search_note(
            context,
            f"{search_type.value.title()} search unavailable because Tavily is not configured.",
        )
        return False

    return True


async def _run_search_agent(
    *,
    category: SearchType,
    agent: Any,
    context: TravelContext,
) -> None:
    with usage_scope(getattr(agent, "name", None) or category.value):
        await Runner.run(
            starting_agent=agent,
            input=_json_context(context),
            context=context,
        )
    if context.search_status.get(category.value) == "running":
        context.search_status[category.value] = "failed"
        record_search_note(
            context,
            f"{category.value.title()} search did not return usable provider data.",
        )
    else:
        context.search_status.setdefault(category.value, "completed")


def _search_result_count(context: TravelContext, category: SearchType) -> int:
    return {
        SearchType.FLIGHTS: len(context.flights_data),
        SearchType.HOTELS: len(context.hotels_data),
        SearchType.ATTRACTIONS: len(context.attractions_data),
        SearchType.LOGISTICS: len(context.logistics_data),
    }[category]


async def _run_searches(
    *,
    agents: TravelAgents,
    context: TravelContext,
    settings: Settings,
    on_progress: ProgressCallback | None = None,
) -> None:
    agent_by_search = {
        SearchType.FLIGHTS: agents.flights_search,
        SearchType.HOTELS: agents.hotels_search,
        SearchType.ATTRACTIONS: agents.attractions_search,
        SearchType.LOGISTICS: agents.logistics_search,
    }
    selected: list[tuple[SearchType, Any]] = []
    spec = context.spec
    for search_type, agent in agent_by_search.items():
        key = search_type.value
        if spec is None or search_type not in spec.search_plan:
            _emit(on_progress, key, "skipped", "Not needed for this request")
            continue
        if _search_is_runnable(search_type, context, settings):
            selected.append((search_type, agent))
            continue
        detail = context.search_notes[-1] if context.search_notes else None
        status = (
            "failed" if context.search_status.get(key) == "unavailable" else "skipped"
        )
        _emit(on_progress, key, status, detail)

    if not selected:
        return

    async def run_with_progress(search_type: SearchType, agent: Any) -> None:
        key = search_type.value
        _emit(on_progress, key, "running", "Contacting search provider…")
        await _run_search_agent(category=search_type, agent=agent, context=context)
        status = context.search_status.get(key)
        if status in {"completed", "no_results"}:
            count = _search_result_count(context, search_type)
            detail = (
                f"{count} provider result{'s' if count != 1 else ''}"
                if count
                else "No matching provider results"
            )
            _emit(on_progress, key, "completed", detail)
        else:
            detail = context.search_notes[-1] if context.search_notes else None
            _emit(on_progress, key, "failed", detail)

    outcomes = await asyncio.gather(
        *(run_with_progress(search_type, agent) for search_type, agent in selected),
        return_exceptions=True,
    )
    for (search_type, _), outcome in zip(selected, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            context.search_status[search_type.value] = "failed"
            record_search_note(
                context,
                f"{search_type.value.title()} search failed; the itinerary will use available information.",
            )
            _emit(
                on_progress,
                search_type.value,
                "failed",
                f"{search_type.value.title()} search failed; using the information available.",
            )


def _coerce_trip_spec(value: Any) -> TripSpec:
    if isinstance(value, TripSpec):
        return value
    try:
        return TripSpec.model_validate(value)
    except (ValidationError, TypeError, ValueError) as exc:
        raise TravelPlanningError(
            "The trip parser returned an invalid trip specification."
        ) from exc


def _interruption_name(item: Any) -> str | None:
    name = getattr(item, "tool_name", None)
    if isinstance(name, str):
        return name
    raw_item = getattr(item, "raw_item", None)
    if isinstance(raw_item, dict):
        raw_name = raw_item.get("name")
    else:
        raw_name = getattr(raw_item, "name", None)
    return raw_name if isinstance(raw_name, str) else None


def _interruption_arguments(item: Any) -> Any:
    raw_item = getattr(item, "raw_item", None)
    if isinstance(raw_item, dict):
        return raw_item.get("arguments")
    return getattr(raw_item, "arguments", None)


def extract_clarification_questions(
    interruptions: list[Any],
) -> list[ClarificationQuestion]:
    """Extract validated questions from pending ask_user tool interruptions."""
    questions: list[ClarificationQuestion] = []
    seen_ids: set[str] = set()
    for item in interruptions:
        if _interruption_name(item) != "ask_user":
            continue
        arguments = _interruption_arguments(item)
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError as exc:
                raise TravelPlanningError(
                    "The orchestrator requested clarification with invalid arguments."
                ) from exc
        if not isinstance(arguments, dict):
            raise TravelPlanningError(
                "The orchestrator requested clarification with invalid arguments."
            )
        raw_questions = arguments.get("questions")
        if not isinstance(raw_questions, list) or not raw_questions:
            raise TravelPlanningError(
                "The orchestrator requested clarification without any questions."
            )
        for raw_question in raw_questions:
            try:
                question = ClarificationQuestion.model_validate(raw_question)
            except (ValidationError, TypeError, ValueError) as exc:
                raise TravelPlanningError(
                    "The orchestrator requested an invalid clarification question."
                ) from exc
            if question.id in seen_ids:
                raise TravelPlanningError(
                    "The orchestrator requested duplicate clarification question ids."
                )
            seen_ids.add(question.id)
            questions.append(question)
    if not questions:
        raise TravelPlanningError(
            "The orchestrator paused without a valid clarification request."
        )
    if len(questions) > MAX_QUESTIONS_PER_ROUND:
        raise TravelPlanningError(
            "The orchestrator requested too many clarification questions at once."
        )
    return questions


@dataclass
class PlanningSession:
    """Request-scoped workflow that can pause for clarification and resume."""

    query: str
    settings: Settings
    agents: TravelAgents
    tracker: UsageTracker
    on_progress: ProgressCallback | None = None
    clarification_enabled: bool = False
    context: TravelContext = field(init=False)
    _state: Any = field(init=False, default=None)
    _interruptions: list[Any] = field(init=False, default_factory=list)
    _started: bool = field(init=False, default=False)
    _finished: bool = field(init=False, default=False)

    def __post_init__(self) -> None:
        self.context = TravelContext(user_query=self.query)

    @property
    def waiting_for_answers(self) -> bool:
        return self._state is not None and bool(self._interruptions)

    async def _run_agent(self, agent: Any, agent_input: Any) -> Any:
        with usage_scope(getattr(agent, "name", None) or "Travel Agent"):
            return await Runner.run(
                starting_agent=agent,
                input=agent_input,
                context=self.context,
            )

    async def start(self) -> PlanResponse:
        if self._started:
            raise TravelPlanningError("This planning session has already started.")
        self._started = True
        _emit(self.on_progress, "parse", "running", "Reading your request…")
        result = await self._run_agent(self.agents.orchestrator, self.query)
        return await self._handle_orchestrator_result(result)

    async def submit_answers(self, answers: list[ClarificationAnswer]) -> PlanResponse:
        if not self.waiting_for_answers or self._state is None:
            raise TravelPlanningError(
                "This planning session is not waiting for clarification answers."
            )
        self.context.clarification_answers = list(answers)
        if self.context.clarification_history:
            exchange = self.context.clarification_history[-1]
            exchange.answers = list(answers)
            exchange.answered_at = datetime.now(UTC)

        state = self._state
        for interruption in self._interruptions:
            state.approve(interruption)
        self._state = None
        self._interruptions = []
        _emit(
            self.on_progress,
            "parse",
            "running",
            "Applying your answers to the trip request…",
        )
        result = await self._run_agent(self.agents.orchestrator, state)
        return await self._handle_orchestrator_result(result)

    async def _handle_orchestrator_result(self, result: Any) -> PlanResponse:
        interruptions = list(getattr(result, "interruptions", None) or [])
        if interruptions:
            questions = extract_clarification_questions(interruptions)
            if self.context.clarification_rounds >= MAX_CLARIFICATION_ROUNDS:
                raise TravelPlanningError(
                    "The orchestrator requested clarification too many times."
                )
            self.context.clarification_rounds += 1
            self.context.clarification_history.append(
                ClarificationExchange(
                    round=self.context.clarification_rounds,
                    questions=questions,
                    asked_at=datetime.now(UTC),
                )
            )
            self._state = result.to_state()
            self._interruptions = interruptions
            _emit(
                self.on_progress,
                "parse",
                "needs_input",
                "Waiting for your answers",
            )
            raise ClarificationRequired(questions)

        self.context.spec = _coerce_trip_spec(result.final_output)
        _emit(
            self.on_progress,
            "parse",
            "completed",
            f"{self.context.spec.destination} · {self.context.spec.dates}",
        )
        return await self._finish_plan()

    async def _finish_plan(self) -> PlanResponse:
        if self._finished:
            raise TravelPlanningError("This planning session has already finished.")
        self._finished = True
        await _run_searches(
            agents=self.agents,
            context=self.context,
            settings=self.settings,
            on_progress=self.on_progress,
        )

        _emit(
            self.on_progress,
            "plan",
            "running",
            "Arranging your days around what matters…",
        )
        planner_result = await self._run_agent(
            self.agents.itinerary_planner, _json_context(self.context)
        )
        draft = planner_result.final_output
        if not isinstance(draft, str) or not draft.strip():
            _emit(
                self.on_progress,
                "plan",
                "failed",
                "The itinerary planner returned an empty draft.",
            )
            raise TravelPlanningError("The itinerary planner returned an empty draft.")
        self.context.draft_itinerary = draft.strip()
        _emit(self.on_progress, "plan", "completed", "Itinerary draft ready")

        _emit(
            self.on_progress,
            "synthesize",
            "running",
            "Polishing your travel brief…",
        )
        synthesis_result = await self._run_agent(
            self.agents.synthesizer,
            _json_context(self.context, include_draft=True),
        )
        itinerary_markdown = synthesis_result.final_output
        if not isinstance(itinerary_markdown, str) or not itinerary_markdown.strip():
            _emit(
                self.on_progress,
                "synthesize",
                "failed",
                "The travel brief synthesizer returned an empty result.",
            )
            raise TravelPlanningError(
                "The travel brief synthesizer returned an empty result."
            )
        _emit(self.on_progress, "synthesize", "completed", "Travel brief ready")

        return PlanResponse(
            status="success",
            spec=self.context.spec,  # type: ignore[arg-type]
            itinerary_markdown=itinerary_markdown.strip(),
            search_status=dict(self.context.search_status),
            search_notes=list(self.context.search_notes),
            usage=self.tracker.summary(),
        )


def create_planning_session(
    query: str,
    *,
    settings: Settings | None = None,
    agents: TravelAgents | None = None,
    on_progress: ProgressCallback | None = None,
    clarification_enabled: bool = False,
    tracker: UsageTracker | None = None,
) -> PlanningSession:
    settings = settings or get_settings()
    tracker = tracker or UsageTracker()
    agents = agents or create_agents(
        settings,
        usage_tracker=tracker,
        enable_clarification=clarification_enabled,
    )
    return PlanningSession(
        query=query,
        settings=settings,
        agents=agents,
        tracker=tracker,
        on_progress=on_progress,
        clarification_enabled=clarification_enabled,
    )


async def plan_trip(
    query: str,
    *,
    settings: Settings | None = None,
    agents: TravelAgents | None = None,
    on_progress: ProgressCallback | None = None,
    clarification_enabled: bool = False,
) -> PlanResponse:
    """Run orchestration, parallel searches, planning, and final synthesis."""
    session = create_planning_session(
        query,
        settings=settings,
        agents=agents,
        on_progress=on_progress,
        clarification_enabled=clarification_enabled,
    )
    return await session.start()
