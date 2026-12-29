
"""Advanced multi-agent chat service."""

import json
import logging
from collections import OrderedDict
from threading import Lock
from time import monotonic

from app.core.config import get_settings
from app.database.session import get_session_factory
from app.llm.intent import IntentValidationError
from app.memory.context_resolver import (
    get_previous_forecast_request,
    resolve_question,
)
from app.orchestration.progress import checkpoint
from app.orchestration.state import AgentState
from app.orchestration.workflow import graph
from app.query_engine.builder import QueryBuildError
from app.query_engine.validator import SQLValidationError
from app.repositories.conversation_repository import (
    ConversationConflictError,
    get_completed_response,
    get_conversation,
    get_conversation_messages,
    save_exchange,
)
from app.schemas.analytics import (
    ChatRequest,
    ChatResponse,
)
from app.schemas.query_plan import QueryPlan
from app.security.questions import QuestionPolicyError, is_privileged_request
from app.semantic.registry import SemanticValidationError
from app.services.insights_service import (
    generate_anomaly_insights,
    generate_growth_insights,
    generate_insights,
    generate_trend_insights,
)
from app.services.recommendation_service import generate_recommendations

logger = logging.getLogger(__name__)

_query_cache: OrderedDict[str, tuple[float, ChatResponse]] = OrderedDict()
_cache_lock = Lock()


def get_cached_response(question: str) -> ChatResponse | None:
    settings = get_settings()
    if not settings.QUERY_CACHE_ENABLED:
        return None

    with _cache_lock:
        entry = _query_cache.get(question)
        if entry is None:
            return None

        created_at, response = entry
        age_seconds = monotonic() - created_at
        if age_seconds >= settings.QUERY_CACHE_TTL_SECONDS:
            del _query_cache[question]
            return None

        _query_cache.move_to_end(question)

    return response.model_copy(
        deep=True,
        update={"cache_hit": True, "cache_age_seconds": round(age_seconds, 3)},
    )


def store_cached_response(question: str, response: ChatResponse) -> None:
    if response.selected_agent == "forecast":
        return

    settings = get_settings()
    if not settings.QUERY_CACHE_ENABLED:
        return

    if response.status != "success" or response.analytics is None:
        return

    with _cache_lock:
        _query_cache[question] = (monotonic(), response.model_copy(deep=True))
        _query_cache.move_to_end(question)
        while len(_query_cache) > settings.QUERY_CACHE_MAX_ENTRIES:
            _query_cache.popitem(last=False)

        logger.info("Query response cached | entries=%s", len(_query_cache))


class ConversationNotFoundError(Exception):
    pass

