
"""Specialized agent for sales analytics."""

import logging

from app.llm.intent import (
    interpret_question,
    IntentValidationError,
)

from app.orchestration.state import AgentState

from app.semantic.registry import load_catalog


logger = logging.getLogger(__name__)


SALES_AGENT_INSTRUCTIONS = """
You are a specialized Sales Analytics Agent.

Your responsibilities include:

- Net revenue analysis
- Gross sales analysis
- Order count analysis
- Sales quantity analysis
- Cancellation credit analysis
- Average order value analysis

Only select metrics belonging to the sales domain.

Use the approved semantic metadata.

Do not calculate financial results yourself.

Do not generate SQL.

Do not silently ignore requested filters,
comparisons, rankings or grouped analysis.

If the question requires unsupported functionality,
return an unsupported intent.

If essential information is ambiguous,
return a clarification intent.

Follow the original JSON output format
and all existing business rules.
"""


def sales_agent(state: AgentState) -> AgentState:
    """Interpret sales questions and update workflow state."""

    # 1. Retrieve the original user question
    question = state["question"]

    logger.info("Sales Analytics Agent activated")

    # 2. Interpret the question using sales instructions
    intent = interpret_question(
        question,
        agent_instructions=SALES_AGENT_INSTRUCTIONS,
    )

    # 3. Handle clarification and unsupported requests
    if intent.status != "query":

        return {
            "intent": intent,
            "status": intent.status,
            "answer": intent.message or "Unable to process.",
            "analytics": None,
        }

    # 4. Retrieve approved business metadata
    catalog = load_catalog()

    metric = catalog.metrics.get(intent.metric)

    # 5. Enforce sales-domain restrictions
    if metric is None or metric.domain != "sales":

        raise IntentValidationError(
            "The Sales Agent selected a metric "
            "outside its approved domain."
        )

    logger.info(
        "Sales intent validated | metric=%s",
        intent.metric,
    )

    # 6. Return state updates
    return {
        "intent": intent,
        "status": "pending",
    }
    