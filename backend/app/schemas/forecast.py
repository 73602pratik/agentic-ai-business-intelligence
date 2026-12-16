"""Request schemas for business metric forecasting."""
from decimal import Decimal
from datetime import date
from typing import Literal
from pydantic import (BaseModel,ConfigDict,Field,model_validator,)

class ForecastRequest(BaseModel):
    """Validated request for monthly forecasting."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,)
    metric: Literal["net_revenue","gross_sales",] = "net_revenue"
    horizon_months: int = Field(
        default=3,
        ge=1,
        le=3,
        strict=True,
        description=(
            "Number of future calendar months "
            "to forecast."),)
    history_end_exclusive: date | None = Field(
        default=None,
        description=(
            "Exclusive historical cutoff date. "
            "Must be the first day of a calendar month. "
            "When omitted, use the latest complete "
            "month available in the dataset."),)
    @model_validator(mode="after")
    def validate_history_cutoff(self,) -> "ForecastRequest":
        """Ensure the cutoff defines complete months."""
        if (
            self.history_end_exclusive is not None
            and self.history_end_exclusive.day != 1):
            raise ValueError(
                "Historical cutoff must be the "
                "first day of a calendar month.")
        return self

ForecastModelName = Literal[
    "naive",
    "moving_average",
    "seasonal_naive",
    "linear_regression",
    "exponential_smoothing",
]


class ForecastModelScore(BaseModel):
    """Model evaluation metrics."""

    model: ForecastModelName

    mae: Decimal = Field(ge=0)

    rmse: Decimal = Field(ge=0)


class ForecastPoint(BaseModel):
    """Prediction for one calendar month."""

    period: date

    predicted_value: Decimal

    actual_value: Decimal | None = None


class ForecastResult(BaseModel):
    """Structured forecasting and evaluation results."""

    status: Literal["success"] = "success"

    metric_id: str

    unit: str

    selected_model: ForecastModelName

    history_end_exclusive: date

    history_months: int

    training_months: int

    validation_months: int

    test_months: int

    horizon_months: int

    validation_scores: list[ForecastModelScore]

    test_score: ForecastModelScore

    test_predictions: list[ForecastPoint]

    forecast: list[ForecastPoint]

    warnings: list[str] = Field(
        default_factory=list
    )

class ForecastPlanningDecision(BaseModel):
    """Validated interpretation of a forecasting question."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    status: Literal[
        "forecast",
        "clarification",
        "unsupported",
    ]

    request: ForecastRequest | None

    message: str | None = Field(
        min_length=1,
        max_length=500,
    )

    @model_validator(mode="after")
    def validate_decision(
        self,
    ) -> "ForecastPlanningDecision":
        """Validate consistency of the forecasting decision."""

        if self.status == "forecast":

            if self.request is None:
                raise ValueError(
                    "Forecast decisions require "
                    "a validated forecast request."
                )

            if self.message is not None:
                raise ValueError(
                    "Forecast decisions must have "
                    "a null message."
                )

            required_fields = {
                "metric",
                "horizon_months",
                "history_end_exclusive",
            }

            if not required_fields.issubset(
                self.request.model_fields_set
            ):
                raise ValueError(
                    "All forecast request fields "
                    "must be explicitly provided."
                )

        else:

            if self.request is not None:
                raise ValueError(
                    "Non-forecast decisions must "
                    "have a null request."
                )

            if not self.message:
                raise ValueError(
                    "Non-forecast decisions require "
                    "an explanatory message."
                )

        return self