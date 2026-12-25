
"""Security validation for deterministic analytical SQL."""

from sqlglot import parse, parse_one, exp
from sqlglot.errors import SqlglotError

from app.schemas.query_plan import QueryPlan

from app.query_engine.builder import (
    BuiltQuery,
    build_query,
)

from app.semantic.registry import (
    load_catalog,
    uses_buyer_profiles,
    validate_query_plan,
)


# ==========================================
# 1. SECURITY EXCEPTION
# ==========================================

class SQLValidationError(ValueError):
    """Raised when SQL violates query security policies."""


# ==========================================
# 2. PARSE SQL STATEMENT
# ==========================================

def parse_select(sql: str) -> exp.Select:
    """Parse exactly one read-only SELECT statement."""

    if not sql.strip():
        raise SQLValidationError(
            "SQL statement cannot be empty."
        )

    try:

        statements = parse(
            sql,
            read="databricks",
        )

    except SqlglotError as exc:

        raise SQLValidationError(
            "Unable to parse SQL statement."
        ) from exc

    if len(statements) != 1:

        raise SQLValidationError(
            "Exactly one SQL statement is required."
        )

    tree = statements[0]

    if not isinstance(tree, exp.Select):

        raise SQLValidationError(
            "Only SELECT statements are permitted."
        )

    return tree


# ==========================================
# 3. VALIDATE TABLES
# ==========================================

def validate_tables(tree: exp.Select) -> None:
    """Ensure every table is approved."""

    catalog = load_catalog()

    tables = list(tree.find_all(exp.Table))

    if not tables:
        raise SQLValidationError(
            "Query must reference an approved table."
        )

    seen_aliases = set()

    for table in tables:

        full_name = ".".join([
            table.catalog,
            table.db,
            table.name,
        ])

        alias = table.alias

        definition = catalog.tables.get(alias)

        if definition is None:

            raise SQLValidationError(
                f"Unapproved table alias: {alias}"
            )

        if full_name != definition.name:

            raise SQLValidationError(
                f"Unapproved table: {full_name}"
            )

        if alias in seen_aliases:

            raise SQLValidationError(
                "Duplicate table aliases are not permitted."
            )

        seen_aliases.add(alias)

    if "f" not in seen_aliases:

        raise SQLValidationError(
            "Approved fact table is required."
        )


# ==========================================
# 4. VALIDATE COLUMNS
# ==========================================

def validate_columns(tree: exp.Select, plan: QueryPlan) -> None:
    """Ensure every referenced column is approved."""

    catalog = load_catalog()

    available_aliases = {
        table.alias
        for table in tree.find_all(exp.Table)
    }

    # The outer query can only read approved projections of the buyer subquery.
    # Its source columns are still checked against the physical catalog below.
    derived_columns: set[str] = set()
    if uses_buyer_profiles(plan):
        from_clause = tree.args.get("from_")
        source = from_clause.this if from_clause else None
        if not isinstance(source, exp.Subquery) or source.alias != "buyers":
            raise SQLValidationError("Expected a buyer profile subquery.")
        derived_columns = (
            {"customer_key", "retained"}
            if plan.metric == "customer_retention_rate"
            else {"customer_key", "recency", "frequency", "monetary"}
        )
        derived_columns.intersection_update(source.this.named_selects)

    for column in tree.find_all(exp.Column):

        alias = column.table
        if (
            alias == "buyers"
            and column.name in derived_columns
            and column.find_ancestor(exp.Select) is tree
        ):
            continue

        if alias not in available_aliases:

            raise SQLValidationError(
                f"Unknown or unqualified column: "
                f"{column.sql()}"
            )

        definition = catalog.tables[alias]

        if column.name not in definition.columns:

            raise SQLValidationError(
                f"Unapproved column: {column.sql()}"
            )


# ==========================================
# 5. VALIDATE GROUPING
# ==========================================

def validate_grouping(
    tree: exp.Select,
    plan: QueryPlan,
) -> None:
    """Ensure grouping matches selected dimensions."""

    catalog = load_catalog()

    group = tree.args.get("group")

    if not plan.is_grouped:

        if group is not None:

            raise SQLValidationError(
                "Unexpected GROUP BY clause."
            )

        return

    if group is None:

        raise SQLValidationError(
            "Grouped query requires GROUP BY."
        )

    expected = [
        parse_one(
            catalog.dimensions[dimension].expression,
            read="databricks",
        )
        for dimension in plan.dimensions
    ]

    actual = list(group.expressions)

    if actual != expected:

        raise SQLValidationError(
            "GROUP BY does not match requested dimensions."
        )


# ==========================================
# 6. VALIDATE PARAMETERS
# ==========================================

def validate_parameters(
    tree: exp.Select,
    query: BuiltQuery,
) -> None:
    """Ensure placeholders match bound parameters."""

    placeholders = list(
        tree.find_all(exp.Placeholder)
    )

    if len(placeholders) != len(query.parameters):

        raise SQLValidationError(
            "SQL placeholder count does not match "
            "the number of bound parameters."
        )

    for parameter in query.parameters:

        if type(parameter) not in {str, int}:

            raise SQLValidationError(
                "Unsupported parameter data type."
            )


# ==========================================
# 7. VALIDATE RESULT LIMIT
# ==========================================

def validate_limit(
    tree: exp.Select,
    plan: QueryPlan,
) -> None:
    """Enforce the configured result limit."""

    limit = tree.args.get("limit")

    if not plan.is_grouped:

        if limit is not None:

            raise SQLValidationError(
                "Unexpected LIMIT for scalar query."
            )

        return

    if limit is None:

        raise SQLValidationError(
            "Grouped queries require a result limit."
        )

    value = limit.expression

    if (
        not isinstance(value, exp.Literal)
        or not value.is_int
    ):

        raise SQLValidationError(
            "LIMIT must be an integer literal."
        )

    if int(value.this) != plan.fetch_limit:

        raise SQLValidationError(
            "LIMIT does not match the approved query plan."
        )


# ==========================================
# 8. MAIN SECURITY VALIDATOR
# ==========================================

def validate_query(
    plan: QueryPlan,
    query: BuiltQuery,
) -> BuiltQuery:
    """Validate SQL and return the trusted generated query."""

    # Revalidate the query plan
    plan = QueryPlan.model_validate(
        plan.model_dump()
    )

    plan = validate_query_plan(plan)

    # Parse the candidate SQL
    tree = parse_select(query.sql)

    # Run independent security checks
    validate_tables(tree)

    validate_columns(tree, plan)

    validate_grouping(tree, plan)

    validate_parameters(tree, query)

    validate_limit(tree, plan)

    # Regenerate the approved deterministic query
    expected_query = build_query(plan)

    expected_tree = parse_select(
        expected_query.sql
    )

    # Compare complete SQL structures
    if tree != expected_tree:

        raise SQLValidationError(
            "SQL structure differs from the "
            "approved deterministic query."
        )

    # Verify parameter values and order
    if query.parameters != expected_query.parameters:

        raise SQLValidationError(
            "Bound parameters differ from "
            "the approved query plan."
        )

    # Return trusted SQL instead of candidate SQL
    return expected_query
