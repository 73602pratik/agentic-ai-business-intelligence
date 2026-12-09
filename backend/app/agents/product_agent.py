
"""Specialized agent for product analytics."""

import logging

from app.orchestration.state import AgentState
from app.schemas.analytics import AnalyticsIntent


logger = logging.getLogger(__name__)


def product_agent(state: AgentState) -> AgentState:
    """Handle product-related analytical requests."""

    logger.info("Product Analytics Agent activated")

    # Product-level operations are not yet supported
    # by the current analytical query engine.

    intent = AnalyticsIntent(
        status="unsupported",
        metric=None,
        start_date=None,
        end_date_exclusive=None,
        message=(
            "Product-level analytics requires filtering, "
            "grouping or additional product metrics. "
            "These capabilities are not currently supported."
        ),
    )

    return {
        "intent": intent,
        "status": "unsupported",
        "answer": intent.message,
        "analytics": None,
    }
