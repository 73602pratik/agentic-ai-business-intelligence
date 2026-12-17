"""Unit tests for hybrid supervisor routing."""

from unittest.mock import patch

import pytest

from app.agents.supervisor import (
    try_rule_based_routing,
    supervisor_agent,
)


@pytest.mark.parametrize(
    "question",
    [
        (
            "Which five products generated the highest "
            "net revenue in the United Kingdom in 2011?"
        ),
        (
            "Show the top ten products by "
            "net revenue in 2010."
        ),
        (
            "List the bottom 5 products by "
            "gross sales in France in 2011."
        ),
    ],
)
def test_deterministic_product_routing(question):

    decision = try_rule_based_routing(question)

    assert decision is not None

    assert decision.selected_agent == "product"


@pytest.mark.parametrize(
    "question",
    [
        "Forecast product revenue for the next three months.",
        "Which customers generated the highest revenue?",
        "What was our total revenue in 2011?",
        "What about gross sales?",
        "Which five products generated the highest profit in 2011?",
    ],
)
def test_complex_questions_use_llm_fallback(question):

    decision = try_rule_based_routing(question)

    assert decision is None


def test_rule_based_routing_skips_llm():

    state = {
        "question": (
            "Which five products generated the highest "
            "net revenue in the United Kingdom in 2011?"
        )
    }

    with patch(
        "app.agents.supervisor.invoke_llm"
    ) as mock_llm:

        result = supervisor_agent(state)

        mock_llm.assert_not_called()

    assert result["selected_agent"] == "product"

    assert result["status"] == "pending"