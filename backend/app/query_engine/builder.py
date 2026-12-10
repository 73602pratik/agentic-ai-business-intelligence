
"""Deterministic SQL generation from validated query plans."""

from dataclasses import dataclass

from app.schemas.query_plan import (
    QueryPlan,
    QueryFilter,
)

from app.semantic.registry import (
    DimensionDefinition,
    load_catalog,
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

    metric = catalog.metrics[plan.metric]

    fact_table = catalog.tables["f"]

    # ======================================
    # 7. INITIALIZE SQL COMPONENTS
    # ======================================

    select_columns: list[str] = []

    required_tables: set[str] = set()

    group_by_columns: list[str] = []

    join_clauses: list[str] = []

    where_conditions: list[str] = [
        "f.transaction_date >= CAST(? AS DATE)",
        "f.transaction_date < CAST(? AS DATE)",
    ]

    parameters: list[str | int] = [
        plan.start_date.isoformat(),
        plan.end_date_exclusive.isoformat(),
    ]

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
        f"{metric.expression} AS {plan.metric}"
    )

    select_columns.append(
        "COUNT(*) AS matched_records"
    )

    # ======================================
    # 10. PROCESS FILTER CONDITIONS
    # ======================================

    for query_filter in plan.filters:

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

        join_clauses.append(
            f"INNER JOIN {table.name} {table_alias}\n"
            f"    ON {table.join}"
        )

    # ======================================
    # 12. ASSEMBLE SQL STATEMENT
    # ======================================

    sql_parts = [
        "SELECT\n    " + ",\n    ".join(select_columns),
        f"FROM {fact_table.name} f",
    ]

    # Add required JOIN statements
    sql_parts.extend(join_clauses)

    # Add WHERE conditions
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
            sort_expression = metric.expression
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
            f"LIMIT {plan.effective_limit}"
        )

    # ======================================
    # 13. RETURN BUILT QUERY
    # ======================================

    return BuiltQuery(
        sql="\n".join(sql_parts),
        parameters=tuple(parameters),
    )
