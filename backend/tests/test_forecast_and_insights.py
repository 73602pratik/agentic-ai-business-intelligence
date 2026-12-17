"""Unit tests for forecasting and business insights."""

from datetime import date
from decimal import Decimal

import pytest

from app.schemas.analytics import AdvancedAnalyticsResponse
from app.schemas.forecast import ForecastRequest

from app.query_engine.builder import build_query

from app.services.forecast_service import (
    ForecastPreparationError,
    build_forecast_history_plan,
    prepare_forecast_data,
    generate_forecast,
)

from app.services.insights_service import (
    next_calendar_month,
    generate_growth_insights,
    generate_trend_insights,
    generate_anomaly_insights,
)


SOURCE_START = date(2009, 12, 1)

SOURCE_END = date(2011, 12, 9)


@pytest.fixture
def forecast_data():
    """Create deterministic synthetic historical data."""

    request = ForecastRequest(
        metric="net_revenue",
        horizon_months=3,
    )

    plan = build_forecast_history_plan(
        request=request,
        source_start_date=SOURCE_START,
        source_end_date=SOURCE_END,
    )

    rows = []

    period = SOURCE_START

    for index in range(24):

        rows.append({
            "month": period.strftime("%Y-%m"),
            "net_revenue": Decimal(1000 + index * 100),
            "matched_records": 10,
        })

        period = next_calendar_month(period)

    analytics = AdvancedAnalyticsResponse(
        status="success",
        metric_id="net_revenue",
        metric_name="Net Revenue",
        description="Synthetic revenue data for testing.",
        unit="GBP",
        dimensions=["month"],
        columns=[
            "month",
            "net_revenue",
            "matched_records",
        ],
        rows=rows,
        row_count=len(rows),
        result_limit=100,
        row_limit_reached=False,
        has_more_rows=False,
        start_date=plan.start_date,
        end_date_exclusive=plan.end_date_exclusive,
        source_start_date=SOURCE_START,
        source_end_date=SOURCE_END,
        coverage_warning=None,
        sql=build_query(plan).sql,
        execution_time_ms=0.0,
    )

    return request, plan, analytics


def test_forecast_excludes_incomplete_month(
    forecast_data,
):
    """December 2011 is incomplete and must be excluded."""

    request, plan, analytics = forecast_data

    assert plan.start_date == date(2009, 12, 1)

    assert plan.end_date_exclusive == date(
        2011, 12, 1
    )


def test_chronological_data_split(forecast_data):
    """Verify training, validation and testing partitions."""

    request, plan, analytics = forecast_data

    prepared = prepare_forecast_data(
        request=request,
        plan=plan,
        analytics=analytics,
    )

    assert len(prepared.history) == 24

    assert len(prepared.training) == 18

    assert len(prepared.validation) == 3

    assert len(prepared.testing) == 3

    assert (
        prepared.training[-1][0]
        < prepared.validation[0][0]
    )

    assert (
        prepared.validation[-1][0]
        < prepared.testing[0][0]
    )


def test_missing_month_is_rejected(forecast_data):
    """Incomplete historical series must not be forecast."""

    request, plan, analytics = forecast_data

    rows = list(analytics.rows)

    # Remove an observation from the middle.
    rows.pop(8)

    incomplete_analytics = analytics.model_copy(
        update={
            "rows": rows,
            "row_count": len(rows),
        }
    )

    with pytest.raises(ForecastPreparationError):

        prepare_forecast_data(
            request=request,
            plan=plan,
            analytics=incomplete_analytics,
        )


def test_forecast_against_known_linear_series(
    forecast_data,
):
    """Linear historical data should produce exact forecasts."""

    request, plan, analytics = forecast_data

    prepared = prepare_forecast_data(
        request=request,
        plan=plan,
        analytics=analytics,
    )

    result = generate_forecast(prepared)

    assert result.status == "success"

    assert len(result.validation_scores) == 5

    assert result.selected_model == "linear_regression"

    assert len(result.forecast) == 3

    expected_values = [
        Decimal("3400.00"),
        Decimal("3500.00"),
        Decimal("3600.00"),
    ]

    actual_values = [
        point.predicted_value
        for point in result.forecast
    ]

    assert actual_values == expected_values

    assert result.test_score.mae == Decimal("0")

    assert result.test_score.rmse == Decimal("0")

    assert result.forecast[0].period == date(
        2011, 12, 1
    )


def test_month_over_month_growth(forecast_data):
    """Verify a known monthly revenue increase."""

    _, plan, analytics = forecast_data

    insights = generate_growth_insights(
        analytics,
        plan,
    )

    growth_insights = [
        item
        for item in insights
        if "month-over-month" in item.title.lower()
    ]

    assert growth_insights

    description = growth_insights[0].description

    assert "2011-10" in description

    assert "2011-11" in description

    assert "£100.00" in description


def test_increasing_linear_trend(forecast_data):
    """Verify the known increasing linear trend."""

    _, plan, analytics = forecast_data

    insights = generate_trend_insights(
        analytics,
        plan,
    )

    assert any(
        item.insight_type == "trend"
        and "increasing" in item.description.lower()
        and "£100.00" in item.description
        for item in insights
    )


def test_no_false_anomalies(forecast_data):
    """Constant monthly changes should not be flagged."""

    _, plan, analytics = forecast_data

    insights = generate_anomaly_insights(
        analytics,
        plan,
    )

    assert any(
        item.insight_type == "anomaly"
        for item in insights
    )

    assert not any(
        item.title.startswith("Potential anomaly:")
        for item in insights
    )