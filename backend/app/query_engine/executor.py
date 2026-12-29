
"""Execute security-validated analytical queries in Databricks."""

import logging

from datetime import date, timedelta
from decimal import Decimal
from time import perf_counter

from app.orchestration.progress import ChatCancelled, checkpoint, watch_query
from app.schemas.query_plan import QueryPlan

from app.schemas.analytics import (
    AnalyticsCell,
    AdvancedAnalyticsResponse,
)

from app.query_engine.builder import BuiltQuery

from app.query_engine.validator import validate_query

from app.semantic.registry import load_catalog, retention_window

from app.integrations.databricks.connection import (
    get_connection,
)

logger = logging.getLogger(__name__)


class AnalyticsExecutionError(RuntimeError):
    """Database query execution failed."""


# ==========================================
# 1. NORMALIZE DATABASE VALUES
# ==========================================

def normalize_value(value) -> AnalyticsCell:
    """Convert database values into supported response types."""

    if value is None:
        return None

    if isinstance(value, date):
        return value.isoformat()

    if type(value) in {str, int, float, Decimal}:
        return value

    raise AnalyticsExecutionError(
        "Unsupported database result type."
    )


# ==========================================
# 2. HISTORICAL COVERAGE VALIDATION
# ==========================================
def get_source_coverage_dates() -> tuple[date, date]:
    """Return the inclusive historical source coverage."""
    catalog = load_catalog()
    coverage = catalog.business.source_coverage
    return (
        date.fromisoformat(coverage.start_date),
        date.fromisoformat(coverage.end_date),
    )

def get_coverage_warning(
    plan: QueryPlan,
) -> str | None:
    """Identify historical data coverage limitations."""

    source_start, source_end = get_source_coverage_dates()
    source_end_exclusive = source_end + timedelta(days=1)

    if plan.metric == "customer_retention_rate":
        prior = retention_window(plan)
        if prior is None:
            return (
                "Retention requires a complete, non-overlapping comparison period "
                "one year earlier. Try January to November 2011."
            )
        if plan.end_date_exclusive > source_end_exclusive:
            return (
                f"Coverage ends on {source_end}. Retention compares {plan.start_date} "
                f"through {source_end} with {prior[0]} through {prior[1] - timedelta(days=1)}."
            )

    if (
        plan.start_date < source_start
        or plan.end_date_exclusive > source_end_exclusive
    ):

        return (
            "The requested period extends beyond "
            "the available historical dataset."
        )

    # Date-related filters may restrict the period
    # independently of the primary date range.
    if any(
        query_filter.dimension in {
            "year", "quarter", "month", "date"
        }
        for query_filter in plan.filters
    ):

        return (
            "Additional date filters are applied. "
            "Calendar periods may be incomplete because "
            f"historical data covers {source_start} "
            f"to {source_end}."
        )

    return None


# ==========================================
# 3. EXECUTE VALIDATED QUERY
# ==========================================

