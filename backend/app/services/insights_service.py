from calendar import month_name
from decimal import Decimal, InvalidOperation
from app.schemas.analytics import (AdvancedAnalyticsResponse,BusinessInsight,)
from datetime import date,timedelta
from app.schemas.query_plan import QueryPlan
from statistics import mean, stdev, median
# ======================================
# Growth calculation
# ======================================
def calculate_growth(previous: Decimal,current: Decimal,) -> Decimal | None:
    if previous <= 0:
        return None
    return ((current - previous)/ previous) * Decimal("100")
# ======================================
# complete period extraction
# ======================================

def get_complete_periods(analytics: AdvancedAnalyticsResponse,) -> dict[int, tuple[str, Decimal]]:
    periods = {}
    monthly = analytics.dimensions == ["month"]
    dimension = "month" if monthly else "year"
    for row in analytics.rows:
        label = str(row.get(dimension))
        value = to_decimal(row.get(analytics.metric_id))
        if value is None:
            continue
        try:
            if monthly:
                period_start = date.fromisoformat(label + "-01")
                year = period_start.year
                month = period_start.month
                period_key = year * 12 + month - 1
                if month == 12:
                    period_end = date(year + 1, 1, 1)
                else:
                    period_end = date(year, month + 1, 1)
            else:
                year = int(label)
                period_key = year
                period_start = date(year, 1, 1)
                period_end = date(year + 1, 1, 1)
        except (ValueError, OverflowError):
            continue
        # Check requested query coverage
        if period_start < analytics.start_date:
            continue
        if period_end > analytics.end_date_exclusive:
            continue
        # Check historical dataset coverage
        if period_start < analytics.source_start_date:
            continue
        if (
            period_end - timedelta(days=1)
            > analytics.source_end_date):
            continue
        # Reject ambiguous duplicate periods
        if period_key in periods:
            return {}
        periods[period_key] = (label,value,)
    return periods
# ====================================
# period comparison 
# ====================================

def compare_periods(
    periods: dict[int, tuple[str, Decimal]],
    lag: int,
    title: str,
    unit: str,
) -> BusinessInsight | None:

    for current_key in sorted(
        periods,
        reverse=True,
    ):

        previous_key = current_key - lag

        if previous_key not in periods:
            continue

        current_label, current_value = (
            periods[current_key]
        )

        previous_label, previous_value = (
            periods[previous_key]
        )

        absolute_change = (
            current_value - previous_value
        )

        if absolute_change > 0:
            direction = "increased"

        elif absolute_change < 0:
            direction = "decreased"

        else:
            direction = "remained unchanged"

        # Compare percentage metrics using
        # percentage points.

        if unit == "percent":

            change_text = (
                f"{absolute_change:+,.2f} "
                "percentage points"
            )

        else:

            growth = calculate_growth(
                previous_value,
                current_value,
            )

            change_text = format_value(
                absolute_change,
                unit,
            )

            if growth is not None:

                change_text += (
                    f" ({growth:+.2f}%)"
                )

            else:

                change_text += (
                    " (percentage growth unavailable "
                    "because the baseline is "
                    "zero or negative)"
                )

        return BusinessInsight(
            insight_type="growth",
            title=title,
            description=(
                f"From {previous_label} "
                f"to {current_label}, "
                f"the metric {direction}. "
                f"Previous value: "
                f"{format_value(previous_value, unit)}. "
                f"Current value: "
                f"{format_value(current_value, unit)}. "
                f"Change: {change_text}."
            ),
        )

    return None

# ======================================
# generate growth insights
# ======================================

