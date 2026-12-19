
"""Unit tests for SQL security validation."""

from datetime import date

import pytest

from app.query_engine.builder import (
    BuiltQuery,
    build_query,
)

from app.query_engine.validator import (
    SQLValidationError,
    parse_select,
    validate_tables,
    validate_columns,
    validate_grouping,
    validate_parameters,
    validate_limit,
    validate_query,
)

from app.schemas.query_plan import (
    QueryPlan,
    QueryFilter,
)


# ==========================================
# 1. COMMON FIXTURES
# ==========================================

FACT_TABLE = "workspace.retail_gold.fact_sales"

COUNTRY_TABLE = "workspace.retail_gold.dim_country"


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
# 2. SQL PARSING TESTS
# ==========================================

def test_valid_select():
    tree = parse_select(
        f"SELECT f.quantity FROM {FACT_TABLE} f"
    )

    assert tree is not None


@pytest.mark.parametrize("sql", ["", " ", "\n", "\t"])
def test_reject_empty_sql(sql):
    with pytest.raises(
        SQLValidationError,
        match="cannot be empty",
    ):
        parse_select(sql)


def test_reject_invalid_sql_syntax():
    with pytest.raises(
        SQLValidationError,
        match="Unable to parse",
    ):
        parse_select("SELECT (")


def test_reject_multiple_statements():
    with pytest.raises(
        SQLValidationError,
        match="Exactly one SQL statement",
    ):
        parse_select("SELECT 1; SELECT 2")


@pytest.mark.parametrize(
    "sql",
    [
        f"DELETE FROM {FACT_TABLE}",
        f"DROP TABLE {FACT_TABLE}",
        f"UPDATE {FACT_TABLE} SET quantity = 0",
        f"INSERT INTO {FACT_TABLE} VALUES (1)",
        f"CREATE TABLE {FACT_TABLE} (id INT)",
        f"ALTER TABLE {FACT_TABLE} ADD COLUMN x INT",
        f"TRUNCATE TABLE {FACT_TABLE}",
    ],
)
def test_reject_non_select_statements(sql):
    with pytest.raises(SQLValidationError):
        parse_select(sql)


def test_reject_union_statement():
    with pytest.raises(
        SQLValidationError,
        match="Only SELECT",
    ):
        parse_select(
            "SELECT 1 UNION SELECT 2"
        )


# ==========================================
# 3. TABLE VALIDATION TESTS
# ==========================================

def test_approved_fact_table():
    tree = parse_select(
        f"SELECT f.quantity FROM {FACT_TABLE} f"
    )

    validate_tables(tree)


def test_approved_dimension_join():
    tree = parse_select(
        f"""
        SELECT g.country_name
        FROM {FACT_TABLE} f
        INNER JOIN {COUNTRY_TABLE} g
        ON f.country_key = g.country_key
        """
    )

    validate_tables(tree)


def test_reject_query_without_table():
    tree = parse_select("SELECT 1")

    with pytest.raises(
        SQLValidationError,
        match="approved table",
    ):
        validate_tables(tree)


def test_reject_unapproved_table_alias():
    tree = parse_select(
        f"SELECT x.quantity FROM {FACT_TABLE} x"
    )

    with pytest.raises(
        SQLValidationError,
        match="Unapproved table alias",
    ):
        validate_tables(tree)


def test_reject_unapproved_table_name():
    tree = parse_select(
        "SELECT f.quantity "
        "FROM workspace.retail_gold.fake_table f"
    )

    with pytest.raises(
        SQLValidationError,
        match="Unapproved table:",
    ):
        validate_tables(tree)


def test_reject_duplicate_table_aliases():
    tree = parse_select(
        f"""
        SELECT f.quantity
        FROM {FACT_TABLE} f
        INNER JOIN {FACT_TABLE} f
        ON f.product_key = f.product_key
        """
    )

    with pytest.raises(
        SQLValidationError,
        match="Duplicate table aliases",
    ):
        validate_tables(tree)


def test_reject_missing_fact_table():
    tree = parse_select(
        f"SELECT g.country_name FROM {COUNTRY_TABLE} g"
    )

    with pytest.raises(
        SQLValidationError,
        match="Approved fact table is required",
    ):
        validate_tables(tree)


def test_reject_unqualified_table_name():
    tree = parse_select(
        "SELECT f.quantity FROM fact_sales f"
    )

    with pytest.raises(
        SQLValidationError,
        match="Unapproved table:",
    ):
        validate_tables(tree)


# ==========================================
# 4. COLUMN VALIDATION TESTS
# ==========================================

@pytest.mark.parametrize(
    "column",
    [
        "quantity",
        "unit_price",
        "signed_revenue",
        "invoice_no",
        "transaction_date",
        "customer_key",
    ],
)
def test_approved_columns(column):
    tree = parse_select(
        f"SELECT f.{column} FROM {FACT_TABLE} f"
    )

    validate_columns(tree)


