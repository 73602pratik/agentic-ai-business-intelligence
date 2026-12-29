
"""Central gateway for LLM invocation."""

import json
import logging
from time import perf_counter

from langchain_core.messages import (
    AIMessage,
    SystemMessage,
    HumanMessage,
)

from app.llm.factory import get_llm
from app.security.questions import is_privileged_request


logger = logging.getLogger(__name__)


class LLMExecutionError(RuntimeError):
    """Raised when LLM inference fails."""


class IntentValidationError(ValueError):
    """Raised when the model does not return a valid analytics intent."""


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate field")
    return fields


def _reject_nonfinite(value: str) -> None:
    raise ValueError("Non-finite numbers are invalid in JSON.")


def _validate_reply(content: object) -> None:
    """Disallow ambiguous JSON before individual agents validate their own schemas."""
    if not isinstance(content, str) or len(content) > 65_536:
        raise IntentValidationError("Expected a bounded textual model response.")
    try:
        data = json.loads(
            content, object_pairs_hook=_unique_fields, parse_constant=_reject_nonfinite
        )
    except (ValueError, RecursionError):
        raise IntentValidationError("Invalid model response.") from None
    if not isinstance(data, dict):
        raise IntentValidationError("Expected a JSON object.")
    # These strings can be displayed or forwarded to another agent.
    for key in ("resolved_question", "message", "routing_reason"):
        value = data.get(key)
        if isinstance(value, str) and is_privileged_request(value):
            raise IntentValidationError("Unexpected instructions in model output.")


def invoke_llm(
    system_prompt: str,
    user_prompt: str,
) -> AIMessage:
    """Execute an LLM request and track usage."""

    # 1. Prepare messages
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    # 2. Start latency measurement
    start_time = perf_counter()

    try:

        # 3. Retrieve the configured model
        llm = get_llm()

        # 4. Execute model inference
        response = llm.invoke(messages)

        if not isinstance(response, AIMessage):
            raise TypeError(
                "Unexpected LLM response type."
            )

    except Exception as exc:

        logger.error(
            "LLM inference failed: %s",
            type(exc).__name__,
        )

        raise LLMExecutionError(
            "Unable to generate an AI response."
        ) from exc

    _validate_reply(response.content)

    # 5. Calculate response time
    elapsed_time = perf_counter() - start_time

    # 6. Retrieve token usage
    usage = response.usage_metadata or {}

    # 7. Log inference metadata
    logger.info(
        "LLM completed | latency=%.2fs | "
        "input_tokens=%s | output_tokens=%s | "
        "total_tokens=%s",
        elapsed_time,
        usage.get("input_tokens", "unknown"),
        usage.get("output_tokens", "unknown"),
        usage.get("total_tokens", "unknown"),
    )

    # 8. Return original model response
    return response