def generate_growth_insights(
    analytics: AdvancedAnalyticsResponse,
    plan: QueryPlan,
) -> list[BusinessInsight]:

    insights = []

    if analytics.status != "success":
        return insights

    # Support monthly and annual time series

    if analytics.dimensions not in (
        ["month"],
        ["year"],
    ):
        return insights

    # Do not analyze truncated time series

    if analytics.has_more_rows:
        return insights

    # Additional temporal filters may exclude
    # portions of an otherwise complete period.

    temporal_dimensions = {
        "date",
        "month",
        "quarter",
        "year",
    }

    if any(
        query_filter.dimension in temporal_dimensions
        for query_filter in plan.filters
    ):
        return insights

    periods = get_complete_periods(analytics)

    if analytics.dimensions == ["month"]:

        mom = compare_periods(
            periods=periods,
            lag=1,
            title="Latest available month-over-month change",
            unit=analytics.unit,
        )

        if mom is not None:
            insights.append(mom)

        yoy = compare_periods(
            periods=periods,
            lag=12,
            title="Latest available year-over-year change",
            unit=analytics.unit,
        )

        if yoy is not None:
            insights.append(yoy)

    else:

        yoy = compare_periods(
            periods=periods,
            lag=1,
            title="Latest available annual growth",
            unit=analytics.unit,
        )

        if yoy is not None:
            insights.append(yoy)

    if not insights:

        insights.append(
            BusinessInsight(
                insight_type="growth",
                title="Growth analysis unavailable",
                description=(
                    "Insufficient comparable complete "
                    "calendar periods are available "
                    "in the returned results."
                ),
            )
        )

    return insights

# ======================================
# NUMERIC CONVERSION
# ======================================

def to_decimal(value) -> Decimal | None:

    if value is None:
        return None

    try:

        number = Decimal(str(value))

        return number if number.is_finite() else None

    except (InvalidOperation, ValueError):

        return None


# ======================================
# VALUE FORMATTING
# ======================================

def format_value(
    value: Decimal,
    unit: str,
) -> str:

    if unit == "GBP":
        return f"£{value:,.2f}"

    if unit == "percent":
        return f"{value:,.2f}%"

    if unit in {"orders", "customers", "units"}:
        return f"{value:,.0f}"

    return f"{value:,.2f} {unit}"


# ======================================
# DIMENSION LABEL
# ======================================

def get_row_label(
    row: dict,
    dimensions: list[str],
) -> str:

    return " | ".join(
        str(row[dimension])
        if row.get(dimension) is not None
        else "Unknown"
        for dimension in dimensions
    )


# ======================================
# BUSINESS INSIGHTS ENGINE
# ======================================

def generate_insights(
    analytics: AdvancedAnalyticsResponse,
) -> list[BusinessInsight]:

    insights: list[BusinessInsight] = []

    metric_id = analytics.metric_id
    metric_name = analytics.metric_name

    valid_rows = []

    for row in analytics.rows:

        value = to_decimal(row.get(metric_id))

        if value is not None:
            valid_rows.append((row, value))

    # ==================================
    # 1. SCALAR INSIGHTS
    # ==================================

    if (
        analytics.status == "success"
        and not analytics.dimensions
        and valid_rows
    ):

        _, value = valid_rows[0]

        insights.append(
            BusinessInsight(
                insight_type="summary",
                title=f"{metric_name} summary",
                description=(
                    f"{metric_name} was "
                    f"{format_value(value, analytics.unit)} "
                    "for the selected query scope."
                ),
            )
        )

    # ==================================
    # 2. GROUPED INSIGHTS
    # ==================================

    elif (
        analytics.status == "success"
        and analytics.dimensions
        and valid_rows
    ):

        insights.append(
            BusinessInsight(
                insight_type="summary",
                title="Analytical observations",
                description=(
                    f"The query returned "
                    f"{analytics.row_count} groups, "
                    f"with {len(valid_rows)} "
                    "valid numeric observations."
                ),
            )
        )

        if len(valid_rows) >= 2:

            highest_row, highest_value = max(
                valid_rows,
                key=lambda item: item[1],
            )

            lowest_row, lowest_value = min(
                valid_rows,
                key=lambda item: item[1],
            )

            highest_label = get_row_label(
                highest_row,
                analytics.dimensions,
            )

            lowest_label = get_row_label(
                lowest_row,
                analytics.dimensions,
            )

            highest_ties = sum(
                value == highest_value
                for _, value in valid_rows
            )

            lowest_ties = sum(
                value == lowest_value
                for _, value in valid_rows
            )

            insights.append(
                BusinessInsight(
                    insight_type="highest",
                    title=f"Highest {metric_name}",
                    description=(
                        f"{highest_label}: "
                        f"{format_value(highest_value, analytics.unit)}. "
                        "Highest among returned groups. "
                        f"Groups sharing this value: {highest_ties}."
                    ),
                )
            )

            insights.append(
                BusinessInsight(
                    insight_type="lowest",
                    title=f"Lowest {metric_name}",
                    description=(
                        f"{lowest_label}: "
                        f"{format_value(lowest_value, analytics.unit)}. "
                        "Lowest among returned groups. "
                        f"Groups sharing this value: {lowest_ties}."
                    ),
                )
            )

    # ==================================
    # 3. COVERAGE WARNING
    # ==================================

    if analytics.coverage_warning:

        insights.append(
            BusinessInsight(
                insight_type="coverage",
                title="Historical data coverage",
                description=(
                    f"{analytics.coverage_warning} "
                    "Available data covers "
                    f"{analytics.source_start_date} to "
                    f"{analytics.source_end_date}."
                ),
            )
        )

    # ==================================
    # 4. TRUNCATION WARNING
    # ==================================

    if analytics.has_more_rows:

        insights.append(
            BusinessInsight(
                insight_type="truncation",
                title="Partial result set",
                description=(
                    f"Only {analytics.row_count} groups "
                    "are displayed. Additional matching "
                    "groups exist. Insights describe "
                    "the returned results only."
                ),
            )
        )

    return insights

