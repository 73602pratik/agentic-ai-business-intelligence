
"""Advanced LangGraph workflow for business intelligence."""

import logging

from decimal import Decimal
from typing import Literal

from langgraph.graph import (
    StateGraph,
    START,
    END,
)

from app.orchestration.state import (
    AgentState,
    AgentType,
)

from app.agents.supervisor import supervisor_agent

from app.agents.sales_agent import advanced_sales_agent

from app.agents.customer_agent import advanced_customer_agent

from app.agents.product_agent import advanced_product_agent

from app.agents.forecast_agent import forecast_agent

from app.schemas.query_plan import QueryPlanningDecision

from app.schemas.analytics import AdvancedAnalyticsResponse

from app.query_engine.builder import build_query

from app.query_engine.validator import validate_query

from app.query_engine.executor import execute_validated_query

from app.llm.intent import IntentValidationError


logger = logging.getLogger(__name__)


# ==========================================
# 1. SUPERVISOR ROUTING
# ==========================================

def route_to_agent(
    state: AgentState,
) -> AgentType:

    return state["selected_agent"]


# ==========================================
# 2. ROUTE AFTER ADVANCED AGENT
# ==========================================

def route_after_agent(
    state: AgentState,
) -> Literal["prepare", "finish"]:

    decision = state.get("planning_decision")

    if decision is None:

        raise IntentValidationError(
            "Query planning decision is missing."
        )

    if decision.status == "query":
        return "prepare"

    return "finish"


# ==========================================
# 3. BUILD AND VALIDATE SQL
# ==========================================

def prepare_advanced_query(
    state: AgentState,
) -> AgentState:

    logger.info(
        "Advanced SQL preparation node activated"
    )

    decision = state.get("planning_decision")

    if (
        decision is None
        or decision.status != "query"
        or decision.plan is None
    ):

        raise IntentValidationError(
            "A valid analytical query plan is required."
        )

    plan = decision.plan

    query = build_query(plan)

    validated_query = validate_query(
        plan,
        query,
    )

    return {
        "validated_query": validated_query,
        "status": "pending",
        "error": None,
    }


# ==========================================
# 4. DATABASE EXECUTION NODE
# ==========================================

def execute_advanced_query(
    state: AgentState,
) -> AgentState:

    logger.info(
        "Advanced database execution node activated"
    )

    decision = state.get("planning_decision")

    query = state.get("validated_query")

    if (
        decision is None
        or decision.status != "query"
        or decision.plan is None
        or query is None
    ):

        raise IntentValidationError(
            "Validated query execution inputs are missing."
        )

    result = execute_validated_query(
        plan=decision.plan,
        query=query,
    )

    return {
        "advanced_analytics": result,
        "status": result.status,
        "error": None,
    }


# ==========================================
# 5. FORMAT BUSINESS VALUES
# ==========================================

def format_metric_value(
    value,
    unit: str,
) -> str:

    if value is None:
        return "Unavailable"

    number = Decimal(str(value))

    if unit == "GBP":

        return f"£{number:,.2f}"

    if unit.lower() == "percent":

        return f"{number:,.2f}%"

    if unit.lower() in {
        "orders",
        "customers",
        "units",
    }:

        return f"{number:,.0f} {unit}"

    return f"{number:,} {unit}"


# ==========================================
# 6. FORMAT ANALYTICAL RESPONSE
# ==========================================

