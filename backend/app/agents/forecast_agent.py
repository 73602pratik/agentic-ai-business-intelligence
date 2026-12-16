"""Specialized agent for business forecasting."""
import logging
from app.orchestration.state import AgentState
from pydantic import ValidationError
from app.llm.intent import IntentValidationError
from app.llm.gateway import invoke_llm
from app.schemas.forecast import ForecastPlanningDecision
from app.schemas.query_plan import (
    QueryPlanningDecision,
)

from app.query_engine.executor import (
    get_source_coverage_dates,
)

from app.services.forecast_service import (
    build_forecast_history_plan,
    ForecastPreparationError,
)
logger = logging.getLogger(__name__)


def forecast_agent(
    state: AgentState,
) -> AgentState:
    """Interpret and prepare a forecasting request."""

    logger.info(
        "Forecast Agent activated"
    )

    forecast_decision = plan_forecast_question(
        state["question"]
    )

    if (
        forecast_decision.status != "forecast"
        or forecast_decision.request is None
    ):

        decision = QueryPlanningDecision(
            status=forecast_decision.status,
            plan=None,
            message=forecast_decision.message,
        )

        return {
            "forecast_decision": forecast_decision,
            "planning_decision": decision,
            "status": decision.status,
            "answer": decision.message,
            "advanced_analytics": None,
            "forecast_result": None,
        }

    source_start, source_end = (
        get_source_coverage_dates()
    )

    try:

        plan = build_forecast_history_plan(
            request=forecast_decision.request,
            source_start_date=source_start,
            source_end_date=source_end,
        )

    except ForecastPreparationError as exc:

        message = str(exc)

        rejected_forecast = ForecastPlanningDecision(
            status="unsupported",
            request=None,
            message=message,
        )

        decision = QueryPlanningDecision(
            status="unsupported",
            plan=None,
            message=message,
        )

        return {
            "forecast_decision": rejected_forecast,
            "planning_decision": decision,
            "status": "unsupported",
            "answer": message,
            "advanced_analytics": None,
            "forecast_result": None,
        }

    decision = QueryPlanningDecision(
        status="query",
        plan=plan,
        message=None,
    )

    logger.info(
        "Forecast history plan generated | metric=%s | "
        "horizon=%s",
        plan.metric,
        forecast_decision.request.horizon_months,
    )

    return {
        "forecast_decision": forecast_decision,
        "planning_decision": decision,
        "status": "pending",
        "forecast_result": None,
        "error": None,
    }

FORECAST_SYSTEM_PROMPT = """
You are a business forecasting request interpreter.

Convert the user's natural-language question into
a validated forecasting decision.

Supported metrics:
- net_revenue
- gross_sales

Supported scope:
- Overall business metrics only.
- Monthly forecasting.
- Forecast horizon between 1 and 3 months.

Rules:

1. Never calculate or invent forecast values.

2. Never generate SQL.

3. Return unsupported for requests involving
   individual products, customers, countries,
   unsupported metrics, or horizons beyond
   three months.

4. When the user explicitly requests forecasting
   after the historical dataset cutoff, set
   history_end_exclusive to null.

5. If the user specifies the first forecast month
   explicitly, history_end_exclusive must be the
   first day of that month.

6. If the requested forecasting reference period
   is ambiguous, request clarification.

7. Do not interpret a historical dataset forecast
   as a current-date business prediction.

8. Never omit required request fields.

9. Return only a valid JSON object without
   Markdown or additional explanations.

Successful forecast format:

{
    "status": "forecast",
    "request": {
        "metric": "net_revenue",
        "horizon_months": 3,
        "history_end_exclusive": null
    },
    "message": null
}

Clarification format:

{
    "status": "clarification",
    "request": null,
    "message": "Please specify the metric and forecasting period."
}

Unsupported format:

{
    "status": "unsupported",
    "request": null,
    "message": "Explain the unsupported forecasting request."
}
"""

def plan_forecast_question(
    question: str,
) -> ForecastPlanningDecision:
    """Convert a business question into a forecast request."""

    if not question.strip():
        raise IntentValidationError(
            "Forecast question cannot be empty."
        )

    logger.info(
        "Forecast request planning activated"
    )

    response = invoke_llm(
        system_prompt=FORECAST_SYSTEM_PROMPT,
        user_prompt=question,
    )

    if not isinstance(response.content, str):
        raise IntentValidationError(
            "Invalid forecasting response content."
        )

    try:

        decision = (
            ForecastPlanningDecision.model_validate_json(
                response.content
            )
        )

    except ValidationError as exc:

        logger.warning(
            "Forecast request validation failed"
        )

        raise IntentValidationError(
            "The generated forecast request "
            "failed validation."
        ) from exc

    logger.info(
        "Forecast planning completed | status=%s",
        decision.status,
    )

    return decision