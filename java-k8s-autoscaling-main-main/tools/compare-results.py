import argparse
import json
import statistics
from pathlib import Path


FIELDS = (
    "requests",
    "latency_p95_ms",
    "http_error_rate",
    "slo_violation_rate",
    "replica_hours",
    "cpu_request_core_hours",
    "memory_request_gib_hours",
    "estimated_resource_cost",
)
SLO_FIELDS = (
    "latency_p95_below_500ms",
    "http_error_rate_below_1_percent",
    "combined_violation_rate_below_5_percent",
)


def main():
    parser = argparse.ArgumentParser(
        description="Aggregate experiment JSON files by policy and load profile."
    )
    parser.add_argument("--results-directory", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    directory = Path(args.results_directory)
    groups = {}
    for path in sorted(directory.glob("*-results.json")):
        result = json.loads(path.read_text(encoding="utf-8"))
        key = (result["policy"], result["profile"])
        groups.setdefault(key, []).append(result)
    if not groups:
        raise RuntimeError(f"No *-results.json files found in {directory}")

    comparison = []
    for (policy, profile), results in sorted(groups.items()):
        row = {
            "policy": policy,
            "profile": profile,
            "runs": len(results),
            "runs_meeting_all_slos": sum(
                all(result.get("slo_met", {}).get(field) is True for field in SLO_FIELDS)
                and result.get("status", "passed") == "passed"
                for result in results
            ),
        }
        for field in FIELDS:
            values = [result[field] for result in results if result.get(field) is not None]
            row[f"median_{field}"] = statistics.median(values) if values else None
        for field in SLO_FIELDS:
            values = [
                result["slo_met"][field]
                for result in results
                if field in result.get("slo_met", {})
            ]
            row[f"runs_meeting_{field}"] = sum(values)
        comparison.append(row)

    output = Path(args.output)
    output.write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
    print(f"{'Policy':<12} {'Profile':<10} {'Runs':>4} {'p95 ms':>10} {'SLO violations':>16} {'Cost':>12}")
    def display(value, spec):
        return "N/A" if value is None else format(value, spec)

    for row in comparison:
        print(
            f"{row['policy']:<12} {row['profile']:<10} {row['runs']:>4} "
            f"{display(row['median_latency_p95_ms'], '.2f'):>10} "
            f"{display(row['median_slo_violation_rate'], '.4%'):>16} "
            f"{display(row['median_estimated_resource_cost'], '.6f'):>12}"
        )
    print(f"Wrote campaign comparison to {output}")


if __name__ == "__main__":
    main()
