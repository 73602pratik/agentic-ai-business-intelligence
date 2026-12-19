"""Unit tests for the deterministic SQL query engine."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import is_dataclass, replace
from threading import local
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.integrations.databricks import connection as warehouse
from app.query_engine.builder import build_query
from app.query_engine.validator import (
    SQLValidationError,
    validate_query,
)
from app.schemas.query_plan import QueryPlan


def make_plan(**overrides) -> QueryPlan:
    """Create a valid analytical query plan."""

    payload = {
        "metric": "net_revenue",
        "dimensions": [],
        "filters": [],
        "start_date": "2011-01-01",
        "end_date_exclusive": "2012-01-01",
        "order_by": None,
        "order_direction": None,
        "limit": None,
    }

    payload.update(overrides)

    return QueryPlan.model_validate_json(
        json.dumps(payload)
    )


def test_scalar_query_builder():
    """Verify aggregate SQL generation."""

    plan = make_plan()

    query = build_query(plan)

    assert "SUM(f.signed_revenue)" in query.sql

    assert (
        "workspace.retail_gold.fact_sales"
        in query.sql
    )

    assert "GROUP BY" not in query.sql

    assert query.parameters == (
        "2011-01-01",
        "2012-01-01",
    )


def test_valid_sql_is_approved():
    """Verify that valid SQL passes validation."""

    plan = make_plan()

    query = build_query(plan)

    validated = validate_query(plan, query)

    assert validated.sql == query.sql
    assert validated.parameters == query.parameters


def test_grouped_query_builder():
    """Verify ranked product analytics."""

    plan = make_plan(
        dimensions=[
            "product",
            "product_description",
        ],
        filters=[
            {
                "dimension": "country",
                "operator": "eq",
                "value": "United Kingdom",
            }
        ],
        order_by="net_revenue",
        order_direction="desc",
        limit=5,
    )

    query = build_query(plan)

    assert "GROUP BY" in query.sql
    assert "ORDER BY" in query.sql

    assert query.sql.rstrip("; \n").endswith("LIMIT 6")

    assert query.parameters == (
        "2011-01-01",
        "2012-01-01",
        "United Kingdom",
    )

    assert query.sql.count("?") == len(query.parameters)

    assert "United Kingdom" not in query.sql

    validate_query(plan, query)


def test_invalid_date_range():
    """Invalid date ranges must be rejected."""

    with pytest.raises(ValidationError):

        make_plan(
            start_date="2012-01-01",
            end_date_exclusive="2011-01-01",
        )


def test_modified_parameters_are_rejected():
    """Parameters must match the approved query plan."""

    approved_plan = make_plan(
        filters=[
            {
                "dimension": "country",
                "operator": "eq",
                "value": "United Kingdom",
            }
        ]
    )

    modified_plan = make_plan(
        filters=[
            {
                "dimension": "country",
                "operator": "eq",
                "value": "France",
            }
        ]
    )

    modified_query = build_query(modified_plan)

    with pytest.raises(SQLValidationError):

        validate_query(
            approved_plan,
            modified_query,
        )

def modify_query(query, **changes):
    """Create a modified query for security testing."""

    if is_dataclass(query):
        return replace(query, **changes)

    if hasattr(query, "model_copy"):
        return query.model_copy(update=changes)

    raise TypeError("Unsupported query object type.")


@pytest.mark.parametrize(
    "scenario",
    [
        "destructive_sql",
        "unauthorized_table",
        "multiple_statements",
        "modified_metric",
        "excessive_limit",
        "missing_parameters",
    ],
)
def test_unsafe_sql_is_rejected(scenario):
    """Unsafe modifications must fail SQL validation."""

    plan = make_plan(
        dimensions=["product"],
        order_by="net_revenue",
        order_direction="desc",
        limit=5,
    )

    original = build_query(plan)

    if scenario == "destructive_sql":

        modified = modify_query(
            original,
            sql="DROP TABLE workspace.retail_gold.fact_sales",
            parameters=(),
        )

    elif scenario == "unauthorized_table":

        modified = modify_query(
            original,
            sql=original.sql.replace(
                "workspace.retail_gold.fact_sales",
                "workspace.retail_gold.unauthorized_table",
            ),
        )

    elif scenario == "multiple_statements":

        modified = modify_query(
            original,
            sql=original.sql.rstrip("; \n") + "; SELECT 1",
        )

    elif scenario == "modified_metric":

        modified = modify_query(
            original,
            sql=original.sql.replace(
                "SUM(f.signed_revenue)",
                "COUNT(*)",
            ),
        )

    elif scenario == "excessive_limit":

        modified = modify_query(
            original,
            sql=original.sql.replace(
                "LIMIT 6",
                "LIMIT 5000",
            ),
        )

    else:

        modified = modify_query(
            original,
            parameters=(),
        )

    assert (
        modified.sql != original.sql
        or modified.parameters != original.parameters
    )

    with pytest.raises(SQLValidationError):

        validate_query(plan, modified)


def test_quoted_filter_value_is_parameterized():
    """Quoted filter values must remain bound parameters."""

    country_value = "Test'Country"

    plan = make_plan(
        filters=[
            {
                "dimension": "country",
                "operator": "eq",
                "value": country_value,
            }
        ]
    )

    query = build_query(plan)

    assert country_value not in query.sql

    assert country_value in query.parameters

    assert query.sql.count("?") == len(query.parameters)

    validate_query(plan, query)


def test_warehouse_reuses_healthy_sessions_only_on_the_same_thread(monkeypatch):
    monkeypatch.setattr(warehouse, "_worker", local())
    monkeypatch.setattr(warehouse, "_open_connection", lambda: Mock(open=True))
    monkeypatch.setattr(warehouse, "monotonic", lambda: 0)

    def use_session():
        with warehouse.get_connection() as session:
            return session

    first = use_session()
    assert use_session() is first
    with ThreadPoolExecutor(max_workers=1) as worker:
        assert worker.submit(use_session).result() is not first
    assert use_session() is first

    monkeypatch.setattr(warehouse, "monotonic", lambda: warehouse._SESSION_LIFETIME_SECONDS)
    replacement = use_session()
    first.close.assert_called_once()
    assert replacement is not first

    with pytest.raises(RuntimeError, match="query failed"), warehouse.get_connection() as session:
        assert session is replacement
        raise RuntimeError("query failed")
    replacement.close.assert_called_once()
    assert use_session() is not replacement
