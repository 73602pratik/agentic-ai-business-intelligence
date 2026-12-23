
"""Unit tests for the advanced SQL query executor."""

from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from app.schemas.query_plan import QueryPlan, QueryFilter
from app.schemas.analytics import AdvancedAnalyticsResponse
from app.query_engine.builder import BuiltQuery, build_query
from app.query_engine.validator import SQLValidationError

from app.query_engine.executor import (
    normalize_value,
    get_source_coverage_dates,
    get_coverage_warning,
    execute_validated_query,
)

from app.services.analytics_service import AnalyticsExecutionError


# ==================================================
# 1. TEST FIXTURES
# ==================================================

@pytest.fixture
def scalar_plan():
    return QueryPlan(
        metric="net_revenue",
        start_date=date(2011, 1, 1),
        end_date_exclusive=date(2011, 12, 1),
    )


@pytest.fixture
def grouped_plan():
    return QueryPlan(
        metric="net_revenue",
        dimensions=["country"],
        start_date=date(2011, 1, 1),
        end_date_exclusive=date(2011, 12, 1),
        order_by="net_revenue",
        order_direction="desc",
        limit=2,
    )


@pytest.fixture
def mock_database():
    """Mock the Databricks connection and cursor."""

    with patch(
        "app.query_engine.executor.get_connection"
    ) as mock_get_connection:

        connection = MagicMock()
        cursor = MagicMock()

        mock_get_connection.return_value = connection

        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False

        connection.cursor.return_value = cursor

        cursor.__enter__.return_value = cursor
        cursor.__exit__.return_value = False

        cursor.description = [
            ("net_revenue",),
            ("matched_records",),
        ]

        cursor.fetchmany.return_value = [
            (Decimal("1250.50"), 10)
        ]

        yield mock_get_connection, connection, cursor


# ==================================================
# 2. DATABASE VALUE NORMALIZATION
# ==================================================

@pytest.mark.parametrize(
    "value, expected",
    [
        (None, None),
        ("United Kingdom", "United Kingdom"),
        ("", ""),
        (100, 100),
        (0, 0),
        (-100, -100),
        (10.5, 10.5),
        (Decimal("100.25"), Decimal("100.25")),
        (date(2011, 1, 1), "2011-01-01"),
        (
            datetime(2011, 1, 1, 10, 30),
            "2011-01-01T10:30:00",
        ),
    ],
)
def test_normalize_supported_values(value, expected):
    result = normalize_value(value)

    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    "value",
    [
        True,
        False,
        [],
        {},
        (),
        b"invalid",
        complex(1, 2),
        object(),
    ],
)
def test_normalize_unsupported_values(value):

    with pytest.raises(
        AnalyticsExecutionError,
        match="Unsupported database result type",
    ):
        normalize_value(value)


# ==================================================
# 3. HISTORICAL COVERAGE
# ==================================================

def test_source_coverage_dates():

    start, end = get_source_coverage_dates()

    assert start == date(2009, 12, 1)
    assert end == date(2011, 12, 9)


def test_valid_period_has_no_warning(scalar_plan):

    assert get_coverage_warning(scalar_plan) is None


def test_exact_source_boundaries():

    plan = QueryPlan(
        metric="net_revenue",
        start_date=date(2009, 12, 1),
        end_date_exclusive=date(2011, 12, 10),
    )

    assert get_coverage_warning(plan) is None


@pytest.mark.parametrize(
    "start, end",
    [
        (date(2008, 1, 1), date(2010, 1, 1)),
        (date(2011, 1, 1), date(2012, 1, 1)),
        (date(2008, 1, 1), date(2012, 1, 1)),
        (date(2025, 1, 1), date(2026, 1, 1)),
    ],
)
def test_outside_historical_coverage(start, end):

    plan = QueryPlan(
        metric="net_revenue",
        start_date=start,
        end_date_exclusive=end,
    )

    warning = get_coverage_warning(plan)

    assert warning is not None
    assert "extends beyond" in warning


