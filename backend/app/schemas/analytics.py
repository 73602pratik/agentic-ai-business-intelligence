
"""Request and response schemas for business analytics."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from app.schemas.query_plan import QueryPlanningDecision
from pydantic import BaseModel, ConfigDict, Field, model_validator
from uuid import UUID
from app.schemas.forecast import ForecastPlanningDecision, ForecastResult

class AnalyticsRequest(BaseModel):
    """Incoming business analytics request."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    metric: str = Field(
        min_length=1,
        max_length=100,
        examples=["net_revenue"],
        description="Approved business metric identifier.",
    )

    start_date: date = Field(
        examples=["2011-01-01"],
        description="Inclusive start date.",
    )

    end_date_exclusive: date = Field(
        examples=["2012-01-01"],
        description="Exclusive end date.",
    )

    @model_validator(mode="after")
    def validate_date_range(self) -> "AnalyticsRequest":
        """Validate the requested analytical period."""

        if self.start_date >= self.end_date_exclusive:
            raise ValueError(
                "End date must be after start date."
            )

        return self


class MetricInfo(BaseModel):
    """Information about an available business metric."""

    metric_id: str
    name: str
    domain: str
    description: str
    unit: str


class AnalyticsResponse(BaseModel):
    """Structured response containing analytical results."""

    status: Literal["success", "no_data"]

    # Business metric information
    metric_id: str
    metric_name: str
    description: str

    # Analytical result
    value: Decimal | int | None
    unit: str

    # Requested period
    start_date: date
    end_date_exclusive: date

    # Query information
    matched_records: int = Field(ge=0)
    sql: str

    # Historical data coverage
    source_start_date: date
    source_end_date: date

    coverage_warning: str | None = None



class ChatRequest(BaseModel):
    """Natural-language business question."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )
    question: str = Field(
        min_length=1,
        max_length=2000,
        examples=[
            "What was our revenue in 2011?"
        ],
    )
    conversation_id: UUID | None = None
    client_request_id: UUID | None = Field(
        default=None,
        description="Reuse this ID to retry the same question in a saved conversation.",
    )

    @model_validator(mode="after")
    def validate_retry_scope(self) -> "ChatRequest":
        if self.client_request_id is not None and self.conversation_id is None:
            raise ValueError("client_request_id requires a conversation_id.")
        return self



class AnalyticsIntent(BaseModel):
    """Validated interpretation of a business question."""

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

    metric: str | None = Field(
        min_length=1,
        max_length=100,
    )

    start_date: date | None

    end_date_exclusive: date | None

    message: str | None = Field(
        min_length=1,
        max_length=500,
    )

    @model_validator(mode="after")
    def validate_intent(self) -> "AnalyticsIntent":
        """Validate consistency between intent fields."""

        if self.status == "query":

            if self.message is not None:
                raise ValueError(
                    "Query intent must have a null message."
                )

            # Reuse existing AnalyticsRequest validation
            self.to_analytics_request()

        else:

            if (
                self.metric is not None
                or self.start_date is not None
                or self.end_date_exclusive is not None
            ):
                raise ValueError(
                    "Non-query intents must have null "
                    "metric and date fields."
                )

            if not self.message:
                raise ValueError(
                    "Non-query intents require a message."
                )

        return self

    def to_analytics_request(self) -> AnalyticsRequest:
        """Convert a query intent into an analytics request."""

        if self.status != "query":
            raise ValueError(
                "Only query intents can be executed."
            )

        return AnalyticsRequest.model_validate(
            self.model_dump(
                include={
                    "metric",
                    "start_date",
                    "end_date_exclusive",
                }
            )
        )

class BusinessInsight(BaseModel):
    model_config = ConfigDict(extra="forbid")
    insight_type: Literal["summary","highest","lowest","coverage","truncation","growth","trend","seasonality","anomaly"]
    title: str
    description: str
class BusinessRecommendation(BaseModel):
    """Evidence-based recommendation for business users."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    category: Literal[
        "data_quality",
        "diagnostic",
        "planning",
        "forecast_validation",
    ]

    priority: Literal[
        "high",
        "medium",
        "low",
    ]

    title: str = Field(
        min_length=1,
        max_length=150,
    )

    action: str = Field(
        min_length=1,
        max_length=1000,
    )

    evidence: str = Field(
        min_length=1,
        max_length=1000,
    )
class ChatResponse(BaseModel):
    """Response from the advanced multi-agent BI assistant."""
    model_config = ConfigDict(extra="forbid")
    status: Literal["success","no_data","clarification","unsupported",]
    question: str
    answer: str
    selected_agent: Literal["sales","customer","product","forecast","unsupported",]
    routing_reason: str
    planning_decision: QueryPlanningDecision
    analytics: AdvancedAnalyticsResponse | None = None
    cache_hit: bool = False
    cache_age_seconds: float | None = Field(default=None,ge=0,)
    conversation_id: UUID | None = None
    message_id: UUID | None = None
    client_request_id: UUID | None = None
    resolved_question: str | None = None
    insights: list[BusinessInsight] = Field(default_factory=list)
    forecast_decision: ForecastPlanningDecision | None = None
    forecast: ForecastResult | None = None
    recommendations: list[BusinessRecommendation] = Field(default_factory=list)


class SupervisorDecision(BaseModel):
    """Validated routing decision from the supervisor."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    selected_agent: Literal[
        "sales",
        "customer",
        "product",
        "forecast",
        "unsupported",
    ]

    routing_reason: str = Field(
        min_length=1,
        max_length=300,
    )


# ==========================================
# ADVANCED ANALYTICAL RESPONSE
# ==========================================

AnalyticsCell = str | int | float | Decimal | None


class AdvancedAnalyticsResponse(BaseModel):
    """Result of an advanced analytical SQL query."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success", "no_data"]

    # Business metadata
    metric_id: str
    metric_name: str
    description: str
    unit: str

    # Analytical dimensions
    dimensions: list[str]

    # Dynamic result table
    columns: list[str]
    rows: list[dict[str, AnalyticsCell]]

    row_count: int = Field(ge=0)

    # Result limits
    result_limit: int = Field(ge=1)
    row_limit_reached: bool = False
    has_more_rows: bool

    # Requested period
    start_date: date
    end_date_exclusive: date

    # Dataset coverage
    source_start_date: date
    source_end_date: date

    coverage_warning: str | None = None

    # SQL metadata
    sql: str

    execution_time_ms: float = Field(ge=0)
