
"""Unit tests for the business semantic catalog."""

import json

import pytest

from app.semantic.registry import (
    load_catalog,
    normalize_name,
    get_metric,
    get_dimension,
    get_table,
    get_approved_tables,
    get_semantic_context,
    validate_filter_value,
    SemanticValidationError,
)


# ==========================================
# 1. CATALOG LOADING TESTS
# ==========================================

def test_catalog_loads_successfully():
    catalog = load_catalog()

    assert catalog.version == "1.0"
    assert catalog.business.name == "Online Retail Analytics"
    assert catalog.business.currency == "GBP"


def test_required_metrics_exist():
    catalog = load_catalog()

    expected_metrics = {
        "net_revenue",
        "gross_sales",
        "return_value",
        "total_orders",
        "unique_customers",
        "units_sold",
        "units_returned",
        "average_order_value",
        "return_value_rate",
    }

    assert expected_metrics.issubset(catalog.metrics)


def test_required_tables_exist():
    catalog = load_catalog()

    assert {"f", "p", "c", "g", "d"}.issubset(
        catalog.tables
    )


def test_default_revenue_metric():
    catalog = load_catalog()

    assert catalog.business.default_revenue_metric == "net_revenue"


def test_catalog_is_cached():
    assert load_catalog() is load_catalog()


# ==========================================
# 2. METRIC RESOLUTION TESTS
# ==========================================

@pytest.mark.parametrize(
    "metric_name",
    [
        "net_revenue",
        "Net Revenue",
        "revenue",
        "net sales",
        "total revenue",
        "sales revenue",
        "  TOTAL REVENUE  ",
    ],
)
def test_revenue_alias_resolution(metric_name):
    metric = get_metric(metric_name)

    assert metric.expression == "SUM(f.signed_revenue)"
    assert metric.unit == "GBP"


@pytest.mark.parametrize(
    "metric_name",
    [
        "profit",
        "profit_margin",
        "inventory_balance",
        "market_share",
        "current_revenue",
    ],
)
def test_unsupported_metrics(metric_name):
    with pytest.raises(KeyError):
        get_metric(metric_name)


def test_average_order_value_alias():
    metric = get_metric("aov")

    assert metric.name == "Average Order Value"


def test_normalize_metric_name():
    assert normalize_name("  NET_REVENUE  ") == "net revenue"


# ==========================================
# 3. DIMENSION AND TABLE TESTS
# ==========================================

def test_country_dimension():
    dimension = get_dimension("country")

    assert dimension.expression == "g.country_name"
    assert dimension.table == "g"
    assert dimension.value_type == "string"


def test_unknown_dimension():
    with pytest.raises(KeyError):
        get_dimension("unknown_dimension")


def test_fact_table():
    table = get_table("f")

    assert table.name == "workspace.retail_gold.fact_sales"
    assert "signed_revenue" in table.columns


def test_unknown_table():
    with pytest.raises(KeyError):
        get_table("unknown_table")


def test_approved_tables():
    tables = get_approved_tables()

    assert "workspace.retail_gold.fact_sales" in tables
    assert "workspace.retail_gold.dim_date" in tables


def test_semantic_context():
    context = json.loads(get_semantic_context())

    assert context["business"]["currency"] == "GBP"
    assert "net_revenue" in context["metrics"]


# ==========================================
# 4. VALID FILTER TESTS
# ==========================================

@pytest.mark.parametrize(
    "dimension,value",
    [
        ("country", "United Kingdom"),
        ("year", 2011),
        ("quarter", 4),
        ("date", "2011-01-01"),
        ("month", "2011-12"),
        ("customer", "12345"),
    ],
)
def test_valid_filter_values(dimension, value):
    definition = get_dimension(dimension)

    validate_filter_value(
        dimension=dimension,
        value=value,
        definition=definition,
    )


# ==========================================
# 5. INVALID FILTER TESTS
# ==========================================

@pytest.mark.parametrize(
    "dimension,value",
    [
        ("country", 123),
        ("year", "2011"),
        ("year", 0),
        ("year", 10000),
        ("quarter", 0),
        ("quarter", 5),
        ("date", "2011-02-30"),
        ("date", "01-01-2011"),
        ("date", 20110101),
        ("month", "2011-13"),
        ("month", "2011-00"),
        ("month", "0000-01"),
        ("month", 201112),
    ],
)
def test_invalid_filter_values(dimension, value):
    definition = get_dimension(dimension)

    with pytest.raises(SemanticValidationError):
        validate_filter_value(
            dimension=dimension,
            value=value,
            definition=definition,
        )
