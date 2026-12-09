
"""Central gateway for LLM invocation."""

import logging
from time import perf_counter

from langchain_core.messages import (
    AIMessage,
    SystemMessage,
    HumanMessage,
)

from app.llm.factory import get_llm


logger = logging.getLogger(__name__)


class LLMExecutionError(RuntimeError):
    """Raised when LLM inference fails."""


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
