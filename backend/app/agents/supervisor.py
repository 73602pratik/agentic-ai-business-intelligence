
"""Supervisor agent for intelligent domain routing."""

import logging

from pydantic import ValidationError

from app.llm.gateway import invoke_llm
from app.llm.intent import IntentValidationError
from app.llm.prompts import SUPERVISOR_SYSTEM_PROMPT

from app.schemas.analytics import (
    SupervisorDecision,
    AnalyticsIntent,
)

from app.orchestration.state import AgentState


logger = logging.getLogger(__name__)


def supervisor_agent(state: AgentState) -> AgentState:
    """Classify the question and select an agent."""

    # 1. Retrieve the user's question
    question = state["question"]

    logger.info("Supervisor Agent activated")

    # 2. Invoke the configured LLM
    response = invoke_llm(
        system_prompt=SUPERVISOR_SYSTEM_PROMPT,
        user_prompt=question,
    )

    # 3. Verify that the response is textual
    if not isinstance(response.content, str):

        raise IntentValidationError(
            "Expected a textual supervisor response."
        )

    # 4. Validate the routing decision
    try:

        decision = SupervisorDecision.model_validate_json(
            response.content
        )

    except ValidationError as exc:

        raise IntentValidationError(
            "The supervisor generated an invalid "
            "routing decision."
        ) from exc

    logger.info(
        "Supervisor selected agent: %s",
        decision.selected_agent,
    )

    # 5. Handle unsupported questions
    if decision.selected_agent == "unsupported":

        intent = AnalyticsIntent(
            status="unsupported",
            metric=None,
            start_date=None,
            end_date_exclusive=None,
            message=(
                "This question is outside the currently "
                "supported business analytics capabilities."
            ),
        )

        return {
            "selected_agent": "unsupported",
            "routing_reason": decision.routing_reason,
            "intent": intent,
            "status": "unsupported",
            "answer": intent.message,
            "analytics": None,
        }

    # 6. Return validated routing information
    return {
        "selected_agent": decision.selected_agent,
        "routing_reason": decision.routing_reason,
        "status": "pending",
    }
