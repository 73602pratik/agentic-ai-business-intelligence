
"""Specialized agent for business forecasting."""

import logging

from app.orchestration.state import AgentState
from app.schemas.analytics import AnalyticsIntent


logger = logging.getLogger(__name__)


def forecast_agent(state: AgentState) -> AgentState:
    """Handle predictive analytics requests."""

    logger.info("Forecasting Agent activated")

    # Forecasting requires historical time-series
    # extraction and a validated forecasting model.

    intent = AnalyticsIntent(
        status="unsupported",
        metric=None,
        start_date=None,
        end_date_exclusive=None,
        message=(
            "Predictive analytics is not currently "
            "supported. Forecasting requires historical "
            "time-series data and a trained forecasting "
            "model."
        ),
    )

    return {
        "intent": intent,
        "status": "unsupported",
        "answer": intent.message,
        "analytics": None,
    }
