
"""Natural-language query planning using the configured LLM."""

import logging
import re
from datetime import date, timedelta

from pydantic import ValidationError

from app.llm.gateway import invoke_llm
from app.llm.intent import IntentValidationError
from app.llm.prompts import (
    build_query_planner_prompt,
)
from app.orchestration.state import AgentState
from app.schemas.query_plan import (
    MAX_ROW_LIMIT,
    QueryFilter,
    QueryPlan,
    QueryPlanningDecision,
)
from app.semantic.registry import (
    CUSTOMER_METRICS,
    SemanticValidationError,
    load_catalog,
    validate_query_plan,
)

logger = logging.getLogger(__name__)

_MONTHS = (
    "january february march april may june july august september october november december"
).split()
_METRIC_ALIASES = {
    "unique customers": "unique_customers",
    "how many unique customers purchased": "unique_customers",
    "how many unique customers made a purchase": "unique_customers",
    "how many repeat customers purchased": "repeat_customers",
    "how many repeat customers did we have": "repeat_customers",
    "how many customers purchased more than once": "repeat_customers",
    "what percentage of customers purchase repeatedly": "repeat_customer_rate",
    "what percentage of customers purchased repeatedly": "repeat_customer_rate",
    "what percentage of customers purchased more than once": "repeat_customer_rate",
    "customer retention": "customer_retention_rate",
    "how many customers were inactive": "inactive_customers",
    "how many customers were inactive for 90 days": "inactive_customers",
    "how many customers were inactive for at least 90 days": "inactive_customers",
    "how many customers were inactive for 90 or more days": "inactive_customers",
    "average net revenue per customer": "customer_monetary_value",
    "how many orders were placed": "total_orders",
    "total net revenue": "net_revenue",
    "total gross sales": "gross_sales",
}
_RFM_SEGMENTS = {
    "rfm segments", "rfm segmentation", "customer segments", "customer segmentation",
    "customer segments by rfm", "customers by rfm segment", "rfm analysis",
}
_CUSTOMER_RANKINGS = {
    "revenue": "customer_monetary_value",
    "net revenue": "customer_monetary_value",
    "monetary value": "customer_monetary_value",
    "purchase frequency": "purchase_frequency",
    "recency": "customer_recency",
}
_NUMBERS = "one two three four five six seven eight nine ten".split()
RANK_COUNT = rf"(?:[1-9][0-9]{{0,2}}|{'|'.join(_NUMBERS)})"
REVENUE_METRIC = r"(?:net revenue|gross sales|revenue)"


def _ranking_plan(text: str) -> QueryPlan | None:
    """Only unfiltered, annual top-N requests with an explicit count and measure."""
    scope = rf"({RANK_COUNT}) (products|countries|customers)"
    period = r"([a-z ]+) in ((?:19|20)[0-9]{2})"
    match = re.fullmatch(rf"(?:show|list) (?:me )?(?:the )?top {scope} by {period}", text)
    if not match:
        match = re.fullmatch(rf"which {scope} generated the (?:most|highest) {period}", text)
    if not match:
        return None
    count, group, measure, year_text = match.groups()
    limit = int(count) if count.isdigit() else _NUMBERS.index(count) + 1
    if limit > MAX_ROW_LIMIT:
        return None
    year = int(year_text)
    filters = []
    if group == "customers":
        if measure not in _CUSTOMER_RANKINGS:
            return None
        metric = _CUSTOMER_RANKINGS[measure]
        dimensions = ["customer"]
        filters = [QueryFilter(dimension="customer", operator="is_not_null")]
    else:
        if not re.fullmatch(REVENUE_METRIC, measure):
            return None
        metric = (
            load_catalog().business.default_revenue_metric
            if measure == "revenue"
            else measure.replace(" ", "_")
        )
        dimensions = ["product", "product_description"] if group == "products" else ["country"]
    return QueryPlan(
        metric=metric,
        dimensions=dimensions,
        filters=filters,
        start_date=date(year, 1, 1),
        end_date_exclusive=date(year + 1, 1, 1),
        order_by=metric,
        order_direction="desc",
        limit=limit,
    )


def explicit_metric_plan(question: str) -> QueryPlan | None:
    """Recognize only a complete metric and period. Never discard extra filters or qualifiers."""
    text = " ".join(question.lower().split()).rstrip("?.")
    if text.startswith(("which ", "list ")) or re.match(r"show (?:me )?(?:the )?top ", text):
        return _ranking_plan(text)
    match = re.fullmatch(
        r"(?:(?:show(?: me)?|what was|what were|what is) (?:our |the )?)?"
        r"(?P<monthly>monthly )?(?P<metric>[a-z0-9 -]+?)(?P<quarter> by quarter)? "
        r"(?:(?:in|for) (?:(?P<month>[a-z]+) )?|from (?P<first>[a-z]+) to (?P<last>[a-z]+) )"
        r"(?P<year>(?:19|20)[0-9]{2})",
        text,
    )
    if not match or (match["monthly"] and match["quarter"]):
        return None

    catalog = load_catalog()
    metrics = {definition.name.lower(): key for key, definition in catalog.metrics.items()}
    for key in CUSTOMER_METRICS:
        metrics.update(dict.fromkeys(catalog.metrics[key].aliases, key))
    segments = match["metric"] in _RFM_SEGMENTS
    metric = "unique_customers" if segments else (
        metrics.get(match["metric"]) or _METRIC_ALIASES.get(match["metric"])
    )
    if not metric:
        return None

    year = int(match["year"])
    try:
        first = _MONTHS.index(match["month"] or match["first"] or "january") + 1
        last = _MONTHS.index(match["month"] or match["last"] or "december") + 1
    except ValueError:
        return None
    if first > last:
        return None

    dimensions = ["month"] if match["monthly"] else []
    if match["quarter"]:
        dimensions = ["year", "quarter"]
    if dimensions and (segments or metric in CUSTOMER_METRICS):
        return None
    if segments:
        dimensions = ["rfm_segment"]
    return QueryPlan(
        metric=metric,
        dimensions=dimensions,
        start_date=date(year, first, 1),
        end_date_exclusive=date(year + last // 12, last % 12 + 1, 1),
    )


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

    # The supervisor may already have supplied a validated, unambiguous plan.
    decision = state.get("planning_decision") or plan_question(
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
