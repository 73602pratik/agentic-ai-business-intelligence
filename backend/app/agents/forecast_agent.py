"""Specialized agent for business forecasting."""

import logging
import re

from pydantic import ValidationError

from app.llm.gateway import invoke_llm
from app.llm.intent import IntentValidationError
from app.orchestration.state import AgentState
from app.query_engine.executor import get_source_coverage_dates
from app.query_engine.planner import COUNTRIES, requested_countries
from app.schemas.forecast import ForecastPlanningDecision, ForecastRequest
from app.schemas.query_plan import QueryPlanningDecision
from app.services.forecast_service import ForecastPreparationError, build_forecast_history_plan

logger = logging.getLogger(__name__)

_MONTH_COUNTS = "zero one two three four five six seven eight nine ten eleven twelve".split()
_COUNTRY = "|".join(map(re.escape, COUNTRIES))
_SCOPE = rf"(?:in|for) (?:the )?(?:{_COUNTRY})(?: only)?|by country"
_FORECAST = re.compile(
    r"forecast (?:monthly )?(?P<metric>net revenue|gross sales)"
    r"(?: in this dataset)?"
    rf"(?: (?P<scope>{_SCOPE}))?"
    r" for (?:the )?"
    rf"(?:next month|(?:next )?(?P<count>[0-9]{{1,4}}|{'|'.join(_MONTH_COUNTS)}) months?)"
    r"(?: after (?:the )?(?:historical )?dataset cut-?off| in this dataset)?"
    rf"(?: (?P<suffix>{_SCOPE}))?"
)


def explicit_forecast_decision(question: str) -> ForecastPlanningDecision | None:
    """Recognize complete monthly requests anchored to the dataset's last complete month."""
    match = _FORECAST.fullmatch(" ".join(question.lower().split()).rstrip("?."))
    if not match:
        return None

    if match["scope"] or match["suffix"]:
        return ForecastPlanningDecision(
            status="unsupported",
            request=None,
            message=(
                "Forecasts cover the whole business. Remove the country filter or grouping "
                "and ask for overall net revenue or gross sales."
            ),
        )

    count = match["count"] or "one"
    months = int(count) if count.isdigit() else _MONTH_COUNTS.index(count)
    if not 1 <= months <= 3:
        return ForecastPlanningDecision(
            status="unsupported",
            request=None,
            message="Choose a forecast horizon of 1 to 3 months after the last complete month.",
        )

    return ForecastPlanningDecision(
        status="forecast",
        request=ForecastRequest(
            metric="net_revenue" if match["metric"] == "net revenue" else "gross_sales",
            horizon_months=months,
            history_end_exclusive=None,
        ),
        message=None,
    )


def forecast_agent(
    state: AgentState,
) -> AgentState:
    """Interpret and prepare a forecasting request."""

    logger.info(
        "Forecast Agent activated"
    )

    forecast_decision = state.get("forecast_decision") or plan_forecast_question(
        state["question"]
    )

    if forecast_decision.status != "forecast":
        if forecast_decision.message is None:
            raise IntentValidationError("Forecast explanation is missing.")
        decision = QueryPlanningDecision(
            status=forecast_decision.status,
            plan=None,
            message=forecast_decision.message,
        )

        return {
            "forecast_decision": forecast_decision,
            "planning_decision": decision,
            "status": forecast_decision.status,
            "answer": forecast_decision.message,
            "advanced_analytics": None,
            "forecast_result": None,
        }

    if forecast_decision.request is None:
        raise IntentValidationError("Forecast request is missing.")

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

    if requested_countries(question):
        return ForecastPlanningDecision(
            status="unsupported",
            request=None,
            message="Forecasts cover the whole business. Country forecasts are unavailable.",
        )
    if decision.status != "forecast":
        return ForecastPlanningDecision(
            status=decision.status,
            request=None,
            message=(
                "Which metric, first forecast month and horizon should I use?"
                if decision.status == "clarification"
                else "Choose overall net revenue or gross sales for one to three months."
            ),
        )
    logger.info(
        "Forecast planning completed | status=%s",
        decision.status,
    )

    return decision
