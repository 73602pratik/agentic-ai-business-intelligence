"""Exercise the generated customer SQL against a small, offline invoice ledger."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import date
from typing import Any
from unittest.mock import patch

import pytest

from app.query_engine.builder import build_query
from app.query_engine.validator import SQLValidationError, validate_query
from app.schemas.analytics import AnalyticsRequest, ChatRequest
from app.schemas.query_plan import QueryFilter, QueryPlan
from app.semantic.registry import SemanticValidationError, retention_window
from app.services.analytics_service import AnalyticsService
from app.services.chat_service import ChatService


@pytest.fixture
def ledger() -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(":memory:")) as db:
        db.create_function(
            "DATEDIFF",
            2,
            lambda end, start: (date.fromisoformat(end) - date.fromisoformat(start)).days,
        )
        db.executescript("""
            CREATE TABLE dim_customer (customer_key TEXT, customer_id TEXT);
            INSERT INTO dim_customer VALUES
                ('a', '101'), ('b', '102'), ('c', '103'), ('d', '104'), ('e', '105'),
                ('UNKNOWN', NULL);
            CREATE TABLE fact_sales (
                customer_key TEXT, transaction_date TEXT, invoice_no TEXT,
                transaction_type TEXT, signed_revenue REAL
            );
            INSERT INTO fact_sales VALUES
                ('a', '2010-01-01', '01', 'SALE', 10),
                ('a', '2010-01-31', '02', 'SALE', 20),
                ('b', '2010-01-31', '03', 'SALE', 30),
                ('c', '2010-02-01', '04', 'SALE', 40),
                ('UNKNOWN', '2010-01-01', '05', 'SALE', 50),

                ('a', '2011-01-01', '11', 'SALE', 600),
                ('a', '2011-09-10', '12', 'SALE', 600),
                ('a', '2011-12-09', 'C1', 'CANCELLATION', -20),
                ('b', '2011-01-31', 'C2', 'CANCELLATION', -200),
                ('b', '2011-02-01', '13', 'SALE', 600),
                ('b', '2011-09-11', '14', 'SALE', 600),
                ('c', '2011-01-01', '15', 'SALE', 600),
                ('c', '2011-12-09', '16', 'SALE', 600),
                ('c', '2011-12-09', 'C3', 'CANCELLATION', -201),
                ('d', '2011-12-09', '17', 'SALE', 550),
                ('d', '2011-12-09', '17', 'SALE', 550),
                ('e', '2011-12-09', 'C4', 'CANCELLATION', -80),
                ('UNKNOWN', '2011-01-01', '18', 'SALE', 9000);
        """)
        yield db


def annual_plan(metric: str, **options: Any) -> QueryPlan:
    return QueryPlan(
        metric=metric, start_date=date(2011, 1, 1), end_date_exclusive=date(2012, 1, 1), **options
    )


def run_query(db: sqlite3.Connection, plan: QueryPlan) -> list[tuple]:
    query = validate_query(plan, build_query(plan))
    # SQLite compares ISO dates as text and has no three-part catalog names.
    sql = query.sql.replace("CAST(? AS DATE)", "?").replace("workspace.retail_gold.", "")
    cursor = db.execute(sql, query.parameters)
    assert [col[0] for col in cursor.description] == [
        *plan.dimensions,
        plan.metric,
        "matched_records",
    ]
    return cursor.fetchall()


def test_country_scopes_both_purchases_and_credits_before_ranking(ledger):
    ledger.executescript("""
        ALTER TABLE fact_sales ADD COLUMN country_key TEXT DEFAULT 'fr';
        CREATE TABLE dim_country (country_key TEXT, country_name TEXT);
        INSERT INTO dim_country VALUES ('fr', 'France'), ('uk', 'United Kingdom');
        UPDATE fact_sales SET country_key = 'uk' WHERE invoice_no IN ('11', 'C1', '13', 'C3');
    """)
    plan = annual_plan(
        "customer_monetary_value", dimensions=["customer"],
        filters=[
            QueryFilter(dimension="customer", operator="is_not_null"),
            QueryFilter(dimension="country", operator="eq", value="United Kingdom"),
        ],
        order_by="customer_monetary_value", order_direction="desc", limit=5,
    )
    # C has only a credit in this country. A's French invoice cannot inflate UK spend.
    assert run_query(ledger, plan) == [("102", 600, 1), ("101", 580, 1)]
    with pytest.raises(SemanticValidationError):
        build_query(plan.model_copy(update={"filters": plan.filters + [plan.filters[-1]]}))


@pytest.mark.parametrize(
    "metric, expected",
    [
        ("repeat_customers", 3),
        ("repeat_customer_rate", 75),
        ("inactive_customers", 1),
        ("customer_recency", (90 + 89 + 0 + 0) / 4),
        ("purchase_frequency", (2 + 2 + 2 + 1) / 4),
        ("customer_monetary_value", (1180 + 1000 + 999 + 1100) / 4),
    ],
)
def test_profiles_count_buyers_once(
    ledger: sqlite3.Connection, metric: str, expected: float
) -> None:
    # Credits affect value only. The two lines of invoice 17 represent one purchase.
    assert run_query(ledger, annual_plan(metric)) == [(expected, 4)]


def test_profiles_use_only_the_requested_period(ledger: sqlite3.Connection) -> None:
    january = QueryPlan(
        metric="customer_recency", start_date=date(2011, 1, 1), end_date_exclusive=date(2011, 2, 1)
    )
    # Both buyers purchased on 1 January. February sales cannot reset their recency.
    assert run_query(ledger, january) == [(30, 2)]
    rate = january.model_copy(update={"metric": "repeat_customer_rate"})
    assert run_query(ledger, rate) == [(0, 2)]
    empty = rate.model_copy(update={"start_date": date(2011, 1, 31)})
    assert run_query(ledger, empty) == [(None, 0)]


def test_rfm_boundaries_and_inactive_precedence(ledger: sqlite3.Connection) -> None:
    # The 90-day buyer is inactive despite high spend. At 89 days exactly GBP 1000 qualifies.
    plan = annual_plan("unique_customers", dimensions=["rfm_segment"])
    assert run_query(ledger, plan) == [
        ("High value", 1, 1),
        ("Inactive", 1, 1),
        ("One-time", 1, 1),
        ("Repeat", 1, 1),
    ]


@pytest.mark.parametrize(
    "metric, ranked",
    [
        ("customer_monetary_value", [("101", 1180, 1), ("104", 1100, 1), ("102", 1000, 1)]),
        ("purchase_frequency", [("101", 2, 1), ("102", 2, 1), ("103", 2, 1)]),
        ("customer_recency", [("101", 90, 1), ("102", 89, 1), ("103", 0, 1)]),
    ],
)
def test_customer_ranking_is_stable(
    ledger: sqlite3.Connection, metric: str, ranked: list[tuple]
) -> None:
    plan = annual_plan(
        metric,
        dimensions=["customer"],
        filters=[QueryFilter(dimension="customer", operator="is_not_null")],
        order_by=metric,
        order_direction="desc",
        limit=2,
    )
    # The executor uses one extra row to detect truncation.
    assert run_query(ledger, plan) == ranked


@pytest.mark.parametrize(
    "month, rate, cohort",
    [
        (1, 50, 2),  # A returned. B's credit and later February purchase do not count.
        (2, 0, 1),  # C bought in the gap between periods but did not return in February.
        (3, None, 0),  # No baseline buyers is different from zero retention.
    ],
)
def test_retention_compares_the_same_month_last_year(
    ledger: sqlite3.Connection, month: int, rate: float | None, cohort: int
) -> None:
    plan = QueryPlan(
        metric="customer_retention_rate",
        start_date=date(2011, month, 1),
        end_date_exclusive=date(2011, month + 1, 1),
    )
    assert run_query(ledger, plan) == [(rate, cohort)]


def test_first_covered_day_is_valid_for_retention(ledger: sqlite3.Connection) -> None:
    ledger.execute("INSERT INTO fact_sales VALUES ('a', '2009-12-01', 'a0', 'SALE', 20)")
    ledger.execute("INSERT INTO fact_sales VALUES ('a', '2010-12-31', 'a1', 'SALE', 40)")
    plan = QueryPlan(
        metric="customer_retention_rate",
        start_date=date(2010, 12, 1),
        end_date_exclusive=date(2011, 1, 1),
    )
    assert retention_window(plan) == (date(2009, 12, 1), date(2010, 1, 1))
    assert run_query(ledger, plan) == [(100, 1)]


def test_partial_year_retention_uses_matching_days(ledger: sqlite3.Connection) -> None:
    # Coverage ends on 9 December 2011. Include D in the 2010 cohort and exclude E.
    ledger.execute("INSERT INTO fact_sales VALUES ('d', '2010-12-09', 'd0', 'SALE', 20)")
    ledger.execute("INSERT INTO fact_sales VALUES ('e', '2010-12-10', 'e0', 'SALE', 40)")
    plan = annual_plan("customer_retention_rate")
    assert retention_window(plan) == (date(2010, 1, 1), date(2010, 12, 10))
    assert run_query(ledger, plan) == [(100, 4)]


@pytest.mark.parametrize(
    "start, end",
    [
        (date(2010, 1, 1), date(2011, 1, 1)),  # Incomplete prior year.
        (date(2010, 12, 1), date(2011, 12, 9)),  # Overlapping cohorts.
        (date(2012, 1, 1), date(2013, 1, 1)),  # Current period outside the data.
    ],
)
def test_unavailable_retention_is_not_zero(
    ledger: sqlite3.Connection, start: date, end: date
) -> None:
    plan = QueryPlan(metric="customer_retention_rate", start_date=start, end_date_exclusive=end)
    assert retention_window(plan) is None
    assert run_query(ledger, plan) == [(None, 0)]


@pytest.mark.parametrize(
    "metric, dimensions, filters",
    [
        ("repeat_customer_rate", ["month"], []),
        ("customer_recency", ["customer"], []),
        (
            "customer_retention_rate",
            [],
            [QueryFilter(dimension="country", operator="eq", value="UK")],
        ),
        ("net_revenue", ["rfm_segment"], []),
        ("unique_customers", ["rfm_segment", "month"], []),
        (
            "unique_customers",
            ["rfm_segment"],
            [QueryFilter(dimension="customer", operator="is_null")],
        ),
    ],
)
def test_invalid_profile_groupings_and_filters_are_rejected(
    metric: str, dimensions: list[str], filters: list[QueryFilter]
) -> None:
    with pytest.raises(SemanticValidationError):
        build_query(annual_plan(metric, dimensions=dimensions, filters=filters))


def test_derived_query_cannot_change_buyer_eligibility() -> None:
    plan = annual_plan("repeat_customers")
    query = build_query(plan)
    modified = replace(query, sql=query.sql.replace("'UNKNOWN'", "'another-key'"))
    assert modified != query
    with pytest.raises(SQLValidationError):
        validate_query(plan, modified)


@pytest.mark.parametrize(
    "year, value, buyers, status",
    [(2010, None, 0, "no_data"), (2011, 62.5, 8, "success")],
)
def test_explorer_and_chat_use_the_same_retention_query(
    year: int, value: float | None, buyers: int, status: str
) -> None:
    metric = "customer_retention_rate"
    request = AnalyticsRequest(
        metric=metric, start_date=date(year, 1, 1), end_date_exclusive=date(year + 1, 1, 1)
    )
    with (
        patch("app.query_engine.executor.get_connection") as connection,
        patch("app.services.chat_service.get_cached_response", return_value=None),
        patch("app.services.chat_service.store_cached_response"),
    ):
        db = connection.return_value.__enter__.return_value
        cursor = db.cursor.return_value.__enter__.return_value
        cursor.description = [(metric,), ("matched_records",)]
        cursor.fetchmany.return_value = [(value, buyers)]
        direct = AnalyticsService().execute_metric(request)
        chat = ChatService().chat(
            ChatRequest(question=f"Show customer retention rate in {year}."), owner_id="test"
        )

    assert chat.analytics is not None
    assert chat.status == direct.status == status
    assert chat.analytics.sql == direct.sql
    assert chat.analytics.coverage_warning == direct.coverage_warning
    assert chat.analytics.rows == [{metric: value, "matched_records": buyers}]
    assert direct.value == value and direct.matched_records == buyers
    assert cursor.execute.call_count == 2
    assert cursor.execute.call_args_list[0] == cursor.execute.call_args_list[1]
    if value is None:
        assert "unavailable" in chat.answer and "0%" not in chat.answer
    else:
        assert "62.50%" in chat.answer and "2010-12-09" in chat.answer
        assert "2011-01-01 through 2011-12-09" in chat.answer
