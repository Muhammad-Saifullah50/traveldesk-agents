import asyncio
import json
from typing import Any

import pytest
from agents import Agent, set_tracing_disabled
from agents.items import ModelResponse
from agents.models.interface import Model, ModelTracing
from agents.usage import Usage
from openai.types.responses.response_function_tool_call import (
    ResponseFunctionToolCall,
)
from openai.types.responses.response_output_message import ResponseOutputMessage
from openai.types.responses.response_output_text import ResponseOutputText
from pydantic import SecretStr

from app.agents_def import TravelAgents, create_agents
from app.config import Settings
from app.context import (
    BudgetTier,
    ClarificationAnswer,
    TravelContext,
    TripSpec,
)
from app.tools.clarification_tool import ask_user
from app.usage import UsageTracker, UsageTrackingLitellmModel
from app.workflow import (
    ClarificationRequired,
    TravelPlanningError,
    create_planning_session,
    extract_clarification_questions,
)

set_tracing_disabled(True)


def _message(text: str, message_id: str = "msg_1") -> ResponseOutputMessage:
    return ResponseOutputMessage(
        id=message_id,
        content=[
            ResponseOutputText(
                annotations=[],
                text=text,
                type="output_text",
            )
        ],
        role="assistant",
        status="completed",
        type="message",
    )


def _function_call(
    *,
    arguments: dict[str, Any],
    call_id: str = "call_1",
    name: str = "ask_user",
) -> ResponseFunctionToolCall:
    return ResponseFunctionToolCall(
        arguments=json.dumps(arguments),
        call_id=call_id,
        name=name,
        type="function_call",
    )


class ScriptedModel(Model):
    def __init__(self, responses: list[ModelResponse]) -> None:
        self.responses = list(responses)
        self.inputs: list[Any] = []

    async def get_response(
        self,
        system_instructions,
        input,
        model_settings,
        tools,
        output_schema,
        handoffs,
        tracing: ModelTracing,
        *,
        previous_response_id=None,
        conversation_id=None,
        prompt=None,
    ) -> ModelResponse:
        self.inputs.append(input)
        if not self.responses:
            raise AssertionError("Unexpected model call")
        return self.responses.pop(0)

    def stream_response(self, *args, **kwargs):
        raise NotImplementedError


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        openrouter_api_key=SecretStr("test-key"),
        openrouter_model="openrouter/example/test-model",
    )


def _spec() -> TripSpec:
    return TripSpec(
        origin="Karachi",
        destination="Lisbon",
        dates="2027-09-12 to 2027-09-17",
        budget_tier=BudgetTier.MID_RANGE,
        interests=[],
        search_plan=[],
    )


