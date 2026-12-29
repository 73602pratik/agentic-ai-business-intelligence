"""Hybrid supervisor agent for intelligent domain routing."""

import logging
import re

from pydantic import ValidationError

from app.agents.forecast_agent import explicit_forecast_decision
from app.agents.scope import guidance, unavailable_metric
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
from app.schemas.analytics import SupervisorDecision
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

    unavailable = unavailable_metric(question)
    if unavailable:
        return unavailable
    if re.fullmatch(
        r"(?:what|how) about (?:it|that|(?:19|20)\d\d)[?.]?", " ".join(question.split()), re.I
    ):
        return guidance("Which metric and period would you like to analyse?", "clarification")

    forecast = explicit_forecast_decision(question)
    if forecast is not None:
        return {
            "selected_agent": "forecast",
            "forecast_decision": forecast,
            "routing_reason": "Explicit monthly forecast request.",
            "status": "pending",
        }

    plan = explicit_metric_plan(question)
    if plan is not None:
        plan = optimize_query_plan(plan)
        catalog = load_catalog()
        coverage = catalog.business.source_coverage
        if (
            plan.end_date_exclusive.isoformat() <= coverage.start_date
            or plan.start_date.isoformat() > coverage.end_date
        ):
            return guidance(
                f"No retail data covers that period. Choose dates from {coverage.start_date} "
                f"through {coverage.end_date}."
            )
        domain = catalog.metrics[plan.metric].domain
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
            # Route using the validated enum. Model prose is not evidence for an answer.
            decision = decision.model_copy(
                update={"routing_reason": f"The model selected the {decision.selected_agent} agent."}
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

        return guidance(
            "This question is outside the currently supported business analytics capabilities."
        )

    # 4. Return validated routing information.
    return {
        "selected_agent": decision.selected_agent,
        "routing_reason": decision.routing_reason,
        "status": "pending",
    }
