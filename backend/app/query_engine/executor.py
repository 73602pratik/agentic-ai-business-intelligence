
"""Execute security-validated analytical queries in Databricks."""

import logging

from datetime import date, timedelta
from decimal import Decimal
from time import perf_counter

from app.schemas.query_plan import QueryPlan

from app.schemas.analytics import (
    AnalyticsCell,
    AdvancedAnalyticsResponse,
)

from app.query_engine.builder import BuiltQuery

from app.query_engine.validator import validate_query

from app.semantic.registry import load_catalog

from app.integrations.databricks.connection import (
    get_connection,
)

from app.services.analytics_service import (
    AnalyticsExecutionError,
)


logger = logging.getLogger(__name__)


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

def get_coverage_warning(
    plan: QueryPlan,
) -> str | None:
    """Identify historical data coverage limitations."""

    catalog = load_catalog()

    coverage = catalog.business.source_coverage

    source_start = date.fromisoformat(
        coverage.start_date
    )

    source_end = date.fromisoformat(
        coverage.end_date
    )

    source_end_exclusive = (
        source_end + timedelta(days=1)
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

    try:

        with get_connection() as connection:

            with connection.cursor() as cursor:

                cursor.execute(
                    trusted_query.sql,
                    parameters=trusted_query.parameters,
                )

                # Retrieve database column names
                columns = [
                    column[0]
                    for column in cursor.description
                ]

                # Defensive fetch limit
                raw_rows = cursor.fetchmany(
                    plan.effective_limit + 1
                )

    except Exception as exc:

        logger.error(
            "Advanced SQL execution failed | type=%s",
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

    if len(raw_rows) > plan.effective_limit:

        raise AnalyticsExecutionError(
            "Database result exceeded the approved limit."
        )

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

        description=metric.description,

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
    )