def next_calendar_month(value: date) -> date:
    """Return the first day of the following month."""

    if value.month == 12:
        return date(value.year + 1, 1, 1)

    return date(value.year, value.month + 1, 1)


def get_complete_monthly_series(
    analytics: AdvancedAnalyticsResponse,
) -> list[tuple[date, Decimal]] | None:
    """Extract consecutive, complete monthly observations."""

    if analytics.dimensions != ["month"]:
        return None

    if analytics.has_more_rows:
        return None

    coverage_start = max(
        analytics.start_date,
        analytics.source_start_date,
    )

    coverage_end = min(
        analytics.end_date_exclusive,
        analytics.source_end_date + timedelta(days=1),
    )

    # Calculate the expected complete calendar months.
    current_month = coverage_start.replace(day=1)

    if current_month < coverage_start:
        current_month = next_calendar_month(
            current_month
        )

    expected_months: list[date] = []

    while next_calendar_month(
        current_month
    ) <= coverage_end:

        expected_months.append(current_month)

        current_month = next_calendar_month(
            current_month
        )

    expected_set = set(expected_months)

    observations: dict[date, Decimal] = {}

    for row in analytics.rows:

        raw_month = row.get("month")

        if not isinstance(raw_month, str):
            return None

        try:
            period = date.fromisoformat(
                f"{raw_month}-01"
            )

        except ValueError:
            return None

        # Ignore partial months at coverage boundaries.
        if period not in expected_set:
            continue

        # Reject duplicate observations.
        if period in observations:
            return None

        raw_value = row.get(
            analytics.metric_id
        )

        if raw_value is None:
            return None

        try:
            value = Decimal(str(raw_value))

        except (InvalidOperation, ValueError):
            return None

        if not value.is_finite():
            return None

        observations[period] = value

    # Do not silently replace missing months with zero.
    if set(observations) != expected_set:
        return None

    return [
        (period, observations[period])
        for period in expected_months
    ]

