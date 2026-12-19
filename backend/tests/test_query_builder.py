
"""Unit tests for deterministic SQL query generation."""

from datetime import date

import pytest

from app.query_engine.builder import (
    BuiltQuery,
    build_filter,
    build_query,
    get_placeholder,
)
from app.schemas.query_plan import QueryFilter, QueryPlan
from app.semantic.registry import (
    get_dimension,
    SemanticValidationError,
)


# ==========================================
# 1. COMMON TEST FIXTURE
# ==========================================

@pytest.fixture
def make_plan():
    def factory(**kwargs):
        data = {
            "metric": "net_revenue",
            "dimensions": [],
            "filters": [],
            "start_date": date(2011, 1, 1),
            "end_date_exclusive": date(2012, 1, 1),
        }

        data.update(kwargs)

        return QueryPlan(**data)

    return factory


# ==========================================
# 2. PARAMETER PLACEHOLDER TESTS
# ==========================================

@pytest.mark.parametrize(
    "dimension, expected",
    [
        ("country", "?"),
        ("product", "?"),
        ("customer", "?"),
        ("year", "?"),
        ("quarter", "?"),
        ("month", "?"),
        ("date", "CAST(? AS DATE)"),
    ],
)
def test_parameter_placeholder(dimension, expected):
    definition = get_dimension(dimension)

    assert get_placeholder(definition) == expected


# ==========================================
# 3. COMPARISON OPERATOR TESTS
# ==========================================

@pytest.mark.parametrize(
    "operator, sql_operator",
    [
        ("eq", "="),
        ("ne", "!="),
        ("gt", ">"),
        ("gte", ">="),
        ("lt", "<"),
        ("lte", "<="),
    ],
)
def test_comparison_operators(operator, sql_operator):
    query_filter = QueryFilter(
        dimension="year",
        operator=operator,
        value=2011,
    )

    definition = get_dimension("year")

    sql, parameters = build_filter(
        query_filter, definition
    )

    assert sql == f"d.year {sql_operator} ?"
    assert parameters == [2011]


# ==========================================
# 4. LIST FILTER TESTS
# ==========================================

@pytest.mark.parametrize(
    "operator, expected_operator",
    [
        ("in", "IN"),
        ("not_in", "NOT IN"),
    ],
)
def test_list_filters(operator, expected_operator):
    query_filter = QueryFilter(
        dimension="country",
        operator=operator,
        value=["France", "Germany"],
    )

    sql, parameters = build_filter(
        query_filter,
        get_dimension("country"),
    )

    assert sql == (
        f"g.country_name {expected_operator} (?, ?)"
    )

    assert parameters == ["France", "Germany"]


# ==========================================
# 5. NULL FILTER TESTS
# ==========================================

@pytest.mark.parametrize(
    "operator, expected",
    [
        ("is_null", "IS NULL"),
        ("is_not_null", "IS NOT NULL"),
    ],
)
def test_null_filters(operator, expected):
    query_filter = QueryFilter(
        dimension="customer",
        operator=operator,
        value=None,
    )

    sql, parameters = build_filter(
        query_filter,
        get_dimension("customer"),
    )

    assert sql == f"c.customer_id {expected}"
    assert parameters == []


# ==========================================
# 6. DATE FILTER TESTS
# ==========================================

def test_date_comparison_filter():
    query_filter = QueryFilter(
        dimension="date",
        operator="gte",
        value="2011-06-01",
    )

    sql, parameters = build_filter(
        query_filter,
        get_dimension("date"),
    )

    assert sql == "d.calendar_date >= CAST(? AS DATE)"
    assert parameters == ["2011-06-01"]


def test_date_list_filter():
    query_filter = QueryFilter(
        dimension="date",
        operator="in",
        value=["2011-01-01", "2011-02-01"],
    )

    sql, parameters = build_filter(
        query_filter,
        get_dimension("date"),
    )

    assert sql == (
        "d.calendar_date IN "
        "(CAST(? AS DATE), CAST(? AS DATE))"
    )

    assert parameters == [
        "2011-01-01",
        "2011-02-01",
    ]


# ==========================================
# 7. SCALAR QUERY TESTS
# ==========================================