@pytest.mark.parametrize(
    "dimension, value",
    [
        ("year", 2011),
        ("quarter", 1),
        ("month", "2011-01"),
        ("date", "2011-01-01"),
    ],
)
def test_additional_date_filter_warning(
    scalar_plan, dimension, value
):

    plan = scalar_plan.model_copy(
        update={
            "filters": [
                QueryFilter(
                    dimension=dimension,
                    operator="eq",
                    value=value,
                )
            ]
        }
    )

    warning = get_coverage_warning(plan)

    assert warning is not None
    assert "Additional date filters" in warning
    assert "2009-12-01" in warning
    assert "2011-12-09" in warning


def test_non_date_filter_has_no_warning(scalar_plan):

    plan = scalar_plan.model_copy(
        update={
            "filters": [
                QueryFilter(
                    dimension="country",
                    operator="eq",
                    value="France",
                )
            ]
        }
    )

    assert get_coverage_warning(plan) is None


# ==================================================
# 4. SUCCESSFUL SQL EXECUTION
# ==================================================

def test_successful_scalar_execution(
    scalar_plan, mock_database
):

    mock_get_connection, connection, cursor = mock_database

    query = build_query(scalar_plan)

    result = execute_validated_query(
        scalar_plan, query
    )

    assert isinstance(
        result, AdvancedAnalyticsResponse
    )

    assert result.status == "success"
    assert result.metric_id == "net_revenue"
    assert result.unit == "GBP"
    assert result.dimensions == []

    assert result.columns == [
        "net_revenue",
        "matched_records",
    ]

    assert result.rows == [
        {
            "net_revenue": Decimal("1250.50"),
            "matched_records": 10,
        }
    ]

    assert result.row_count == 1
    assert result.result_limit == 1
    assert result.row_limit_reached is False
    assert result.has_more_rows is False

    mock_get_connection.assert_called_once_with()
    connection.cursor.assert_called_once_with()

    cursor.execute.assert_called_once_with(
        query.sql,
        parameters=query.parameters,
    )

    cursor.fetchmany.assert_called_once_with(1)


def test_execution_metadata(
    scalar_plan, mock_database
):

    query = build_query(scalar_plan)

    result = execute_validated_query(
        scalar_plan, query
    )

    assert result.metric_name
    assert result.description

    assert result.start_date == scalar_plan.start_date

    assert (
        result.end_date_exclusive
        == scalar_plan.end_date_exclusive
    )

    assert result.source_start_date == date(2009, 12, 1)
    assert result.source_end_date == date(2011, 12, 9)

    assert result.coverage_warning is None
    assert result.execution_time_ms >= 0
    assert result.sql == query.sql


def test_connection_and_cursor_cleanup(
    scalar_plan, mock_database
):

    _, connection, cursor = mock_database

    execute_validated_query(
        scalar_plan,
        build_query(scalar_plan),
    )

    connection.__enter__.assert_called_once()
    cursor.__enter__.assert_called_once()

    cursor.__exit__.assert_called_once_with(
        None, None, None
    )

    connection.__exit__.assert_called_once_with(
        None, None, None
    )


def test_filtered_query_parameter_binding(
    scalar_plan, mock_database
):

    _, _, cursor = mock_database

    plan = scalar_plan.model_copy(
        update={
            "filters": [
                QueryFilter(
                    dimension="country",
                    operator="eq",
                    value="France",
                )
            ]
        }
    )

    query = build_query(plan)

    execute_validated_query(plan, query)

    assert "France" in query.parameters
    assert "France" not in query.sql

    cursor.execute.assert_called_once_with(
        query.sql,
        parameters=query.parameters,
    )


# ==================================================
# 5. EMPTY AND NO-DATA RESULTS
# ==================================================

@pytest.mark.parametrize(
    "raw_rows",
    [
        [],
        [(None, 0)],
        [(0, 0)],
        [(None, 10)],
    ],
)
def test_no_data_results(
    scalar_plan, mock_database, raw_rows
):

    _, _, cursor = mock_database

    cursor.fetchmany.return_value = raw_rows

    result = execute_validated_query(
        scalar_plan,
        build_query(scalar_plan),
    )

    assert result.status == "no_data"
    assert result.row_count == len(raw_rows)