def execute_validated_query(
    plan: QueryPlan,
    query: BuiltQuery,
) -> AdvancedAnalyticsResponse:
    """Execute a validated query and return structured results."""

    # Revalidate at the database execution boundary
    plan = QueryPlan.model_validate(
        plan.model_dump()
    )

    trusted_query = validate_query(
        plan,
        query,
    )

    catalog = load_catalog()

    metric = catalog.metrics[plan.metric]

    logger.info(
        "Advanced SQL execution started | metric=%s",
        plan.metric,
    )

    start_time = perf_counter()

    # ======================================
    # 4. DATABASE EXECUTION
    # ======================================

    execution_stage = "connection"
    try:

        connection_start = perf_counter()

        checkpoint()
        with get_connection() as connection:

            connection_time_ms = (
                perf_counter() - connection_start
            ) * 1000

            logger.info(
                "Databricks connection established | "
                "connection_ms=%.2f",
                connection_time_ms,
            )

            # Create cursor
            cursor_start = perf_counter()

            execution_stage = "cursor_creation"
            with connection.cursor() as cursor, watch_query(lambda: cursor.cancel()):

                cursor_time_ms = (
                    perf_counter() - cursor_start
                ) * 1000

                # Execute validated SQL
                query_start = perf_counter()

                execution_stage = "query_execution"
                cursor.execute(
                    trusted_query.sql,
                    parameters=trusted_query.parameters,
                )
                checkpoint()

                query_time_ms = (
                    perf_counter() - query_start
                ) * 1000

                # Retrieve result metadata and rows
                execution_stage = "result_fetching"
                fetch_start = perf_counter()

                columns = [
                    column[0]
                    for column in cursor.description
                ]

                raw_rows = cursor.fetchmany(
                    plan.fetch_limit
                )

                fetch_time_ms = (
                    perf_counter() - fetch_start
                ) * 1000

                execution_stage = "resource_cleanup"
                cleanup_start = perf_counter()

        # Both context managers have finished
        cleanup_time_ms = (
            perf_counter() - cleanup_start
        ) * 1000

        logger.info(
            "Databricks execution metrics | "
            "connection_ms=%.2f | "
            "cursor_ms=%.2f | "
            "query_ms=%.2f | "
            "fetch_ms=%.2f | "
            "cleanup_ms=%.2f | "
            "rows=%s",
            connection_time_ms,
            cursor_time_ms,
            query_time_ms,
            fetch_time_ms,
            cleanup_time_ms,
            len(raw_rows),
        )

    except ChatCancelled:
        raise
    except Exception as exc:
        # A driver's cancellation exception is an expected result after a disconnect.
        checkpoint()
        logger.error(
            "Advanced SQL execution failed | "
            "stage=%s | "
            "metric=%s | "
            "exception_type=%s",
            execution_stage,
            plan.metric,
            type(exc).__name__,
        )
        raise AnalyticsExecutionError(
            "Unable to execute the analytical query."
        ) from exc

    # ======================================
    # 5. VALIDATE RESULT STRUCTURE
    # ======================================

    expected_columns = [
        *plan.dimensions,
        plan.metric,
        "matched_records",
    ]

    if columns != expected_columns:

        raise AnalyticsExecutionError(
            "Database returned unexpected result columns."
        )

    # Validate the internal fetch boundary

    if len(raw_rows) > plan.fetch_limit:

        raise AnalyticsExecutionError(
        "Query exceeded the approved fetch limit."
        )


    # Detect additional matching rows

    has_more_rows = (
    plan.is_grouped
    and len(raw_rows) > plan.effective_limit
    )


# Remove the additional detection row

    raw_rows = raw_rows[:plan.effective_limit]

    # ======================================
    # 6. CONVERT ROWS INTO JSON-READY DATA
    # ======================================

    rows = []

    for raw_row in raw_rows:

        row = {
            column: normalize_value(value)

            for column, value in zip(
                columns,
                raw_row,
                strict=True,
            )
        }

        rows.append(row)

    # ======================================
    # 7. DETERMINE RESULT STATUS
    # ======================================

    has_data = any(
        row["matched_records"] > 0
        and row[plan.metric] is not None
        for row in rows
    )

    status = (
        "success" if has_data else "no_data"
    )

    # ======================================
    # 8. EXECUTION METADATA
    # ======================================

    execution_time_ms = (
        perf_counter() - start_time
    ) * 1000

    coverage = catalog.business.source_coverage

    logger.info(
        "Advanced SQL execution completed | "
        "status=%s | rows=%s | duration_ms=%.2f",
        status,
        len(rows),
        execution_time_ms,
    )

    # ======================================
    # 9. RETURN STRUCTURED RESPONSE
    # ======================================

    return AdvancedAnalyticsResponse(

        status=status,

        metric_id=plan.metric,

        metric_name=metric.name,

        description=(
            "Known buyers who last bought at least 90 days before the last covered day "
            "are Inactive. Of the remaining buyers, those with at least two sales invoices "
            "and £1,000 or more in net revenue are High value. Other buyers with multiple "
            "invoices are Repeat, and those with one invoice are One-time."
            if plan.dimensions == ["rfm_segment"]
            else metric.description
        ),

        unit=metric.unit,

        dimensions=plan.dimensions,

        columns=columns,

        rows=rows,

        row_count=len(rows),

        result_limit=plan.effective_limit,

        row_limit_reached=(
            plan.is_grouped
            and len(rows) == plan.effective_limit
        ),

        start_date=plan.start_date,

        end_date_exclusive=plan.end_date_exclusive,

        source_start_date=date.fromisoformat(
            coverage.start_date
        ),

        source_end_date=date.fromisoformat(
            coverage.end_date
        ),

        coverage_warning=get_coverage_warning(plan),

        sql=trusted_query.sql,

        execution_time_ms=execution_time_ms,
        has_more_rows=has_more_rows,
    )
