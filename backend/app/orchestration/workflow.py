
"""LangGraph workflow for multi-agent business analytics."""

import logging

from typing import Literal

from langgraph.graph import StateGraph, START, END

from app.orchestration.state import AgentState, AgentType

from app.agents.supervisor import supervisor_agent
from app.agents.sales_agent import sales_agent
from app.agents.customer_agent import customer_agent
from app.agents.product_agent import product_agent
from app.agents.forecast_agent import forecast_agent

from app.services.analytics_service import (
    AnalyticsService,
    format_analytics_answer,
)

from app.llm.intent import IntentValidationError


logger = logging.getLogger(__name__)

analytics_service = AnalyticsService()


# ==========================================
# 1. SUPERVISOR ROUTING
# ==========================================

def route_to_agent(state: AgentState) -> AgentType:
    """Select the appropriate specialized agent."""

    return state["selected_agent"]


# ==========================================
# 2. ANALYTICS ROUTING
# ==========================================

def route_after_agent(
    state: AgentState,
) -> Literal["execute", "finish"]:
    """Determine whether database execution is required."""

    intent = state.get("intent")

    if intent is None:
        raise IntentValidationError(
            "Agent did not produce an analytical intent."
        )

    if intent.status == "query":
        return "execute"

    return "finish"


# ==========================================
# 3. ANALYTICS EXECUTION NODE
# ==========================================

def execute_analytics(state: AgentState) -> AgentState:
    """Execute a validated analytical request."""

    logger.info("Analytics execution node activated")

    intent = state.get("intent")

    if intent is None or intent.status != "query":
        raise IntentValidationError(
            "A valid query intent is required."
        )

    request = intent.to_analytics_request()

    result = analytics_service.execute_metric(request)

    logger.info(
        "Analytics completed | metric=%s | status=%s",
        result.metric_id,
        result.status,
    )

    return {
        "analytics": result,
        "status": result.status,
        "error": None,
    }


# ==========================================
# 4. RESPONSE GENERATION NODE
# ==========================================

def generate_response(state: AgentState) -> AgentState:
    """Generate the final business response."""

    logger.info("Response generation node activated")

    intent = state.get("intent")

    if intent is None:
        raise IntentValidationError(
            "Cannot generate response without an intent."
        )

    # Handle unsupported and clarification requests
    if intent.status != "query":

        return {
            "answer": intent.message or "Unable to process.",
            "status": intent.status,
            "analytics": None,
        }

    # Retrieve the actual database result
    result = state.get("analytics")

    if result is None:
        raise IntentValidationError(
            "Analytical result is missing."
        )

    # Generate a deterministic business answer
    answer = format_analytics_answer(result)

    logger.info(
        "Response generated | status=%s",
        result.status,
    )

    return {
        "answer": answer,
        "status": result.status,
    }


# ==========================================
# 5. INITIALIZE GRAPH
# ==========================================

workflow = StateGraph(AgentState)


# ==========================================
# 6. REGISTER NODES
# ==========================================

workflow.add_node("supervisor", supervisor_agent)

workflow.add_node("sales", sales_agent)
workflow.add_node("customer", customer_agent)
workflow.add_node("product", product_agent)
workflow.add_node("forecast", forecast_agent)

workflow.add_node(
    "execute_analytics",
    execute_analytics,
)

workflow.add_node(
    "generate_response",
    generate_response,
)


# ==========================================
# 7. WORKFLOW ENTRY POINT
# ==========================================

workflow.add_edge(START, "supervisor")


# ==========================================
# 8. SUPERVISOR CONDITIONAL ROUTING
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
# 9. DOMAIN AGENT CONDITIONAL ROUTING
# ==========================================

for agent in ["sales", "customer"]:

    workflow.add_conditional_edges(
        agent,
        route_after_agent,
        {
            "execute": "execute_analytics",
            "finish": "generate_response",
        },
    )


# ==========================================
# 10. RESPONSE GENERATION EDGES
# ==========================================

workflow.add_edge(
    "product",
    "generate_response",
)

workflow.add_edge(
    "forecast",
    "generate_response",
)

workflow.add_edge(
    "execute_analytics",
    "generate_response",
)


# ==========================================
# 11. TERMINATION POINT
# ==========================================

workflow.add_edge("generate_response", END)


# ==========================================
# 12. COMPILE GRAPH
# ==========================================

graph = workflow.compile()
