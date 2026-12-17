
"""Tests for query plan schemas and semantic validation."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.schemas.query_plan import (
    QueryPlan,
    QueryFilter,
    QueryPlanningDecision,
    DEFAULT_ROW_LIMIT,
    MAX_ROW_LIMIT,
)

from app.semantic.registry import (
    validate_query_plan,
    SemanticValidationError,
)


# ==========================================
# 1. REUSABLE QUERY PLAN FIXTURE
# ==========================================

@pytest.fixture
def base_plan():
    return {
        "metric": "net_revenue",
        "start_date": date(2011, 1, 1),
        "end_date_exclusive": date(2012, 1, 1),
    }


# ==========================================
# 2. VALID QUERY PLAN TESTS
# ==========================================

def test_valid_scalar_query(base_plan):
    plan = QueryPlan(**base_plan)

    assert plan.metric == "net_revenue"
    assert plan.is_grouped is False
    assert plan.effective_limit == 1
    assert plan.fetch_limit == 1


def test_valid_grouped_query(base_plan):
    plan = QueryPlan(
        **base_plan,
        dimensions=["country"],
    )

    assert plan.is_grouped is True
    assert plan.effective_limit == DEFAULT_ROW_LIMIT
    assert plan.fetch_limit == DEFAULT_ROW_LIMIT + 1


def test_top_five_countries(base_plan):
    plan = QueryPlan(
        **base_plan,
        dimensions=["country"],
        order_by="net_revenue",
        order_direction="desc",
        limit=5,
    )

    assert plan.effective_limit == 5
    assert plan.fetch_limit == 6


def test_maximum_allowed_limit(base_plan):
    plan = QueryPlan(
        **base_plan,
        dimensions=["country"],
        order_by="net_revenue",
        order_direction="desc",
        limit=MAX_ROW_LIMIT,
    )

    assert plan.effective_limit == 500


# ==========================================
# 3. INVALID QUERY PLAN TESTS
# ==========================================

@pytest.mark.parametrize(
    "changes",
    [
        {"end_date_exclusive": date(2010, 1, 1)},
        {"end_date_exclusive": date(2011, 1, 1)},
        {"dimensions": ["country", "country"]},
        {"dimensions": ["net_revenue"]},
        {"order_by": "net_revenue"},
        {"order_direction": "desc"},
        {
            "dimensions": ["country"],
            "order_by": "product",
            "order_direction": "desc",
        },
        {
            "order_by": "net_revenue",
            "order_direction": "desc",
        },
        {"limit": 10},
        {"dimensions": ["country"], "limit": 10},
        {"limit": 0},
        {"limit": 501},
        {
            "dimensions": [
                "country", "product", "customer",
                "year", "month",
            ],
        },
        {"metric": "DROP TABLE"},
    ],
)
def test_invalid_query_plans(base_plan, changes):
    payload = {**base_plan, **changes}

    with pytest.raises(ValidationError):
        QueryPlan(**payload)


# ==========================================
# 4. QUERY FILTER SCHEMA TESTS
# ==========================================

@pytest.mark.parametrize(
    "operator,value",
    [
        ("eq", "United Kingdom"),
        ("ne", "France"),
        ("in", ["France", "Germany"]),
        ("not_in", ["France"]),
        ("is_null", None),
        ("is_not_null", None),
    ],
)
def test_valid_filter_structure(operator, value):
    query_filter = QueryFilter(
        dimension="country",
        operator=operator,
        value=value,
    )

    assert query_filter.operator == operator
    assert query_filter.value == value


@pytest.mark.parametrize(
    "operator,value",
    [
        ("eq", None),
        ("eq", ["France", "Germany"]),
        ("in", "France"),
        ("in", []),
        ("not_in", []),
        ("in", ["France"] * 51),
        ("is_null", "France"),
        ("is_not_null", "France"),
        ("invalid_operator", "France"),
    ],
)
def test_invalid_filter_structure(operator, value):
    with pytest.raises(ValidationError):
        QueryFilter(
            dimension="country",
            operator=operator,
            value=value,
        )


# ==========================================
# 5. SEMANTIC METRIC VALIDATION
# ==========================================

def test_approved_metric(base_plan):
    plan = QueryPlan(**base_plan)

    assert validate_query_plan(plan) is plan


@pytest.mark.parametrize(
    "metric",
    [
        "profit",
        "profit_margin",
        "market_share",
        "inventory_balance",
        "current_revenue",
    ],
)
def test_unapproved_metrics(base_plan, metric):
    plan = QueryPlan(
        **{**base_plan, "metric": metric}
    )

    with pytest.raises(
        SemanticValidationError,
        match="not approved",
    ):
        validate_query_plan(plan)


# ==========================================
# 6. SEMANTIC DIMENSION VALIDATION
# ==========================================

def test_approved_dimension(base_plan):
    plan = QueryPlan(
        **base_plan,
        dimensions=["country"],
    )

    assert validate_query_plan(plan) is plan


def test_unapproved_dimension(base_plan):
    plan = QueryPlan(
        **base_plan,
        dimensions=["unknown_dimension"],
    )

    with pytest.raises(SemanticValidationError):
        validate_query_plan(plan)


def test_unapproved_filter_dimension(base_plan):
    plan = QueryPlan(
        **base_plan,
        filters=[
            QueryFilter(
                dimension="unknown_dimension",
                operator="eq",
                value="test",
            )
        ],
    )

    with pytest.raises(SemanticValidationError):
        validate_query_plan(plan)


# ==========================================
# 7. QUARTER GROUPING BUSINESS RULES
# ==========================================

def test_quarter_without_year(base_plan):
    plan = QueryPlan(
        **base_plan,
        dimensions=["quarter"],
    )

    with pytest.raises(
        SemanticValidationError,
        match="Quarter grouping",
    ):
        validate_query_plan(plan)


def test_quarter_with_year(base_plan):
    plan = QueryPlan(
        **base_plan,
        dimensions=["year", "quarter"],
    )

    assert validate_query_plan(plan) is plan


# ==========================================
# 8. CUSTOMER GROUPING BUSINESS RULES
# ==========================================

def test_customer_grouping_without_filter(base_plan):
    plan = QueryPlan(
        **base_plan,
        dimensions=["customer"],
    )

    with pytest.raises(SemanticValidationError):
        validate_query_plan(plan)


@pytest.mark.parametrize(
    "operator,value",
    [
        ("is_not_null", None),
        ("eq", "12345"),
        ("in", ["12345", "67890"]),
    ],
)
def test_customer_grouping_with_known_identity(
    base_plan, operator, value
):
    plan = QueryPlan(
        **base_plan,
        dimensions=["customer"],
        filters=[
            QueryFilter(
                dimension="customer",
                operator=operator,
                value=value,
            )
        ],
    )

    assert validate_query_plan(plan) is plan


def test_customer_grouping_with_null_identity(base_plan):
    plan = QueryPlan(
        **base_plan,
        dimensions=["customer"],
        filters=[
            QueryFilter(
                dimension="customer",
                operator="is_null",
            )
        ],
    )

    with pytest.raises(SemanticValidationError):
        validate_query_plan(plan)


# ==========================================
# 9. SEMANTIC FILTER VALIDATION
# ==========================================

@pytest.mark.parametrize(
    "dimension,operator,value",
    [
        ("country", "eq", "France"),
        ("country", "in", ["France", "Germany"]),
        ("year", "eq", 2011),
        ("quarter", "eq", 4),
        ("date", "gte", "2011-01-01"),
        ("month", "eq", "2011-12"),
        ("customer", "is_not_null", None),
    ],
)
def test_valid_semantic_filters(
    base_plan, dimension, operator, value
):
    plan = QueryPlan(
        **base_plan,
        filters=[
            QueryFilter(
                dimension=dimension,
                operator=operator,
                value=value,
            )
        ],
    )

    assert validate_query_plan(plan) is plan


@pytest.mark.parametrize(
    "dimension,operator,value",
    [
        ("country", "gt", "France"),
        ("country", "is_null", None),
        ("year", "eq", "2011"),
        ("quarter", "eq", 5),
        ("date", "eq", "2011-02-30"),
        ("month", "eq", "2011-13"),
        ("country", "eq", 123),
    ],
)
def test_invalid_semantic_filters(
    base_plan, dimension, operator, value
):
    plan = QueryPlan(
        **base_plan,
        filters=[
            QueryFilter(
                dimension=dimension,
                operator=operator,
                value=value,
            )
        ],
    )

    with pytest.raises(SemanticValidationError):
        validate_query_plan(plan)


# ==========================================
# 10. LLM PLANNING DECISION TESTS
# ==========================================

def test_valid_query_decision(base_plan):
    decision = QueryPlanningDecision(
        status="query",
        plan=QueryPlan(**base_plan),
        message=None,
    )

    assert decision.status == "query"
    assert decision.plan is not None


@pytest.mark.parametrize(
    "status",
    ["clarification", "unsupported"],
)
def test_valid_non_query_decision(status):
    decision = QueryPlanningDecision(
        status=status,
        plan=None,
        message="Additional information is required.",
    )

    assert decision.plan is None
    assert decision.message is not None


@pytest.mark.parametrize(
    "status,has_plan,message",
    [
        ("query", False, None),
        ("query", True, "Unexpected message"),
        ("unsupported", True, "Unsupported metric"),
        ("clarification", False, None),
        ("unsupported", False, None),
    ],
)
def test_invalid_planning_decision(
    base_plan, status, has_plan, message
):
    with pytest.raises(ValidationError):
        QueryPlanningDecision(
            status=status,
            plan=QueryPlan(**base_plan) if has_plan else None,
            message=message,
        )
