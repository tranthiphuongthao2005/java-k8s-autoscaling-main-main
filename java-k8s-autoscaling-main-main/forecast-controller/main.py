import logging
import math
import os
import time
from datetime import datetime, timedelta, timezone

import requests
from kubernetes import client, config

from forecast import forecast_rate


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)

PROMETHEUS_URL = os.getenv(
    "PROMETHEUS_URL",
    "http://monitoring-kube-prometheus-prometheus.default.svc:9090",
)
NAMESPACE = os.getenv("NAMESPACE", "default")
DEPLOYMENT = os.getenv("DEPLOYMENT", "autoscale-demo")
TARGET_RPS_PER_POD = float(os.getenv("TARGET_RPS_PER_POD", "2"))
FORECAST_HORIZON_SECONDS = int(os.getenv("FORECAST_HORIZON_SECONDS", "30"))
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "10"))
SCALE_DOWN_STABILIZATION_SECONDS = int(
    os.getenv("SCALE_DOWN_STABILIZATION_SECONDS", "60")
)
MIN_REPLICAS = int(os.getenv("MIN_REPLICAS", "1"))
MAX_REPLICAS = int(os.getenv("MAX_REPLICAS", "10"))
PROM_QUERY = (
    'sum(rate(http_server_requests_seconds_count'
    '{namespace="default",service="autoscale-demo",uri!~"/actuator.*"}[30s]))'
)


def load_kubernetes_client():
    config.load_incluster_config()
    return client.AppsV1Api()


def fetch_request_rate_history():
    end = datetime.now(timezone.utc)
    start = end - timedelta(seconds=120)
    response = requests.get(
        f"{PROMETHEUS_URL.rstrip('/')}/api/v1/query_range",
        params={
            "query": PROM_QUERY,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "step": "10s",
        },
        timeout=5,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("status") != "success":
        raise RuntimeError(f"Prometheus query failed: {payload}")
    results = payload.get("data", {}).get("result", [])
    if not results:
        raise RuntimeError("Prometheus returned no application request-rate series")
    values = results[0].get("values", [])
    return [(float(timestamp), float(value)) for timestamp, value in values]


def run():
    apps = load_kubernetes_client()
    scale_down_started = None

    while True:
        try:
            history = fetch_request_rate_history()
            current_rate, predicted_rate = forecast_rate(
                history, FORECAST_HORIZON_SECONDS
            )
            scale = apps.read_namespaced_deployment_scale(DEPLOYMENT, NAMESPACE)
            current_replicas = max(MIN_REPLICAS, scale.spec.replicas or MIN_REPLICAS)
            desired_replicas = min(
                MAX_REPLICAS,
                max(MIN_REPLICAS, math.ceil(predicted_rate / TARGET_RPS_PER_POD)),
            )

            if desired_replicas < current_replicas:
                if scale_down_started is None:
                    scale_down_started = time.monotonic()
                if (
                    time.monotonic() - scale_down_started
                    < SCALE_DOWN_STABILIZATION_SECONDS
                ):
                    desired_replicas = current_replicas
            else:
                scale_down_started = None

            logging.info(
                "current_rps=%.2f predicted_rps=%.2f horizon_s=%d replicas=%d->%d",
                current_rate,
                predicted_rate,
                FORECAST_HORIZON_SECONDS,
                current_replicas,
                desired_replicas,
            )
            if desired_replicas != current_replicas:
                apps.patch_namespaced_deployment_scale(
                    DEPLOYMENT,
                    NAMESPACE,
                    {"spec": {"replicas": desired_replicas}},
                )
        except Exception:
            logging.exception("Forecast scaling iteration failed")
        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    run()
