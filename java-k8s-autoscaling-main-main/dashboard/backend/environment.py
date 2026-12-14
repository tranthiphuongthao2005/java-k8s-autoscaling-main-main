"""Host tools and fixed local service endpoints used by setup-demo.sh."""
import shutil
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor

import httpx

from .cluster import snapshot
from tools.experiment import k6_executable, now

SERVICES = {
    "spring_boot": (8080, "/actuator/health"),
    "grafana": (3000, "/api/health"),
    "prometheus": (9090, '/api/v1/query?query=kube_deployment_spec_replicas{namespace="default",deployment="autoscale-demo"}'),
}


def docker_engine():
    try:
        result = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"],
                                capture_output=True, timeout=5)
        return "ready" if result.returncode == 0 else "unavailable"
    except subprocess.TimeoutExpired:
        return "timeout"
    except OSError:
        return "unavailable"


def probe(name):
    port, path = SERVICES[name]
    report = {"port": port, "listening": False, "status": "unreachable"}
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            report["listening"] = True
        response = httpx.get(f"http://127.0.0.1:{port}{path}", trust_env=False, timeout=3)
        response.raise_for_status()
        payload = response.json()
        if name == "prometheus":
            if payload.get("status") != "success":
                report["status"] = "query_failed"
            else:
                report["status"] = "ready" if payload["data"]["result"] else "missing_data"
        elif name == "grafana":
            report["status"] = "ready" if payload["database"] == "ok" else "unhealthy"
        else:
            report["status"] = "ready" if payload["status"] == "UP" else "unhealthy"
    except httpx.HTTPStatusError as exc:
        report["status"] = f"http_{exc.response.status_code}"
    except (httpx.TimeoutException, TimeoutError):
        report["status"] = "timeout"
    except (httpx.HTTPError, OSError):
        report["status"] = "unreachable"
    except (ValueError, KeyError, TypeError, AttributeError):
        report["status"] = "invalid_response"
    return report


def inspect_environment():
    tools = {name: "installed" if shutil.which(name) else "missing"
             for name in ("docker", "kind", "kubectl", "helm", "bash", "python", "node")}
    tools["k6"] = "installed" if k6_executable() else "missing"
    with ThreadPoolExecutor(max_workers=5) as pool:
        engine = pool.submit(docker_engine) if tools["docker"] == "installed" else None
        cluster = pool.submit(snapshot)
        services = dict(zip(SERVICES, pool.map(probe, SERVICES)))
        return {"checked_at": now(), "tools": tools,
                "docker_engine": engine.result() if engine else "missing",
                "services": services, "cluster": cluster.result()}
