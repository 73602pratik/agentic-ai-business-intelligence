"""Convert model output into a validated analytics intent."""

from pydantic import ValidationError

from app.llm.gateway import invoke_llm
from app.llm.prompts import build_analytics_prompt
from app.schemas.analytics import AnalyticsIntent
from app.semantic.registry import load_catalog


class IntentValidationError(ValueError):
    """Raised when the model does not return a valid analytics intent."""


def interpret_question(
    question: str,
    *,
    agent_instructions: str = "",
) -> AnalyticsIntent:
    system_prompt = build_analytics_prompt()
    if agent_instructions:
        system_prompt += (
            "\n\n# SPECIALIZED AGENT INSTRUCTIONS\n\n"
            + agent_instructions
        )

    response = invoke_llm(system_prompt, question)
    try:
        intent = AnalyticsIntent.model_validate_json(response.text)
    except ValidationError as exc:
        raise IntentValidationError("The model returned an invalid analytics intent.") from exc

    if intent.status == "query" and intent.metric not in load_catalog().metrics:
        raise IntentValidationError("The model returned an unapproved metric.")

    return intent
