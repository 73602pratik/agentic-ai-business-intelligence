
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

# Exact country labels in the Online Retail II source. Never treat an arbitrary
# qualifier (such as "France excluding credits") as a country name.
COUNTRIES = {
    label.lower(): label
    for label in (
        "Australia", "Austria", "Bahrain", "Belgium", "Bermuda", "Brazil", "Canada",
        "Channel Islands", "Cyprus", "Czech Republic", "Denmark", "EIRE", "European Community",
        "Finland", "France", "Germany", "Greece", "Hong Kong", "Iceland", "Israel", "Italy",
        "Japan", "Korea", "Lebanon", "Lithuania", "Malta", "Netherlands", "Nigeria", "Norway",
        "Poland", "Portugal", "RSA", "Saudi Arabia", "Singapore", "Spain", "Sweden",
        "Switzerland", "Thailand", "USA", "United Arab Emirates", "United Kingdom", "West Indies",
    )
}
COUNTRIES["uk"] = "United Kingdom"
_COUNTRY_NAME = rf"(?:the )?({'|'.join(map(re.escape, COUNTRIES))})\b"
_COUNTRY_SCOPE = re.compile(rf"\b(?:in|for|from|within) {_COUNTRY_NAME}")
_NEXT_COUNTRY = re.compile(rf"(?:, ?(?:and )?| (?:and|or|vs\.?|versus) ){_COUNTRY_NAME}")


def requested_countries(question: str) -> set[str]:
    """Recognize explicitly named scopes even when the full question needs the model."""
    text = " ".join(question.lower().split())
    places = set()
    for match in _COUNTRY_SCOPE.finditer(text):
        places.add(COUNTRIES[match[1]])
        end = match.end()
        while following := _NEXT_COUNTRY.match(text, end):
            places.add(COUNTRIES[following[1]])
            end = following.end()
    return places


_YEAR = r"(?:19|20)[0-9]{2}"
_PERIOD = re.compile(
    rf" (?:(?:in|for) (?:(?P<month>[a-z]+) )?"
    rf"|from (?P<first>[a-z]+)(?: (?P<start_year>{_YEAR}))? to (?P<last>[a-z]+) )"
    rf"(?P<year>{_YEAR})(?: and (?P<second_year>{_YEAR}))?$"
)
_SHOW = r"(?:show|list) (?:me )?(?:the )?"
_COUNT = rf"(?P<count>{RANK_COUNT})"
_SCOPE = rf"{_COUNT} (?P<group>products|countries|customers)"
_MEASURE = r"(?P<measure>[a-z ]+)"
_RANKINGS = (
    rf"{_SHOW}(?P<order>top|bottom) {_SCOPE} by {_MEASURE}",
    rf"which {_SCOPE} (?:generated|had|earned|produced) the "
    rf"(?P<order>most|highest|least|lowest) {_MEASURE}",
    rf"{_SHOW}{_SCOPE} with the (?P<order>highest|lowest) {_MEASURE}",
    rf"{_SHOW}{_COUNT} (?P<order>highest|lowest) (?P<measure>{REVENUE_METRIC}) "
    rf"(?P<group>products|countries)",
    rf"{_SHOW}{_COUNT} (?P<order>best-selling) (?P<group>products) by {_MEASURE}",
)


def _metric_id(name: str) -> str | None:
    """Match an entire catalog label, leaving ambiguous aliases to the planner."""
    catalog = load_catalog()
    if name == "revenue":
        return catalog.business.default_revenue_metric
    matches = [
        key for key, definition in catalog.metrics.items()
        if name == definition.name.lower() or name in definition.aliases
    ]
    if not matches:
        return _METRIC_ALIASES.get(name)
    return matches[0] if len(matches) == 1 else None


