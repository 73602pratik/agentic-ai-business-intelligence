
"""Structured query plans for advanced business analytics."""

from datetime import date
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


# ==========================================
# 1. QUERY ENGINE CONSTRAINTS
# ==========================================

DEFAULT_ROW_LIMIT = 100
MAX_ROW_LIMIT = 500

Identifier = Annotated[
    str,
    Field(
        min_length=1,
        max_length=100,
        pattern=r"^[a-z][a-z0-9_]*$",
    ),
]

FilterValue = Annotated[
    str,
    Field(min_length=1, max_length=250),
] | int


# ==========================================
# 2. SUPPORTED FILTER OPERATORS
# ==========================================

FilterOperator = Literal[
    "eq",
    "ne",
    "gt",
    "gte",
    "lt",
    "lte",
    "in",
    "not_in",
    "is_null",
    "is_not_null",
]


# ==========================================
# 3. QUERY FILTER SCHEMA
# ==========================================

class QueryFilter(BaseModel):
    """A validated dimension-level filter."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    dimension: Identifier

    operator: FilterOperator

    value: (
        FilterValue
        | list[FilterValue]
        | None
    ) = None

    @model_validator(mode="after")
    def validate_filter(self) -> "QueryFilter":
        """Validate values according to the operator."""

        # NULL operators must not contain values
        if self.operator in {
            "is_null",
            "is_not_null",
        }:

            if self.value is not None:
                raise ValueError(
                    "NULL operators cannot have a value."
                )

        # IN operators require a non-empty list
        elif self.operator in {"in", "not_in"}:

            if not isinstance(self.value, list):
                raise ValueError(
                    "IN operators require a list of values."
                )

            if not 1 <= len(self.value) <= 50:
                raise ValueError(
                    "Filter lists must contain 1 to 50 values."
                )

        # Comparison operators require a scalar value
        else:

            if (
                self.value is None
                or isinstance(self.value, list)
            ):
                raise ValueError(
                    "Comparison operators require "
                    "a single value."
                )

        return self


# ==========================================
# 4. STRUCTURED QUERY PLAN
# ==========================================

class QueryPlan(BaseModel):
    """Validated plan for a business analytics query."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    # Business metric
    metric: Identifier

    # Grouping dimensions
    dimensions: list[Identifier] = Field(
        default_factory=list,
        max_length=4,
    )

    # Filtering conditions
    filters: list[QueryFilter] = Field(
        default_factory=list,
        max_length=10,
    )

    # Historical period
    start_date: date

    end_date_exclusive: date

    # Sorting configuration
    order_by: Identifier | None = None

    order_direction: Literal[
        "asc",
        "desc",
    ] | None = None

    # Result row limit
    limit: int | None = Field(
        default=None,
        ge=1,
        le=MAX_ROW_LIMIT,
    )

    # ======================================
    # 5. CROSS-FIELD VALIDATION
    # ======================================

    @model_validator(mode="after")
    def validate_plan(self) -> "QueryPlan":
        """Validate query plan consistency."""

        # Validate the date range
        if self.start_date >= self.end_date_exclusive:
            raise ValueError(
                "End date must be after start date."
            )

        # Prevent duplicate grouping dimensions
        if len(self.dimensions) != len(set(self.dimensions)):
            raise ValueError(
                "Duplicate dimensions are not allowed."
            )

        # Prevent metric and dimension alias conflicts
        if self.metric in self.dimensions:
            raise ValueError(
                "Metric cannot also be a dimension."
            )

        # Sorting field and direction must occur together
        if (self.order_by is None) != (
            self.order_direction is None
        ):
            raise ValueError(
                "order_by and order_direction "
                "must be provided together."
            )

        # Sorting must reference a selected output field
        allowed_sort_fields = {
            self.metric,
            *self.dimensions,
        }

        if (
            self.order_by is not None
            and self.order_by not in allowed_sort_fields
        ):
            raise ValueError(
                "Sorting field must be a selected "
                "metric or dimension."
            )

        # Scalar queries do not require sorting or limits
        if not self.dimensions:

            if self.order_by is not None or self.limit is not None:
                raise ValueError(
                    "Scalar queries do not require "
                    "sorting or row limits."
                )

        # Explicit limits require deterministic sorting
        if self.limit is not None and self.order_by is None:
            raise ValueError(
                "An explicit limit requires sorting."
            )

        return self

    @property
    def is_grouped(self) -> bool:
        """Determine whether grouping is required."""

        return bool(self.dimensions)

    @property
    def effective_limit(self) -> int:
        """Return the maximum number of result rows."""

        if not self.is_grouped:
            return 1

        return (
            self.limit
            if self.limit is not None
            else DEFAULT_ROW_LIMIT
        )
    @property
    def fetch_limit(self) -> int:

        if not self.is_grouped:
            return 1

        return self.effective_limit + 1
# ==========================================
# LLM QUERY PLANNING RESPONSE
# ==========================================

class QueryPlanningDecision(BaseModel):
    """Validated response from the LLM query planner."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    status: Literal[
        "query",
        "clarification",
        "unsupported",
    ]

    plan: QueryPlan | None

    message: str | None = Field(
        min_length=1,
        max_length=500,
    )

    @model_validator(mode="after")
    def validate_decision(self) -> "QueryPlanningDecision":

        if self.status == "query":

            if self.plan is None:
                raise ValueError(
                    "Query status requires a query plan."
                )

            if self.message is not None:
                raise ValueError(
                    "Query status requires a null message."
                )

        else:

            if self.plan is not None:
                raise ValueError(
                    "Non-query status requires a null plan."
                )

            if not self.message:
                raise ValueError(
                    "A clarification or explanation is required."
                )

        return self