@pytest.mark.parametrize(
    "metric_value",
    [
        0,
        -100,
        Decimal("0.00"),
        Decimal("-50.25"),
    ],
)
def test_zero_and_negative_revenue_are_valid(
    scalar_plan, mock_database, metric_value
):

    _, _, cursor = mock_database

    cursor.fetchmany.return_value = [
        (metric_value, 5)
    ]

    result = execute_validated_query(
        scalar_plan,
        build_query(scalar_plan),
    )

    assert result.status == "success"
    assert result.rows[0]["net_revenue"] == metric_value


# ==================================================
# 6. GROUPED RESULTS AND ROW LIMITS
# ==================================================

@pytest.mark.parametrize(
    "raw_rows, expected_count, reached, more_rows",
    [
        ([], 0, False, False),
        ([("France", 100, 5)], 1, False, False),
        (
            [
                ("France", 100, 5),
                ("Germany", 90, 4),
            ],
            2,
            True,
            False,
        ),
        (
            [
                ("France", 100, 5),
                ("Germany", 90, 4),
                ("Spain", 80, 3),
            ],
            2,
            True,
            True,
        ),
    ],
)
def test_grouped_result_limits(
    grouped_plan,
    mock_database,
    raw_rows,
    expected_count,
    reached,
    more_rows,
):

    _, _, cursor = mock_database

    cursor.description = [
        ("country",),
        ("net_revenue",),
        ("matched_records",),
    ]

    cursor.fetchmany.return_value = raw_rows

    result = execute_validated_query(
        grouped_plan,
        build_query(grouped_plan),
    )

    assert result.row_count == expected_count
    assert len(result.rows) == expected_count

    assert result.result_limit == 2
    assert result.row_limit_reached is reached
    assert result.has_more_rows is more_rows

    assert result.dimensions == ["country"]

    expected_status = (
        "success" if expected_count else "no_data"
    )

    assert result.status == expected_status

    cursor.fetchmany.assert_called_once_with(3)


def test_extra_detection_row_is_removed(
    grouped_plan, mock_database
):

    _, _, cursor = mock_database

    cursor.description = [
        ("country",),
        ("net_revenue",),
        ("matched_records",),
    ]

    cursor.fetchmany.return_value = [
        ("France", 100, 5),
        ("Germany", 90, 4),
        ("Spain", 80, 3),
    ]

    result = execute_validated_query(
        grouped_plan,
        build_query(grouped_plan),
    )

    countries = [
        row["country"] for row in result.rows
    ]

    assert countries == ["France", "Germany"]
    assert "Spain" not in countries
    assert result.has_more_rows is True


# ==================================================
# 7. RESULT STRUCTURE VALIDATION
# ==================================================

@pytest.mark.parametrize(
    "description",
    [
        [],
        [("wrong_column",), ("matched_records",)],
        [("matched_records",), ("net_revenue",)],
        [("net_revenue",)],
        [
            ("net_revenue",),
            ("matched_records",),
            ("unexpected_column",),
        ],
    ],
)
def test_unexpected_result_columns(
    scalar_plan, mock_database, description
):

    _, _, cursor = mock_database

    cursor.description = description

    with pytest.raises(
        AnalyticsExecutionError,
        match="unexpected result columns",
    ):
        execute_validated_query(
            scalar_plan,
            build_query(scalar_plan),
        )


def test_scalar_fetch_limit_violation(
    scalar_plan, mock_database
):

    _, _, cursor = mock_database

    cursor.fetchmany.return_value = [
        (100, 5),
        (200, 10),
    ]

    with pytest.raises(
        AnalyticsExecutionError,
        match="exceeded the approved fetch limit",
    ):
        execute_validated_query(
            scalar_plan,
            build_query(scalar_plan),
        )


def test_grouped_fetch_limit_violation(
    grouped_plan, mock_database
):

    _, _, cursor = mock_database

    cursor.description = [
        ("country",),
        ("net_revenue",),
        ("matched_records",),
    ]

    cursor.fetchmany.return_value = [
        ("France", 100, 5),
        ("Germany", 90, 4),
        ("Spain", 80, 3),
        ("Italy", 70, 2),
    ]

    with pytest.raises(
        AnalyticsExecutionError,
        match="exceeded the approved fetch limit",
    ):
        execute_validated_query(
            grouped_plan,
            build_query(grouped_plan),
        )