def format_advanced_answer(
    result: AdvancedAnalyticsResponse,
) -> str:

    period = (
        f"{result.start_date} to "
        f"{result.end_date_exclusive} (exclusive)"
    )

    # No data available
    if result.status == "no_data":

        answer = (
            f"{result.metric_name} is unavailable "
            f"for the requested period: {period}."
        )

    # Scalar aggregation
    elif not result.dimensions:

        value = result.rows[0][result.metric_id]

        formatted_value = format_metric_value(
            value,
            result.unit,
        )

        answer = (
            f"{result.metric_name} for the period "
            f"{period} was {formatted_value}."
        )

    # Grouped analytical results
    else:

        dimension_names = ", ".join(
            result.dimensions
        )

        answer = (
            f"{result.metric_name} grouped by "
            f"{dimension_names} for the period "
            f"{period}.\n\n"
            f"Returned {result.row_count} result rows."
        )

        # Display a preview of up to five rows
        for index, row in enumerate(
            result.rows[:5],
            start=1,
        ):

            labels = " | ".join(
                str(row.get(dimension))
                if row.get(dimension) is not None
                else "Unknown"
                for dimension in result.dimensions
            )

            formatted_value = format_metric_value(
                row[result.metric_id],
                result.unit,
            )

            answer += (
                f"\n{index}. {labels}: "
                f"{formatted_value}"
            )

        if result.row_count > 5:

            answer += (
                "\n\nAdditional returned rows are "
                "available in the analytical result table."
            )

        if result.has_more_rows:

            answer += (
                f"\n\nShowing {result.row_count} results. "
                "Additional matching results are available."
        )

    # Historical coverage warning
    if result.coverage_warning:

        answer += (
            f"\n\nNote: {result.coverage_warning} "
            f"Available data covers "
            f"{result.source_start_date} to "
            f"{result.source_end_date}."
        )

    return answer

    # The configured result limit was reached.
    if result.has_more_rows:

        answer += (
        f"\n\nShowing {result.row_count} results. "
        "Additional matching results are available."
        )

# ==========================================
# 7. FINAL RESPONSE GENERATION
# ==========================================

def generate_response(
    state: AgentState,
) -> AgentState:

    logger.info(
        "Advanced response generation activated"
    )

    decision = state.get("planning_decision")

    # Convert legacy unsupported/forecast responses
    # into the advanced planning response format.
    if decision is None:

        intent = state.get("intent")

        if (
            intent is None
            or intent.status not in {
                "unsupported",
                "clarification",
            }
        ):

            raise IntentValidationError(
                "Final analytical decision is missing."
            )

        decision = QueryPlanningDecision(
            status=intent.status,
            plan=None,
            message=(
                intent.message
                or "This request is not supported."
            ),
        )

    # Handle clarification or unsupported questions
    if decision.status != "query":

        return {
            "planning_decision": decision,
            "status": decision.status,
            "answer": decision.message,
            "advanced_analytics": None,
        }

    # Handle successful analytical execution
    result = state.get("advanced_analytics")

    if result is None:

        raise IntentValidationError(
            "Advanced analytical result is missing."
        )

    answer = format_advanced_answer(result)

    return {
        "planning_decision": decision,
        "answer": answer,
        "status": result.status,
    }


# ==========================================
# 8. INITIALIZE WORKFLOW
# ==========================================

workflow = StateGraph(AgentState)


# ==========================================
# 9. REGISTER NODES
# ==========================================

workflow.add_node(
    "supervisor",
    supervisor_agent,
)

workflow.add_node(
    "sales",
    advanced_sales_agent,
)

workflow.add_node(
    "customer",
    advanced_customer_agent,
)

workflow.add_node(
    "product",
    advanced_product_agent,
)

workflow.add_node(
    "forecast",
    forecast_agent,
)

workflow.add_node(
    "prepare_advanced_query",
    prepare_advanced_query,
)

workflow.add_node(
    "execute_advanced_query",
    execute_advanced_query,
)

workflow.add_node(
    "generate_response",
    generate_response,
)


# ==========================================
# 10. ENTRY POINT
# ==========================================

workflow.add_edge(
    START,
    "supervisor",
)


# ==========================================
# 11. SUPERVISOR CONDITIONAL ROUTING
# ==========================================

workflow.add_conditional_edges(
    "supervisor",
    route_to_agent,
    {
        "sales": "sales",
        "customer": "customer",
        "product": "product",
        "forecast": "forecast",
        "unsupported": "generate_response",
    },
)


# ==========================================
# 12. ANALYTICAL AGENT ROUTING
# ==========================================

for agent in [
    "sales",
    "customer",
    "product",
]:

    workflow.add_conditional_edges(
        agent,
        route_after_agent,
        {
            "prepare": "prepare_advanced_query",
            "finish": "generate_response",
        },
    )


# ==========================================
# 13. DATABASE EXECUTION FLOW
# ==========================================

workflow.add_edge(
    "prepare_advanced_query",
    "execute_advanced_query",
)

workflow.add_edge(
    "execute_advanced_query",
    "generate_response",
)

workflow.add_edge(
    "forecast",
    "generate_response",
)

workflow.add_edge(
    "generate_response",
    END,
)


# ==========================================
# 14. COMPILE GRAPH
# ==========================================

graph = workflow.compile()
