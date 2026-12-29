"""Explicit, non-analytical outcomes for questions outside the retail catalog."""

import re
from typing import Literal

from app.orchestration.state import AgentState
from app.schemas.query_plan import QueryPlanningDecision


def guidance(
    message: str, status: Literal["unsupported", "clarification"] = "unsupported"
) -> AgentState:
    return {
        "selected_agent": "unsupported",
        "routing_reason": "No executable retail query is available for this request.",
        "planning_decision": QueryPlanningDecision(status=status, plan=None, message=message),
        "status": status,
    }


def unavailable_metric(question: str) -> AgentState | None:
    text = " ".join(question.casefold().split())
    if re.search(r"\b(?:(?:gross |net )?profits?|profitability|margins?)\b", text):
        return guidance(
            "The retail data has no product costs. I can report net revenue or gross sales, "
            "but cannot calculate profit or margin."
        )
    if re.search(r"\b(?:employees?|headcount|payroll|hiring|inventory levels?)\b", text):
        return guidance("The dataset covers retail transactions, products and customers.")
    inactivity = re.search(r"\binactive (?:for )?(?:at least )?(\d+)(?: or more)? days?\b", text)
    if inactivity and inactivity[1] != "90":
        return guidance("Inactivity requires at least 90 days since the last purchase.")
    return None
