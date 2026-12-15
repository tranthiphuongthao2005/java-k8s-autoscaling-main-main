"""Shared single-run orchestration for the PowerShell CLI and dashboard."""
from __future__ import annotations
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
LAB_CONFIG = ROOT / "dashboard" / "backend" / "data" / "kind.yaml"
CONTEXT = "kind-autoscale-demo"
APP = "autoscale-demo"
SCALER = "autoscale-forecast-scaler"
POLICIES = {"cpu": "hpa-demo", "requests": "hpa-rps", "forecast": "forecast-scaler"}
PROFILES = ("burst", "periodic", "ramp")
RPS = 'sum(rate(http_server_requests_seconds_count{namespace="default",service="autoscale-demo",uri!~"/actuator.*"}[30s]))'


@dataclass(frozen=True)
class Config:
    policy: str
    profile: str
    campaign: str = "comparison"
    prometheus_url: str = "http://localhost:9090"
    local: bool = False
    plan: dict | None = None

    def __post_init__(self):
        dashboard = self.local and self.plan is not None
        if ((self.policy not in POLICIES and not (dashboard and self.policy == "fixed"))
                or (self.profile not in PROFILES and not (dashboard and self.profile in ("custom","stress")))):
            raise ValueError("Unsupported policy or load profile")
        if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,79}", self.campaign) or self.campaign.endswith("."):
            raise ValueError("Invalid campaign name")
        if not re.fullmatch(r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?/?", self.prometheus_url):
            raise ValueError("Use a local Prometheus URL or port-forward")


class MissingData(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    # A dashboard reader can briefly hold the destination open on Windows.
    for attempt in range(6):
        try:
            temp.replace(path)
            return
        except PermissionError:
            if sys.platform != "win32" or attempt == 5:
                raise
            time.sleep(0.05 * (attempt + 1))


@contextmanager
def exclusive(directory):
    # OS locks are released even if the process crashes.
    with (directory / ".experiment.lock").open("a+b") as handle:
        try:
            if sys.platform == "win32":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Another experiment holds the lock") from exc
        yield


def kubectl(*args):
    command = ["kubectl", "--context", CONTEXT, "--namespace", "default",
               "--request-timeout=15s", *args]
    if LAB_CONFIG.is_file():
        command[1:1] = ["--kubeconfig", str(LAB_CONFIG)]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=40)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"kubectl {args[0]} failed")
    return result.stdout.strip()


def read_json(url):
    with urlopen(url, timeout=8) as response:
        return json.load(response)


def metric(config, query):
    suffix = "/api/v1/query?" + urlencode({"query": query})
    if config.local:
        payload = read_json(config.prometheus_url.rstrip("/") + suffix)
    else:
        proxy = "/api/v1/namespaces/default/services/prometheus-operated:9090/proxy"
        payload = json.loads(kubectl("get", "--raw", proxy + suffix))
    if payload.get("status") != "success":
        raise RuntimeError("Prometheus query failed")
    rows = payload["data"]["result"]
    if rows:
        value = float(rows[0]["value"][1])
        if math.isfinite(value):
            return value
    return None


def k6_executable():
    installed = shutil.which("k6")
    portable = ROOT / "dashboard" / "backend" / "data" / "bin" / "k6.exe"
    return installed or (str(portable) if sys.platform == "win32" and portable.is_file() else None)


def preflight(config):
    if config.local and not k6_executable():
        raise RuntimeError("k6 not found on PATH or in dashboard/backend/data/bin")
    kubectl("get", "deployment", APP)
    resources = kubectl("api-resources", "--api-group=k6.io", "-o", "name").split()
    if "testruns.k6.io" in resources:
        runs = json.loads(kubectl("get", "testruns.k6.io", "-o", "json"))
        for run in runs["items"]:
            if (run["metadata"]["name"] in {f"autoscale-{p}" for p in PROFILES}
                    and run.get("status", {}).get("stage") not in ("finished", "error")):
                raise RuntimeError("A k6 TestRun is still active")
    elif not config.local:
        raise RuntimeError("k6 Operator TestRun is unavailable")
    if config.local:
        if read_json("http://localhost:8080/actuator/health").get("status") != "UP":
            raise RuntimeError("Application is not healthy")
    if metric(config, 'kube_deployment_spec_replicas{namespace="default",deployment="autoscale-demo"}') is None:
        raise MissingData("Prometheus cannot see the deployment")
    if config.policy == "cpu":
        kubectl("top", "pods", "-l", "app=autoscale-demo")
    elif config.policy == "requests":
        kubectl("get", "--raw", "/apis/external.metrics.k8s.io/v1beta1")


