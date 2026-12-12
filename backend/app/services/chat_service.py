
"""Advanced multi-agent chat service."""

import logging

from app.schemas.analytics import (
    ChatRequest,
    ChatResponse,
)
from collections import OrderedDict
from threading import Lock
from time import monotonic

from app.core.config import get_settings

from app.orchestration.state import AgentState

from app.orchestration.workflow import graph

from app.llm.intent import IntentValidationError

from app.query_engine.builder import QueryBuildError

from app.query_engine.validator import SQLValidationError

from app.semantic.registry import SemanticValidationError


logger = logging.getLogger(__name__)

_query_cache: OrderedDict[str, tuple[float, ChatResponse]] = OrderedDict()
_query_cache_lock = Lock()


def get_cached_response(question: str) -> ChatResponse | None:
    settings = get_settings()
    if not settings.QUERY_CACHE_ENABLED:
        return None

    with _query_cache_lock:
        entry = _query_cache.get(question)
        if entry is None:
            return None

        stored_at, response = entry
        age_seconds = monotonic() - stored_at
        if age_seconds >= settings.QUERY_CACHE_TTL_SECONDS:
            del _query_cache[question]
            return None

        _query_cache.move_to_end(question)

    return response.model_copy(
        deep=True,
        update={"cache_hit": True, "cache_age_seconds": round(age_seconds, 3)},
    )


def store_cached_response(question: str, response: ChatResponse) -> None:
    settings = get_settings()
    if not settings.QUERY_CACHE_ENABLED:
        return

    # Cache only successful analytical responses.
    if response.status != "success" or response.analytics is None:
        return

    snapshot = response.model_copy(deep=True)
    with _query_cache_lock:
        _query_cache[question] = (monotonic(), snapshot)
        _query_cache.move_to_end(question)
        while len(_query_cache) > settings.QUERY_CACHE_MAX_ENTRIES:
            _query_cache.popitem(last=False)

        logger.info("Query response cached | entries=%s", len(_query_cache))


class ChatService:
    """Execute the advanced BI workflow."""

    def chat(
        self,
        request: ChatRequest,
    ) -> ChatResponse:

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

        initial_state: AgentState = {
            "question": request.question,
            "status": "pending",
        }

        # Execute LangGraph workflow
        try:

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

        logger.info(
            "Workflow completed | agent=%s | status=%s",
            selected_agent,
            status,
        )

        response = ChatResponse(
            status=status,
            question=request.question,
            answer=answer,
            selected_agent=selected_agent,
            routing_reason=routing_reason,
            planning_decision=decision,
            analytics=analytics,
        )
        store_cached_response(request.question, response)
        return response