def test_scalar_query_returns_built_query(make_plan):
    result = build_query(make_plan())

    assert isinstance(result, BuiltQuery)


def test_scalar_query_metric_expression(make_plan):
    result = build_query(make_plan())

    assert (
        "SUM(f.signed_revenue) AS net_revenue"
        in result.sql
    )


def test_scalar_query_fact_table(make_plan):
    result = build_query(make_plan())

    assert (
        "FROM workspace.retail_gold.fact_sales f"
        in result.sql
    )


def test_scalar_query_matched_records(make_plan):
    result = build_query(make_plan())

    assert "COUNT(*) AS matched_records" in result.sql


@pytest.mark.parametrize(
    "clause",
    ["JOIN", "GROUP BY", "ORDER BY", "LIMIT"],
)
def test_scalar_query_excludes_clauses(make_plan, clause):
    result = build_query(make_plan())

    assert clause not in result.sql


# ==========================================
# 8. DATE BOUNDARY TESTS
# ==========================================

def test_inclusive_start_date(make_plan):
    result = build_query(make_plan())

    assert (
        "f.transaction_date >= CAST(? AS DATE)"
        in result.sql
    )


def test_exclusive_end_date(make_plan):
    result = build_query(make_plan())

    assert (
        "f.transaction_date < CAST(? AS DATE)"
        in result.sql
    )


def test_date_parameter_order(make_plan):
    result = build_query(make_plan())

    assert result.parameters == (
        "2011-01-01",
        "2012-01-01",
    )


# ==========================================
# 9. DIMENSION JOIN TESTS
# ==========================================

@pytest.mark.parametrize(
    "dimension, table, alias, expression",
    [
        (
            "country",
            "dim_country",
            "g",
            "g.country_name",
        ),
        (
            "product",
            "dim_product",
            "p",
            "p.stock_code",
        ),
        (
            "product_description",
            "dim_product",
            "p",
            "p.description",
        ),
        (
            "year",
            "dim_date",
            "d",
            "d.year",
        ),
        (
            "month",
            "dim_date",
            "d",
            "d.year_month",
        ),
        (
            "date",
            "dim_date",
            "d",
            "d.calendar_date",
        ),
    ],
)
def test_dimension_join(
    make_plan, dimension, table, alias, expression
):
    result = build_query(
        make_plan(dimensions=[dimension])
    )

    assert (
        f"INNER JOIN workspace.retail_gold.{table} {alias}"
        in result.sql
    )

    assert f"{expression} AS {dimension}" in result.sql
    assert f"GROUP BY\n    {expression}" in result.sql


def test_customer_dimension_join(make_plan):
    plan = make_plan(
        dimensions=["customer"],
        filters=[
            QueryFilter(
                dimension="customer",
                operator="is_not_null",
                value=None,
            )
        ],
    )

    result = build_query(plan)

    assert (
        "INNER JOIN workspace.retail_gold.dim_customer c"
        in result.sql
    )

    assert "c.customer_id AS customer" in result.sql
    assert "c.customer_id IS NOT NULL" in result.sql


def test_multiple_dimension_joins(make_plan):
    result = build_query(
        make_plan(
            dimensions=["country", "product", "year"]
        )
    )

    assert "dim_country g" in result.sql
    assert "dim_product p" in result.sql
    assert "dim_date d" in result.sql

    assert (
        "GROUP BY\n"
        "    g.country_name,\n"
        "    p.stock_code,\n"
        "    d.year"
        in result.sql
    )


def test_no_duplicate_dimension_join(make_plan):
    result = build_query(
        make_plan(
            dimensions=["product", "product_description"]
        )
    )

    assert result.sql.count(
        "INNER JOIN workspace.retail_gold.dim_product p"
    ) == 1


def test_filter_only_dimension_join(make_plan):
    result = build_query(
        make_plan(
            filters=[
                QueryFilter(
                    dimension="country",
                    operator="eq",
                    value="France",
                )
            ]
        )
    )

    assert "dim_country g" in result.sql
    assert "g.country_name = ?" in result.sql
    assert "GROUP BY" not in result.sql


# ==========================================
# 10. SORTING TESTS
# ==========================================

