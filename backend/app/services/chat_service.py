
"""Advanced multi-agent chat service."""

import logging

from app.schemas.analytics import (
    ChatRequest,
    ChatResponse,
)

from app.orchestration.state import AgentState

from app.orchestration.workflow import graph

from app.llm.intent import IntentValidationError

from app.query_engine.builder import QueryBuildError

from app.query_engine.validator import SQLValidationError

from app.semantic.registry import SemanticValidationError


logger = logging.getLogger(__name__)


class ChatService:
    """Execute the advanced BI workflow."""

    def chat(
        self,
        request: ChatRequest,
    ) -> ChatResponse:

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

        return ChatResponse(
            status=status,
            question=request.question,
            answer=answer,
            selected_agent=selected_agent,
            routing_reason=routing_reason,
            planning_decision=decision,
            analytics=analytics,
        )