def calculate_linear_trend(
    values: list[Decimal],
) -> tuple[Decimal, Decimal | None]:
    """Calculate regression slope and coefficient of determination."""

    if len(values) < 3:
        raise ValueError(
            "At least three observations are required."
        )

    n = Decimal(len(values))

    x = [
        Decimal(i)
        for i in range(len(values))
    ]

    mean_x = sum(x) / n
    mean_y = sum(values) / n

    numerator = sum(
        (xi - mean_x) * (yi - mean_y)
        for xi, yi in zip(x, values)
    )

    denominator = sum(
        (xi - mean_x) ** 2
        for xi in x
    )

    slope = numerator / denominator

    intercept = mean_y - slope * mean_x

    predictions = [
        intercept + slope * xi
        for xi in x
    ]

    residual_sum_squares = sum(
        (actual - predicted) ** 2
        for actual, predicted
        in zip(values, predictions)
    )

    total_sum_squares = sum(
        (actual - mean_y) ** 2
        for actual in values
    )

    # R-squared is undefined for constant observations.
    if total_sum_squares == 0:
        return slope, None

    r_squared = (
        Decimal("1")
        - residual_sum_squares / total_sum_squares
    )

    r_squared = max(
        Decimal("0"),
        min(Decimal("1"), r_squared),
    )

    return slope, r_squared


def format_trend_value(
    value: Decimal,
    unit: str,
) -> str:
    """Format trend calculations for business users."""

    if unit == "GBP":
        return f"£{value:,.2f}"

    if unit == "%":
        return f"{value:,.2f}%"

    return f"{value:,.2f} {unit}".strip()


def generate_seasonality_insight(
    series: list[tuple[date, Decimal]],
    metric_name: str,
) -> BusinessInsight:
    """Check for recurring peak months across annual cycles."""

    cycle_count = len(series) // 12

    if cycle_count < 2:
        return BusinessInsight(
            insight_type="seasonality",
            title="Seasonality analysis unavailable",
            description=(
                f"Only {len(series)} consecutive complete "
                "months are available. At least 24 months "
                "are required for preliminary annual "
                "seasonality analysis."
            ),
        )

    # Use the latest complete 12-month cycles.
    usable_series = series[-cycle_count * 12:]

    peak_month_sets: list[set[int]] = []

    for index in range(0, len(usable_series), 12):

        cycle = usable_series[index:index + 12]

        highest_value = max(
            value
            for _, value in cycle
        )

        peak_months = {
            period.month
            for period, value in cycle
            if value == highest_value
        }

        peak_month_sets.append(peak_months)

    recurring_peaks = set.intersection(
        *peak_month_sets
    )

    if not recurring_peaks:
        return BusinessInsight(
            insight_type="seasonality",
            title="No consistent seasonal peak identified",
            description=(
                "No common peak month was identified "
                f"across {cycle_count} complete annual "
                "cycles. Other seasonal patterns may exist."
            ),
        )

    months = ", ".join(
        month_name[month]
        for month in sorted(recurring_peaks)
    )

    return BusinessInsight(
        insight_type="seasonality",
        title="Potential recurring seasonal peak",
        description=(
            f"{months} appeared as a peak month for "
            f"{metric_name} across {cycle_count} annual "
            "cycles. This is exploratory evidence, not "
            "statistical confirmation of seasonality."
        ),
    )
