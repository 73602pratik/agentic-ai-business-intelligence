
"""Business semantic catalog loading and retrieval."""
import re
from calendar import monthrange

from datetime import date, timedelta
from typing import Literal

from app.schemas.query_plan import (
    QueryPlan,
    QueryFilter,
    FilterOperator,
)

import json
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict


CATALOG_PATH = Path(__file__).with_name("catalog.yaml")

PROFILE_METRICS = frozenset({"customer_recency", "purchase_frequency", "customer_monetary_value"})
CUSTOMER_METRICS = PROFILE_METRICS | {
    "repeat_customers", "repeat_customer_rate", "customer_retention_rate", "inactive_customers",
}


def uses_buyer_profiles(plan: QueryPlan) -> bool:
    return plan.metric in CUSTOMER_METRICS or "rfm_segment" in plan.dimensions


def retention_window(plan: QueryPlan) -> tuple[date, date] | None:
    """Find the same covered dates one year earlier, preserving exclusive ends."""
    coverage = load_catalog().business.source_coverage
    first = date.fromisoformat(coverage.start_date)
    last = date.fromisoformat(coverage.end_date)
    if plan.start_date <= first or plan.start_date > last:
        return None

    def prior_year(day: date) -> date:
        days = monthrange(day.year - 1, day.month)[1]
        return day.replace(year=day.year - 1, day=min(day.day, days))

    start = prior_year(plan.start_date)
    end = prior_year(min(plan.end_date_exclusive, last + timedelta(days=1)))
    if not first <= start < end <= plan.start_date:
        return None
    return start, end


