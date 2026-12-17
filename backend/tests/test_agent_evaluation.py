"""Live benchmark evaluation for AI analytical responses."""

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


pytestmark = pytest.mark.skipif(
    os.getenv("BI_RUN_AGENT_EVAL") != "1",
    reason="Live agent evaluation is explicitly enabled.",
)


@pytest.fixture(scope="module")
def client():
    """Create authenticated evaluation client."""

    api_key = os.getenv("BI_TEST_API_KEY")

    if not api_key:
        pytest.fail("BI_TEST_API_KEY is required.")

    with httpx.Client(
        base_url="http://127.0.0.1:8000",
        headers={"X-API-Key": api_key},
        timeout=120.0,
    ) as http_client:

        yield http_client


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
def test_agent_benchmark(client, benchmark):
    """Evaluate one live natural-language question."""

    response = client.post(
        "/api/v1/chat",
        json={
            "question": benchmark["question"]
        },
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload.get("cache_hit") is not True, (
        "Cached responses cannot measure live agent behavior."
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