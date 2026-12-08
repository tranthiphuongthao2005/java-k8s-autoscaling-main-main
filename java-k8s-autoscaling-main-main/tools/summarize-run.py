import argparse
import csv
import json
from datetime import datetime
from pathlib import Path


def parse_timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.timestamp()


def read_resource_samples(path):
    samples = []
    with Path(path).open(newline="", encoding="utf-8") as source:
        for row in csv.DictReader(source):
            samples.append(
                (
                    parse_timestamp(row["timestamp"]),
                    int(row["replicas"]),
                )
            )
    if len(samples) < 2:
        raise ValueError("Resource CSV must contain at least two timestamped samples")
    samples.sort(key=lambda sample: sample[0])
    return samples


def metric_values(summary, name):
    metrics = summary.get("metrics", summary)
    metric = metrics.get(name, {})
    return metric.get("values", metric)


def main():
    parser = argparse.ArgumentParser(
        description="Summarize k6 SLO results and replica-request resource cost."
    )
    parser.add_argument("--summary", required=True, help="k6 --summary-export JSON")
    parser.add_argument("--resources", required=True, help="CSV: timestamp,replicas")
    parser.add_argument("--policy", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--cpu-request-cores", type=float, default=0.2)
    parser.add_argument("--memory-request-gib", type=float, default=0.25)
    parser.add_argument("--cpu-price-per-core-hour", type=float, default=0.04)
    parser.add_argument("--memory-price-per-gib-hour", type=float, default=0.004)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    with Path(args.summary).open(encoding="utf-8") as source:
        summary = json.load(source)
    duration = metric_values(summary, "http_req_duration")
    failed = metric_values(summary, "http_req_failed")
    slo = metric_values(summary, "slo_violations")
    requests = metric_values(summary, "http_reqs")
    latency_p95 = duration.get("p(95)")
    http_error_rate = failed.get("rate", failed.get("value"))
    slo_violation_rate = slo.get("rate", slo.get("value"))
    samples = read_resource_samples(args.resources)

    replica_seconds = sum(
        replicas * (samples[index + 1][0] - timestamp)
        for index, (timestamp, replicas) in enumerate(samples[:-1])
    )
    replica_hours = replica_seconds / 3600
    cpu_cost = (
        replica_hours * args.cpu_request_cores * args.cpu_price_per_core_hour
    )
    memory_cost = (
        replica_hours * args.memory_request_gib * args.memory_price_per_gib_hour
    )
    result = {
        "policy": args.policy,
        "profile": args.profile,
        "requests": requests.get("count"),
        "latency_p95_ms": latency_p95,
        "http_error_rate": http_error_rate,
        "slo_violation_rate": slo_violation_rate,
        "slo_met": {
            "latency_p95_below_500ms": (
                latency_p95 is not None and latency_p95 < 500
            ),
            "http_error_rate_below_1_percent": (
                http_error_rate is not None and http_error_rate < 0.01
            ),
            "combined_violation_rate_below_5_percent": (
                slo_violation_rate is not None and slo_violation_rate < 0.05
            ),
        },
        "replica_hours": replica_hours,
        "cpu_request_core_hours": replica_hours * args.cpu_request_cores,
        "memory_request_gib_hours": replica_hours * args.memory_request_gib,
        "estimated_resource_cost": cpu_cost + memory_cost,
        "cost_assumptions": {
            "cpu_price_per_core_hour": args.cpu_price_per_core_hour,
            "memory_price_per_gib_hour": args.memory_price_per_gib_hour,
            "cpu_request_cores": args.cpu_request_cores,
            "memory_request_gib": args.memory_request_gib,
        },
    }
    Path(args.output).write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