class TableDefinition(BaseModel):
    """Approved analytical table metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    columns: list[str]
    relationship: str | None = None
    join: str | None = None


class DimensionDefinition(BaseModel):
    """Approved analytical dimension."""

    expression: str

    table: str

    value_type: Literal[
        "string",
        "integer",
        "date",
        "year_month",
    ]

    allowed_operators: list[FilterOperator]

class MetricDefinition(BaseModel):
    """Approved business metric definition."""

    model_config = ConfigDict(extra="forbid")

    name: str
    domain: Literal["sales", "customer"]
    description: str
    expression: str
    unit: str
    aliases: list[str]


class SourceCoverage(BaseModel):
    """Historical dataset coverage."""

    start_date: str
    end_date: str


class BusinessDefinition(BaseModel):
    """General business information."""

    name: str
    currency: str
    fact_grain: str
    source_coverage: SourceCoverage
    default_revenue_metric: str


class QueryExample(BaseModel):
    """Approved SQL example."""

    question: str
    metric: str
    sql: str


class SemanticCatalog(BaseModel):
    """Complete validated semantic catalog."""

    model_config = ConfigDict(extra="forbid")

    version: str
    business: BusinessDefinition
    tables: dict[str, TableDefinition]
    dimensions: dict[str, DimensionDefinition]
    metrics: dict[str, MetricDefinition]
    business_rules: list[str]
    unsupported_metrics: dict[str, str]
    examples: list[QueryExample]


def normalize_name(value: str) -> str:
    """Normalize business metric names and aliases."""

    return " ".join(
        value.lower().replace("_", " ").split()
    )


@lru_cache(maxsize=1)
def load_catalog() -> SemanticCatalog:
    """Load and validate the business semantic catalog."""

    if not CATALOG_PATH.is_file():
        raise FileNotFoundError(
            f"Semantic catalog not found: {CATALOG_PATH}"
        )

    with CATALOG_PATH.open(
        "r", encoding="utf-8"
    ) as file:

        raw_catalog = yaml.safe_load(file)

    catalog = SemanticCatalog.model_validate(raw_catalog)

    # Verify the central fact table exists.
    if "f" not in catalog.tables:
        raise ValueError(
            "The semantic catalog requires a fact table."
        )

    # Verify dimension references.
    for name, dimension in catalog.dimensions.items():
        if dimension.table not in catalog.tables:
            raise ValueError(
                f"Unknown table reference in dimension: {name}"
            )

    # Verify the default metric exists.
    if (
        catalog.business.default_revenue_metric
        not in catalog.metrics
    ):
        raise ValueError(
            "Default revenue metric is not defined."
        )

    # Verify example metric references.
    for example in catalog.examples:
        if example.metric not in catalog.metrics:
            raise ValueError(
                f"Unknown example metric: {example.metric}"
            )

    return catalog


def get_metric(name: str) -> MetricDefinition:
    """Retrieve a metric by its identifier, name or alias."""

    catalog = load_catalog()
    requested_name = normalize_name(name)

    matches: list[MetricDefinition] = []

    for metric_id, metric in catalog.metrics.items():

        names = [
            metric_id,
            metric.name,
            *metric.aliases,
        ]

        if requested_name in {
            normalize_name(item) for item in names
        }:
            matches.append(metric)

    if not matches:
        raise KeyError(
            f"Unsupported or unknown metric: {name}"
        )

    if len(matches) > 1:
        raise ValueError(
            f"Ambiguous metric name: {name}"
        )

    return matches[0]


def get_dimension(name: str) -> DimensionDefinition:
    """Retrieve an approved business dimension."""

    catalog = load_catalog()

    if name not in catalog.dimensions:
        raise KeyError(f"Unknown dimension: {name}")

    return catalog.dimensions[name]


def get_table(alias: str) -> TableDefinition:
    """Retrieve approved table metadata."""

    catalog = load_catalog()

    if alias not in catalog.tables:
        raise KeyError(f"Unknown table alias: {alias}")

    return catalog.tables[alias]


def get_approved_tables() -> list[str]:
    """Return fully qualified approved table names."""

    catalog = load_catalog()

    return [
        table.name
        for table in catalog.tables.values()
    ]


def get_semantic_context() -> str:
    """Serialize trusted metadata for future AI prompts."""

    catalog = load_catalog()

    return json.dumps(
        catalog.model_dump(mode="json"),
        indent=2,
        ensure_ascii=False,
    )



# ==========================================
# SEMANTIC QUERY PLAN VALIDATION
# ==========================================

class SemanticValidationError(ValueError):
    """Raised when a query violates semantic business rules."""


def validate_filter_value(
    dimension: str,
    value: str | int,
    definition: DimensionDefinition,
) -> None:
    """Validate a filter value against dimension metadata."""

    value_type = definition.value_type

    # 1. String dimensions
    if value_type == "string":

        if not isinstance(value, str):
            raise SemanticValidationError(
                f"Dimension '{dimension}' requires "
                "a string value."
            )

    # 2. Integer dimensions
    elif value_type == "integer":

        if type(value) is not int:
            raise SemanticValidationError(
                f"Dimension '{dimension}' requires "
                "an integer value."
            )

        if dimension == "quarter" and not 1 <= value <= 4:
            raise SemanticValidationError(
                "Quarter must be between 1 and 4."
            )

        if dimension == "year" and not 1 <= value <= 9999:
            raise SemanticValidationError(
                "Invalid calendar year."
            )

    # 3. Calendar date dimensions
    elif value_type == "date":

        if not isinstance(value, str):
            raise SemanticValidationError(
                f"Dimension '{dimension}' requires "
                "a date string."
            )

        try:

            parsed_date = date.fromisoformat(value)

            if parsed_date.isoformat() != value:
                raise ValueError("Invalid date format.")

        except ValueError as exc:

            raise SemanticValidationError(
                "Date must be a valid YYYY-MM-DD value."
            ) from exc

    # 4. Year-month dimensions
    elif value_type == "year_month":

        if not isinstance(value, str):
            raise SemanticValidationError(
                "Month requires a string value."
            )

        if not re.fullmatch(
            r"[0-9]{4}-(0[1-9]|1[0-2])",
            value,
        ):
            raise SemanticValidationError(
                "Month must use YYYY-MM format."
            )

        try:

            date.fromisoformat(f"{value}-01")

        except ValueError as exc:

            raise SemanticValidationError(
                "Invalid calendar month."
            ) from exc


def validate_semantic_filter(
    query_filter: QueryFilter,
    definition: DimensionDefinition,
) -> None:
    """Validate an individual query filter."""

    dimension = query_filter.dimension

    # Validate the requested operator
    if query_filter.operator not in definition.allowed_operators:

        raise SemanticValidationError(
            f"Operator '{query_filter.operator}' "
            f"is not allowed for dimension '{dimension}'."
        )

    # NULL operators do not require values
    if query_filter.operator in {
        "is_null",
        "is_not_null",
    }:
        return

    # Convert scalar values into a list for shared validation
    values = (
        query_filter.value
        if isinstance(query_filter.value, list)
        else [query_filter.value]
    )

    # Validate every filter value
    for value in values:

        if value is None:
            raise SemanticValidationError(
                "Filter value cannot be null."
            )

        validate_filter_value(
            dimension=dimension,
            value=value,
            definition=definition,
        )


def validate_query_plan(plan: QueryPlan) -> QueryPlan:
    """Validate a structured plan against the semantic catalog."""

    catalog = load_catalog()

    # ======================================
    # 1. VALIDATE METRIC
    # ======================================

    if plan.metric not in catalog.metrics:

        raise SemanticValidationError(
            f"Metric '{plan.metric}' is not approved."
        )

    if "rfm_segment" in plan.dimensions:
        if plan.metric != "unique_customers" or plan.dimensions != ["rfm_segment"] or plan.filters:
            raise SemanticValidationError(
                "RFM segments require unfiltered unique customers grouped only by segment."
            )

    if plan.metric in CUSTOMER_METRICS and (plan.dimensions or plan.filters):
        identities = [f for f in plan.filters if f.dimension == "customer"]
        other_filters = [f for f in plan.filters if f.dimension != "customer"]
        # A single country can scope the transaction lines used to rank net spend.
        country_ranking = (
            plan.metric == "customer_monetary_value"
            and len(other_filters) == 1
            and other_filters[0].dimension == "country"
            and other_filters[0].operator == "eq"
        )
        if not (
            plan.metric in PROFILE_METRICS
            and plan.dimensions == ["customer"]
            and identities == [QueryFilter(dimension="customer", operator="is_not_null")]
            and (not other_filters or country_ranking)
        ):
            raise SemanticValidationError(
                "Unsupported grouping or filter for a customer profile metric."
            )

    # ======================================
    # 2. VALIDATE GROUPING DIMENSIONS
    # ======================================

    for dimension in plan.dimensions:

        if dimension not in catalog.dimensions:

            raise SemanticValidationError(
                f"Dimension '{dimension}' is not approved."
            )

    # ======================================
    # 3. VALIDATE FILTER DIMENSIONS AND VALUES
    # ======================================

    for query_filter in plan.filters:

        definition = catalog.dimensions.get(
            query_filter.dimension
        )

        if definition is None:

            raise SemanticValidationError(
                f"Filter dimension "
                f"'{query_filter.dimension}' is not approved."
            )

        validate_semantic_filter(
            query_filter=query_filter,
            definition=definition,
        )

    # ======================================
    # 4. VALIDATE QUARTER GROUPING
    # ======================================

    if (
        "quarter" in plan.dimensions
        and "year" not in plan.dimensions
    ):

        raise SemanticValidationError(
            "Quarter grouping must include the year "
            "dimension."
        )

    # ======================================
    # 5. VALIDATE CUSTOMER GROUPING
    # ======================================

    if "customer" in plan.dimensions:

        customer_filters = [
            query_filter
            for query_filter in plan.filters
            if query_filter.dimension == "customer"
        ]

        if any(
            query_filter.operator == "is_null"
            for query_filter in customer_filters
        ):
            raise SemanticValidationError(
                "Customer grouping requires known "
                "customer identities."
            )

        has_known_customer_filter = any(
            query_filter.operator in {
                "is_not_null",
                "eq",
                "in",
            }
            for query_filter in customer_filters
        )

        if not has_known_customer_filter:

            raise SemanticValidationError(
                "Customer grouping requires an explicit "
                "filter for known customer identities."
            )

    # ======================================
    # 6. RETURN VALIDATED PLAN
    # ======================================

    return plan
