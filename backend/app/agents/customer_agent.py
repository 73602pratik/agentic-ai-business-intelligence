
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

7. Support single customer metrics, including repeat purchases,
   year-over-year retention, 90-day inactivity and the three
   RFM averages. This scalar interface cannot group or rank
   customers or estimate lifetime value.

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

Use only the approved customer metrics. Exclude unknown identities and
cancellation-only customers. Credits reduce monetary value only.

- Repeat purchases require two or more distinct sales invoices within the period.
  Use repeat_customer_rate for a percentage and repeat_customers for a count.
- Use customer_retention_rate for the share of last year's buyers who returned
  in the equivalent period. Ask for a period if none is given.
- inactive_customers counts buyers with at least 90 days since their last
  purchase at the end of the covered period. Other thresholds are unsupported.
- For RFM segmentation use unique_customers with dimensions ["rfm_segment"]
  and no filters. Do not request individual scores.
- To rank known buyers by net spend, purchase frequency or days since last
  purchase use customer_monetary_value, purchase_frequency or customer_recency.
  Group by customer and use exactly one customer is_not_null filter.
  For customer_monetary_value rankings only, you may add one country eq
  filter to restrict all purchases and cancellation credits to that country.
  More days means a longer absence. Sort ascending for most recent buyers.
- Otherwise use those three measures as ungrouped averages.

Preserve requested periods, filters, groupings and limits. Return unsupported
for unsupported combinations, lifetime value, churn predictions or custom
segment thresholds. Never substitute a different calculation.

Follow the shared query planner schema and business rules.
"""


def advanced_customer_agent(state: AgentState) -> AgentState:
    """Plan a customer analytics query for the advanced workflow."""

    logger.info("Advanced Customer Agent activated")

    return plan_for_agent(
        state,
        agent_instructions=ADVANCED_CUSTOMER_INSTRUCTIONS,
    )