@pytest.mark.parametrize(
    "direction, expected",
    [
        ("asc", "ASC"),
        ("desc", "DESC"),
    ],
)
def test_metric_sorting(make_plan, direction, expected):
    result = build_query(
        make_plan(
            dimensions=["country"],
            order_by="net_revenue",
            order_direction=direction,
        )
    )

    assert (
        f"ORDER BY SUM(f.signed_revenue) "
        f"{expected} NULLS LAST"
        in result.sql
    )


def test_dimension_sorting(make_plan):
    result = build_query(
        make_plan(
            dimensions=["country"],
            order_by="country",
            order_direction="desc",
        )
    )

    assert (
        "ORDER BY g.country_name DESC NULLS LAST"
        in result.sql
    )


def test_default_dimension_sorting(make_plan):
    result = build_query(
        make_plan(dimensions=["country"])
    )

    assert (
        "ORDER BY g.country_name ASC NULLS LAST"
        in result.sql
    )


def test_stable_secondary_sorting(make_plan):
    result = build_query(
        make_plan(
            dimensions=["country", "product"],
            order_by="net_revenue",
            order_direction="desc",
        )
    )

    assert (
        "ORDER BY SUM(f.signed_revenue) DESC NULLS LAST, "
        "g.country_name ASC NULLS LAST, "
        "p.stock_code ASC NULLS LAST"
        in result.sql
    )


# ==========================================
# 11. RESULT LIMIT TESTS
# ==========================================

def test_default_grouped_limit(make_plan):
    result = build_query(
        make_plan(dimensions=["country"])
    )

    assert result.sql.endswith("LIMIT 101")


@pytest.mark.parametrize("limit", [1, 5, 10, 100, 500])
def test_custom_grouped_limit(make_plan, limit):
    result = build_query(
        make_plan(
            dimensions=["country"],
            order_by="net_revenue",
            order_direction="desc",
            limit=limit,
        )
    )

    assert result.sql.endswith(f"LIMIT {limit + 1}")


# ==========================================
# 12. SQL INJECTION PREVENTION TESTS
# ==========================================

@pytest.mark.parametrize(
    "payload",
    [
        "UK' OR 1=1 --",
        "'; DROP TABLE fact_sales; --",
        "' UNION SELECT password FROM users --",
        "' OR '1'='1",
        "France; DELETE FROM fact_sales",
    ],
)
def test_filter_values_are_parameterized(
    make_plan, payload
):
    result = build_query(
        make_plan(
            filters=[
                QueryFilter(
                    dimension="country",
                    operator="eq",
                    value=payload,
                )
            ]
        )
    )

    assert payload not in result.sql
    assert "g.country_name = ?" in result.sql
    assert result.parameters[-1] == payload


def test_multiple_filter_parameter_order(make_plan):
    result = build_query(
        make_plan(
            filters=[
                QueryFilter(
                    dimension="country",
                    operator="in",
                    value=["France", "Germany"],
                ),
                QueryFilter(
                    dimension="year",
                    operator="eq",
                    value=2011,
                ),
            ]
        )
    )

    assert result.parameters == (
        "2011-01-01",
        "2012-01-01",
        "France",
        "Germany",
        2011,
    )

    assert result.sql.count("?") == len(
        result.parameters
    )


# ==========================================
# 13. SEMANTIC ERROR TESTS
# ==========================================

@pytest.mark.parametrize(
    "metric",
    ["profit", "profit_margin", "inventory_balance"],
)
def test_reject_unsupported_metrics(make_plan, metric):
    with pytest.raises(SemanticValidationError):
        build_query(make_plan(metric=metric))


def test_reject_unknown_dimension(make_plan):
    with pytest.raises(SemanticValidationError):
        build_query(
            make_plan(dimensions=["unknown_dimension"])
        )


# ==========================================
# 14. DETERMINISTIC SQL GENERATION
# ==========================================

def test_query_generation_is_deterministic(make_plan):
    plan = make_plan(
        dimensions=["country", "product"],
        order_by="net_revenue",
        order_direction="desc",
        limit=5,
    )

    first = build_query(plan)
    second = build_query(plan)

    assert first.sql == second.sql
    assert first.parameters == second.parameters
    assert first == second