def _ranking_plan(
    text: str, start: date, end: date, filters: list[QueryFilter]
) -> QueryPlan | None:
    """Require an explicit count, metric and ranking direction."""
    for pattern in _RANKINGS:
        match = re.fullmatch(pattern, text)
        if match:
            break
    else:
        return None
    count, group, measure = match["count"], match["group"], match["measure"]
    limit = int(count) if count.isdigit() else _NUMBERS.index(count) + 1
    if limit > MAX_ROW_LIMIT:
        return None
    if group == "customers":
        if measure not in _CUSTOMER_RANKINGS:
            return None
        metric = _CUSTOMER_RANKINGS[measure]
        if filters and metric != "customer_monetary_value":
            return None
        dimensions = ["customer"]
        filters = [QueryFilter(dimension="customer", operator="is_not_null"), *filters]
    else:
        metric = _metric_id(measure)
        if metric not in {"net_revenue", "gross_sales"} or (group == "countries" and filters):
            return None
        dimensions = ["product", "product_description"] if group == "products" else ["country"]
    return QueryPlan(
        metric=metric,
        dimensions=dimensions,
        filters=filters,
        start_date=start,
        end_date_exclusive=end,
        order_by=metric,
        order_direction="asc" if match["order"] in {"bottom", "least", "lowest"} else "desc",
        limit=limit,
    )


def explicit_metric_plan(question: str) -> QueryPlan | None:
    """Recognize only a complete metric and period. Never discard extra filters or qualifiers."""
    text = " ".join(question.lower().split()).rstrip("?.")
    period = _PERIOD.search(text)
    if not period:
        return None
    first_year = int(period["start_year"] or period["year"])
    last_year = int(period["second_year"] or period["year"])
    if period["second_year"] and (
        period["month"] or period["first"] or last_year != first_year + 1
    ):
        return None
    try:
        first = _MONTHS.index(period["month"] or period["first"] or "january") + 1
        last = _MONTHS.index(period["month"] or period["last"] or "december") + 1
    except ValueError:
        return None
    start = date(first_year, first, 1)
    end = date(last_year + last // 12, last % 12 + 1, 1)
    if start >= end:
        return None

    text = text[:period.start()]
    filters = []
    prefix, separator, place = text.rpartition(" in ")
    if separator:
        country = COUNTRIES.get(place.removeprefix("the "))
        if not country:
            return None
        text = prefix
        filters.append(QueryFilter(dimension="country", operator="eq", value=country))

    if not period["second_year"] and text.startswith(("show ", "list ", "which ")):
        ranking = _ranking_plan(text, start, end, filters)
        if ranking:
            return ranking

    match = re.fullmatch(
        r"(?:(?:show(?: me)?|what was|what were|what is) (?:our |the )?)?"
        r"(?:(?P<grain>monthly|annual) )?(?P<metric>[a-z0-9 -]+?)"
        r"(?: (?:grouped )?by (?P<group>quarter|country))?",
        text,
    )
    if not match or (match["grain"] and match["group"]):
        return None
    if period["second_year"] and match["grain"] != "annual":
        return None
    if match["grain"] == "annual" and (period["month"] or period["first"]):
        return None

    segments = match["metric"] in _RFM_SEGMENTS
    metric = "unique_customers" if segments else _metric_id(match["metric"])
    if not metric:
        return None
    dimensions = []
    if match["grain"]:
        dimensions = ["month" if match["grain"] == "monthly" else "year"]
    if match["group"] == "quarter":
        dimensions = ["year", "quarter"]
    if match["group"] == "country":
        if filters:
            return None
        dimensions = ["country"]
    if (dimensions or filters) and (segments or metric in CUSTOMER_METRICS):
        return None
    if segments:
        dimensions = ["rfm_segment"]
    return QueryPlan(
        metric=metric,
        dimensions=dimensions,
        filters=filters,
        start_date=start,
        end_date_exclusive=end,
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
        countries = requested_countries(question)
        if countries:
            filters = [item for item in decision.plan.filters if item.dimension == "country"]
            if len(filters) != 1 or filters[0].operator not in {"eq", "in"}:
                raise IntentValidationError("The plan did not preserve the country filter.")
            selected = filters[0].value
            if set(selected if isinstance(selected, list) else [selected]) != countries:
                raise IntentValidationError("The plan changed the requested countries.")
        optimized_plan = optimize_query_plan(
            decision.plan
        )

        decision = QueryPlanningDecision.model_validate({
            "status": "query",
            "plan": optimized_plan.model_dump(),
            "message": None,
        })

    else:
        # A model's free-form explanation can include unverified figures. No query ran.
        decision = QueryPlanningDecision(
            status=decision.status,
            plan=None,
            message=(
                "Which metric, period and filters should I use?"
                if decision.status == "clarification"
                else "That combination is unavailable. Try one retail metric and a date range."
            ),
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