def generate_trend_insights(
    analytics: AdvancedAnalyticsResponse,
    plan: QueryPlan,
) -> list[BusinessInsight]:
    """Generate deterministic monthly time-series insights."""

    if analytics.status != "success":
        return []

    if analytics.dimensions != ["month"]:
        return []

    # Temporal filters may create incomplete or
    # non-comparable monthly periods.
    temporal_dimensions = {
        "date",
        "month",
        "quarter",
        "year",
    }

    if any(
        item.dimension in temporal_dimensions
        for item in plan.filters
    ):
        return []

    series = get_complete_monthly_series(
        analytics
    )

    if series is None or len(series) < 3:
        return [
            BusinessInsight(
                insight_type="trend",
                title="Trend analysis unavailable",
                description=(
                    "At least three consecutive complete "
                    "monthly observations are required. "
                    "Missing, invalid or truncated results "
                    "cannot be used."
                ),
            )
        ]

    insights: list[BusinessInsight] = []

    values = [
        value
        for _, value in series
    ]

    metric_name = analytics.metric_name
    unit = analytics.unit

    slope, r_squared = calculate_linear_trend(
        values
    )

    if slope > 0:
        direction = "increasing"

    elif slope < 0:
        direction = "decreasing"

    else:
        direction = "flat"

    first_period = series[0][0].strftime("%Y-%m")
    last_period = series[-1][0].strftime("%Y-%m")

    fit_description = (
        f"R²: {r_squared:.3f}."
        if r_squared is not None
        else "R² is undefined because the values are constant."
    )

    # 1. Overall fitted trend
    insights.append(
        BusinessInsight(
            insight_type="trend",
            title=f"{metric_name} trend",
            description=(
                f"The fitted linear trend is {direction} "
                f"across {len(values)} complete months "
                f"from {first_period} to {last_period}. "
                f"Estimated monthly change: "
                f"{format_trend_value(slope, unit)}. "
                f"{fit_description} "
                "This describes historical observations, "
                "not a forecast."
            ),
        )
    )

    # 2. Latest three-month moving average
    moving_average = (
        sum(values[-3:]) / Decimal("3")
    )

    average_start = series[-3][0].strftime(
        "%Y-%m"
    )

    insights.append(
        BusinessInsight(
            insight_type="trend",
            title="Latest three-month moving average",
            description=(
                f"Average monthly {metric_name} from "
                f"{average_start} to {last_period}: "
                f"{format_trend_value(moving_average, unit)}."
            ),
        )
    )

    # 3. Highest and lowest complete periods
    highest_value = max(values)
    lowest_value = min(values)

    highest_periods = ", ".join(
        period.strftime("%Y-%m")
        for period, value in series
        if value == highest_value
    )

    lowest_periods = ", ".join(
        period.strftime("%Y-%m")
        for period, value in series
        if value == lowest_value
    )

    insights.append(
        BusinessInsight(
            insight_type="trend",
            title="Highest and lowest complete months",
            description=(
                f"Highest: {highest_periods} — "
                f"{format_trend_value(highest_value, unit)}. "
                f"Lowest: {lowest_periods} — "
                f"{format_trend_value(lowest_value, unit)}. "
                "Incomplete calendar months are excluded."
            ),
        )
    )

    # 4. Preliminary seasonality
    insights.append(
        generate_seasonality_insight(
            series,
            metric_name,
        )
    )

    return insights

def detect_anomalous_changes(
    series: list[tuple[date, Decimal]],
    lag: int,
) -> tuple[
    list[tuple[date, Decimal, Decimal, Decimal]],
    int,
    int,
]:
    """
    Detect unusual metric changes using a rolling
    median and median absolute deviation.

    Returns:
        Anomaly candidates containing:
        (period, change, baseline median, modified z-score),
        number of scored observations,
        number of skipped zero-MAD observations.
    """

    if lag not in (1, 12):
        raise ValueError(
            "Anomaly comparison lag must be 1 or 12."
        )

    minimum_baseline = 6
    maximum_baseline = 12

    threshold = Decimal("3.5")
    scaling_factor = Decimal("0.6745")

    changes: list[tuple[date, Decimal]] = []

    for index in range(lag, len(series)):

        period, current_value = series[index]

        previous_value = series[index - lag][1]

        change = current_value - previous_value

        changes.append(
            (period, change)
        )

    anomalies: list[
        tuple[date, Decimal, Decimal, Decimal]
    ] = []

    evaluated_count = 0
    skipped_count = 0

    for index in range(
        minimum_baseline,
        len(changes),
    ):

        period, current_change = changes[index]

        # Use only observations before the current period.
        baseline_start = max(
            0,
            index - maximum_baseline,
        )

        baseline = [
            value
            for _, value
            in changes[baseline_start:index]
        ]

        baseline_median = median(baseline)

        deviations = [
            abs(value - baseline_median)
            for value in baseline
        ]

        mad = median(deviations)

        # A zero MAD cannot provide a valid modified Z-score.
        if mad == 0:
            skipped_count += 1
            continue

        modified_z_score = (
            scaling_factor
            * (current_change - baseline_median)
            / mad
        )

        evaluated_count += 1

        if abs(modified_z_score) >= threshold:

            anomalies.append(
                (
                    period,
                    current_change,
                    baseline_median,
                    modified_z_score,
                )
            )

    return (
        anomalies,
        evaluated_count,
        skipped_count,
    )

