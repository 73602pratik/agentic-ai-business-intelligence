
"""Deterministic SQL generation from validated query plans."""

from dataclasses import dataclass
from datetime import date, timedelta

from app.schemas.query_plan import (
    QueryPlan,
    QueryFilter,
)

from app.semantic.registry import (
    DimensionDefinition,
    load_catalog,
    retention_window,
    uses_buyer_profiles,
    validate_query_plan,
)


# ==========================================
# 1. QUERY BUILDER ERROR
# ==========================================

class QueryBuildError(ValueError):
    """Raised when SQL generation fails."""


# ==========================================
# 2. BUILT QUERY STRUCTURE
# ==========================================

@dataclass(frozen=True)
class BuiltQuery:
    """Generated SQL and separately bound parameters."""

    sql: str
    parameters: tuple[str | int, ...]


# ==========================================
# 3. APPROVED SQL OPERATORS
# ==========================================

SQL_OPERATORS = {
    "eq": "=",
    "ne": "!=",
    "gt": ">",
    "gte": ">=",
    "lt": "<",
    "lte": "<=",
}


# ==========================================
# 4. PARAMETER PLACEHOLDER
# ==========================================

def get_placeholder(
    definition: DimensionDefinition,
) -> str:
    """Return a placeholder appropriate for the data type."""

    if definition.value_type == "date":
        return "CAST(? AS DATE)"

    return "?"


# ==========================================
# 5. BUILD INDIVIDUAL FILTER
# ==========================================

def build_filter(
    query_filter: QueryFilter,
    definition: DimensionDefinition,
) -> tuple[str, list[str | int]]:
    """Convert a validated dimension filter into SQL."""

    expression = definition.expression
    operator = query_filter.operator
    value = query_filter.value

    # Handle NULL operators
    if operator == "is_null":
        return f"{expression} IS NULL", []

    if operator == "is_not_null":
        return f"{expression} IS NOT NULL", []

    placeholder = get_placeholder(definition)

    # Handle IN and NOT IN operators
    if operator in {"in", "not_in"}:

        if not isinstance(value, list) or not value:
            raise QueryBuildError(
                "IN operator requires a non-empty list."
            )

        placeholders = ", ".join(
            placeholder for _ in value
        )

        sql_operator = (
            "IN" if operator == "in" else "NOT IN"
        )

        condition = (
            f"{expression} {sql_operator} "
            f"({placeholders})"
        )

        return condition, value

    # Handle comparison operators
    sql_operator = SQL_OPERATORS.get(operator)

    if sql_operator is None:
        raise QueryBuildError(
            "Unsupported filter operator."
        )

    if value is None or isinstance(value, list):
        raise QueryBuildError(
            "Comparison requires a scalar value."
        )

    condition = (
        f"{expression} {sql_operator} {placeholder}"
    )

    return condition, [value]


def _buyer_source(plan: QueryPlan) -> BuiltQuery:
    """Reduce invoice lines to one row per eligible buyer before aggregating."""
    catalog = load_catalog()
    fact = catalog.tables["f"].name
    coverage = catalog.business.source_coverage
    start = max(plan.start_date, date.fromisoformat(coverage.start_date))
    end = min(plan.end_date_exclusive, date.fromisoformat(coverage.end_date) + timedelta(days=1))
    country_parameters: list[str | int] = []

    if plan.metric == "customer_retention_rate":
        prior = retention_window(plan)
        if prior is None:
            # An unavailable cohort must yield no data, not a zero retention rate.
            return BuiltQuery(f"SELECT 0 AS retained FROM {fact} f WHERE FALSE", ())
        previous_start, previous_end = prior
        # Scan the two periods together. The earliest purchase must be in the
        # baseline and only a purchase in the current window counts as retained.
        sql = f"""SELECT f.customer_key,
        MAX(CASE WHEN f.transaction_date >= CAST(? AS DATE) THEN 1 ELSE 0 END) AS retained
    FROM {fact} f
    WHERE f.customer_key != 'UNKNOWN' AND f.transaction_type = 'SALE'
      AND f.transaction_date >= CAST(? AS DATE) AND f.transaction_date < CAST(? AS DATE)
    GROUP BY f.customer_key
    HAVING MIN(f.transaction_date) < CAST(? AS DATE)"""
        dates = (start, previous_start, end, previous_end)
    else:
        # Keep cancellation credits in monetary value, but only sales qualify
        # customers, update the last purchase or contribute to order frequency.
        # Scope the ledger before aggregating. A buyer can shop in multiple countries.
        country = next((f for f in plan.filters if f.dimension == "country"), None)
        country_join = country_where = ""
        if country is not None:
            geography = catalog.tables["g"]
            if not geography.join or geography.relationship != "many_to_one":
                raise QueryBuildError("Missing approved country join.")
            condition, country_parameters = build_filter(country, catalog.dimensions["country"])
            country_join = f"\n    INNER JOIN {geography.name} g ON {geography.join}"
            country_where = f"\n      AND {condition}"
        sql = f"""SELECT f.customer_key,
        DATEDIFF(CAST(? AS DATE),
            MAX(CASE WHEN f.transaction_type = 'SALE' THEN f.transaction_date END)) AS recency,
        COUNT(DISTINCT CASE WHEN f.transaction_type = 'SALE' THEN f.invoice_no END) AS frequency,
        SUM(f.signed_revenue) AS monetary
    FROM {fact} f{country_join}
    WHERE f.customer_key != 'UNKNOWN'
      AND f.transaction_date >= CAST(? AS DATE) AND f.transaction_date < CAST(? AS DATE){country_where}
    GROUP BY f.customer_key
    HAVING COUNT(CASE WHEN f.transaction_type = 'SALE' THEN 1 END) > 0"""
        dates = (end - timedelta(days=1), start, end)

    parameters = tuple(day.isoformat() for day in dates) + tuple(country_parameters)
    return BuiltQuery(sql, parameters)


