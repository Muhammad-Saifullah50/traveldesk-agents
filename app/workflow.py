from __future__ import annotations

import asyncio
import json
import logging
import re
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
    PlanMetadata,
    PlanResponse,
    SearchType,
    TravelContext,
    TripSpec,
)
from app.tools.clarification_tool import (
    MAX_CLARIFICATION_ROUNDS,
    MAX_QUESTIONS_PER_ROUND,
)
from app.tools.common import record_search_note, resolve_travel_dates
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


def _build_followup_prompt(
    original_query: str, history: list[ClarificationExchange]
) -> str:
    """Rebuild an orchestrator prompt that includes clarification answers."""
    lines = [
        f"Original trip request: {original_query}",
        "",
        "Traveler clarification answers:",
    ]
    for exchange in history:
        for question in exchange.questions:
            answer = next(
                (a for a in exchange.answers if a.question_id == question.id),
                None,
            )
            if answer is None:
                continue
            value = (
                "No preference / use your best judgment."
                if answer.skipped
                else answer.answer
            )
            lines.append(f"- {question.prompt} Answer: {value}")
    lines.extend(
        [
            "",
            "Use these answers to complete the trip specification. Do not ask the same questions again.",
        ]
    )
    return "\n".join(lines)


def _search_is_runnable(
    search_type: SearchType,
    context: TravelContext,
    settings: Settings,
) -> bool:
    spec = context.spec
    if spec is None or search_type not in spec.search_plan:
        return False

    if search_type in {SearchType.FLIGHTS, SearchType.HOTELS}:
        dates = resolve_travel_dates(spec.dates)
        minimum_dates = 1 if search_type is SearchType.FLIGHTS else 2
        if len(dates) < minimum_dates:
            context.search_status[search_type.value] = "skipped"
            record_search_note(
                context,
                (
                    "Flight search skipped because no recognizable travel date was provided."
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


_GENERIC_DESTINATIONS = {
    "travel",
    "trip",
    "vacation",
    "holiday",
    "somewhere",
    "anywhere",
    "unknown",
    "tbd",
    "n/a",
    "destination",
    "place",
    "not specified",
    "not provided",
    "unspecified",
    "ask_user",
    "tool",
    "assistant",
    "system",
    "system_instruction",
    "null",
    "undefined",
    "default",
    "n.a.",
    "na",
    "no destination",
    "any destination",
    "open",
    "undecided",
}
_GENERIC_ORIGINS = {
    "user",
    "me",
    "my location",
    "unknown",
    "tbd",
    "n/a",
    "none",
    "not specified",
    "not provided",
    "unspecified",
    "system_instruction",
    "system",
    "assistant",
    "tool",
    "ask_user",
    "origin",
    "null",
    "undefined",
    "default",
    "n.a.",
    "na",
    "no origin",
    "departure city not provided",
    "unspecified (departure city not provided)",
}
_PLACEHOLDER_DATES = {
    "tbd",
    "unknown",
    "n/a",
    "none",
    "not specified",
    "not provided",
    "unspecified",
    "no dates",
    "undecided",
    "default",
    "n.a.",
    "na",
    "exact dates (i'll type them)",
    "exact dates (ill type them)",
    "i'll give dates",
    "i will give dates",
    "i'll type them",
    "i will type them",
    "dates",
    "specific dates",
}


def _is_generic_destination(value: str) -> bool:
    normalized = value.strip().lower()
    return (
        not normalized
        or normalized in _GENERIC_DESTINATIONS
        or _looks_like_tool_leak(normalized)
    )


def _is_generic_origin(value: str) -> bool:
    normalized = value.strip().lower()
    return (
        not normalized
        or normalized in _GENERIC_ORIGINS
        or _looks_like_tool_leak(normalized)
    )


def _looks_like_tool_leak(value: str) -> bool:
    normalized = value.strip().lower()
    if not normalized:
        return True
    leak_tokens = {
        "ask_user",
        "system_instruction",
        "tool_call",
        "function_call",
        "assistant",
        "system",
        "<tool",
        "</tool",
        "json",
        "schema",
    }
    if any(token in normalized for token in leak_tokens):
        return True
    # Common LLM placeholder/cop-out values that are not real trip inputs.
    placeholder_phrases = (
        "not provided",
        "not specified",
        "unspecified",
        "departure city not provided",
        "no preference provided",
        "user will provide",
        "to be determined",
    )
    return any(phrase in normalized for phrase in placeholder_phrases)


def _is_vague_dates(value: str) -> bool:
    normalized = value.strip().lower()
    if not normalized or normalized in _PLACEHOLDER_DATES:
        return True
    if _looks_like_tool_leak(normalized):
        return True
    # Reject option-label artifacts that are not actual dates.
    if (
        "type them" in normalized
        or "i'll give" in normalized
        or "i will give" in normalized
    ):
        return True
    # Accept explicit flexibility / undecided-but-real choices.
    if normalized in {
        "flexible",
        "flexible / not sure yet",
        "not sure yet",
        "not decided yet",
    }:
        return False
    # Otherwise accept: user may have given real dates or a season/month.
    return False


def _missing_critical_fields(spec: TripSpec) -> list[str]:
    missing: list[str] = []
    suspicious = any(
        _looks_like_tool_leak(value)
        for value in (spec.destination, spec.origin, spec.dates)
    )
    if _is_generic_destination(spec.destination):
        missing.append("a destination")
    if "travel dates or a clear trip length/time window" not in missing and (
        _is_vague_dates(spec.dates) or suspicious
    ):
        missing.append("travel dates or a clear trip length/time window")
    # Origin matters only when flights are actually being planned.
    if (SearchType.FLIGHTS in spec.search_plan and _is_generic_origin(spec.origin)) or (
        suspicious and _is_generic_origin(spec.origin)
    ):
        msg = "your departure city/airport (or say flights are already booked)"
        if msg not in missing:
            missing.append(msg)
    # If the spec looks like leaked tool/prompt tokens, force confirmation of the core fields.
    if suspicious:
        if "a destination" not in missing and _is_generic_destination(spec.destination):
            pass
        if "a destination" not in missing:
            # destination looked non-generic but whole spec is suspicious; still confirm.
            missing.insert(0, "a destination")
        # Ensure origin is asked for when flights are planned or origin is garbage.
        if SearchType.FLIGHTS in spec.search_plan:
            msg = "your departure city/airport (or say flights are already booked)"
            if msg not in missing:
                missing.append(msg)
    # de-dupe while preserving order
    deduped: list[str] = []
    for item in missing:
        if item not in deduped:
            deduped.append(item)
    return deduped


def _query_mentions_destination(query: str) -> bool:
    q = query.strip().lower()
    # Remove common trip-planning boilerplate; if something meaningful remains, the
    # user likely named a destination/place.
    stripped = re.sub(r"[^a-z0-9\s]", " ", q)
    stripped = re.sub(
        r"\b(plan|a|an|the|trip|travel|to|for|me|please|i|want|would|like|go|on|vacation|holiday|"
        r"somewhere|anywhere|week|weeks|days|day|month|months|next|this|coming|budget|mid|range|luxury|"
        r"cheap|with|family|friends|solo|couple)\b",
        " ",
        stripped,
    )
    return bool(stripped.strip())


def _fallback_clarification_questions(
    spec: TripSpec, missing: list[str], *, original_query: str = ""
) -> list[ClarificationQuestion]:
    """Build deterministic clarification questions when the model skips asking.

    This keeps the UX conversational (ask, don't guess) even if the model
    returns a placeholder TripSpec instead of using ask_user.
    """
    questions: list[ClarificationQuestion] = []
    suspicious = any(
        _looks_like_tool_leak(v) for v in (spec.destination, spec.origin, spec.dates)
    )

    ask_destination = _is_generic_destination(spec.destination) or (
        suspicious and "a destination" in missing
    )
    # If the user already named a place in the query but the model dropped it, don't ask them to repeat it.
    if (
        ask_destination
        and original_query
        and _query_mentions_destination(original_query)
        and not _is_generic_destination(original_query)
    ):
        ask_destination = False

    if ask_destination:
        questions.append(
            ClarificationQuestion(
                id="destination",
                prompt="Where would you like to go? (City/country or region)",
                options=[],
            )
        )
    if _is_vague_dates(spec.dates) or (
        suspicious and any("dates" in m for m in missing)
    ):
        questions.append(
            ClarificationQuestion(
                id="dates",
                prompt="When do you want to travel, and for how long? (Type exact dates if you have them, e.g. 2027-06-10 to 2027-06-17.)",
                options=[
                    "Flexible / not sure yet",
                    "Not decided yet",
                ],
            )
        )
    if (SearchType.FLIGHTS in spec.search_plan and _is_generic_origin(spec.origin)) or (
        suspicious and any("departure city" in m for m in missing)
    ):
        questions.append(
            ClarificationQuestion(
                id="origin",
                prompt="Where will you be traveling from? (City or airport). If flights are already booked, tell me.",
                options=["Flights are already booked"],
            )
        )

    # Generic catch-all if we somehow got here without a specific field.
    if not questions:
        questions.append(
            ClarificationQuestion(
                id="details",
                prompt="Could you share a destination, your travel dates (or trip length), and where you're traveling from?",
                options=[],
            )
        )
    return questions[:MAX_QUESTIONS_PER_ROUND]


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
    _fallback_waiting: bool = field(init=False, default=False)

    def __post_init__(self) -> None:
        self.context = TravelContext(user_query=self.query)

    @property
    def waiting_for_answers(self) -> bool:
        return self._fallback_waiting or (
            self._state is not None and bool(self._interruptions)
        )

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
        if not self.waiting_for_answers:
            raise TravelPlanningError(
                "This planning session is not waiting for clarification answers."
            )
        self.context.clarification_answers = list(answers)
        if self.context.clarification_history:
            exchange = self.context.clarification_history[-1]
            exchange.answers = list(answers)
            exchange.answered_at = datetime.now(UTC)

        # Fallback clarification: no tool-interrupt state to resume, so re-run the
        # orchestrator with the original request plus the user's answers.
        if self._fallback_waiting:
            self._fallback_waiting = False
            _emit(
                self.on_progress,
                "parse",
                "running",
                "Applying your answers to the trip request…",
            )
            prompt = _build_followup_prompt(
                self.query, self.context.clarification_history
            )
            result = await self._run_agent(self.agents.orchestrator, prompt)
            return await self._handle_orchestrator_result(result)

        if self._state is None:
            raise TravelPlanningError(
                "This planning session is not waiting for clarification answers."
            )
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

    async def _generate_clarification_questions(
        self, spec: TripSpec, missing: list[str]
    ) -> list[ClarificationQuestion]:
        """Ask the model for dynamic clarification questions; fall back to deterministic ones."""
        prompt = json.dumps(
            {
                "original_request": self.query,
                "parsed_trip_spec": spec.model_dump(mode="json"),
                "missing_or_unclear": missing,
                "instructions": (
                    "Ask only for the missing/unclear details. "
                    "Do not ask for information already present. "
                    "Return 1-3 questions."
                ),
            },
            ensure_ascii=False,
        )
        try:
            result = await self._run_agent(self.agents.clarifier, prompt)
            output = result.final_output
            questions = getattr(output, "questions", None)
            if isinstance(questions, list) and questions:
                cleaned: list[ClarificationQuestion] = []
                seen: set[str] = set()
                for q in questions[:MAX_QUESTIONS_PER_ROUND]:
                    if not isinstance(q, ClarificationQuestion):
                        try:
                            q = ClarificationQuestion.model_validate(q)
                        except Exception:
                            logger.debug(
                                "Skipping invalid clarification question payload",
                                exc_info=True,
                            )
                            continue
                    if q.id in seen:
                        continue
                    seen.add(q.id)
                    cleaned.append(q)
                if cleaned:
                    return cleaned
        except Exception:  # noqa: BLE001
            logger.warning(
                "Dynamic clarification question generation failed; using fallback."
            )

        return _fallback_clarification_questions(
            spec, missing, original_query=self.query
        )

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

        spec = _coerce_trip_spec(result.final_output)
        missing = _missing_critical_fields(spec)
        if missing:
            if self.clarification_enabled:
                if self.context.clarification_rounds >= MAX_CLARIFICATION_ROUNDS:
                    message = (
                        "I still need a bit more detail before planning this trip: "
                        + "; ".join(missing)
                        + "."
                    )
                    _emit(
                        self.on_progress, "parse", "failed", "More trip details needed"
                    )
                    raise TravelPlanningError(message)
                questions = await self._generate_clarification_questions(spec, missing)
                self.context.clarification_rounds += 1
                self.context.clarification_history.append(
                    ClarificationExchange(
                        round=self.context.clarification_rounds,
                        questions=questions,
                        asked_at=datetime.now(UTC),
                    )
                )
                self._fallback_waiting = True
                self._state = None
                self._interruptions = []
                _emit(
                    self.on_progress,
                    "parse",
                    "needs_input",
                    "Waiting for your answers",
                )
                raise ClarificationRequired(questions)
            # Non-interactive (sync / tests without clarification): fail safely.
            message = (
                "I need a bit more detail before planning this trip: "
                + "; ".join(missing)
                + ". Please include a destination, travel dates or trip length, where you're traveling from, and any must-haves."
            )
            _emit(self.on_progress, "parse", "failed", "More trip details needed")
            raise TravelPlanningError(message)
        self.context.spec = spec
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
            metadata=PlanMetadata(
                model=self.settings.openrouter_model,
                prompt_version=self.settings.prompt_version,
                app_version=self.settings.app_version,
            ),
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
