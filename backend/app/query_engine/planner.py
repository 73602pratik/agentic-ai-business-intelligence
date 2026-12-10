
"""Natural-language query planning using the configured LLM."""

import logging

from pydantic import ValidationError

from app.schemas.query_plan import (
    QueryPlanningDecision,
)

from app.semantic.registry import (
    validate_query_plan,
    SemanticValidationError,
)
from app.orchestration.state import AgentState
from app.llm.gateway import invoke_llm

from app.llm.prompts import (
    build_query_planner_prompt,
)

from app.llm.intent import IntentValidationError


logger = logging.getLogger(__name__)


# ==========================================
# 1. VALIDATE LLM OUTPUT
# ==========================================

def validate_planner_response(
    raw_response: str,
) -> QueryPlanningDecision:
    """Validate structural and semantic correctness."""

    try:

        decision = (
            QueryPlanningDecision.model_validate_json(
                raw_response
            )
        )

    except ValidationError as exc:

        raise IntentValidationError(
            "LLM generated an invalid query planning response."
        ) from exc

    # Validate semantic metadata for supported queries
    if decision.status == "query":

        if decision.plan is None:
            raise IntentValidationError(
                "Query plan is missing."
            )

        try:

            validate_query_plan(decision.plan)

        except SemanticValidationError as exc:

            raise IntentValidationError(
                "LLM generated a semantically invalid query plan."
            ) from exc

    return decision


# ==========================================
# 2. GENERATE QUERY PLAN
# ==========================================

def plan_question(
    question: str,
    *,
    agent_instructions: str = "",
) -> QueryPlanningDecision:
    """Convert a business question into a query plan."""

    question = question.strip()

    if not 1 <= len(question) <= 2000:
        raise ValueError(
            "Question must contain 1 to 2000 characters."
        )

    logger.info("Advanced query planner activated")

    # Build the dynamic system prompt
    system_prompt = build_query_planner_prompt()

    if agent_instructions.strip():

        system_prompt += (
        "\n\n# SPECIALIZED AGENT INSTRUCTIONS\n\n"
        + agent_instructions
        )

    # Invoke our configured Databricks LLM
    response = invoke_llm(
        system_prompt=system_prompt,
        user_prompt=question,
    )

    # Validate response content
    if not isinstance(response.content, str):
        raise IntentValidationError(
            "Expected a textual JSON response from the LLM."
        )

    # Validate structure and business semantics
    decision = validate_planner_response(
        response.content
    )

    # Log validated query information
    if decision.plan is not None:

        logger.info(
            "Query plan generated | metric=%s | "
            "dimensions=%s | filters=%s | limit=%s",
            decision.plan.metric,
            decision.plan.dimensions,
            len(decision.plan.filters),
            decision.plan.effective_limit,
        )

    else:

        logger.info(
            "Query planning completed | status=%s",
            decision.status,
        )

    return decision


def plan_for_agent(
    state: AgentState,
    *,
    agent_instructions: str,
) -> AgentState:
    """Run advanced query planning for an analytical agent."""

    decision = plan_question(
        question=state["question"],
        agent_instructions=agent_instructions,
    )

    if decision.status != "query":

        return {
            "planning_decision": decision,
            "validated_query": None,
            "analytics": None,
            "status": decision.status,
            "answer": (
                decision.message
                or "Unable to process the analytical request."
            ),
        }

    return {
        "planning_decision": decision,
        "validated_query": None,
        "status": "pending",
        "error": None,
    }
