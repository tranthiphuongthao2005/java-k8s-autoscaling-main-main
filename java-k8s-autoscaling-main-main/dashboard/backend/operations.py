"""Fixed, local kind operations. No command arguments come from HTTP."""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from threading import Timer, Event

from tools.experiment import APP, CONTEXT, LAB_CONFIG, ROOT, exclusive
from . import cluster

ACTIONS = ("setup", "deploy", "rebuild")
CHARTS = "https://prometheus-community.github.io/helm-charts"
OPERATOR = "https://raw.githubusercontent.com/grafana/k6-operator/main/bundle.yaml"
METRICS = "https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml"


def command(args, log, *, capture=False, timeout=900):
    """Stream output without a shell. Captured discovery data never enters the log."""
    env = dict(os.environ, KIND_EXPERIMENTAL_PROVIDER="docker")
    if capture:
        result = subprocess.run(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=30)
        if result.returncode:
            raise RuntimeError(f"{args[0]} {args[1]} failed (exit {result.returncode})")
        return result.stdout
    expired = Event()
    with subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace") as proc:
        def expire():
            expired.set()
            proc.kill()

        timer = Timer(timeout, expire)
        timer.start()
        try:
            for line in proc.stdout:
                if line.strip():
                    log(line.strip()[:1000])
            code = proc.wait()
        finally:
            timer.cancel()
    if expired.is_set():
        raise RuntimeError(f"{args[0]} timed out after {timeout}s")
    if code:
        raise RuntimeError(f"{args[0]} {args[1]} failed (exit {code})")


def prepare(action, log, step):
    required = ["docker", "kind", "kubectl"]
    if action == "setup":
        required.append("helm")
    for name in required:
        if not shutil.which(name):
            raise RuntimeError(f"Missing tool: {name}")
    step("Checking Docker and kind")
    command(["docker", "info", "--format", "{{.ServerVersion}}"], log, capture=True)
    names = command(["kind", "get", "clusters"], log, capture=True).splitlines()
    if APP not in names and action != "setup":
        raise RuntimeError("Missing kind cluster autoscale-demo. Run setup first.")
    LAB_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=LAB_CONFIG.parent) as folder:
        path = Path(folder) / "config"
        if APP in names:
            state = command(["docker", "inspect", "--format", "{{.State.Status}}",
                             APP + "-control-plane"], log, capture=True).strip()
            if state != "running":
                raise RuntimeError(f"autoscale-demo-control-plane is {state}. Start the existing kind node first.")
            command(["kind", "export", "kubeconfig", "--name", APP, "--kubeconfig", str(path)], log)
        else:
            step("Creating kind cluster autoscale-demo")
            command(["kind", "create", "cluster", "--name", APP, "--config", "kind-config.yaml",
                     "--kubeconfig", str(path), "--wait", "180s"], log)
        # Use credentials exported from the named Docker cluster, never the current kubeconfig.
        with cluster.connect(path) as api:
            cluster.client.CoreV1Api(api).read_namespace("default", _request_timeout=cluster.TIMEOUT)
        path.replace(LAB_CONFIG)


def execute(action, log, step):
    if action not in ACTIONS:
        raise ValueError("Unknown operation")
    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    with exclusive(results):
        prepare(action, log, step)
        deploy(action, log, step)


def deploy(action, log, step):
    def kube(*args, ns="default", capture=False):
        namespace = ["--namespace", ns] if ns else []
        return command(["kubectl", "--kubeconfig", str(LAB_CONFIG), "--context", CONTEXT,
                        *namespace, *args], log, capture=capture)

    def chart(release, name, *args):
        command(["helm", "upgrade", "--install", release, name, "--repo", CHARTS,
                 "--kubeconfig", str(LAB_CONFIG), "--kube-context", CONTEXT, "--namespace", "default",
                 "--wait", "--timeout", "10m", *args], log)

    def apply(file):
        kube("apply", "-f", file)

    def build(image, folder):
        command(["docker", "build", "-t", image, folder], log)
        command(["kind", "load", "docker-image", image, "--name", APP], log)

    step("Checking active load tests")
    resources = kube("api-resources", "--api-group=k6.io", "-o", "name", capture=True)
    if "testruns.k6.io" in resources.split():
        runs = json.loads(kube("get", "testruns.k6.io", "-o", "json", capture=True))
        if any(r.get("status", {}).get("stage") not in ("finished", "error") for r in runs["items"]):
            raise RuntimeError("A k6 TestRun is still active")

    if action == "setup":
        step("Installing Metrics Server")
        kube("apply", "-f", METRICS, ns="kube-system")
        kube("patch", "deployment", "metrics-server", "--type=json", "-p",
             '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]',
             ns="kube-system")
        kube("rollout", "status", "deployment/metrics-server", "--timeout=180s", ns="kube-system")
        step("Installing Prometheus and Grafana")
        chart("monitoring", "kube-prometheus-stack",
              "--set", "prometheus.service.type=NodePort,prometheus.service.nodePort=30090",
              "--set", "prometheus.prometheusSpec.enableRemoteWriteReceiver=true",
              "--set", "grafana.service.type=NodePort,grafana.service.nodePort=30300")
        prometheus = "statefulset/prometheus-monitoring-kube-prometheus-prometheus"
        kube("wait", "--for=create", prometheus, "--timeout=600s")
        kube("rollout", "status", prometheus, "--timeout=600s")
        for file in sorted((ROOT / "k8s").glob("grafana-dashboard-*.yaml")):
            apply(str(file))
        step("Installing k6 Operator and monitors")
        # The upstream bundle declares its own namespace and cluster-scoped CRDs.
        kube("apply", "--server-side", "-f", OPERATOR, ns=None)
        kube("wait", "--for=condition=Established", "crd/testruns.k6.io", "--timeout=120s")
        apply("k8s/k6-service-and-service-monitor.yaml")
        apply("k8s/k6-testrun-service-monitor.yaml")
        step("Building forecast image")
        build("autoscale-forecast-controller:latest", "forecast-controller")

    if action in ("setup", "rebuild"):
        step("Building and loading application image")
        build(APP + ":latest", ".")
    step("Deploying Spring Boot")
    apply("k8s/deployment.yaml")
    apply("k8s/app-nodeport.yaml")
    if action in ("setup", "rebuild"):
        kube("rollout", "restart", "deployment/" + APP)
    kube("rollout", "status", "deployment/" + APP, "--timeout=180s")
    if action == "setup":
        step("Installing Prometheus Adapter")
        apply("k8s/app-service-monitor.yaml")
        chart("prometheus-adapter", "prometheus-adapter", "-f", "k8s/prometheus-adapter-values.yaml")
        other = kube("get", "hpa/autoscale-demo-rps", "deployment/autoscale-forecast-scaler",
                     "--ignore-not-found", "-o", "name", capture=True)
        if not other.strip():
            apply("k8s/hpa-demo.yaml")
        else:
            log("Preserving existing scaling policy")
    step("Verifying application rollout")
    kube("wait", "--for=condition=available", "deployment/" + APP, "--timeout=120s")