def test_reject_unapproved_column():
    tree = parse_select(
        f"SELECT f.password FROM {FACT_TABLE} f"
    )

    with pytest.raises(
        SQLValidationError,
        match="Unapproved column",
    ):
        validate_columns(tree)


def test_reject_unqualified_column():
    tree = parse_select(
        f"SELECT quantity FROM {FACT_TABLE} f"
    )

    with pytest.raises(
        SQLValidationError,
        match="Unknown or unqualified column",
    ):
        validate_columns(tree)


def test_reject_unknown_column_alias():
    tree = parse_select(
        f"SELECT x.quantity FROM {FACT_TABLE} f"
    )

    with pytest.raises(
        SQLValidationError,
        match="Unknown or unqualified column",
    ):
        validate_columns(tree)


# ==========================================
# 5. GROUPING VALIDATION TESTS
# ==========================================

def test_valid_scalar_grouping(make_plan):
    plan = make_plan()
    query = build_query(plan)

    validate_grouping(
        parse_select(query.sql),
        plan,
    )


def test_valid_dimension_grouping(make_plan):
    plan = make_plan(dimensions=["country"])
    query = build_query(plan)

    validate_grouping(
        parse_select(query.sql),
        plan,
    )


def test_reject_unexpected_grouping(make_plan):
    plan = make_plan()

    tree = parse_select(
        f"""
        SELECT f.quantity
        FROM {FACT_TABLE} f
        GROUP BY f.quantity
        """
    )

    with pytest.raises(
        SQLValidationError,
        match="Unexpected GROUP BY",
    ):
        validate_grouping(tree, plan)


def test_reject_missing_grouping(make_plan):
    plan = make_plan(dimensions=["country"])

    tree = parse_select(
        f"SELECT f.quantity FROM {FACT_TABLE} f"
    )

    with pytest.raises(
        SQLValidationError,
        match="requires GROUP BY",
    ):
        validate_grouping(tree, plan)


def test_reject_incorrect_grouping(make_plan):
    plan = make_plan(dimensions=["country"])

    tree = parse_select(
        f"""
        SELECT f.quantity
        FROM {FACT_TABLE} f
        GROUP BY f.quantity
        """
    )

    with pytest.raises(
        SQLValidationError,
        match="GROUP BY does not match",
    ):
        validate_grouping(tree, plan)


# ==========================================
# 6. PARAMETER VALIDATION TESTS
# ==========================================

def test_valid_bound_parameters(make_plan):
    query = build_query(make_plan())

    validate_parameters(
        parse_select(query.sql),
        query,
    )


@pytest.mark.parametrize(
    "parameters",
    [
        (),
        ("2011-01-01",),
        (
            "2011-01-01",
            "2012-01-01",
            "extra",
        ),
    ],
)
def test_reject_parameter_count_mismatch(
    make_plan, parameters
):
    original = build_query(make_plan())

    candidate = BuiltQuery(
        sql=original.sql,
        parameters=parameters,
    )

    with pytest.raises(
        SQLValidationError,
        match="placeholder count",
    ):
        validate_parameters(
            parse_select(candidate.sql),
            candidate,
        )


@pytest.mark.parametrize(
    "invalid_parameter",
    [None, True, 10.5, ["France"], {"country": "France"}],
)
def test_reject_unsupported_parameter_type(
    make_plan, invalid_parameter
):
    original = build_query(make_plan())

    candidate = BuiltQuery(
        sql=original.sql,
        parameters=(
            invalid_parameter,
            "2012-01-01",
        ),
    )

    with pytest.raises(
        SQLValidationError,
        match="Unsupported parameter data type",
    ):
        validate_parameters(
            parse_select(candidate.sql),
            candidate,
        )


# ==========================================
# 7. RESULT LIMIT VALIDATION TESTS
# ==========================================

def test_valid_scalar_limit(make_plan):
    plan = make_plan()
    query = build_query(plan)

    validate_limit(
        parse_select(query.sql),
        plan,
    )


def test_valid_grouped_limit(make_plan):
    plan = make_plan(dimensions=["country"])
    query = build_query(plan)

    validate_limit(
        parse_select(query.sql),
        plan,
    )


def test_reject_scalar_query_limit(make_plan):
    plan = make_plan()

    tree = parse_select(
        f"SELECT f.quantity FROM {FACT_TABLE} f LIMIT 10"
    )

    with pytest.raises(
        SQLValidationError,
        match="Unexpected LIMIT",
    ):
        validate_limit(tree, plan)


def test_reject_missing_grouped_limit(make_plan):
    plan = make_plan(dimensions=["country"])

    tree = parse_select(
        f"SELECT f.quantity FROM {FACT_TABLE} f"
    )

    with pytest.raises(
        SQLValidationError,
        match="require a result limit",
    ):
        validate_limit(tree, plan)


@pytest.mark.parametrize("limit", ["?", "1.5"])
def test_reject_non_integer_limit(make_plan, limit):
    plan = make_plan(dimensions=["country"])

    tree = parse_select(
        f"""
        SELECT f.quantity
        FROM {FACT_TABLE} f
        LIMIT {limit}
        """
    )

    with pytest.raises(
        SQLValidationError,
        match="integer literal",
    ):
        validate_limit(tree, plan)


