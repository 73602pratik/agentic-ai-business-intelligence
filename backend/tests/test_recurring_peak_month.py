from datetime import date
from decimal import Decimal

from app.services.insights_service import generate_seasonality_insight


def test_recurring_peak_month_across_december_to_november_cycles():
    series = [
        (date(2009 + i // 12, i % 12 + 1, 1), Decimal(i % 12))
        for i in range(11, 35)
    ]
    insight = generate_seasonality_insight(series, "net revenue")
    assert "December appeared as a peak month" in insight.description
