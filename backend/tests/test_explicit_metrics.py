"""Offline expectations for historical business questions and their bound SQL."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app.agents.supervisor import supervisor_agent
from app.query_engine.builder import build_query
from app.query_engine.planner import explicit_metric_plan, plan_for_agent
from app.query_engine.validator import validate_query
from app.schemas.query_plan import QueryFilter

_BENCHMARKS = Path(__file__).parents[1] / "evaluations" / "benchmark_questions.json"
_QUESTIONS = {
    case["id"]: case["question"] for case in json.loads(_BENCHMARKS.read_text(encoding="utf-8"))
}
_PRODUCT = ["product", "product_description"]


@pytest.mark.parametrize(
    "case,dimensions,start,end,limit,country",
    [
        ("smoke_01", [], "2011-01-01", "2012-01-01", None, None),
        ("smoke_02", _PRODUCT, "2011-01-01", "2012-01-01", 5, "United Kingdom"),
        ("smoke_03", ["month"], "2011-01-01", "2012-01-01", None, None),
        ("full_06", [], "2011-01-01", "2012-01-01", None, None),
        ("full_07", [], "2010-01-01", "2011-01-01", None, None),
        ("full_08", ["country"], "2011-01-01", "2012-01-01", 5, None),
        ("full_09", ["country"], "2011-01-01", "2012-01-01", None, None),
        ("full_10", [], "2011-01-01", "2012-01-01", None, "United Kingdom"),
        ("full_11", [], "2011-01-01", "2012-01-01", None, "France"),
        ("full_12", ["month"], "2011-01-01", "2011-04-01", None, None),
        ("full_13", ["year"], "2010-01-01", "2012-01-01", None, None),
        ("full_14", ["month"], "2009-12-01", "2011-12-01", None, None),
        ("full_15", [], "2011-01-01", "2011-07-01", None, None),
        ("full_16", _PRODUCT, "2011-01-01", "2012-01-01", 5, None),
        ("full_17", _PRODUCT, "2010-01-01", "2011-01-01", 10, None),
        ("full_18", _PRODUCT, "2011-01-01", "2012-01-01", 5, "France"),
        ("full_19", _PRODUCT, "2011-01-01", "2012-01-01", 5, None),
        ("full_20", ["customer"], "2011-01-01", "2012-01-01", 10, None),
        ("full_21", ["customer"], "2011-01-01", "2012-01-01", 5, "United Kingdom"),
        ("full_22", ["customer"], "2010-01-01", "2011-01-01", 3, None),
    ],
)
def test_historical_benchmarks_preserve_the_request_without_a_model(
    case: str, dimensions: list[str], start: str, end: str, limit: int | None, country: str | None
) -> None:
    question = _QUESTIONS[case]
    with (
        patch("app.agents.supervisor.invoke_llm", side_effect=AssertionError("Model routing")),
        patch("app.query_engine.planner.invoke_llm", side_effect=AssertionError("Model planning")),
    ):
        state = supervisor_agent({"question": question})
        decision = plan_for_agent({"question": question, **state}, agent_instructions="")[
            "planning_decision"
        ]

    plan = decision.plan
    assert plan is not None
    assert plan.dimensions == dimensions
    assert (plan.start_date.isoformat(), plan.end_date_exclusive.isoformat()) == (start, end)
    expected_filters = []
    if dimensions == ["customer"]:
        assert state["selected_agent"] == "customer"
        assert plan.metric == "customer_monetary_value"
        expected_filters.append(QueryFilter(dimension="customer", operator="is_not_null"))
    else:
        assert state["selected_agent"] == ("product" if dimensions == _PRODUCT else "sales")
        assert plan.metric == ("gross_sales" if case == "full_06" else "net_revenue")
    if country:
        expected_filters.append(QueryFilter(dimension="country", operator="eq", value=country))
    assert plan.filters == expected_filters
    assert plan.limit == limit
    assert plan.order_by == (plan.metric if limit else None)
    direction = "asc" if case == "full_19" else "desc"
    assert plan.order_direction == (direction if limit else None)

    checked = validate_query(plan, build_query(plan))
    if country:
        assert country in checked.parameters and country not in checked.sql


def test_out_of_range_dates_are_preserved_but_do_not_trigger_a_query() -> None:
    question = _QUESTIONS["full_27"]
    plan = explicit_metric_plan(question)
    assert plan is not None
    assert (plan.start_date.isoformat(), plan.end_date_exclusive.isoformat()) == (
        "2025-01-01",
        "2026-01-01",
    )
    with patch("app.agents.supervisor.invoke_llm", side_effect=AssertionError("Model routing")):
        state = supervisor_agent({"question": question})
    assert state["status"] == "unsupported"
    assert state["planning_decision"].plan is None


@pytest.mark.parametrize(
    "label,metric",
    [
        ("Revenue", "net_revenue"),
        ("total revenue", "net_revenue"),
        ("net sales", "net_revenue"),
        ("sales revenue", "net_revenue"),
        ("gross revenue", "gross_sales"),
        ("order count", "total_orders"),
        ("AOV", "average_order_value"),
        ("return rate by value", "return_value_rate"),
    ],
)
def test_exact_catalog_aliases(label: str, metric: str) -> None:
    plan = explicit_metric_plan(f"What was our {label} in 2011?")
    assert plan is not None and plan.metric == metric
    assert not plan.filters and not plan.dimensions


def test_country_is_preserved_for_trends_and_rankings() -> None:
    trend = explicit_metric_plan("Show monthly net revenue in France in 2011.")
    top = explicit_metric_plan("Show the top five products by net revenue in France in 2011.")
    bottom = explicit_metric_plan("List the bottom 5 products by gross revenue in the UK in 2011.")
    assert trend and top and bottom
    assert trend.dimensions == ["month"]
    assert (
        trend.filters
        == top.filters
        == [QueryFilter(dimension="country", operator="eq", value="France")]
    )
    assert top.dimensions == bottom.dimensions == _PRODUCT
    assert (top.limit, top.order_direction, top.metric) == (5, "desc", "net_revenue")
    assert (bottom.limit, bottom.order_direction, bottom.metric) == (5, "asc", "gross_sales")
    assert validate_query(bottom, build_query(bottom)).parameters == (
        "2011-01-01",
        "2012-01-01",
        "United Kingdom",
    )


@pytest.mark.parametrize(
    "question",
    [
        "Show annual net revenue for 2009 and 2011.",
        "Show annual net revenue from March to May 2011.",
        "Show monthly revenue from January 2011 to December 2010.",
        "Show revenue in France and Germany in 2011.",
        "Show revenue in France in the UK in 2011.",
        "Show revenue in Europe in 2011.",
        "Show revenue excluding returns in 2011.",
        "Show the best-selling products in 2011.",
        "Show the top 5 customers by purchase frequency in the UK in 2011.",
        "Show top 501 products by revenue in the UK in 2011.",
        "Show bottom 5 countries by net revenue in France in 2011.",
        "Show customer retention rate by country in 2011.",
        "Show the top five products by revenue in France in 2011 excluding postage.",
        "Forecast revenue in 2011.",
    ],
)
def test_unsupported_qualifiers_are_not_dropped(question: str) -> None:
    assert explicit_metric_plan(question) is None
