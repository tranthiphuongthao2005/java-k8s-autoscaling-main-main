"""Read the newest local experiment without mixing data from different runs."""
import asyncio
import json
import math
import time
from datetime import datetime

from tools.experiment import ROOT, CONTEXT
from . import cluster, metrics

DESIRED = 'kube_deployment_spec_replicas{namespace="default",deployment="autoscale-demo"}'
PRICE = 0.009


def number(value, upper=math.inf):
    if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= upper:
        return value
    return None


def sample_stats(path):
    durations, violations = [], []
    if not path.is_file():
        return None, None
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            # k6 may still be writing the last record.
            if not line.endswith("\n"):
                break
            if '"http_req_duration"' not in line and '"slo_violations"' not in line:
                continue
            point = json.loads(line)
            if point.get("type") != "Point":
                continue
            value = number(point["data"]["value"])
            if point["metric"] == "http_req_duration" and value is not None:
                durations.append(value)
            elif point["metric"] == "slo_violations" and value in (0, 1):
                violations.append(value)
    p95 = None
    if durations:
        durations.sort()
        index = (len(durations) - 1) * 0.95
        low = math.floor(index)
        p95 = durations[low] + (durations[math.ceil(index)] - durations[low]) * (index - low)
    return p95, sum(violations) / len(violations) if violations else None


def running_cost(start, end):
    # Match the collector's 10-second left-endpoint integration. Never bridge a gap.
    intervals = int((end - start) // 10)
    if intervals < 1:
        return None
    values = metrics.fetch(DESIRED, start, end, 10)
    steps = [values.get(int(start) + i * 10) for i in range(intervals + 1)]
    if any(number(value) is None for value in steps):
        return None
    return sum(steps[:-1]) * 10 / 3600 * PRICE


def latest_run(directory, now):
    latest = None
    for path in directory.glob("*/*-run.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if (record["context"] != CONTEXT or record["namespace"] != "default"
                    or not record["config"]["local"] or not record.get("load_started_at")):
                continue
            start = datetime.fromisoformat(record["load_started_at"]).timestamp()
            if latest is None or start > latest[0]:
                latest = start, path, record
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    if not latest:
        return None
    start, path, record = latest
    status = record["status"]
    end = datetime.fromisoformat(record["load_ended_at"]).timestamp() if record.get("load_ended_at") else now
    base = path.name.removesuffix("-run.json")
    p95 = rate = cost = None
    if status in ("passed", "slo_failed", "recovering"):
        report = json.loads(path.with_name(base + "-results.json").read_text(encoding="utf-8"))
        if report.get("run_id") != record["run_id"]:
            return None
        p95 = number(report.get("latency_p95_ms"))
        rate = number(report.get("slo_violation_rate"), 1)
        cost = number(report.get("estimated_resource_cost"))
    elif status in ("running", "collecting"):
        if end - start > 245 or now - end > 300:
            status = "stale"
        else:
            samples = path.with_name(base + "-samples.ndjson")
            p95, rate = sample_stats(samples)
            if status == "running" and now - (samples.stat().st_mtime if samples.exists() else start) > 25:
                status = "stale"
            if status != "stale" and record["config"].get("prometheus_url", "").rstrip("/") in (
                    "http://localhost:9090", "http://127.0.0.1:9090"):
                cost = running_cost(start, end)
    return dict(status=status, start=start, end=end, policy=record["config"]["policy"],
                id=record["run_id"], slo=(record["config"].get("plan") or {}).get("slo"),
                profile=record["config"]["profile"], p95=p95, rate=rate, cost=cost)


def snapshot(minutes):
    current = cluster.snapshot()
    series = metrics.history(minutes)["points"] if current["status"] == "connected" else []
    now = time.time()
    try:
        run = latest_run(ROOT / "results", now)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        run = None
    return {"cluster": current, "points": series, "run": run, "at": now}


async def events(minutes):
    yield "retry: 3000\n\n"
    while True:
        frame = await asyncio.to_thread(snapshot, minutes)
        yield "event: snapshot\ndata: " + json.dumps(frame, allow_nan=False) + "\n\n"
        await asyncio.sleep(5)
