"""Opt-in local or live evaluation of the same natural-language retail questions."""

import json
import os

from decimal import Decimal
from pathlib import Path

import httpx
import pytest


BASE_DIR = Path(__file__).resolve().parents[1]

BENCHMARK_FILE = (
    BASE_DIR
    / "evaluations"
    / "benchmark_questions.json"
)

BENCHMARKS = json.loads(
    BENCHMARK_FILE.read_text(encoding="utf-8")
)


LOCAL = os.getenv("BI_RUN_LOCAL_BENCHMARKS") == "1"
LIVE = os.getenv("BI_RUN_AGENT_EVAL") == "1"
pytestmark = pytest.mark.skipif(not (LOCAL or LIVE), reason="Retail evaluation is opt-in.")


@pytest.fixture(scope="module")
def submit():
    """Run exclusively offline unless the live suite was explicitly selected."""
    if LOCAL:
        if LIVE:
            pytest.fail("Choose either BI_RUN_LOCAL_BENCHMARKS or BI_RUN_AGENT_EVAL.")
        from evaluations.local_retail import local_chat

        with local_chat() as ask:
            yield ask
        return

    api_key = os.getenv("BI_TEST_API_KEY")

    if not api_key:
        pytest.fail("BI_TEST_API_KEY is required.")

    with httpx.Client(
        base_url=os.getenv("BI_TEST_BASE_URL", "http://127.0.0.1:8000"),
        headers={"X-API-Key": api_key},
        timeout=120.0,
    ) as http_client:

        def ask(question):
            response = http_client.post("/api/v1/chat", json={"question": question})
            assert response.status_code == 200
            return response.json()

        yield ask


def get_nested_value(payload, path):
    """Retrieve values using dotted JSON paths."""

    current = payload

    for part in path.split("."):

        if isinstance(current, list):

            current = current[int(part)]

        else:

            current = current[part]

    return current


def assert_expected_value(actual, expected, field):
    """Compare actual and expected analytical results."""

    if isinstance(expected, dict):

        if "one_of" in expected:

            assert actual in expected["one_of"], (
                f"{field}: expected one of "
                f"{expected['one_of']}, got {actual}"
            )

            return

        if "percent" in expected:
            assert abs(Decimal(str(actual)) - Decimal(expected["percent"])) < Decimal("0.001"), field
            return

        if "decimal" in expected:

            assert Decimal(str(actual)) == Decimal(
                expected["decimal"]
            ), (
                f"{field}: incorrect numerical result"
            )

            return

    assert actual == expected, (
        f"{field}: expected {expected!r}, "
        f"got {actual!r}"
    )


@pytest.mark.parametrize(
    "benchmark",
    BENCHMARKS,
    ids=[item["id"] for item in BENCHMARKS],
)
def test_agent_benchmark(submit, benchmark):
    """Evaluate one question using the same assertions for both execution modes."""
    payload = submit(benchmark["question"])
    if payload["status"] in {"unsupported", "clarification"}:
        assert payload["planning_decision"]["plan"] is None
        assert payload["analytics"] is None and payload["forecast"] is None

    assert payload.get("cache_hit") is not True, (
        "Cached responses cannot measure agent behavior."
    )

    for field, expected in benchmark["expected"].items():

        actual = get_nested_value(
            payload,
            field,
        )

        assert_expected_value(
            actual,
            expected,
            field,
        )