def test_planning_session_pauses_then_resumes_with_answers() -> None:
    questions = {
        "questions": [
            {
                "id": "dates",
                "prompt": "Which exact dates should we use?",
                "options": ["2027-09-12 to 2027-09-17"],
            }
        ]
    }
    model = ScriptedModel(
        [
            ModelResponse(
                output=[_function_call(arguments=questions)],
                usage=Usage(),
                response_id=None,
            ),
            ModelResponse(
                output=[_message(_spec().model_dump_json(), "msg_spec")],
                usage=Usage(),
                response_id=None,
            ),
            ModelResponse(
                output=[_message("Day 1: Explore Lisbon.", "msg_draft")],
                usage=Usage(),
                response_id=None,
            ),
            ModelResponse(
                output=[_message("# Lisbon Travel Brief", "msg_brief")],
                usage=Usage(),
                response_id=None,
            ),
        ]
    )
    agents = TravelAgents(
        orchestrator=Agent(
            name="Travel Orchestrator",
            instructions="Parse the trip.",
            tools=[ask_user],
            output_type=TripSpec,
            model=model,
        ),
        flights_search=Agent(name="Flight Search Agent", model=model),
        hotels_search=Agent(name="Hotel Search Agent", model=model),
        attractions_search=Agent(name="Attractions Search Agent", model=model),
        logistics_search=Agent(name="Logistics Search Agent", model=model),
        itinerary_planner=Agent(
            name="Itinerary Planner", instructions="Draft it.", model=model
        ),
        synthesizer=Agent(
            name="Travel Brief Synthesizer",
            instructions="Write it.",
            model=model,
        ),
        clarifier=Agent(name="Clarification Agent", instructions="Ask.", model=model),
    )

    async def scenario():
        session = create_planning_session(
            "Trip to Lisbon in September",
            settings=_settings(),
            agents=agents,
            clarification_enabled=True,
        )
        with pytest.raises(ClarificationRequired) as raised:
            await session.start()

        assert [question.id for question in raised.value.questions] == ["dates"]
        assert session.waiting_for_answers
        assert session.context.clarification_rounds == 1
        assert len(session.context.clarification_history) == 1
        assert session.context.clarification_history[0].answers == []

        result = await session.submit_answers(
            [
                ClarificationAnswer(
                    question_id="dates",
                    answer="2027-09-12 to 2027-09-17",
                )
            ]
        )
        return session, result

    session, result = asyncio.run(scenario())

    assert result.status == "success"
    assert result.itinerary_markdown == "# Lisbon Travel Brief"
    assert result.spec.destination == "Lisbon"
    assert result.usage is not None
    assert result.usage.requests == 0
    assert not session.waiting_for_answers
    exchange = session.context.clarification_history[0]
    assert exchange.answers[0].answer == "2027-09-12 to 2027-09-17"
    assert exchange.answered_at is not None
    resumed_input = model.inputs[1]
    tool_outputs = [
        item for item in resumed_input if item.get("type") == "function_call_output"
    ]
    assert len(tool_outputs) == 1
    payload = json.loads(tool_outputs[0]["output"])
    assert payload["answers"][0]["answer"] == "2027-09-12 to 2027-09-17"
    assert payload["answers"][0]["skipped"] is False


def test_planning_session_supports_two_rounds_then_auto_continues() -> None:
    def ask(question_id: str, prompt: str) -> ModelResponse:
        return ModelResponse(
            output=[
                _function_call(
                    arguments={
                        "questions": [
                            {
                                "id": question_id,
                                "prompt": prompt,
                                "options": [],
                            }
                        ]
                    },
                    call_id=f"call_{question_id}",
                )
            ],
            usage=Usage(),
            response_id=None,
        )

    model = ScriptedModel(
        [
            ask("dates", "Which dates?"),
            ask("budget", "Which budget?"),
            ask("interests", "What interests?"),
            ModelResponse(
                output=[_message(_spec().model_dump_json(), "msg_spec")],
                usage=Usage(),
                response_id=None,
            ),
            ModelResponse(
                output=[_message("Day 1: Explore.", "msg_draft")],
                usage=Usage(),
                response_id=None,
            ),
            ModelResponse(
                output=[_message("# Brief", "msg_brief")],
                usage=Usage(),
                response_id=None,
            ),
        ]
    )
    agents = TravelAgents(
        orchestrator=Agent(
            name="Travel Orchestrator",
            instructions="Parse.",
            tools=[ask_user],
            output_type=TripSpec,
            model=model,
        ),
        flights_search=Agent(name="Flight Search Agent", model=model),
        hotels_search=Agent(name="Hotel Search Agent", model=model),
        attractions_search=Agent(name="Attractions Search Agent", model=model),
        logistics_search=Agent(name="Logistics Search Agent", model=model),
        itinerary_planner=Agent(name="Itinerary Planner", model=model),
        synthesizer=Agent(name="Travel Brief Synthesizer", model=model),
        clarifier=Agent(name="Clarification Agent", instructions="Ask.", model=model),
    )

    async def scenario():
        session = create_planning_session(
            "Trip to Lisbon",
            settings=_settings(),
            agents=agents,
            clarification_enabled=True,
        )
        with pytest.raises(ClarificationRequired) as first:
            await session.start()
        assert first.value.questions[0].id == "dates"

        with pytest.raises(ClarificationRequired) as second:
            await session.submit_answers(
                [ClarificationAnswer(question_id="dates", answer="Sep 12-17")]
            )
        assert second.value.questions[0].id == "budget"
        assert session.context.clarification_rounds == 2

        result = await session.submit_answers(
            [ClarificationAnswer(question_id="budget", answer="", skipped=True)]
        )
        return session, result

    session, result = asyncio.run(scenario())

    assert result.status == "success"
    assert result.itinerary_markdown == "# Brief"
    assert session.context.clarification_rounds == 2
    assert len(session.context.clarification_history) == 2
    assert session.context.clarification_history[1].answers[0].skipped is True
    flat_inputs = [
        item for turn in model.inputs for item in turn if isinstance(item, dict)
    ]
    tool_outputs = [
        json.loads(item["output"])
        for item in flat_inputs
        if item.get("type") == "function_call_output"
    ]
    assert any(
        "Clarification limit reached" in json.dumps(payload) for payload in tool_outputs
    )


