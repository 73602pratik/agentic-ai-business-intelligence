"""Generate evidence-based business recommendations."""

from app.schemas.analytics import (
    AdvancedAnalyticsResponse,
    BusinessInsight,
    BusinessRecommendation,
)

from app.schemas.forecast import ForecastResult

from app.services.insights_service import (
    format_trend_value,
)


MAX_RECOMMENDATIONS = 5


def generate_recommendations(
    analytics: AdvancedAnalyticsResponse | None,
    insights: list[BusinessInsight],
    forecast: ForecastResult | None = None,
) -> list[BusinessRecommendation]:
    """Generate actionable recommendations from validated results."""

    recommendations: list[
        BusinessRecommendation
    ] = []

    if (
        analytics is None
        or analytics.status != "success"
    ):
        return recommendations

    # ==========================================
    # 1. HISTORICAL DATA COVERAGE
    # ==========================================

    if analytics.coverage_warning:

        recommendations.append(
            BusinessRecommendation(
                category="data_quality",
                priority="high",
                title="Verify historical data coverage",
                action=(
                    "Use comparable complete periods "
                    "before evaluating business performance. "
                    "Avoid treating partial months or years "
                    "as complete reporting periods."
                ),
                evidence=(
                    f"{analytics.coverage_warning} "
                    f"Available historical data covers "
                    f"{analytics.source_start_date} to "
                    f"{analytics.source_end_date}."
                ),
            )
        )

    # ==========================================
    # 2. PARTIAL RESULT SET
    # ==========================================

    if analytics.has_more_rows:

        recommendations.append(
            BusinessRecommendation(
                category="data_quality",
                priority="medium",
                title="Review the complete result scope",
                action=(
                    "Request a wider result set within "
                    "approved query limits, or use a "
                    "complete aggregate before drawing "
                    "conclusions about the full population."
                ),
                evidence=(
                    f"Only {analytics.row_count} groups "
                    "are displayed. Additional matching "
                    "groups are available."
                ),
            )
        )

    # ==========================================
    # 3. FORECAST RELIABILITY
    # ==========================================

    if forecast is not None:

        validation_mae = format_trend_value(
            forecast.validation_scores[0].mae,
            forecast.unit,
        )

        test_mae = format_trend_value(
            forecast.test_score.mae,
            forecast.unit,
        )

        test_rmse = format_trend_value(
            forecast.test_score.rmse,
            forecast.unit,
        )

        recommendations.append(
            BusinessRecommendation(
                category="forecast_validation",
                priority="high",
                title="Validate forecast reliability",
                action=(
                    "Collect additional historical data "
                    "and perform rolling-origin backtesting "
                    "before using these predictions for "
                    "operational planning. Retain an "
                    "independent evaluation dataset."
                ),
                evidence=(
                    f"Selected model: "
                    f"{forecast.selected_model}. "
                    f"Validation MAE: {validation_mae}. "
                    f"Independent test MAE: {test_mae}. "
                    f"Test RMSE: {test_rmse}. "
                    f"The test contains only "
                    f"{forecast.test_months} observations."
                ),
            )
        )

        # Do not generate operational recommendations
        # from an experimental forecast.
        return recommendations[:MAX_RECOMMENDATIONS]

    # ==========================================
    # 4. ANOMALY INVESTIGATION
    # ==========================================

    anomaly_insights = [
        insight
        for insight in insights
        if (
            insight.insight_type == "anomaly"
            and insight.title.startswith(
                "Potential anomaly:"
            )
        )
    ]

    # Limit repeated recommendations.
    for insight in anomaly_insights[:2]:

        recommendations.append(
            BusinessRecommendation(
                category="diagnostic",
                priority="high",
                title=(
                    f"Investigate {insight.title.lower()}"
                ),
                action=(
                    "Compare the flagged period with "
                    "its historical baseline. Examine "
                    "product performance, country "
                    "contributions, transaction activity "
                    "and returns where relevant. "
                    "Check for ordinary seasonal effects "
                    "before identifying a business issue."
                ),
                evidence=insight.description,
            )
        )

    # ==========================================
    # 5. SEASONAL PATTERNS
    # ==========================================

    seasonal_insight = next(
        (
            insight
            for insight in insights
            if (
                insight.insight_type == "seasonality"
                and insight.title
                == "Potential recurring seasonal peak"
            )
        ),
        None,
    )

    if seasonal_insight is not None:

        recommendations.append(
            BusinessRecommendation(
                category="planning",
                priority="medium",
                title="Investigate recurring seasonal demand",
                action=(
                    "Compare the identified seasonal "
                    "period across additional years. "
                    "Review product demand and "
                    "operational requirements before "
                    "making seasonal planning decisions."
                ),
                evidence=seasonal_insight.description,
            )
        )

    # ==========================================
    # 6. GROWTH ANALYSIS
    # ==========================================

    growth_insight = next(
        (
            insight
            for insight in insights
            if (
                insight.insight_type == "growth"
                and insight.title.startswith(
                    "Latest available"
                )
            )
        ),
        None,
    )

    if growth_insight is not None:

        recommendations.append(
            BusinessRecommendation(
                category="diagnostic",
                priority="medium",
                title="Investigate factors behind metric changes",
                action=(
                    "Compare the identified periods using "
                    "product, customer and country "
                    "breakdowns where appropriate. "
                    "Examine related approved metrics "
                    "to identify potential drivers."
                ),
                evidence=growth_insight.description,
            )
        )

    # ==========================================
    # 7. PRODUCT PERFORMANCE
    # ==========================================

    if "product" in analytics.dimensions:

        highest_insight = next(
            (
                insight
                for insight in insights
                if insight.insight_type == "highest"
            ),
            None,
        )

        if highest_insight is not None:

            recommendations.append(
                BusinessRecommendation(
                    category="diagnostic",
                    priority="medium",
                    title="Review leading product performance",
                    action=(
                        "Compare the leading returned "
                        "product groups using revenue, "
                        "units sold and returns. "
                        "Check whether any stock codes "
                        "represent postage or other "
                        "non-merchandise charges. "
                        "Do not interpret revenue as profit."
                    ),
                    evidence=highest_insight.description,
                )
            )

    return recommendations[:MAX_RECOMMENDATIONS]