@pytest.mark.parametrize("limit", [1, 100, 500, 10000])
def test_reject_incorrect_grouped_limit(make_plan, limit):
    plan = make_plan(dimensions=["country"])

    tree = parse_select(
        f"""
        SELECT f.quantity
        FROM {FACT_TABLE} f
        LIMIT {limit}
        """
    )

    with pytest.raises(
        SQLValidationError,
        match="LIMIT does not match",
    ):
        validate_limit(tree, plan)


# ==========================================
# 8. COMPLETE QUERY VALIDATION TESTS
# ==========================================

@pytest.mark.parametrize(
    "dimensions",
    [
        [],
        ["country"],
        ["product"],
        ["year"],
        ["month"],
        ["country", "product"],
    ],
)
def test_accept_valid_generated_query(
    make_plan, dimensions
):
    plan = make_plan(dimensions=dimensions)

    query = build_query(plan)

    result = validate_query(plan, query)

    assert result == query


def test_accept_filtered_query(make_plan):
    plan = make_plan(
        dimensions=["country"],
        filters=[
            QueryFilter(
                dimension="year",
                operator="eq",
                value=2011,
            )
        ],
    )

    query = build_query(plan)

    assert validate_query(plan, query) == query


def test_accept_ranked_query(make_plan):
    plan = make_plan(
        dimensions=["country"],
        order_by="net_revenue",
        order_direction="desc",
        limit=5,
    )

    query = build_query(plan)

    assert validate_query(plan, query) == query


# ==========================================
# 9. SQL TAMPERING TESTS
# ==========================================

def test_reject_modified_metric_expression(make_plan):
    plan = make_plan()
    original = build_query(plan)

    candidate = BuiltQuery(
        sql=original.sql.replace(
            "SUM(f.signed_revenue)",
            "SUM(f.gross_sales)",
        ),
        parameters=original.parameters,
    )

    with pytest.raises(
        SQLValidationError,
        match="SQL structure differs",
    ):
        validate_query(plan, candidate)


def test_reject_modified_date_condition(make_plan):
    plan = make_plan()
    original = build_query(plan)

    candidate = BuiltQuery(
        sql=original.sql.replace(
            "f.transaction_date >=",
            "f.transaction_date >",
        ),
        parameters=original.parameters,
    )

    with pytest.raises(
        SQLValidationError,
        match="SQL structure differs",
    ):
        validate_query(plan, candidate)


def test_reject_modified_sorting(make_plan):
    plan = make_plan(
        dimensions=["country"],
        order_by="net_revenue",
        order_direction="desc",
    )

    original = build_query(plan)

    candidate = BuiltQuery(
        sql=original.sql.replace(
            "DESC NULLS LAST",
            "ASC NULLS LAST",
        ),
        parameters=original.parameters,
    )

    with pytest.raises(
        SQLValidationError,
        match="SQL structure differs",
    ):
        validate_query(plan, candidate)


def test_reject_modified_join_condition(make_plan):
    plan = make_plan(dimensions=["country"])
    original = build_query(plan)

    candidate = BuiltQuery(
        sql=original.sql.replace(
            "f.country_key = g.country_key",
            "f.product_key = g.country_key",
        ),
        parameters=original.parameters,
    )

    with pytest.raises(
        SQLValidationError,
        match="SQL structure differs",
    ):
        validate_query(plan, candidate)


def test_reject_modified_parameter_values(make_plan):
    plan = make_plan()
    original = build_query(plan)

    candidate = BuiltQuery(
        sql=original.sql,
        parameters=(
            "2010-01-01",
            "2012-01-01",
        ),
    )

    with pytest.raises(
        SQLValidationError,
        match="Bound parameters differ",
    ):
        validate_query(plan, candidate)


def test_reject_modified_parameter_order(make_plan):
    plan = make_plan()
    original = build_query(plan)

    candidate = BuiltQuery(
        sql=original.sql,
        parameters=original.parameters[::-1],
    )

    with pytest.raises(
        SQLValidationError,
        match="Bound parameters differ",
    ):
        validate_query(plan, candidate)


def test_reject_appended_sql_statement(make_plan):
    plan = make_plan()
    original = build_query(plan)

    candidate = BuiltQuery(
        sql=original.sql + "; SELECT 1",
        parameters=original.parameters,
    )

    with pytest.raises(
        SQLValidationError,
        match="Exactly one SQL statement",
    ):
        validate_query(plan, candidate)


# ==========================================
# 10. TRUSTED SQL RETURN TEST
# ==========================================

def test_return_regenerated_trusted_query(make_plan):
    plan = make_plan()
    original = build_query(plan)

    candidate = BuiltQuery(
        sql="  " + original.sql + "\n",
        parameters=original.parameters,
    )

    result = validate_query(plan, candidate)

    assert result.sql == original.sql
    assert result.parameters == original.parameters
    assert result.sql != candidate.sql