def format_anomaly_change(
    value: Decimal,
    unit: str,
) -> str:
    """Format changes using appropriate metric units."""

    if unit.strip().lower() in {
        "%",
        "percent",
        "percentage",
    }:
        return f"{value:,.2f} percentage points"

    return format_trend_value(
        value,
        unit,
    )


def generate_anomaly_insights(
    analytics: AdvancedAnalyticsResponse,
    plan: QueryPlan,
) -> list[BusinessInsight]:
    """Generate cautious monthly anomaly insights."""

    if analytics.status != "success":
        return []

    if analytics.dimensions != ["month"]:
        return []

    temporal_dimensions = {
        "date",
        "month",
        "quarter",
        "year",
    }

    if any(
        item.dimension in temporal_dimensions
        for item in plan.filters
    ):
        return []

    # Reuse the complete-month helper from Phase 14.3.
    series = get_complete_monthly_series(
        analytics
    )

    if series is None or len(series) < 8:
        return [
            BusinessInsight(
                insight_type="anomaly",
                title="Anomaly analysis unavailable",
                description=(
                    "At least eight consecutive complete "
                    "months are required. Missing, invalid "
                    "or truncated observations cannot "
                    "be used."
                ),
            )
        ]

    # 12-month lag + 6 baseline changes + 1 observation.
    if len(series) >= 19:

        lag = 12

        method_description = (
            "year-over-year changes"
        )

        limitation = (
            "Same-calendar-month comparisons reduce "
            "annual seasonal effects but do not "
            "eliminate them."
        )

    else:

        lag = 1

        method_description = (
            "month-over-month changes"
        )

        limitation = (
            "The analysis is not seasonally adjusted. "
            "Ordinary seasonal changes may be flagged."
        )

    (
        anomalies,
        evaluated_count,
        skipped_count,
    ) = detect_anomalous_changes(
        series,
        lag,
    )

    insights: list[BusinessInsight] = []

    # No observation could be scored reliably.
    if evaluated_count == 0:

        return [
            BusinessInsight(
                insight_type="anomaly",
                title="Anomaly analysis unavailable",
                description=(
                    "No observations could be scored "
                    "because the historical baseline "
                    "had zero median absolute deviation."
                ),
            )
        ]

    # Rank candidates by absolute statistical deviation.
    ranked_anomalies = sorted(
        anomalies,
        key=lambda item: abs(item[3]),
        reverse=True,
    )

    # Bound the number of insights returned to the user.
    displayed_anomalies = ranked_anomalies[:5]

    insights.append(
        BusinessInsight(
            insight_type="anomaly",
            title="Anomaly detection summary",
            description=(
                f"Evaluated {evaluated_count} observations "
                f"using {method_description}. "
                f"Identified {len(anomalies)} potential "
                "anomalies using a modified Z-score "
                "threshold of 3.5. "
                f"Showing {len(displayed_anomalies)} "
                "candidates. "
                f"Skipped {skipped_count} observations "
                "with zero baseline MAD. "
                f"{limitation}"
            ),
        )
    )

    for (
        period,
        change,
        baseline_median,
        score,
    ) in displayed_anomalies:

        period_label = period.strftime(
            "%Y-%m"
        )

        direction = (
            "unusually high"
            if score > 0
            else "unusually low"
        )

        insights.append(
            BusinessInsight(
                insight_type="anomaly",
                title=(
                    f"Potential anomaly: {period_label}"
                ),
                description=(
                    f"{analytics.metric_name} recorded "
                    f"an {direction} change relative to "
                    "its historical baseline. "
                    "Observed change: "
                    f"{format_anomaly_change(change, analytics.unit)}. "
                    "Baseline median change: "
                    f"{format_anomaly_change(baseline_median, analytics.unit)}. "
                    f"Modified Z-score: {score:.2f}. "
                    "Further investigation is required "
                    "to establish the cause."
                ),
            )
        )

    return insights