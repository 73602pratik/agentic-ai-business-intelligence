
"""Natural-language business analytics service."""

from decimal import Decimal

from app.llm.intent import interpret_question

from app.schemas.analytics import (
    ChatRequest,
    ChatResponse,
    AnalyticsResponse,
)

from app.services.analytics_service import (AnalyticsService, format_analytics_answer)


class ChatService:
    """Coordinate LLM interpretation and business analytics."""

    def __init__(self):

        self.analytics_service = AnalyticsService()

    def chat(self, request: ChatRequest) -> ChatResponse:
        """Process a natural-language business question."""

        # 1. Interpret and validate the question
        intent = interpret_question(request.question)

        # 2. Handle non-query intents
        if intent.status != "query":

            return ChatResponse(
                status=intent.status,
                question=request.question,
                answer=intent.message or "Unable to process.",
                intent=intent,
                analytics=None,
            )

        # 3. Convert intent into an analytics request
        analytics_request = intent.to_analytics_request()

        # 4. Execute the approved business query
        result = self.analytics_service.execute_metric(
            analytics_request
        )

        # 5. Generate a grounded business answer
        answer = format_analytics_answer(result)

        # 6. Return structured chat response
        return ChatResponse(
            status=result.status,
            question=request.question,
            answer=answer,
            intent=intent,
            analytics=result,
        )

    @staticmethod
    def format_answer(result: AnalyticsResponse) -> str:
        """Format verified analytical results into readable text."""

        if result.status == "no_data" or result.value is None:

            answer = (
                f"{result.metric_name} is unavailable "
                "for the requested period."
            )

        else:

            value = Decimal(str(result.value))

            # Format monetary values
            if result.unit == "GBP":

                formatted_value = f"£{value:,.2f}"

            # Format percentages
            elif result.unit.lower() == "percent":

                formatted_value = f"{value:,.2f}%"

            # Format counts and quantities
            elif result.unit.lower() in {
                "orders",
                "customers",
                "units",
            }:

                formatted_value = (
                    f"{value:,.0f} {result.unit}"
                )

            else:

                formatted_value = (
                    f"{value:,} {result.unit}"
                )

            answer = (
                f"{result.metric_name} for the period "
                f"from {result.start_date} to "
                f"{result.end_date_exclusive} "
                f"(exclusive) was {formatted_value}."
            )

        # Include historical coverage limitations
        if result.coverage_warning:

            answer += (
                "\n\n"
                f"Note: {result.coverage_warning} "
                f"Available data covers "
                f"{result.source_start_date} to "
                f"{result.source_end_date}."
            )

        return answer
