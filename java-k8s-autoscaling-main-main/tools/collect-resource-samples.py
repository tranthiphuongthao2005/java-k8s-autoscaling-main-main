import argparse
import csv
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen


QUERIES = {
    "replicas": 'kube_deployment_spec_replicas{namespace="default",deployment="autoscale-demo"}',
    "cpu_cores": (
        'sum(rate(container_cpu_usage_seconds_total{namespace="default",'
        'pod=~"autoscale-demo-.*",container="autoscale-demo"}[1m]))'
    ),
    "memory_gib": (
        'sum(container_memory_working_set_bytes{namespace="default",'
        'pod=~"autoscale-demo-.*",container="autoscale-demo"}) / 1073741824'
    ),
}


class MissingSamples(Exception):
    pass


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def query_range(base_url, query, start, end, step, timeout, retries):
    params = urlencode(
        {"query": query, "start": start, "end": end, "step": f"{step}s"}
    )
    url = f"{base_url.rstrip('/')}/api/v1/query_range?{params}"
    for attempt in range(retries + 1):
        try:
            with urlopen(url, timeout=timeout) as response:
                payload = json.load(response)
            break
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            if attempt == retries:
                raise RuntimeError(
                    f"Prometheus query_range failed after {retries + 1} attempts "
                    f"(timeout={timeout}s): {query}"
                ) from error
            delay = min(5 * (2**attempt), 30)
            print(
                f"Prometheus query timed out/failed; retrying in {delay}s "
                f"({attempt + 1}/{retries}): {query}",
                flush=True,
            )
            time.sleep(delay)
    if payload.get("status") != "success":
        raise RuntimeError(f"Prometheus query failed: {payload}")
    result = payload.get("data", {}).get("result", [])
    if not result:
        raise MissingSamples(f"Prometheus query returned no series: {query}")
    return {
        int(float(timestamp)): float(value)
        for timestamp, value in result[0].get("values", [])
    }


def main():
    parser = argparse.ArgumentParser(
        description="Export replica, CPU, and memory samples from Prometheus."
    )
    parser.add_argument("--prometheus-url", default="http://localhost:9090")
    parser.add_argument("--start", required=True, help="ISO-8601 UTC timestamp")
    parser.add_argument("--end", required=True, help="ISO-8601 UTC timestamp")
    parser.add_argument("--step", type=int, default=10)
    parser.add_argument("--request-timeout-seconds", type=int, default=60)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    if args.step <= 0 or args.request_timeout_seconds <= 0 or args.retries < 0:
        parser.error("--step and --request-timeout-seconds must be positive; retries cannot be negative")

    start = parse_time(args.start)
    end = parse_time(args.end)
    if end <= start:
        parser.error("--end must be later than --start")

    series = {
        name: query_range(
            args.prometheus_url,
            query,
            start,
            end,
            args.step,
            args.request_timeout_seconds,
            args.retries,
        )
        for name, query in QUERIES.items()
    }
    common_timestamps = sorted(
        set(series["replicas"])
        & set(series["cpu_cores"])
        & set(series["memory_gib"])
    )
    if len(common_timestamps) < 2:
        raise MissingSamples(
            "Fewer than two aligned samples were collected; increase test duration "
            "or reduce the sampling step."
        )

    for timestamp in common_timestamps:
        if any(not math.isfinite(values[timestamp]) or values[timestamp] < 0
               for values in series.values()):
            raise MissingSamples(f"Invalid resource sample at {timestamp}")

    with Path(args.output).open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(
            target, fieldnames=["timestamp", "replicas", "cpu_cores", "memory_gib"]
        )
        writer.writeheader()
        for timestamp in common_timestamps:
            writer.writerow(
                {
                    "timestamp": datetime.fromtimestamp(
                        timestamp
                    ).astimezone().isoformat(),
                    "replicas": round(series["replicas"][timestamp]),
                    "cpu_cores": series["cpu_cores"][timestamp],
                    "memory_gib": series["memory_gib"][timestamp],
                }
            )

    print(f"Wrote {len(common_timestamps)} samples to {args.output}")


if __name__ == "__main__":
    try:
        main()
    except MissingSamples as exc:
        print(exc, file=sys.stderr)
        sys.exit(3)
