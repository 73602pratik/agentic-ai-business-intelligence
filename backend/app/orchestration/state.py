
"""Shared state for the multi-agent analytics workflow."""

from typing import Literal, TypedDict

from app.schemas.analytics import (
    AnalyticsIntent,
    AnalyticsResponse,
)


# Available agent types
AgentType = Literal[
    "sales",
    "customer",
    "product",
    "forecast",
    "unsupported",
]


class AgentState(TypedDict, total=False):
    """Shared information between LangGraph nodes."""

    # Original user question
    question: str

    # Supervisor routing
    selected_agent: AgentType

    # Reason behind agent selection
    routing_reason: str

    # Validated analytical intent
    intent: AnalyticsIntent

    # Database execution result
    analytics: AnalyticsResponse | None

    # Final response
    answer: str

    # Workflow status
    status: Literal[
        "pending",
        "success",
        "no_data",
        "clarification",
        "unsupported",
        "error",
    ]

    # Error information
    error: str | None