def test_unsupported_database_result(
    scalar_plan, mock_database
):

    _, _, cursor = mock_database

    cursor.fetchmany.return_value = [
        (object(), 10)
    ]

    with pytest.raises(
        AnalyticsExecutionError,
        match="Unsupported database result type",
    ):
        execute_validated_query(
            scalar_plan,
            build_query(scalar_plan),
        )


# ==================================================
# 8. DATABASE ERROR HANDLING
# ==================================================

@pytest.mark.parametrize(
    "stage",
    [
        "connection",
        "connection_enter",
        "cursor_creation",
        "cursor_enter",
        "query_execution",
        "result_fetching",
        "cursor_cleanup",
        "connection_cleanup",
    ],
)
def test_database_failure_handling(
    scalar_plan, mock_database, stage
):

    mock_get_connection, connection, cursor = mock_database

    error = RuntimeError("Simulated database failure")

    targets = {
        "connection": mock_get_connection,
        "connection_enter": connection.__enter__,
        "cursor_creation": connection.cursor,
        "cursor_enter": cursor.__enter__,
        "query_execution": cursor.execute,
        "result_fetching": cursor.fetchmany,
        "cursor_cleanup": cursor.__exit__,
        "connection_cleanup": connection.__exit__,
    }

    targets[stage].side_effect = error

    with pytest.raises(
        AnalyticsExecutionError,
        match="Unable to execute the analytical query",
    ) as exc_info:

        execute_validated_query(
            scalar_plan,
            build_query(scalar_plan),
        )

    assert exc_info.value.__cause__ is error


def test_cleanup_after_query_failure(
    scalar_plan, mock_database
):

    _, connection, cursor = mock_database

    cursor.execute.side_effect = RuntimeError(
        "Query failed"
    )

    with pytest.raises(AnalyticsExecutionError):

        execute_validated_query(
            scalar_plan,
            build_query(scalar_plan),
        )

    cursor.__exit__.assert_called_once()
    connection.__exit__.assert_called_once()

    cursor.fetchmany.assert_not_called()


# ==================================================
# 9. SECURITY AT EXECUTION BOUNDARY
# ==================================================

def test_invalid_sql_rejected_before_connection(
    scalar_plan, mock_database
):

    mock_get_connection, _, cursor = mock_database

    malicious_query = BuiltQuery(
        sql="DROP TABLE workspace.retail_gold.fact_sales",
        parameters=(),
    )

    with pytest.raises(SQLValidationError):

        execute_validated_query(
            scalar_plan,
            malicious_query,
        )

    mock_get_connection.assert_not_called()
    cursor.execute.assert_not_called()


def test_tampered_parameters_rejected(
    scalar_plan, mock_database
):

    mock_get_connection, _, cursor = mock_database

    valid_query = build_query(scalar_plan)

    tampered_query = BuiltQuery(
        sql=valid_query.sql,
        parameters=(
            "2000-01-01",
            "2011-12-01",
        ),
    )

    with pytest.raises(SQLValidationError):

        execute_validated_query(
            scalar_plan,
            tampered_query,
        )

    mock_get_connection.assert_not_called()
    cursor.execute.assert_not_called()


def test_tampered_sql_rejected(
    scalar_plan, mock_database
):

    mock_get_connection, _, _ = mock_database

    query = build_query(scalar_plan)

    tampered_query = BuiltQuery(
        sql=query.sql + "; SELECT 1",
        parameters=query.parameters,
    )

    with pytest.raises(SQLValidationError):

        execute_validated_query(
            scalar_plan,
            tampered_query,
        )

    mock_get_connection.assert_not_called()


# ==================================================
# 10. RESPONSE COVERAGE WARNING
# ==================================================

def test_response_includes_coverage_warning(
    scalar_plan, mock_database
):

    plan = scalar_plan.model_copy(
        update={
            "end_date_exclusive": date(2012, 1, 1)
        }
    )

    result = execute_validated_query(
        plan,
        build_query(plan),
    )

    assert result.coverage_warning is not None
    assert "extends beyond" in result.coverage_warning
