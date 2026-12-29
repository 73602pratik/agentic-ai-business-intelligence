"""Unit tests for hybrid supervisor routing."""

from unittest.mock import patch

import pytest

from app.agents.supervisor import (
    supervisor_agent,
    try_rule_based_routing,
)
from app.memory.context_resolver import resolve_question
from app.query_engine.builder import build_query
from app.query_engine.planner import explicit_metric_plan, plan_for_agent
from app.query_engine.validator import validate_query


@pytest.mark.parametrize(
    "question",
    [
        (
            "Which five products generated the highest "
            "net revenue in the United Kingdom in 2011?"
        ),
        (
            "Show the top ten products by "
            "net revenue in 2010."
        ),
        (
            "List the bottom 5 products by "
            "gross sales in France in 2011."
        ),
    ],
)
def test_deterministic_product_routing(question):

    decision = try_rule_based_routing(question)

    assert decision is not None

    assert decision.selected_agent == "product"


@pytest.mark.parametrize(
    "question",
    [
        "Forecast product revenue for the next three months.",
        "Which customers generated the highest revenue?",
        "What was our total revenue in 2011?",
        "What about gross sales?",
        "Which five products generated the highest profit in 2011?",
    ],
)
def test_complex_questions_use_llm_fallback(question):

    decision = try_rule_based_routing(question)

    assert decision is None


def test_rule_based_routing_skips_llm():

    state = {
        "question": (
            "Which five products generated the highest "
            "net revenue in the United Kingdom in 2011?"
        )
    }

    with patch(
        "app.agents.supervisor.invoke_llm"
    ) as mock_llm:

        result = supervisor_agent(state)

        mock_llm.assert_not_called()

    assert result["selected_agent"] == "product"

    assert result["status"] == "pending"


@pytest.mark.parametrize(
    "question,agent,metric,dimensions,start,end",
    [
        ("How many unique customers purchased in 2011?", "customer", "unique_customers",
         [], "2011-01-01", "2012-01-01"),
        ("What was our total net revenue in 2011?", "sales", "net_revenue",
         [], "2011-01-01", "2012-01-01"),
        ("Show monthly gross sales from January to November 2011.", "sales", "gross_sales",
         ["month"], "2011-01-01", "2011-12-01"),
        ("Show average order value for December 2010.", "sales", "average_order_value",
         [], "2010-12-01", "2011-01-01"),
        ("Show total orders by quarter in 2011.", "sales", "total_orders",
         ["year", "quarter"], "2011-01-01", "2012-01-01"),
    ],
)
def test_explicit_metrics_skip_models_but_still_validate_sql(
    question, agent, metric, dimensions, start, end
):
    with patch("app.agents.supervisor.invoke_llm") as route, patch(
        "app.query_engine.planner.invoke_llm"
    ) as interpret:
        state = {"question": question}
        state.update(supervisor_agent(state))
        result = plan_for_agent(state, agent_instructions="")
        route.assert_not_called()
        interpret.assert_not_called()

    plan = result["planning_decision"].plan
    assert state["selected_agent"] == agent
    assert (plan.metric, plan.dimensions) == (metric, dimensions)
    assert validate_query(plan, build_query(plan)).parameters == (start, end)


@pytest.mark.parametrize(
    "question",
    [
        "Show monthly net revenue in France excluding credits in 2011.",
        "What was our net profit in 2011?",
        "Show gross sales from December to April 2011.",
        "Forecast gross sales for 2011.",
        "Show gross sales for 2011 by country.",
        "Show the top 501 countries by net revenue in 2011.",
        "Show the top five products by net revenue in France or Germany in 2011.",
        "How many unique customers purchased in 2011 excluding returns?",
        "Show monthly repeat customers in 2011.",
        "Show customer retention rate in France in 2011.",
        "How many customers were inactive for 30 days in 2011?",
        "Show RFM segments by country in 2011.",
        "Show the top five customers by profit in 2011.",
    ],
)
def test_qualified_or_ambiguous_questions_use_original_planner(question):
    assert explicit_metric_plan(question) is None


@pytest.mark.parametrize(
    "question,metric,dimensions",
    [
        ("Show RFM segments in 2011.", "unique_customers", ["rfm_segment"]),
        ("Show repeat customers in 2011.", "repeat_customers", []),
        ("What percentage of customers purchased more than once in 2011?",
         "repeat_customer_rate", []),
        ("How many customers were inactive for at least 90 days in 2011?",
         "inactive_customers", []),
        ("Show customer retention rate from January to November 2011.",
         "customer_retention_rate", []),
        ("Show the top five customers by net revenue in 2011.",
         "customer_monetary_value", ["customer"]),
        ("Show me the top 5 customers by purchase frequency in 2011.",
         "purchase_frequency", ["customer"]),
        ("Show top 5 customers by recency in 2011.", "customer_recency", ["customer"]),
    ],
)
def test_customer_questions_and_year_followups_skip_the_model(question, metric, dimensions):
    with patch("app.agents.supervisor.invoke_llm") as route:
        state = supervisor_agent({"question": question})
        route.assert_not_called()
    assert state["selected_agent"] == "customer"
    plan = state["planning_decision"].plan
    assert (plan.metric, plan.dimensions) == (metric, dimensions)
    if dimensions == ["customer"]:
        assert (plan.limit, plan.order_by, plan.order_direction) == (5, metric, "desc")
    validate_query(plan, build_query(plan))
    history = [{"role": "user", "content": question}, {"role": "assistant", "content": "Result"}]
    with patch("app.memory.context_resolver.invoke_llm") as resolve:
        updated = resolve_question("What about 2010?", history, plan)
        assert updated == question.replace("2011", "2010")
        resolve.assert_not_called()


@pytest.mark.parametrize(
    "question,agent,dimensions",
    [
        ("Which five countries generated the most revenue in 2011?", "sales", ["country"]),
        ("Show top 5 products by net revenue in 2011.", "product",
         ["product", "product_description"]),
    ],
)
def test_annual_ranking_keeps_requested_limit_and_sort(question, agent, dimensions):
    with patch("app.agents.supervisor.invoke_llm") as route:
        state = supervisor_agent({"question": question})
        route.assert_not_called()
    assert state["selected_agent"] == agent
    plan = state["planning_decision"].plan
    assert plan.dimensions == dimensions
    assert (plan.metric, plan.order_by, plan.order_direction, plan.limit) == (
        "net_revenue", "net_revenue", "desc", 5
    )
    validate_query(plan, build_query(plan))


def test_year_follow_up_preserves_month_range_only_for_matching_history():
    question = "Show monthly net revenue from January to November 2011."
    history = [{"role": "user", "content": question}, {"role": "assistant", "content": "Result"}]
    plan = explicit_metric_plan(question)
    with patch("app.memory.context_resolver.invoke_llm") as resolve:
        updated = resolve_question("What about 2010?", history, plan)
        assert updated == question.replace("2011", "2010")
        assert explicit_metric_plan(updated).end_date_exclusive.isoformat() == "2010-12-01"
        resolve.assert_not_called()

        history[0]["content"] = "Show net revenue in France in 2011."
        resolve.return_value = '{"resolved_question":"Show net revenue in France in 2010."}'
        assert "France" in resolve_question("What about 2010?", history, plan)
        resolve.assert_called_once()
