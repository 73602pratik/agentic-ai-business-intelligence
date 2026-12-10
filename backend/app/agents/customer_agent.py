
"""Specialized agent for customer analytics."""

import logging

from app.llm.intent import (
    interpret_question,
    IntentValidationError,
)

from app.orchestration.state import AgentState
from app.query_engine.planner import plan_for_agent

from app.semantic.registry import load_catalog


logger = logging.getLogger(__name__)


CUSTOMER_AGENT_INSTRUCTIONS = """
You are a specialized Customer Analytics Agent
for an online retail business.

Your responsibilities include:

- Unique purchasing customer analysis
- Customer counts over historical periods
- Customer purchasing behaviour analysis
- Customer retention analysis
- Customer segmentation

Only select approved metrics belonging
to the customer domain.

IMPORTANT BUSINESS RULES:

1. Count distinct known purchasing customers.

2. Exclude unknown customer identities
   from customer count metrics.

3. Do not count cancellation-only customers
   as purchasing customers.

4. Never invent customer information,
   customer identities or analytical results.

5. Do not generate or execute SQL.

6. Do not silently ignore requested filters,
   rankings, comparisons or grouped analysis.

7. Customer retention, segmentation, RFM,
   customer lifetime value and customer-level
   rankings are not currently supported.

8. Return an unsupported intent when the
   requested functionality is unavailable.

9. Return a clarification intent when
   essential information is ambiguous.

Follow the original JSON output format
and all existing business rules.
"""


def customer_agent(state: AgentState) -> AgentState:
    """Interpret customer questions and update state."""

    # 1. Retrieve the original user question
    question = state["question"]

    logger.info("Customer Analytics Agent activated")

    # 2. Interpret the question using the LLM
    intent = interpret_question(
        question,
        agent_instructions=CUSTOMER_AGENT_INSTRUCTIONS,
    )

    # 3. Handle non-query intents
    if intent.status != "query":

        return {
            "intent": intent,
            "status": intent.status,
            "answer": intent.message or "Unable to process.",
            "analytics": None,
        }

    # 4. Retrieve the semantic catalog
    catalog = load_catalog()

    metric = catalog.metrics.get(intent.metric)

    # 5. Validate customer-domain restrictions
    if metric is None or metric.domain != "customer":

        raise IntentValidationError(
            "The Customer Agent selected a metric "
            "outside its approved domain."
        )

    logger.info(
        "Customer intent validated | metric=%s",
        intent.metric,
    )

    # 6. Return updated workflow state
    return {
        "intent": intent,
        "status": "pending",
    }


ADVANCED_CUSTOMER_INSTRUCTIONS = """
You are a specialized Customer Analytics Agent.

Use approved customer metrics for historical purchasing
customer counts. Count distinct known purchasing customers
and exclude cancellation-only customers.

Preserve requested filters and groupings when supported.
Customer retention, segmentation, RFM, lifetime value,
and customer-level rankings are unsupported.

Follow the shared query planner schema and business rules.
"""


def advanced_customer_agent(state: AgentState) -> AgentState:
    """Plan a customer analytics query for the advanced workflow."""

    logger.info("Advanced Customer Agent activated")

    return plan_for_agent(
        state,
        agent_instructions=ADVANCED_CUSTOMER_INSTRUCTIONS,
    )
