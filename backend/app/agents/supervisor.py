"""Hybrid supervisor agent for intelligent domain routing."""

import logging
import re

from pydantic import ValidationError

from app.llm.gateway import invoke_llm
from app.llm.intent import IntentValidationError
from app.llm.prompts import SUPERVISOR_SYSTEM_PROMPT
from app.orchestration.state import AgentState
from app.query_engine.planner import (
    RANK_COUNT,
    REVENUE_METRIC,
    explicit_metric_plan,
    optimize_query_plan,
)
from app.schemas.analytics import (
    AnalyticsIntent,
    SupervisorDecision,
)
from app.schemas.query_plan import QueryPlanningDecision
from app.semantic.registry import load_catalog

logger = logging.getLogger(__name__)


# ======================================
# DETERMINISTIC ROUTING PATTERNS
# ======================================

HISTORICAL_SCOPE = (
    r"(?: in [a-z]+(?:[ '-][a-z]+){0,7})?"
    r" in (?:19|20)\d{2}"
)

PRODUCT_RANKING_PATTERNS = (
    re.compile(
        rf"which {RANK_COUNT} products? "
        rf"(?:generated|had|earned|produced) "
        rf"the (?:highest|lowest) {REVENUE_METRIC}"
        rf"{HISTORICAL_SCOPE}"
    ),
    re.compile(
        rf"(?:show|list) (?:me )?(?:the )?"
        rf"(?:top|bottom) {RANK_COUNT} products? "
        rf"by {REVENUE_METRIC}"
        rf"{HISTORICAL_SCOPE}"
    ),
)


def try_rule_based_routing(
    question: str,
) -> SupervisorDecision | None:
    """Route explicitly recognized historical product queries."""

    normalized = " ".join(
        question.lower().strip().split()
    )

    normalized = normalized.rstrip("?.").strip()

    for pattern in PRODUCT_RANKING_PATTERNS:

        if pattern.fullmatch(normalized):

            return SupervisorDecision(
                selected_agent="product",
                routing_reason=(
                    "Explicit historical product revenue "
                    "ranking identified by deterministic routing."
                ),
            )

    # Unrecognized or complex questions use the LLM.
    return None


# ======================================
# HYBRID SUPERVISOR
# ======================================

def supervisor_agent(state: AgentState) -> AgentState:
    """Select an agent using hybrid routing."""

    question = state["question"]

    logger.info("Supervisor Agent activated")

    plan = explicit_metric_plan(question)
    if plan is not None:
        plan = optimize_query_plan(plan)
        domain = load_catalog().metrics[plan.metric].domain
        return {
            "selected_agent": "product" if "product" in plan.dimensions else domain,
            "routing_reason": "Explicit metric and reporting period matched the catalog.",
            "planning_decision": QueryPlanningDecision(status="query", plan=plan, message=None),
            "status": "pending",
        }

    # 1. Attempt deterministic routing.
    decision = try_rule_based_routing(question)

    if decision is not None:

        logger.info(
            "Supervisor routing | method=rule_based | agent=%s",
            decision.selected_agent,
        )

    else:

        # 2. Fall back to intelligent LLM routing.
        logger.info(
            "Supervisor routing | method=llm"
        )

        response = invoke_llm(
            system_prompt=SUPERVISOR_SYSTEM_PROMPT,
            user_prompt=question,
        )

        if not isinstance(response.content, str):

            raise IntentValidationError(
                "Expected a textual supervisor response."
            )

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

    # 3. Handle unsupported questions.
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

    # 4. Return validated routing information.
    return {
        "selected_agent": decision.selected_agent,
        "routing_reason": decision.routing_reason,
        "status": "pending",
    }