def wait_until(predicate, description, timeout=180, checkpoint=None):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out waiting for {description}")
        if checkpoint:
            checkpoint(5)
        else:
            time.sleep(5)


def reset(config, checkpoint=None):
    kubectl("delete", "hpa", APP, APP + "-rps", "--ignore-not-found")
    kubectl("delete", "deployment", SCALER, "--ignore-not-found", "--cascade=foreground")
    kubectl("scale", "deployment/" + APP, "--replicas=1")

    def ready():
        pods = json.loads(kubectl("get", "pods", "-l", "app=autoscale-demo", "-o", "json"))["items"]
        return (len(pods) == 1 and not pods[0]["metadata"].get("deletionTimestamp")
                and any(c["type"] == "Ready" and c["status"] == "True"
                        for c in pods[0]["status"].get("conditions", [])))

    wait_until(ready, "one Ready application pod", checkpoint=checkpoint)
    # Register the /api/work counter before waiting for rate() on a fresh deployment.
    if config.local:
        with urlopen("http://localhost:8080/api/work?cpuMillis=1", timeout=8) as response:
            response.read()
    else:
        kubectl("get", "--raw", "/api/v1/namespaces/default/services/autoscale-demo:80/proxy/api/work?cpuMillis=1")
    quiet = 0

    def idle():
        nonlocal quiet
        rate = metric(config, RPS)
        quiet = quiet + 1 if ready() and rate is not None and rate <= 0.1 else 0
        return quiet >= 3

    wait_until(idle, "three consecutive low-RPS samples", checkpoint=checkpoint)


def activate(config, manifest=None, checkpoint=None):
    kubectl("apply", "-f", str(manifest or f"k8s/{POLICIES[config.policy]}.yaml"))

    def healthy():
        if config.policy == "forecast":
            obj = json.loads(kubectl("get", "deployment", SCALER, "-o", "json"))
            return obj.get("status", {}).get("availableReplicas") == 1 and metric(config, RPS) is not None
        name = APP if config.policy == "cpu" else APP + "-rps"
        obj = json.loads(kubectl("get", "hpa", name, "-o", "json"))
        status = obj.get("status", {})
        return bool(status.get("currentMetrics")) and any(
            c["type"] == "ScalingActive" and c["status"] == "True"
            for c in status.get("conditions", []))

    wait_until(healthy, "policy readiness and metrics", checkpoint=checkpoint)


