from __future__ import annotations

import math
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from agents.extensions.models.litellm_model import LitellmModel

from app.context import AgentUsage, UsageSummary

_current_agent: ContextVar[str | None] = ContextVar(
    "traveldesk_usage_agent", default=None
)


@contextmanager
def usage_scope(agent_name: str) -> Iterator[None]:
    """Attribute LLM calls made inside this block to one agent."""
    token = _current_agent.set(agent_name)
    try:
        yield
    finally:
        _current_agent.reset(token)


@dataclass(slots=True)
class UsageEvent:
    """One completed LLM request with provider-reported usage and cost."""

    id: str
    plan_id: str
    user_id: str
    agent: str
    model: str
    requests: int = 1
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0
    provider_cost_usd: float | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


def _value(source: Any, key: str, default: Any = None) -> Any:
    if isinstance(source, dict):
        return source.get(key, default)
    return getattr(source, key, default)


def _non_negative_int(value: Any) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return max(parsed, 0)


def extract_provider_cost(response: Any) -> float | None:
    """Read OpenRouter's reported request cost from a LiteLLM response."""
    hidden = getattr(response, "_hidden_params", None)
    if not isinstance(hidden, dict):
        hidden = getattr(response, "hidden_params", None)
    if not isinstance(hidden, dict):
        return None

    candidates: list[Any] = [hidden.get("response_cost")]
    additional_headers = hidden.get("additional_headers")
    if isinstance(additional_headers, dict):
        candidates.append(
            additional_headers.get("llm_provider-x-litellm-response-cost")
        )

    for candidate in candidates:
        if candidate is None or isinstance(candidate, bool):
            continue
        try:
            cost = float(candidate)
        except (TypeError, ValueError):
            continue
        if math.isfinite(cost) and cost >= 0:
            return cost
    return None


class UsageTracker:
    """Request-scoped accumulator for provider-reported LLM usage."""

    def __init__(self, *, plan_id: str = "", user_id: str = "") -> None:
        self.plan_id = plan_id
        self.user_id = user_id
        self._events: list[UsageEvent] = []

    def record(
        self,
        *,
        agent: str,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        total_tokens: int | None = None,
        cached_tokens: int = 0,
        reasoning_tokens: int = 0,
        requests: int = 1,
        provider_cost_usd: float | None = None,
    ) -> UsageEvent:
        resolved_total = (
            _non_negative_int(total_tokens)
            if total_tokens is not None
            else _non_negative_int(input_tokens) + _non_negative_int(output_tokens)
        )
        event = UsageEvent(
            id=uuid.uuid4().hex,
            plan_id=self.plan_id,
            user_id=self.user_id,
            agent=agent,
            model=model,
            requests=max(_non_negative_int(requests), 1),
            input_tokens=_non_negative_int(input_tokens),
            output_tokens=_non_negative_int(output_tokens),
            total_tokens=resolved_total,
            cached_tokens=_non_negative_int(cached_tokens),
            reasoning_tokens=_non_negative_int(reasoning_tokens),
            provider_cost_usd=provider_cost_usd,
        )
        self._events.append(event)
        return event

    @property
    def events(self) -> list[UsageEvent]:
        return list(self._events)

    def summary(self) -> UsageSummary:
        totals = {
            "requests": 0,
            "priced_requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "cached_tokens": 0,
            "reasoning_tokens": 0,
        }
        groups: dict[tuple[str, str], dict[str, Any]] = {}
        for event in self._events:
            priced = event.provider_cost_usd is not None
            for key in ("input_tokens", "output_tokens", "total_tokens"):
                totals[key] += getattr(event, key)
            totals["cached_tokens"] += event.cached_tokens
            totals["reasoning_tokens"] += event.reasoning_tokens
            totals["requests"] += event.requests
            if priced:
                totals["priced_requests"] += event.requests

            key = (event.agent, event.model)
            group = groups.setdefault(
                key,
                {
                    "agent": event.agent,
                    "model": event.model,
                    "requests": 0,
                    "priced_requests": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "cached_tokens": 0,
                    "reasoning_tokens": 0,
                    "cost_total": 0.0,
                    "all_priced": True,
                },
            )
            group["requests"] += event.requests
            if priced:
                group["priced_requests"] += event.requests
                group["cost_total"] += event.provider_cost_usd or 0.0
            else:
                group["all_priced"] = False
            for field_name in (
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "cached_tokens",
                "reasoning_tokens",
            ):
                group[field_name] += getattr(event, field_name)

        all_priced = totals["requests"] == totals["priced_requests"]
        total_cost = (
            round(sum(event.provider_cost_usd or 0.0 for event in self._events), 6)
            if all_priced
            else None
        )
        by_agent = [
            AgentUsage(
                agent=group["agent"],
                model=group["model"],
                requests=group["requests"],
                priced_requests=group["priced_requests"],
                input_tokens=group["input_tokens"],
                output_tokens=group["output_tokens"],
                total_tokens=group["total_tokens"],
                cached_tokens=group["cached_tokens"],
                reasoning_tokens=group["reasoning_tokens"],
                cost_usd=(
                    round(group["cost_total"], 6) if group["all_priced"] else None
                ),
            )
            for group in groups.values()
        ]
        by_agent.sort(key=lambda item: (item.agent, item.model))
        return UsageSummary(
            **totals,
            cost_usd=total_cost if totals["requests"] else 0.0,
            cost_source=(
                "openrouter" if (all_priced or totals["requests"] == 0) else None
            ),
            by_agent=by_agent,
        )


class UsageTrackingLitellmModel(LitellmModel):
    """LiteLLM adapter that records provider-reported usage for each call."""

    def __init__(self, *, tracker: UsageTracker, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._usage_tracker = tracker

    async def _fetch_response(self, *args: Any, **kwargs: Any) -> Any:
        response = await super()._fetch_response(*args, **kwargs)
        self._record_usage(response)
        return response

    def _record_usage(self, response: Any) -> None:
        if isinstance(response, tuple):
            # Streaming is not used by TravelDesk's agent runs.
            return
        usage = getattr(response, "usage", None)
        if usage is None:
            return
        agent_name = _current_agent.get() or "Travel Agent"
        model_name = str(self.model)
        prompt_details = _value(usage, "prompt_tokens_details")
        completion_details = _value(usage, "completion_tokens_details")
        input_tokens = _value(usage, "prompt_tokens", 0)
        output_tokens = _value(usage, "completion_tokens", 0)
        total_tokens = _value(usage, "total_tokens", None)
        self._usage_tracker.record(
            agent=agent_name,
            model=model_name,
            input_tokens=_non_negative_int(input_tokens),
            output_tokens=_non_negative_int(output_tokens),
            total_tokens=(
                _non_negative_int(total_tokens) if total_tokens is not None else None
            ),
            cached_tokens=_non_negative_int(_value(prompt_details, "cached_tokens", 0)),
            reasoning_tokens=_non_negative_int(
                _value(completion_details, "reasoning_tokens", 0)
            ),
            provider_cost_usd=extract_provider_cost(response),
        )
