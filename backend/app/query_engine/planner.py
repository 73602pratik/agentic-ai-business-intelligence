
"""Natural-language query planning using the configured LLM."""

import logging
from datetime import timedelta
from pydantic import ValidationError

from app.schemas.query_plan import (
    QueryPlanningDecision,
)
from app.schemas.query_plan import QueryPlan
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

def optimize_query_plan(plan: QueryPlan) -> QueryPlan:

    # Validate the original plan
    validate_query_plan(plan)

    optimized_filters = []
    seen_filters = set()

    removed_duplicates = 0
    removed_year_filters = 0

    # Determine all years covered by the primary date range
    first_year = plan.start_date.year

    last_year = (
        plan.end_date_exclusive - timedelta(days=1)
    ).year

    covered_years = set(
        range(first_year, last_year + 1)
    )

    for query_filter in plan.filters:

        # ======================================
        # 1. REMOVE IDENTICAL DUPLICATE FILTERS
        # ======================================

        filter_key = query_filter.model_dump_json()

        if filter_key in seen_filters:

            removed_duplicates += 1
            continue

        seen_filters.add(filter_key)

        # ======================================
        # 2. REMOVE REDUNDANT YEAR FILTERS
        # ======================================

        if query_filter.dimension == "year":

            if query_filter.operator == "eq":

                allowed_years = {
                    query_filter.value
                }

                if covered_years.issubset(allowed_years):

                    removed_year_filters += 1
                    continue

            elif query_filter.operator == "in":

                allowed_years = set(
                    query_filter.value
                )

                if covered_years.issubset(allowed_years):

                    removed_year_filters += 1
                    continue

        # Preserve all other filters
        optimized_filters.append(query_filter)

    # ======================================
    # 3. REBUILD THE OPTIMIZED QUERY PLAN
    # ======================================

    plan_data = plan.model_dump()

    plan_data["filters"] = [
        query_filter.model_dump()
        for query_filter in optimized_filters
    ]

    optimized_plan = QueryPlan.model_validate(
        plan_data
    )

    # Validate the optimized plan again
    validate_query_plan(optimized_plan)

    logger.info(
        "Query plan optimization completed | "
        "original_filters=%s | "
        "optimized_filters=%s | "
        "duplicates_removed=%s | "
        "redundant_year_filters_removed=%s",
        len(plan.filters),
        len(optimized_plan.filters),
        removed_duplicates,
        removed_year_filters,
    )

    return optimized_plan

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
    # Optimize validated analytical query plans

    if decision.status == "query" and decision.plan is not None:
        optimized_plan = optimize_query_plan(
            decision.plan
        )

        decision = QueryPlanningDecision.model_validate({
            "status": "query",
            "plan": optimized_plan.model_dump(),
            "message": None,
        })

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
