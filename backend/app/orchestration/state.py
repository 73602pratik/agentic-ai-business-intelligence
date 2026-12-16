"""Shared state for the multi-agent BI workflow."""
from typing import Literal, TypedDict
from app.schemas.analytics import (
    AnalyticsIntent,
    AnalyticsResponse,
    AdvancedAnalyticsResponse,)
from app.schemas.query_plan import (QueryPlanningDecision,)
from app.query_engine.builder import BuiltQuery
from app.schemas.forecast import ForecastRequest, ForecastPlanningDecision, ForecastResult

AgentType = Literal[
    "sales",
    "customer",
    "product",
    "forecast",
    "unsupported",
]


class AgentState(TypedDict, total=False):

    # User input
    question: str

    # Supervisor routing
    selected_agent: AgentType
    routing_reason: str

    # Legacy analytical state
    intent: AnalyticsIntent
    analytics: AnalyticsResponse | None

    # Advanced query engine
    planning_decision: QueryPlanningDecision

    validated_query: BuiltQuery | None

    advanced_analytics: AdvancedAnalyticsResponse | None

    forecast_request: ForecastRequest | None
    forecast_decision: ForecastPlanningDecision | None
    forecast_result: ForecastResult | None

    # Final response
    answer: str

    status: Literal[
        "pending",
        "success",
        "no_data",
        "clarification",
        "unsupported",
        "error",
    ]

    error: str | None
