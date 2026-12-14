"""Read only the lab context. Never select the user's current context."""
import os
from urllib.parse import urlsplit

from kubernetes import client
from kubernetes.config.config_exception import ConfigException
from kubernetes.config.kube_config import KubeConfigLoader, KubeConfigMerger
from urllib3.exceptions import HTTPError
from yaml import YAMLError

from tools.experiment import APP, CONTEXT, SCALER, LAB_CONFIG

NAMESPACE = "default"
TIMEOUT = (2, 4)


def target():
    return {"context": CONTEXT, "namespace": NAMESPACE}


def connect(path=None):
    # Resolve the named context even when current-context is unset or stale.
    if path is None and LAB_CONFIG.is_file():
        path = LAB_CONFIG
    merged = KubeConfigMerger(str(path) if path else os.getenv("KUBECONFIG") or os.path.expanduser("~/.kube/config")).config
    if merged is None or not merged.safe_get("contexts"):
        raise ConfigException("missing_context")
    selected = merged["contexts"].get_with_name(CONTEXT, safe=True)
    if selected is None:
        raise ConfigException("missing_context")
    if selected["context"].safe_get("cluster") != CONTEXT:
        raise ConfigException("wrong_cluster")
    lab = merged["clusters"].get_with_name(CONTEXT)["cluster"]
    endpoint = urlsplit(lab["server"])
    if (endpoint.scheme != "https" or endpoint.hostname not in {"127.0.0.1", "localhost", "::1"}
            or lab.safe_get("insecure-skip-tls-verify") or lab.safe_get("proxy-url")):
        raise ConfigException("unexpected_endpoint")
    settings = client.Configuration()
    KubeConfigLoader(merged, active_context=CONTEXT, config_base_path=None).load_and_set(settings)
    settings.proxy = None
    settings.retries = 0
    return client.ApiClient(settings)


def check_resource(read, name, *, deployment=False):
    try:
        item = read(name, NAMESPACE, _request_timeout=TIMEOUT)
    except client.ApiException as exc:
        if exc.status == 404:
            return {"status": "absent"}
        raise
    if deployment:
        return {"status": "ready" if item.status.ready_replicas else "not_ready",
                "desired": item.spec.replicas, "current": item.status.replicas or 0,
                "ready": item.status.ready_replicas or 0}
    active = any(c.type == "ScalingActive" and c.status == "True"
                 for c in item.status.conditions or []) if item.status else False
    return {"status": "active" if active else "inactive"}


def metric_check(api, group, resource, selector=None):
    try:
        response = client.CustomObjectsApi(api).list_namespaced_custom_object(
            group, "v1beta1", NAMESPACE, resource, label_selector=selector, _request_timeout=TIMEOUT)
        return "ready" if response.get("items") else "missing_data"
    except client.ApiException as exc:
        return {403: "access_denied", 404: "not_found"}.get(exc.status, "unavailable")
    except (HTTPError, OSError):
        return "unavailable"


def read_cluster(api):
    deploy = client.AppsV1Api(api).read_namespaced_deployment
    hpa = client.AutoscalingV2Api(api).read_namespaced_horizontal_pod_autoscaler
    pods = client.CoreV1Api(api).list_namespaced_pod(
        NAMESPACE, label_selector=f"app={APP}", _request_timeout=TIMEOUT)
    return {
        **target(), "status": "connected",
        "application": check_resource(deploy, APP, deployment=True),
        "metrics_server": metric_check(api, "metrics.k8s.io", "pods", f"app={APP}"),
        "adapter": metric_check(api, "external.metrics.k8s.io", "autoscale_requests_per_second"),
        "policies": {"cpu": check_resource(hpa, APP), "requests": check_resource(hpa, APP + "-rps"),
                     "forecast": check_resource(deploy, SCALER, deployment=True)},
        "pods": [
            {"name": p.metadata.name, "phase": p.status.phase,
             "ready": not p.metadata.deletion_timestamp and any(
                 c.type == "Ready" and c.status == "True" for c in p.status.conditions or []),
             "restarts": sum(c.restart_count for c in p.status.container_statuses or [])}
            for p in pods.items
        ],
    }


def snapshot():
    try:
        with connect() as api:
            return read_cluster(api)
    except ConfigException as exc:
        reason = str(exc)
        if reason not in {"missing_context", "wrong_cluster", "unexpected_endpoint"}:
            reason = "invalid_kubeconfig"
    except client.ApiException as exc:
        reason = "access_denied" if exc.status in (401, 403) else "api_unavailable"
    except (HTTPError, OSError, ValueError, YAMLError, KeyError, TypeError):
        reason = "connection_failed"
    return {**target(), "status": "unavailable", "reason": reason}
