
"""Business analytics service."""
from decimal import Decimal
import logging
from datetime import date

from app.integrations.databricks.connection import get_connection

from app.semantic.registry import load_catalog, get_table

from app.schemas.analytics import (
    AnalyticsRequest,
    AnalyticsResponse,
    MetricInfo,
)


logger = logging.getLogger(__name__)


class UnsupportedMetricError(ValueError):
    """Requested metric is not supported."""


class AnalyticsExecutionError(RuntimeError):
    """Database query execution failed."""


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

        # 1. Load the semantic catalog
        catalog = load_catalog()

        metric_id = request.metric.strip().lower()

        # 2. Validate the requested metric
        if metric_id not in catalog.metrics:
            raise UnsupportedMetricError(
                f"Unsupported metric: {metric_id}"
            )

        metric = catalog.metrics[metric_id]

        # 3. Retrieve the approved fact table
        fact_table = get_table("f")

        # 4. Retrieve historical data coverage
        source_start = date.fromisoformat(
            catalog.business.source_coverage.start_date
        )

        source_end = date.fromisoformat(
            catalog.business.source_coverage.end_date
        )

        coverage_warning = None

        if (
            request.start_date < source_start
            or request.end_date_exclusive.toordinal()
            > source_end.toordinal() + 1
        ):
            coverage_warning = (
                "The requested period extends beyond "
                "the available historical dataset."
            )

        # 5. Generate SQL using trusted semantic metadata
        query = f"""
            SELECT
                {metric.expression} AS metric_value,
                COUNT(*) AS matched_records

            FROM {fact_table.name} f

            WHERE f.transaction_date >= CAST(? AS DATE)
              AND f.transaction_date < CAST(? AS DATE)
        """.strip()

        # 6. Bind user-supplied parameters separately
        parameters = [
            request.start_date.isoformat(),
            request.end_date_exclusive.isoformat(),
        ]

        # 7. Execute the query
        try:
            with get_connection() as connection:
                with connection.cursor() as cursor:

                    cursor.execute(
                        query,
                        parameters=parameters,
                    )

                    row = cursor.fetchone()

                    if row is None:
                        raise RuntimeError(
                            "No aggregate result returned."
                        )

                    value = row[0]
                    matched_records = int(row[1])

        except Exception as exc:

            logger.error(
                "Analytics execution failed: %s",
                type(exc).__name__,
            )

            raise AnalyticsExecutionError(
                "Unable to retrieve analytical results."
            ) from exc

        # 8. Generate structured response
        return AnalyticsResponse(
            status=(
                "no_data"
                if matched_records == 0 or value is None
                else "success"
            ),

            metric_id=metric_id,
            metric_name=metric.name,
            description=metric.description,

            value=(
                None if matched_records == 0 else value
            ),

            unit=metric.unit,

            start_date=request.start_date,
            end_date_exclusive=request.end_date_exclusive,

            matched_records=matched_records,

            source_start_date=source_start,
            source_end_date=source_end,

            coverage_warning=coverage_warning,

            sql=query,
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
