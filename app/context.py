from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class BudgetTier(StrEnum):
    BUDGET = "budget"
    MID_RANGE = "mid-range"
    LUXURY = "luxury"


class SearchType(StrEnum):
    FLIGHTS = "flights"
    HOTELS = "hotels"
    ATTRACTIONS = "attractions"
    LOGISTICS = "logistics"


class TripSpec(BaseModel):
    """Validated structured trip constraints produced by the orchestrator."""

    origin: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    dates: str = Field(min_length=1)
    budget_tier: BudgetTier
    interests: list[str] = Field(default_factory=list)
    search_plan: list[SearchType]


class PlanRequest(BaseModel):
    """Request body accepted by POST /plan and POST /plan/jobs."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=5_000)

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("query must not be blank")
        return normalized


class ClarificationQuestion(BaseModel):
    """A question the orchestrator asks the traveler before continuing."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    prompt: str = Field(min_length=1, max_length=500)
    options: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("prompt")
    @classmethod
    def normalize_prompt(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("question prompt must not be blank")
        return normalized

    @field_validator("options")
    @classmethod
    def normalize_options(cls, values: list[str]) -> list[str]:
        options: list[str] = []
        for value in values:
            normalized = value.strip()
            if not normalized:
                continue
            if len(normalized) > 120:
                raise ValueError("question options must be 120 characters or fewer")
            if normalized not in options:
                options.append(normalized)
        return options


class ClarificationAnswer(BaseModel):
    """An answer or explicit skip for one clarification question."""

    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(min_length=1, max_length=64)
    answer: str = Field(default="", max_length=1_000)
    skipped: bool = False

    @field_validator("answer")
    @classmethod
    def normalize_answer(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_answer_or_skip(self) -> "ClarificationAnswer":
        if not self.skipped and not self.answer:
            raise ValueError("answer must not be blank unless skipped is true")
        if self.skipped:
            self.answer = ""
        return self


class ClarificationAnswersRequest(BaseModel):
    """Request body for submitting answers to a paused planning job."""

    model_config = ConfigDict(extra="forbid")

    answers: list[ClarificationAnswer] = Field(min_length=1, max_length=3)

    @field_validator("answers")
    @classmethod
    def answers_must_have_unique_questions(
        cls, answers: list[ClarificationAnswer]
    ) -> list[ClarificationAnswer]:
        question_ids = [answer.question_id for answer in answers]
        if len(question_ids) != len(set(question_ids)):
            raise ValueError("each question may only be answered once")
        return answers


class ClarificationExchange(BaseModel):
    """Persisted record of one clarification round."""

    round: int
    questions: list[ClarificationQuestion]
    answers: list[ClarificationAnswer] = Field(default_factory=list)
    asked_at: datetime
    answered_at: datetime | None = None


class AgentUsage(BaseModel):
    """Aggregated LLM usage for one agent/model pair within a plan."""

    agent: str
    model: str
    requests: int = 0
    priced_requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float | None = None


class UsageSummary(BaseModel):
    """Provider-reported usage and cost for a single planning request."""

    requests: int = 0
    priced_requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float | None = None
    cost_source: Literal["openrouter"] | None = None
    by_agent: list[AgentUsage] = Field(default_factory=list)


class PlanResponse(BaseModel):
    """Successful response contract for POST /plan and finished planning jobs."""

    status: Literal["success"]
    spec: TripSpec
    itinerary_markdown: str
    search_status: dict[str, str] = Field(default_factory=dict)
    search_notes: list[str] = Field(default_factory=list)
    usage: UsageSummary | None = None
    flight_offers: list[dict[str, Any]] = Field(default_factory=list)
    hotel_offers: list[dict[str, Any]] = Field(default_factory=list)


class QuotaResponse(BaseModel):
    """Daily plan quota for the authenticated account."""

    limit: int
    used: int
    remaining: int
    reset_at: datetime


class HealthResponse(BaseModel):
    status: str = "ok"


JobStatus = Literal["pending", "running", "needs_input", "succeeded", "failed"]
StepStatus = Literal[
    "pending", "running", "needs_input", "completed", "skipped", "failed"
]


class PlanStepState(BaseModel):
    key: str
    label: str
    status: StepStatus = "pending"
    detail: str | None = None


class PlanJobResponse(BaseModel):
    id: str
    status: JobStatus
    steps: list[PlanStepState] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    result: PlanResponse | None = None
    usage: UsageSummary | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class TripSummary(BaseModel):
    id: str
    query: str
    origin: str
    destination: str
    dates: str
    created_at: datetime
    total_tokens: int = 0
    cost_usd: float | None = None


@dataclass(slots=True)
class TravelContext:
    """Mutable state scoped to a single agent workflow execution."""

    user_query: str
    spec: TripSpec | None = None
    flights_data: list[dict[str, Any]] = field(default_factory=list)
    hotels_data: list[dict[str, Any]] = field(default_factory=list)
    attractions_data: list[dict[str, Any]] = field(default_factory=list)
    logistics_data: list[dict[str, Any]] = field(default_factory=list)
    draft_itinerary: str | None = None
    search_status: dict[str, str] = field(default_factory=dict)
    search_notes: list[str] = field(default_factory=list)
    clarification_rounds: int = 0
    clarification_answers: list[ClarificationAnswer] = field(default_factory=list)
    clarification_history: list[ClarificationExchange] = field(default_factory=list)
    flight_offers: list[dict[str, Any]] = field(default_factory=list)
    hotel_offers: list[dict[str, Any]] = field(default_factory=list)
    booking_context: dict[str, Any] | None = None
