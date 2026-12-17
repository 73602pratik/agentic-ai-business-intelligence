"""Measure live backend response latency."""

import argparse
import json
import math
import os

from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import httpx


BASE_DIR = Path(__file__).resolve().parent

BENCHMARK_FILE = (
    BASE_DIR / "benchmark_questions.json"
)

CASE_IDS = {
    "smoke_01",
    "smoke_02",
    "smoke_03",
    "smoke_04",
}


def calculate_statistics(
    values: list[float],
) -> dict:
    """Calculate descriptive latency statistics."""

    if not values:
        return {"count": 0}

    ordered = sorted(values)

    p95_index = math.ceil(
        0.95 * len(ordered)
    ) - 1

    return {
        "count": len(values),
        "min_ms": round(min(values), 2),
        "average_ms": round(mean(values), 2),
        "p50_ms": round(median(values), 2),
        "p95_ms": round(
            ordered[p95_index],
            2,
        ),
        "max_ms": round(max(values), 2),
    }


def run_request(
    client: httpx.Client,
    benchmark: dict,
    round_number: int,
) -> dict:
    """Measure one analytical API request."""

    record = {
        "case_id": benchmark["id"],
        "question": benchmark["question"],
        "round": round_number,
        "success": False,
        "http_status": None,
        "application_status": None,
        "selected_agent": None,
        "cache_hit": None,
        "api_latency_ms": None,
        "databricks_latency_ms": None,
        "error": None,
    }

    start = perf_counter()

    try:

        response = client.post(
            "/api/v1/chat",
            json={
                "question": benchmark["question"]
            },
        )

        record["api_latency_ms"] = round(
            (perf_counter() - start) * 1000,
            2,
        )

        record["http_status"] = response.status_code

        if response.status_code != 200:

            record["error"] = "HTTP request failed"

            return record

        payload = response.json()

        record["application_status"] = (
            payload.get("status")
        )

        record["selected_agent"] = (
            payload.get("selected_agent")
        )

        record["cache_hit"] = payload.get(
            "cache_hit"
        )

        analytics = payload.get("analytics")

        if analytics is not None:

            record["databricks_latency_ms"] = (
                analytics.get("execution_time_ms")
            )

        record["success"] = (
            payload.get("status") == "success"
            and payload.get("cache_hit") is not True
        )

        if not record["success"]:
            record["error"] = (
                "Unexpected application status "
                "or cached response"
            )

    except (
        httpx.HTTPError,
        ValueError,
    ) as exc:

        record["api_latency_ms"] = round(
            (perf_counter() - start) * 1000,
            2,
        )

        record["error"] = type(exc).__name__

    return record


def main():
    """Execute sequential performance benchmarks."""

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--rounds",
        type=int,
        default=1,
    )

    parser.add_argument(
        "--output",
        default="evaluations/performance_baseline.json",
    )

    args = parser.parse_args()

    if args.rounds < 1:
        parser.error("Rounds must be at least one.")

    api_key = os.getenv("BI_TEST_API_KEY")

    if not api_key:

        raise ValueError(
            "BI_TEST_API_KEY is required."
        )

    all_benchmarks = json.loads(
        BENCHMARK_FILE.read_text(encoding="utf-8")
    )

    benchmarks = [
        item
        for item in all_benchmarks
        if item["id"] in CASE_IDS
    ]

    if len(benchmarks) != len(CASE_IDS):

        raise ValueError(
            "Required smoke benchmark cases are missing."
        )

    records = []

    with httpx.Client(
        base_url="http://127.0.0.1:8000",
        headers={"X-API-Key": api_key},
        timeout=120.0,
    ) as client:

        for round_number in range(
            1,
            args.rounds + 1,
        ):

            print(f"\n===== ROUND {round_number} =====")

            for benchmark in benchmarks:

                result = run_request(
                    client,
                    benchmark,
                    round_number,
                )

                records.append(result)

                print(
                    f"{result['case_id']} | "
                    f"agent={result['selected_agent']} | "
                    f"API={result['api_latency_ms']} ms | "
                    f"SQL={result['databricks_latency_ms']} ms | "
                    f"success={result['success']}"
                )

    successful = [
        item
        for item in records
        if item["success"]
    ]

    api_latencies = [
        item["api_latency_ms"]
        for item in successful
    ]

    sql_latencies = [
        float(item["databricks_latency_ms"])
        for item in successful
        if item["databricks_latency_ms"] is not None
    ]

    report = {
        "timestamp_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "rounds": args.rounds,
        "total_requests": len(records),
        "successful_requests": len(successful),
        "failed_requests": (
            len(records) - len(successful)
        ),
        "success_rate_percentage": round(
            len(successful) / len(records) * 100,
            2,
        ),
        "api_latency": calculate_statistics(
            api_latencies
        ),
        "databricks_latency": calculate_statistics(
            sql_latencies
        ),
        "requests": records,
    }

    output = Path(args.output)

    output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    output.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("\n===== PERFORMANCE SUMMARY =====")

    print(
        json.dumps(
            {
                key: value
                for key, value in report.items()
                if key != "requests"
            },
            indent=2,
        )
    )

    print(f"\nReport saved to: {output}")


if __name__ == "__main__":

    main()