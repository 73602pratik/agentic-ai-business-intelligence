
"""Business analytics service."""
from decimal import Decimal
from app.query_engine.builder import build_query
from app.query_engine.executor import AnalyticsExecutionError as AnalyticsExecutionError
from app.query_engine.executor import execute_validated_query
from app.schemas.query_plan import QueryPlan
from app.semantic.registry import load_catalog

from app.schemas.analytics import (
    AnalyticsRequest,
    AnalyticsResponse,
    MetricInfo,
)


class UnsupportedMetricError(ValueError):
    """Requested metric is not supported."""


class AnalyticsService:
    """Execute governed business analytics queries."""

    def get_available_metrics(self) -> list[MetricInfo]:
        """Retrieve all approved business metrics."""

        catalog = load_catalog()

        return [
            MetricInfo(
                metric_id=metric_id,
                name=metric.name,
                domain=metric.domain,
                description=metric.description,
                unit=metric.unit,
            )
            for metric_id, metric in catalog.metrics.items()
        ]

    def execute_metric(
        self,
        request: AnalyticsRequest,
    ) -> AnalyticsResponse:
        """Calculate a metric for a requested period."""

        metric_id = request.metric.strip().lower()
        if metric_id not in load_catalog().metrics:
            raise UnsupportedMetricError(f"Unsupported metric: {metric_id}")

        # The explorer and chat must agree on the buyer population and period.
        plan = QueryPlan(
            metric=metric_id,
            start_date=request.start_date,
            end_date_exclusive=request.end_date_exclusive,
        )
        result = execute_validated_query(plan, build_query(plan))
        row = result.rows[0] if result.rows else {}
        return AnalyticsResponse(
            status=result.status,
            metric_id=result.metric_id,
            metric_name=result.metric_name,
            description=result.description,
            unit=result.unit,
            value=row.get(metric_id) if result.status == "success" else None,
            start_date=result.start_date,
            end_date_exclusive=result.end_date_exclusive,
            matched_records=int(row.get("matched_records", 0)),
            source_start_date=result.source_start_date,
            source_end_date=result.source_end_date,
            coverage_warning=result.coverage_warning,
            sql=result.sql,
        )


def format_analytics_answer(result: AnalyticsResponse) -> str:
    """Convert verified analytics results into readable text."""

    if result.status == "no_data" or result.value is None:

        answer = (
            f"{result.metric_name} is unavailable "
            "for the requested period."
        )

    else:

        value = Decimal(str(result.value))

        # Format currency
        if result.unit == "GBP":
            formatted_value = f"£{value:,.2f}"

        # Format percentages
        elif result.unit.lower() == "percent":
            formatted_value = f"{value:,.2f}%"

        # Format counts and quantities
        elif result.unit.lower() in {
            "orders",
            "customers",
            "units",
        }:
            formatted_value = f"{value:,.0f} {result.unit}"

        elif result.unit in {"days", "orders/customer"}:
            formatted_value = f"{value:,.2f} {result.unit}"

        # Format other numerical values
        else:
            formatted_value = f"{value:,} {result.unit}"

        answer = (
            f"{result.metric_name} for the available data "
            f"within the period from {result.start_date} "
            f"to {result.end_date_exclusive} (exclusive) "
            f"was {formatted_value}."
        )

    # Include historical coverage limitations
    if result.coverage_warning:

        answer += (
            f"\n\nNote: {result.coverage_warning} "
            f"Available data covers "
            f"{result.source_start_date} to "
            f"{result.source_end_date}."
        )

    return answer