# ==========================================
# 6. MAIN SQL QUERY BUILDER
# ==========================================

def build_query(plan: QueryPlan) -> BuiltQuery:
    """Generate parameterized SQL from a query plan."""

    # Validate structure again
    plan = QueryPlan.model_validate(
        plan.model_dump()
    )

    # Validate business semantics
    plan = validate_query_plan(plan)

    catalog = load_catalog()

    metric_expression = catalog.metrics[plan.metric].expression

    # ======================================
    # 7. INITIALIZE SQL COMPONENTS
    # ======================================

    select_columns: list[str] = []

    required_tables: set[str] = set()

    group_by_columns: list[str] = []

    join_clauses: list[str] = []

    where_conditions: list[str] = []
    parameters: list[str | int] = []
    if uses_buyer_profiles(plan):
        buyers = _buyer_source(plan)
        source = f"(\n    {buyers.sql}\n) AS buyers"
        parameters.extend(buyers.parameters)
        if "rfm_segment" in plan.dimensions:
            metric_expression = "COUNT(*)"
    else:
        source = f"{catalog.tables['f'].name} f"
        where_conditions = [
            "f.transaction_date >= CAST(? AS DATE)",
            "f.transaction_date < CAST(? AS DATE)",
        ]
        parameters.extend([plan.start_date.isoformat(), plan.end_date_exclusive.isoformat()])

    # ======================================
    # 8. PROCESS GROUPING DIMENSIONS
    # ======================================

    for dimension in plan.dimensions:

        definition = catalog.dimensions[dimension]

        expression = definition.expression

        select_columns.append(
            f"{expression} AS {dimension}"
        )

        group_by_columns.append(expression)

        required_tables.add(definition.table)

    # ======================================
    # 9. ADD APPROVED METRIC
    # ======================================

    select_columns.append(
        f"{metric_expression} AS {plan.metric}"
    )

    select_columns.append(
        "COUNT(*) AS matched_records"
    )

    # ======================================
    # 10. PROCESS FILTER CONDITIONS
    # ======================================

    for query_filter in plan.filters:
        if uses_buyer_profiles(plan) and query_filter.dimension == "country":
            continue  # Bound inside the buyer aggregation.

        definition = catalog.dimensions[
            query_filter.dimension
        ]

        required_tables.add(definition.table)

        condition, filter_parameters = build_filter(
            query_filter,
            definition,
        )

        where_conditions.append(condition)

        parameters.extend(filter_parameters)

    # ======================================
    # 11. BUILD REQUIRED JOINS
    # ======================================

    for table_alias in sorted(required_tables):

        if table_alias == "f":
            continue

        table = catalog.tables.get(table_alias)

        if table is None:
            raise QueryBuildError(
                "Required dimension table is unavailable."
            )

        if not table.join:
            raise QueryBuildError(
                f"Missing approved JOIN for "
                f"table '{table_alias}'."
            )

        if table.relationship != "many_to_one":
            raise QueryBuildError(
                "Unsupported table relationship."
            )

        join = table.join
        if uses_buyer_profiles(plan):
            join = join.replace("f.customer_key", "buyers.customer_key")
        join_clauses.append(
            f"INNER JOIN {table.name} {table_alias}\n"
            f"    ON {join}"
        )

    # ======================================
    # 12. ASSEMBLE SQL STATEMENT
    # ======================================

    sql_parts = [
        "SELECT\n    " + ",\n    ".join(select_columns),
        f"FROM {source}",
    ]

    # Add required JOIN statements
    sql_parts.extend(join_clauses)

    # Add WHERE conditions
    if where_conditions:
        sql_parts.append(
            "WHERE " + "\n  AND ".join(where_conditions)
        )

    # ======================================
    # GROUPING, SORTING AND RANKING
    # ======================================
    if group_by_columns:
        sql_parts.append(
            "GROUP BY\n    "
            + ",\n    ".join(group_by_columns)
        )

    order_by_columns: list[str] = []

    # Custom sorting
    if plan.order_by is not None:
        direction = (
            "DESC"
            if plan.order_direction == "desc"
            else "ASC"
        )

        # Sort by the selected business metric
        if plan.order_by == plan.metric:
            sort_expression = metric_expression
        # Sort by a selected dimension
        elif plan.order_by in plan.dimensions:
            sort_expression = (
                catalog.dimensions[
                    plan.order_by
                ].expression
            )
        else:
            raise QueryBuildError(
                "Invalid sorting field."
            )

        order_by_columns.append(
            f"{sort_expression} "
            f"{direction} NULLS LAST"
        )

    # Add stable secondary sorting
    for dimension in plan.dimensions:
        if dimension == plan.order_by:
            continue

        expression = (
            catalog.dimensions[
                dimension
            ].expression
        )
        order_by_columns.append(
            f"{expression} ASC NULLS LAST"
        )

    if order_by_columns:
        sql_parts.append(
            "ORDER BY "
            + ", ".join(order_by_columns)
        )

    # Apply configured result limit to grouped queries
    if plan.is_grouped:
        sql_parts.append(
            f"LIMIT {plan.fetch_limit}"
        )

    # ======================================
    # 13. RETURN BUILT QUERY
    # ======================================

    return BuiltQuery(
        sql="\n".join(sql_parts),
        parameters=tuple(parameters),
    )