def tool(name, *args):
    result = subprocess.run([sys.executable, ROOT / "tools" / name, *args],
                            cwd=ROOT, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        message = result.stderr.strip()
        if name == "collect-resource-samples.py" and result.returncode == 3:
            raise MissingData(message)
        raise RuntimeError(message or f"{name} failed")


def validate_summary(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        metrics = data.get("metrics", data)

        def get(name, key):
            item = metrics[name]
            values = item.get("values", item)
            value = values.get(key, values.get("value") if key == "rate" else None)
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise MissingData(f"Invalid {name}.{key}")
            return value

        get("http_req_duration", "p(95)")
        if get("http_reqs", "count") < 1:
            raise MissingData("No requests completed")
        for name in ("http_req_failed", "slo_violations"):
            if get(name, "rate") > 1:
                raise MissingData(f"Invalid rate for {name}")
    except (FileNotFoundError, ValueError, AttributeError, KeyError, TypeError) as exc:
        raise MissingData(f"Incomplete k6 summary: {exc}") from exc


def local_run(config, record, files, stage, launch=None):
    record["load_started_at"] = now()
    stage("running")
    try:
        command = [
            k6_executable(), "run", "--summary-export", files["summary"], "--no-usage-report",
            "--out", f"json={files['samples']}",
            "--env", f"LOAD_PROFILE={config.profile}", "--env", "BASE_URL=http://localhost:8080",
            "--env", "LAB_CONFIG=" + (json.dumps(config.plan, separators=(",", ":")) if config.plan else ""),
            "load-tests/test.js"]
        code = launch(command) if launch else subprocess.run(command, cwd=ROOT, timeout=240).returncode
    finally:
        record["load_ended_at"] = now()
    record["k6_exit_code"] = code
    if code in (105, 130, -2, 3221225786):
        return "cancelled"
    if code not in (0, 99):
        raise RuntimeError(f"k6 exited with code {code}")
    stage("collecting")
    validate_summary(files["summary"])
    tool("collect-resource-samples.py", "--prometheus-url", config.prometheus_url,
         "--start", record["load_started_at"], "--end", record["load_ended_at"],
         "--step", "10", "--output", files["resources"])
    pending = files["results"].with_suffix(".pending")
    tool("summarize-run.py", "--summary", files["summary"], "--resources", files["resources"],
         "--policy", config.policy, "--profile", config.profile, "--output", pending)
    report = json.loads(pending.read_text(encoding="utf-8"))
    if config.plan:
        slo = config.plan["slo"]
        report["plan"] = config.plan
        report["slo_met"] = {
            "latency": report["latency_p95_ms"] < slo["latencyMs"],
            "errors": report["http_error_rate"] < slo["errorRate"],
            "violations": report["slo_violation_rate"] < slo["violationRate"],
        }
    status = "passed" if code == 0 and all(report["slo_met"].values()) else "slo_failed"
    report.update(run_id=record["run_id"], status=status)
    save(files["results"], report)
    pending.unlink()
    if config.plan:
        # Dashboard runs have independent thresholds; don't mix them into CLI medians.
        return status
    directory = files["results"].parent
    try:
        tool("compare-results.py", "--results-directory", directory,
             "--output", directory / "comparison.json")
    except (RuntimeError, OSError) as exc:
        record["comparison_warning"] = str(exc)
        print(f"Comparison failed: {exc}", file=sys.stderr)
    return status


def run(config):
    """Run synchronously. Operator mode returns after submission, not SLO evaluation."""
    run_id = uuid4().hex
    directory = ROOT / "results" / config.campaign
    directory.mkdir(parents=True, exist_ok=True)
    prefix = f"{config.policy}-{config.profile}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{run_id}"
    state = directory / f"{prefix}-run.json"
    files = {key: directory / f"{prefix}-{key}.{ext}" for key, ext in
             (("summary", "json"), ("resources", "csv"), ("results", "json"), ("samples", "ndjson"))}
    record = dict(run_id=run_id, config=asdict(config), context=CONTEXT, namespace="default",
                  started_at=now(), ended_at=None, error=None, artifacts={})

    def stage(status):
        record["status"] = status
        record["artifacts"] = {key: path.name for key, path in files.items() if path.exists()}
        save(state, record)
        print(f"{run_id}: {status}", flush=True)

    try:
        with exclusive(directory.parent):
            stage("checking")
            preflight(config)
            stage("resetting")
            reset(config)
            stage("activating")
            activate(config)
            if config.local:
                status = local_run(config, record, files, stage)
            else:
                name = "autoscale-" + config.profile
                kubectl("delete", "testruns.k6.io", name, "--ignore-not-found")
                kubectl("apply", "-f", "k8s/k6-comparison-script.yaml")
                kubectl("apply", "-f", f"k8s/k6-test-{config.profile}.yaml")
                record["test_run"] = name
                status = "submitted"
    except KeyboardInterrupt:
        status = "cancelled"
    except MissingData as exc:
        status, record["error"] = "missing_data", str(exc)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        status, record["error"] = "infrastructure_error", str(exc)
    record["ended_at"] = now()
    stage(status)
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy", choices=POLICIES, required=True)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--campaign", default="comparison")
    parser.add_argument("--prometheus-url", default="http://localhost:9090")
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    try:
        config = Config(**vars(args))
    except ValueError as exc:
        parser.error(str(exc))
    record = run(config)
    if record["error"]:
        print(record["error"], file=sys.stderr)
    print(f"Run metadata: results/{config.campaign}/*-{record['run_id']}-run.json")
    if record["status"] == "submitted":
        print("Operator submitted only. Watch: kubectl --context kind-autoscale-demo -n default get testrun -w")
    return 0 if record["status"] in ("passed", "slo_failed", "submitted") else 1


if __name__ == "__main__":
    sys.exit(main())
