"""Prepare validated historical data for forecasting."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.schemas.analytics import (
    AdvancedAnalyticsResponse,
)

from app.schemas.forecast import ForecastRequest,ForecastModelScore,ForecastPoint,ForecastModelName,ForecastResult

from app.schemas.query_plan import QueryPlan

from app.services.insights_service import (
    get_complete_monthly_series,
    next_calendar_month,
    calculate_linear_trend,
)


MIN_TRAINING_MONTHS = 12

VALIDATION_MONTHS = 3

TEST_MONTHS = 3

MIN_HISTORY_MONTHS = (
    MIN_TRAINING_MONTHS
    + VALIDATION_MONTHS
    + TEST_MONTHS
)


MonthlyObservation = tuple[date, Decimal]


class ForecastPreparationError(ValueError):
    """Historical data cannot be prepared for forecasting."""

@dataclass(frozen=True)
class PreparedForecastData:
    """Chronologically partitioned forecast dataset."""

    metric_id: str

    unit: str

    history_end_exclusive: date

    horizon_months: int

    training: tuple[MonthlyObservation, ...]

    validation: tuple[MonthlyObservation, ...]

    testing: tuple[MonthlyObservation, ...]

    forecast_periods: tuple[date, ...]

    @property
    def history(
        self,
    ) -> tuple[MonthlyObservation, ...]:
        """Return the complete historical series."""

        return (
            self.training
            + self.validation
            + self.testing
        )
def build_forecast_history_plan(
    request: ForecastRequest,
    source_start_date: date,
    source_end_date: date,
) -> QueryPlan:
    """Build a deterministic monthly historical query."""

    if source_start_date > source_end_date:
        raise ForecastPreparationError(
            "Invalid source data coverage."
        )

    # Earliest complete calendar month.
    history_start = source_start_date.replace(
        day=1
    )

    if history_start < source_start_date:

        history_start = next_calendar_month(
            history_start
        )

    # Source end date is inclusive.
    source_end_exclusive = (
        source_end_date + timedelta(days=1)
    )

    # First day after the latest complete month.
    available_cutoff = (
        source_end_exclusive.replace(day=1)
    )

    history_end = (
        request.history_end_exclusive
        or available_cutoff
    )

    if history_end > available_cutoff:
        raise ForecastPreparationError(
            "Requested historical cutoff extends "
            "beyond the latest complete month."
        )

    if history_end <= history_start:
        raise ForecastPreparationError(
            "No complete historical period is available."
        )

    history_months = (
        (history_end.year - history_start.year) * 12
        + history_end.month
        - history_start.month
    )

    if history_months < MIN_HISTORY_MONTHS:

        raise ForecastPreparationError(
            f"At least {MIN_HISTORY_MONTHS} complete "
            f"months are required. "
            f"Only {history_months} are available."
        )

    return QueryPlan(
        metric=request.metric,
        dimensions=["month"],
        filters=[],
        start_date=history_start,
        end_date_exclusive=history_end,
        order_by="month",
        order_direction="asc",
        limit=None,
    )

def prepare_forecast_data(
    request: ForecastRequest,
    plan: QueryPlan,
    analytics: AdvancedAnalyticsResponse,
) -> PreparedForecastData:
    """Validate and partition historical monthly data."""

    if analytics.status != "success":
        raise ForecastPreparationError(
            "Historical query did not return "
            "successful analytical results."
        )

    expected_plan = build_forecast_history_plan(
        request=request,
        source_start_date=analytics.source_start_date,
        source_end_date=analytics.source_end_date,
    )

    if plan != expected_plan:
        raise ForecastPreparationError(
            "Historical query plan does not match "
            "the approved forecast request."
        )

    if analytics.metric_id != request.metric:
        raise ForecastPreparationError(
            "Historical metric does not match "
            "the forecast metric."
        )

    if analytics.dimensions != ["month"]:
        raise ForecastPreparationError(
            "Forecasting requires monthly observations."
        )

    if (
        analytics.start_date != plan.start_date
        or analytics.end_date_exclusive
        != plan.end_date_exclusive
    ):
        raise ForecastPreparationError(
            "Historical result dates do not match "
            "the approved query plan."
        )

    if analytics.has_more_rows:
        raise ForecastPreparationError(
            "Truncated historical results cannot "
            "be used for forecasting."
        )

    series = get_complete_monthly_series(
        analytics
    )

    if series is None:
        raise ForecastPreparationError(
            "Historical series contains missing, "
            "duplicate or invalid observations."
        )

    if len(series) < MIN_HISTORY_MONTHS:
        raise ForecastPreparationError(
            f"At least {MIN_HISTORY_MONTHS} complete "
            "monthly observations are required."
        )

    expected_last_month = (
        plan.end_date_exclusive
    )

    if next_calendar_month(
        series[-1][0]
    ) != expected_last_month:
        raise ForecastPreparationError(
            "Historical series does not end at "
            "the approved forecast cutoff."
        )

    observations = tuple(series)

    training_end = (
        len(observations)
        - VALIDATION_MONTHS
        - TEST_MONTHS
    )

    validation_end = (
        len(observations)
        - TEST_MONTHS
    )

    training = observations[:training_end]

    validation = observations[
        training_end:validation_end
    ]

    testing = observations[validation_end:]

    if len(training) < MIN_TRAINING_MONTHS:
        raise ForecastPreparationError(
            "Insufficient training observations."
        )

    forecast_periods: list[date] = []

    current_period = plan.end_date_exclusive

    for _ in range(request.horizon_months):

        forecast_periods.append(
            current_period
        )

        current_period = next_calendar_month(
            current_period
        )

    return PreparedForecastData(
        metric_id=analytics.metric_id,
        unit=analytics.unit,
        history_end_exclusive=plan.end_date_exclusive,
        horizon_months=request.horizon_months,
        training=training,
        validation=validation,
        testing=testing,
        forecast_periods=tuple(forecast_periods),
    )

FORECAST_MODELS: tuple[ForecastModelName, ...] = (
    "naive",
    "moving_average",
    "seasonal_naive",
    "linear_regression",
    "exponential_smoothing",
)

MOVING_AVERAGE_WINDOW = 3

SEASONAL_PERIOD = 12

SMOOTHING_ALPHA = Decimal("0.3")

def predict_values(
    model: ForecastModelName,
    values: list[Decimal],
    horizon: int,
    non_negative: bool = False,
) -> list[Decimal]:
    """Generate multi-step predictions from historical data."""

    if not values:
        raise ValueError(
            "Forecast history cannot be empty."
        )

    if not 1 <= horizon <= 3:
        raise ValueError(
            "Forecast horizon must be between "
            "one and three months."
        )

    if any(
        not value.is_finite()
        for value in values
    ):
        raise ValueError(
            "Forecast history contains invalid values."
        )

    predictions: list[Decimal]

    # Model 1: Naive forecasting
    if model == "naive":

        predictions = [
            values[-1]
            for _ in range(horizon)
        ]

    # Model 2: Recursive moving average
    elif model == "moving_average":

        if len(values) < MOVING_AVERAGE_WINDOW:
            raise ValueError(
                "Insufficient moving average history."
            )

        history = values.copy()

        predictions = []

        for _ in range(horizon):

            prediction = (
                sum(
                    history[-MOVING_AVERAGE_WINDOW:]
                )
                / Decimal(MOVING_AVERAGE_WINDOW)
            )

            if non_negative:
                prediction = max(
                    Decimal("0"),
                    prediction,
                )

            predictions.append(prediction)

            # Future steps use predictions, not actuals.
            history.append(prediction)

    # Model 3: Seasonal naive
    elif model == "seasonal_naive":

        if len(values) < SEASONAL_PERIOD:
            raise ValueError(
                "Seasonal naive requires at least "
                "12 historical months."
            )

        predictions = [
            values[
                len(values) - SEASONAL_PERIOD + index
            ]
            for index in range(horizon)
        ]

    # Model 4: Linear regression
    elif model == "linear_regression":

        slope, _ = calculate_linear_trend(
            values
        )

        n = Decimal(len(values))

        mean_x = Decimal(len(values) - 1) / 2

        mean_y = sum(values) / n

        intercept = mean_y - slope * mean_x

        predictions = [
            intercept
            + slope * Decimal(len(values) + index)
            for index in range(horizon)
        ]

    # Model 5: Simple exponential smoothing
    elif model == "exponential_smoothing":

        level = values[0]

        for value in values[1:]:

            level = (
                SMOOTHING_ALPHA * value
                + (Decimal("1") - SMOOTHING_ALPHA)
                * level
            )

        predictions = [
            level
            for _ in range(horizon)
        ]

    else:

        raise ValueError(
            f"Unsupported forecasting model: {model}"
        )

    # Gross sales cannot be negative under our metric
    # definition. Net revenue is not constrained here.
    if non_negative:

        predictions = [
            max(Decimal("0"), value)
            for value in predictions
        ]

    return predictions
def evaluate_predictions(
    model: ForecastModelName,
    actual: list[Decimal],
    predicted: list[Decimal],
) -> ForecastModelScore:
    """Evaluate forecast errors using MAE and RMSE."""

    if not actual or len(actual) != len(predicted):
        raise ValueError(
            "Actual and predicted values must have "
            "the same non-zero length."
        )

    if any(
        not value.is_finite()
        for value in actual + predicted
    ):
        raise ValueError(
            "Evaluation values must be finite."
        )

    errors = [
        actual_value - predicted_value
        for actual_value, predicted_value
        in zip(actual, predicted)
    ]

    n = Decimal(len(errors))

    mae = sum(abs(error) for error in errors) / n

    mse = sum(error ** 2 for error in errors) / n

    rmse = mse.sqrt()

    return ForecastModelScore(
        model=model,
        mae=mae,
        rmse=rmse,
    )

def generate_forecast(
    prepared: PreparedForecastData,
) -> ForecastResult:
    """
    Select a forecasting model using validation data,
    evaluate it on independent test data, and generate
    future predictions from the complete history.
    """

    training_values = [
        value
        for _, value in prepared.training
    ]

    validation_values = [
        value
        for _, value in prepared.validation
    ]

    testing_values = [
        value
        for _, value in prepared.testing
    ]

    non_negative = (
        prepared.metric_id == "gross_sales"
    )

    validation_scores: list[
        ForecastModelScore
    ] = []

    # 1. Evaluate every candidate on validation data.
    for model in FORECAST_MODELS:

        predictions = predict_values(
            model=model,
            values=training_values,
            horizon=len(validation_values),
            non_negative=non_negative,
        )

        score = evaluate_predictions(
            model=model,
            actual=validation_values,
            predicted=predictions,
        )

        validation_scores.append(score)

    # 2. Select the model with the lowest validation MAE.
    # RMSE is used as a secondary tie-breaker.
    validation_scores.sort(
        key=lambda score: (
            score.mae,
            score.rmse,
        )
    )

    selected_model = (
        validation_scores[0].model
    )

    # 3. Refit using training and validation observations.
    evaluation_history = (
        training_values + validation_values
    )

    test_predictions = predict_values(
        model=selected_model,
        values=evaluation_history,
        horizon=len(testing_values),
        non_negative=non_negative,
    )

    # 4. Independently evaluate the selected model.
    test_score = evaluate_predictions(
        model=selected_model,
        actual=testing_values,
        predicted=test_predictions,
    )

    test_points = [
        ForecastPoint(
            period=period,
            actual_value=actual,
            predicted_value=prediction.quantize(
                Decimal("0.01")
            ),
        )
        for (period, actual), prediction
        in zip(
            prepared.testing,
            test_predictions,
        )
    ]

    # 5. Refit using all historical observations.
    complete_history = [
        value
        for _, value in prepared.history
    ]

    future_predictions = predict_values(
        model=selected_model,
        values=complete_history,
        horizon=prepared.horizon_months,
        non_negative=non_negative,
    )

    forecast_points = [
        ForecastPoint(
            period=period,
            predicted_value=prediction.quantize(
                Decimal("0.01")
            ),
        )
        for period, prediction
        in zip(
            prepared.forecast_periods,
            future_predictions,
        )
    ]

    return ForecastResult(
        metric_id=prepared.metric_id,
        unit=prepared.unit,
        selected_model=selected_model,
        history_end_exclusive=(
            prepared.history_end_exclusive
        ),
        history_months=len(prepared.history),
        training_months=len(prepared.training),
        validation_months=len(prepared.validation),
        test_months=len(prepared.testing),
        horizon_months=prepared.horizon_months,
        validation_scores=validation_scores,
        test_score=test_score,
        test_predictions=test_points,
        forecast=forecast_points,
        warnings=[
            (
                "Forecasts originate from the historical "
                "dataset cutoff, not the current date."
            ),
            (
                "Model selection uses a small validation "
                "dataset. Generalization is uncertain."
            ),
            (
                "Inspect the independent test errors "
                "before relying on predictions."
            ),
            (
                "Forecasts are point estimates. "
                "Prediction intervals are not included."
            ),
        ],
    )