class ChatService:
    """Execute the advanced BI workflow."""

    def chat(
        self,
        request: ChatRequest,
        *,
        owner_id: str,
    ) -> ChatResponse:

        checkpoint("context")
        if is_privileged_request(request.question):
            raise QuestionPolicyError
        history: list[dict[str, str]] = []
        previous_plan = None
        previous_forecast = None
        expected_updated_at = None

        if request.conversation_id is not None:
            session_factory = get_session_factory()
            with session_factory() as session:
                conversation = get_conversation(
                    session=session,
                    conversation_id=request.conversation_id,
                    owner_id=owner_id,
                    lock=True,
                )
                if conversation is None:
                    raise ConversationNotFoundError("Conversation not found.")

                if request.client_request_id is not None:
                    completed = get_completed_response(
                        session,
                        request.conversation_id,
                        request.client_request_id,
                        owner_id=owner_id,
                    )
                    if completed is not None:
                        if completed.question != request.question:
                            raise ConversationConflictError(
                                "This request ID was used for a different question."
                            )
                        return completed

                expected_updated_at = conversation.updated_at

                previous_messages = get_conversation_messages(
                    session=session,
                    conversation_id=request.conversation_id,
                    limit=6,
                    owner_id=owner_id,
                )
                history = [
                    {"role": message.role, "content": message.content}
                    for message in previous_messages
                ]
                # A previous refusal or clarification must not revive an older query.
                if previous_messages and previous_messages[-1].role == "assistant":
                    last = previous_messages[-1]
                    payload = last.response_payload or {}
                    if not isinstance(payload, dict) or payload.get("status") == "unsupported":
                        history = []
                    elif payload.get("status") == "clarification":
                        history = history[-2:]
                    elif payload.get("selected_agent") == "forecast":
                        previous_forecast = get_previous_forecast_request(payload)
                    elif last.query_plan:
                        previous_plan = QueryPlan.model_validate_json(json.dumps(last.query_plan))
                        resolved = payload.get("resolved_question")
                        if len(history) >= 2 and isinstance(resolved, str):
                            history[-2]["resolved_question"] = resolved

            logger.info(
                "Conversation context loaded | conversation_id=%s | "
                "history_messages=%s | previous_plan_available=%s",
                request.conversation_id,
                len(history),
                previous_plan is not None,
            )
        else:
            cached_response = get_cached_response(request.question)
            if cached_response is not None:
                logger.info(
                    "Query cache HIT | age_seconds=%.3f",
                    cached_response.cache_age_seconds,
                )
                return cached_response

            logger.info("Query cache MISS | executing workflow")

        logger.info(
            "Advanced multi-agent workflow started"
        )

        checkpoint()
        resolved_question = resolve_question(
            question=request.question,
            history=history,
            previous_plan=previous_plan,
            previous_forecast=previous_forecast,
        )
        if is_privileged_request(resolved_question):
            raise IntentValidationError("Invalid context resolution.")
        initial_state: AgentState = {
            "question": resolved_question,
            "status": "pending",
        }

        # Execute LangGraph workflow
        try:

            checkpoint("routing")
            result = graph.invoke(initial_state)

        except (
            QueryBuildError,
            SQLValidationError,
            SemanticValidationError,
        ) as exc:

            logger.warning(
                "Query rejected | type=%s",
                type(exc).__name__,
            )

            raise IntentValidationError(
                "The generated analytical query "
                "failed validation."
            ) from exc

        # Retrieve final state
        decision = result.get("planning_decision")

        analytics = result.get("advanced_analytics")
        forecast_decision = result.get("forecast_decision")
        forecast_result = result.get("forecast_result")

        status = result.get("status")

        answer = result.get("answer")

        selected_agent = result.get("selected_agent")

        routing_reason = result.get("routing_reason")

        # Validate final workflow result
        if decision is None:
            raise IntentValidationError(
                "Query planning decision is missing."
            )

        if not isinstance(answer, str) or not answer.strip():

            raise IntentValidationError(
                "Workflow answer is missing."
            )

        if status not in {
            "success",
            "no_data",
            "clarification",
            "unsupported",
        }:

            raise IntentValidationError(
                "Invalid workflow status."
            )

        if selected_agent is None or not routing_reason:

            raise IntentValidationError(
                "Agent routing information is missing."
            )

        if status in {"success", "no_data"}:

            if (
                decision.status != "query"
                or analytics is None
                or analytics.status != status
            ):

                raise IntentValidationError(
                    "Inconsistent analytical result."
                )

        else:

            if (
                decision.status != status
                or analytics is not None
            ):

                raise IntentValidationError(
                    "Inconsistent planning result."
                )

        if selected_agent == "forecast":
            if forecast_decision is None:
                raise IntentValidationError("Forecast planning decision is missing.")
            if status == "success":
                if (
                    forecast_decision.status != "forecast"
                    or forecast_result is None
                    or forecast_result.metric_id != analytics.metric_id
                ):
                    raise IntentValidationError("Inconsistent forecast result.")
            elif forecast_result is not None:
                raise IntentValidationError("Unexpected forecast result.")
        elif forecast_result is not None:
            raise IntentValidationError(
                "Forecast data returned by a non-forecast agent."
            )

        checkpoint()
        insights = []
        if analytics is not None and selected_agent != "forecast":
            insights = generate_insights(analytics)
            if decision.plan is not None:
                insights.extend(generate_growth_insights(analytics, decision.plan))
                insights.extend(generate_trend_insights(analytics, decision.plan))
                insights.extend(generate_anomaly_insights(analytics, decision.plan))

        recommendations = generate_recommendations(
            analytics=analytics,
            insights=insights,
            forecast=forecast_result,
        )

        logger.info(
            "Workflow completed | agent=%s | status=%s",
            selected_agent,
            status,
        )

        response = ChatResponse(
            status=status,
            question=request.question,
            resolved_question=resolved_question,
            answer=answer,
            selected_agent=selected_agent,
            routing_reason=routing_reason,
            planning_decision=decision,
            analytics=analytics,
            forecast_decision=forecast_decision,
            forecast=forecast_result,
            conversation_id=request.conversation_id,
            client_request_id=request.client_request_id,
            insights=insights,
            recommendations=recommendations,
        )

        if request.conversation_id is not None:
            checkpoint("saving")
            try:
                with session_factory.begin() as session:
                    _, assistant = save_exchange(
                        session=session,
                        conversation_id=request.conversation_id,
                        question=request.question,
                        answer=response.answer,
                        query_plan=(
                            response.planning_decision.plan
                            if response.selected_agent != "forecast"
                            else None
                        ),
                        analytics_result=(
                            response.analytics
                            if response.selected_agent != "forecast"
                            else None
                        ),
                        owner_id=owner_id,
                        expected_updated_at=expected_updated_at,
                        response_payload=response.model_dump(mode="json"),
                    )
                    response.message_id = assistant.id
                    # A stop while acquiring the row lock or flushing rolls back both messages.
                    checkpoint()
            except LookupError as exc:
                raise ConversationNotFoundError("Conversation not found.") from exc

            logger.info(
                "Conversation exchange saved | conversation_id=%s | status=%s",
                request.conversation_id,
                response.status,
            )
        else:
            checkpoint()
            store_cached_response(request.question, response)

        return response
