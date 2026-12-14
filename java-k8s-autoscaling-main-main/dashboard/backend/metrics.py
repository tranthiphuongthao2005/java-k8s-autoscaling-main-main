"""Aligned Prometheus series for the local dashboard."""
import math
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from tools.experiment import RPS

FILTER = 'namespace="default",pod=~"autoscale-demo-.*",container="autoscale-demo"'
QUERIES = {
    "cpu": "sum(rate(container_cpu_usage_seconds_total{" + FILTER + "}[1m]))",
    "ram": "sum(container_memory_working_set_bytes{" + FILTER + "}) / 1073741824",
    "rps": RPS,
    "pods": 'kube_deployment_status_replicas_ready{namespace="default",deployment="autoscale-demo"}',
}


def fetch(query, start, end, step):
    try:
        response = httpx.get("http://127.0.0.1:9090/api/v1/query_range", trust_env=False,
                             params=dict(query=query, start=start, end=end, step=step), timeout=4)
        response.raise_for_status()
        data = response.json()
        rows = data["data"]["result"]
        if data["status"] != "success" or len(rows) != 1:
            return {}
        return {int(t): float(v) for t, v in rows[0]["values"] if math.isfinite(float(v))}
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return {}


def history(minutes):
    step = minutes
    end = int(time.time()) // step * step
    start = end - 60 * minutes
    with ThreadPoolExecutor(max_workers=4) as pool:
        data = dict(zip(QUERIES, pool.map(lambda q: fetch(q, start, end, step), QUERIES.values())))
    points = [{"time": t, **{k: values.get(t) for k, values in data.items()}}
              for t in range(start, end + 1, step)]
    return {"source": "Prometheus", "minutes": minutes, "points": points}
