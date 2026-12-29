"""Offline checks for explicit forecast requests and the agent handoff."""

from datetime import date
from unittest.mock import patch

import pytest

from app.agents.forecast_agent import explicit_forecast_decision, forecast_agent
from app.agents.supervisor import supervisor_agent
from app.schemas.forecast import ForecastPlanningDecision


@pytest.mark.parametrize(
    "question, metric, horizon",
    [
        (
            "Forecast net revenue for three months after the historical dataset cutoff.",
            "net_revenue",
            3,
        ),
        (
            "Forecast gross sales for three months after the historical dataset cutoff.",
            "gross_sales",
            3,
        ),
        (
            "Forecast net revenue for one month after the historical dataset cutoff.",
            "net_revenue",
            1,
        ),
        ("Forecast net revenue for the next three months.", "net_revenue", 3),
        ("Forecast net revenue for 3 months", "net_revenue", 3),
        ("Forecast gross sales for the next month.", "gross_sales", 1),
        ("  FORECAST monthly gross sales for next 2 months in this dataset? ", "gross_sales", 2),
    ],
)
def test_explicit_forecast_uses_complete_history(question: str, metric: str, horizon: int) -> None:
    decision = explicit_forecast_decision(question)
    assert decision is not None and decision.request is not None
    assert decision.request.metric == metric
    assert decision.request.horizon_months == horizon
    assert decision.request.history_end_exclusive is None
    with (
        patch("app.agents.supervisor.invoke_llm") as route,
        patch("app.agents.forecast_agent.plan_forecast_question") as planner,
    ):
        state = supervisor_agent({"question": question})
        route.assert_not_called()
        assert state["selected_agent"] == "forecast"
        assert state["forecast_decision"] == decision
        result = forecast_agent({"question": question, **state})
        planner.assert_not_called()
    plan = result["planning_decision"].plan
    assert plan is not None
    assert plan.metric == metric and plan.dimensions == ["month"] and not plan.filters
    assert plan.start_date == date(2009, 12, 1)
    assert plan.end_date_exclusive == date(2011, 12, 1)  # December is incomplete.


@pytest.mark.parametrize(
    "question, reason",
    [
        ("Forecast net revenue for twelve months after the historical dataset cutoff.", "1 to 3"),
        ("Forecast gross sales for the next 4 months.", "1 to 3"),
        ("Forecast net revenue for 0 months.", "1 to 3"),
        (
            "Forecast net revenue for the United Kingdom for three months "
            "after the historical dataset cutoff.",
            "country",
        ),
        ("Forecast gross sales in France for the next two months.", "country"),
        ("Forecast net revenue for the next 2 months in the UK only.", "country"),
        ("Forecast gross sales for the next 2 months by country.", "country"),
    ],
)
def test_unsupported_requests_never_build_a_query(question: str, reason: str) -> None:
    decision = explicit_forecast_decision(question)
    assert decision is not None and decision.status == "unsupported"
    assert decision.request is None and decision.message and reason in decision.message
    with (
        patch("app.agents.forecast_agent.plan_forecast_question") as planner,
        patch("app.agents.forecast_agent.build_forecast_history_plan") as builder,
    ):
        result = forecast_agent({"question": question, "forecast_decision": decision})
        planner.assert_not_called()
        builder.assert_not_called()
    assert result["planning_decision"].plan is None
    assert result["status"] == "unsupported" and result["answer"] == decision.message


@pytest.mark.parametrize(
    "question",
    [
        "Forecast the next 3 months.",
        "Forecast net revenue for 1.5 months.",
        "Forecast gross sales for 2011.",
        "Forecast gross sales for two months starting September 2011.",
        "Forecast gross sales for one month in September.",
        "Forecast gross sales for two months in a different currency.",
        "Forecast net revenue for the next three months excluding cancellations.",
        "Forecast net revenue for three months after the historical dataset cutoff and compare.",
        "Forecast net revenue and gross sales for the next two months.",
        "Forecast product revenue for the next three months.",
    ],
)
def test_ambiguous_or_qualified_prompts_reach_planner_unchanged(question: str) -> None:
    assert explicit_forecast_decision(question) is None
    clarify = ForecastPlanningDecision(
        status="clarification", request=None, message="Which metric and period?"
    )
    with patch("app.agents.forecast_agent.plan_forecast_question", return_value=clarify) as planner:
        result = forecast_agent({"question": question})
        planner.assert_called_once_with(question)
    assert result["status"] == "clarification"
