"""Check recommendations for the latest saved forecast."""

import json

from sqlalchemy import text

from app.database.connection import get_engine
from app.schemas.analytics import ChatResponse
from app.services.recommendation_service import generate_recommendations


def main() -> None:
    with get_engine().connect() as connection:
        payload = connection.execute(
            text("""
                SELECT response_payload
                FROM public.messages
                WHERE response_payload ->> 'selected_agent' = 'forecast'
                ORDER BY created_at DESC
                LIMIT 1
            """)
        ).scalar_one_or_none()

    if payload is None:
        print("No saved forecast found.")
        return

    response = ChatResponse.model_validate_json(json.dumps(payload))
    recommendations = generate_recommendations(
        analytics=response.analytics,
        insights=response.insights,
        forecast=response.forecast,
    )

    print("Analytics available:", response.analytics is not None)
    print("Forecast available:", response.forecast is not None)
    print("Recommendation count:", len(recommendations))
    for item in recommendations:
        print(item.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
