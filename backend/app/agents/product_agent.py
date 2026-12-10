
"""Specialized agent for product analytics."""

import logging

from app.orchestration.state import AgentState
from app.schemas.analytics import AnalyticsIntent

from app.query_engine.planner import plan_for_agent
logger = logging.getLogger(__name__)


def product_agent(state: AgentState) -> AgentState:
    """Handle product-related analytical requests."""

    logger.info("Product Analytics Agent activated")

    # Product-level operations are not yet supported
    # by the current analytical query engine.

    intent = AnalyticsIntent(
        status="unsupported",
        metric=None,
        start_date=None,
        end_date_exclusive=None,
        message=(
            "Product-level analytics requires filtering, "
            "grouping or additional product metrics. "
            "These capabilities are not currently supported."
        ),
    )

    return {
        "intent": intent,
        "status": "unsupported",
        "answer": intent.message,
        "analytics": None,
    }


ADVANCED_PRODUCT_INSTRUCTIONS = """
You are a specialized Product Analytics Agent.

Focus on historical product performance, including:

- Product-level net revenue
- Product-level gross sales
- Best-selling products by units
- Top and bottom performing products
- Product cancellation credits
- Product cancellation credit rates
- Product performance by country
- Product order volume

For product-level rankings, include both product
and product_description dimensions.

Product stock codes must be treated as strings.

Distinguish revenue-based rankings from quantity-based
rankings.

Do not invent product categories, inventory balances,
product costs or profit margins.

The available product codes may include non-merchandise
items. Do not invent an exclusion rule.

Follow the shared query planner schema and business rules.
"""


def advanced_product_agent(
    state: AgentState,
) -> AgentState:

    logger.info("Advanced Product Agent activated")

    return plan_for_agent(
        state,
        agent_instructions=ADVANCED_PRODUCT_INSTRUCTIONS,
    )