def test_skipped_answer_is_reported_as_best_judgment() -> None:
    from agents.tool import ToolContext

    async def direct():
        context = TravelContext(
            user_query="Trip",
            clarification_rounds=1,
            clarification_answers=[
                ClarificationAnswer(question_id="dates", answer="", skipped=True)
            ],
        )
        arguments = json.dumps(
            {"questions": [{"id": "dates", "prompt": "When?", "options": []}]}
        )
        wrapper = ToolContext(
            context=context,
            tool_name="ask_user",
            tool_call_id="call_1",
            tool_arguments=arguments,
        )
        output = await ask_user.on_invoke_tool(wrapper, arguments)
        return output, context

    output, context = asyncio.run(direct())
    payload = json.loads(output)
    assert payload["answers"][0]["skipped"] is True
    assert "best judgment" in payload["answers"][0]["answer"].lower()
    assert context.clarification_answers == []


def test_tool_reports_limit_after_max_rounds() -> None:
    from agents.tool import ToolContext

    async def scenario():
        context = TravelContext(user_query="Trip", clarification_rounds=2)
        arguments = json.dumps(
            {"questions": [{"id": "dates", "prompt": "When?", "options": []}]}
        )
        wrapper = ToolContext(
            context=context,
            tool_name="ask_user",
            tool_call_id="call_1",
            tool_arguments=arguments,
        )
        return await ask_user.on_invoke_tool(wrapper, arguments)

    payload = json.loads(asyncio.run(scenario()))
    assert "Clarification limit reached" in payload["error"]


def test_extract_clarification_questions_validates_payloads() -> None:
    class FakeInterruption:
        tool_name = "ask_user"

        def __init__(self, arguments: object) -> None:
            self.raw_item = {"arguments": arguments}

    questions = extract_clarification_questions(
        [
            FakeInterruption(
                json.dumps(
                    {
                        "questions": [
                            {"id": "q1", "prompt": "Where?", "options": ["Lisbon"]}
                        ]
                    }
                )
            )
        ]
    )
    assert questions[0].id == "q1"

    for invalid in (
        "not json",
        json.dumps({"questions": []}),
        json.dumps({"questions": [{"id": "q1", "prompt": "Where?"}] * 4}),
        json.dumps({"questions": [{"id": "q1", "prompt": ""}]}),
        json.dumps(
            {
                "questions": [
                    {"id": "q1", "prompt": "Where?"},
                    {"id": "q1", "prompt": "When?"},
                ]
            }
        ),
    ):
        with pytest.raises(TravelPlanningError):
            extract_clarification_questions([FakeInterruption(invalid)])


def test_create_agents_only_attaches_clarification_tool_when_enabled() -> None:
    settings = _settings()
    tracker = UsageTracker()
    with_clarification = create_agents(
        settings, usage_tracker=tracker, enable_clarification=True
    )
    without_clarification = create_agents(settings)

    assert [tool.name for tool in with_clarification.orchestrator.tools] == ["ask_user"]
    assert without_clarification.orchestrator.tools == []
    assert isinstance(with_clarification.orchestrator.model, UsageTrackingLitellmModel)
