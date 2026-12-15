"""Validated local experiments with a per-run manifest and an owned k6 process."""
import json
import csv
import subprocess
import time
from contextlib import nullcontext
from dataclasses import asdict
from threading import Thread
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from tools import experiment as runner
from . import cluster, accuracy, recovery


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Stage(Model):
    duration: str = Field(pattern=r"^[1-9][0-9]{0,2}s$")
    target: int = Field(ge=0, le=100)


class Scenario(Model):
    executor: Literal["ramping-arrival-rate"]
    startRate: int = Field(ge=1, le=100)
    timeUnit: Literal["1s"]
    stages: list[Stage] = Field(min_length=1, max_length=12)
    preAllocatedVUs: Literal[100]
    maxVUs: Literal[300]


class Settings(Model):
    min: int = Field(ge=1, le=10)
    max: int = Field(ge=1, le=10)
    target: float = Field(ge=0.1, le=100, multiple_of=0.1)
    up: int | None = Field(default=None, ge=0, le=3600)
    down: int = Field(ge=0, le=3600)
    samples: int | None = Field(default=None, ge=2, le=13)
    horizon: int | None = Field(default=None, ge=1, le=120)


class Fixed(Model):
    min: int = Field(ge=1, le=5)
    max: int = Field(ge=1, le=5)


class SLO(Model):
    latencyMs: int = Field(ge=1, le=60000)
    errorRate: float = Field(ge=0.0001, le=1)
    violationRate: float = Field(ge=0.0001, le=1)


class Plan(Model):
    version: Literal[1]
    policy: Literal["cpu", "requests", "forecast", "fixed"]
    profile: Literal["burst", "periodic", "ramp", "custom", "stress"]
    settings: Settings | Fixed
    cpuMillis: int = Field(ge=1, le=2000)
    scenario: Scenario
    recoverySeconds: Literal[60,120,180] | None = None
    slo: SLO

    @model_validator(mode="after")
    def validate_plan(self):
        p = self.settings
        if p.min > p.max:
            raise ValueError("Invalid replica bounds")
        if self.policy == "fixed":
            if not isinstance(p,Fixed) or p.min != p.max:
                raise ValueError("Fixed requires one replica count")
        elif isinstance(p,Fixed):
            raise ValueError("Missing autoscaling settings")
        elif self.policy == "forecast":
            if p.samples is None or p.horizon is None or p.up is not None:
                raise ValueError("Invalid forecast settings")
        elif p.up is None or p.samples is not None or p.horizon is not None:
            raise ValueError("Invalid HPA settings")
        if self.policy == "cpu" and not p.target.is_integer():
            raise ValueError("CPU target must be an integer")
        stages = self.scenario.stages
        duration = sum(int(s.duration[:-1]) for s in stages)
        if not 20 <= duration <= 180:
            raise ValueError("Total duration must be 20–180 seconds")
        if self.profile != "custom":
            base = self.scenario.startRate
            peak = max(s.target for s in stages)
            if self.profile=="stress" and (peak>20 or duration>120 or self.cpuMillis>200):
                raise ValueError("Stress limit exceeded")
            boundaries, targets = {
                "stress": ([28,56,84,112,140], [base,(base+peak+1)//2,peak,peak,base]),
                "burst": ([30, 40, 100, 110, 140], [base, peak, peak, base, base]),
                "periodic": ([20, 40, 60, 80, 100, 120, 140], [base, peak, base, peak, base, peak, base]),
                "ramp": ([20, 80, 110, 140], [base, peak, peak, base]),
            }[self.profile]
            ends = [(t * duration + 70) // 140 for t in boundaries]
            expected = [(f"{b-a}s", target) for a, b, target in zip([0]+ends, ends, targets)]
            if peak <= base or [(s.duration, s.target) for s in stages] != expected:
                raise ValueError("Stages do not match the selected preset")
        return self


def resources(plan):
    if plan.policy == "fixed":
        return [{"apiVersion":"autoscaling/v1","kind":"Scale","metadata":{"name":runner.APP},
                 "spec":{"replicas":plan.settings.min}}]
    path = runner.ROOT / "k8s" / (runner.POLICIES[plan.policy] + ".yaml")
    docs = list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
    spec = docs[-1]["spec"]
    p = plan.settings
    if plan.policy != "forecast":
        spec.update(minReplicas=p.min, maxReplicas=p.max)
        spec["behavior"]["scaleUp"]["stabilizationWindowSeconds"] = p.up
        spec["behavior"]["scaleDown"]["stabilizationWindowSeconds"] = p.down
        metric = spec["metrics"][0]
        if plan.policy == "cpu":
            metric["resource"]["target"]["averageUtilization"] = int(p.target)
        else:
            metric["external"]["target"]["averageValue"] = f"{p.target:g}"
    else:
        pod = spec["template"]["spec"]
        container = pod["containers"][0]
        values = dict(MIN_REPLICAS=p.min, MAX_REPLICAS=p.max, TARGET_RPS_PER_POD=p.target,
                      FORECAST_HORIZON_SECONDS=p.horizon, SCALE_DOWN_STABILIZATION_SECONDS=p.down)
        for item in container["env"]:
            if item["name"] in values:
                item["value"] = str(values[item["name"]])
        container["env"].append({"name": "FORECAST_SAMPLES", "value": str(p.samples)})
        container["env"].append({"name": "LAB_FORECAST_TRACE", "value": "1"})
        # Existing local images contain the original fixed six-sample module.
        name = "autoscale-forecast-module"
        module = (runner.ROOT / "forecast-controller/forecast.py").read_text(encoding="utf-8")
        docs.insert(0, {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name},
                        "data": {"forecast.py": module}})
        pod["volumes"] = [{"name": "forecast", "configMap": {"name": name}}]
        container["volumeMounts"] = [{"name": "forecast", "mountPath": "/app/forecast.py",
                                      "subPath": "forecast.py", "readOnly": True}]
    return docs


class Cancelled(Exception):
    pass


def launch(command, checkpoint, log):
    with subprocess.Popen(command, cwd=runner.ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace") as proc:
        def consume():
            for line in proc.stdout:
                if line.strip() and not line.startswith("running ("):
                        message = line.strip()[:500]
                        try:
                            log(message)
                        except UnicodeEncodeError:
                            # Keep draining the pipe on legacy Windows consoles.
                            log(ascii(message))
        reader = Thread(target=consume, daemon=True)
        reader.start()
        deadline = time.monotonic() + 240
        try:
            while proc.poll() is None:
                checkpoint(0.25)
                if time.monotonic() >= deadline:
                    raise TimeoutError("k6 timeout")
            return proc.returncode
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            reader.join(3)


def existing():
    items = json.loads(runner.kubectl("get", "hpa", "-o", "json"))["items"]
    active = [h for h in items if h["spec"]["scaleTargetRef"]["name"] == runner.APP]
    scaler = runner.kubectl("get", "deployment", runner.SCALER, "--ignore-not-found", "-o", "json")
    if scaler:
        active.append(json.loads(scaler))
    if len(active) > 1 or any(x["metadata"]["name"] not in (runner.APP, runner.APP+"-rps", runner.SCALER)
                              for x in active):
        raise RuntimeError("Unexpected scaling controllers for autoscale-demo")
    return [{"apiVersion": obj["apiVersion"], "kind": obj["kind"], "spec": obj["spec"],
             "metadata": {"name": obj["metadata"]["name"], "labels": obj["metadata"].get("labels", {})}}
            for obj in active]


def fixed_ready(count):
    deploy = json.loads(runner.kubectl("get","deployment",runner.APP,"-o","json"))
    status = deploy["status"]
    return (deploy["spec"]["replicas"] == count
            and status.get("observedGeneration",0) >= deploy["metadata"]["generation"]
            and all(status.get(key)==count for key in ("replicas","readyReplicas","availableReplicas"))
            and not existing())


def execute(plan, run_id, stop, notify, log, *, locked=False):
    data = plan.model_dump(exclude_none=True)
    fixed = plan.policy=="fixed"
    campaign = "extended" if fixed or plan.profile=="stress" else "dashboard"
    config = runner.Config(plan.policy, plan.profile, campaign, "http://127.0.0.1:9090", True, data)
    folder = runner.ROOT / "results" / config.campaign
    folder.mkdir(parents=True, exist_ok=True)
    prefix = f"{plan.policy}-{plan.profile}-{run_id}"
    files = {key: folder / f"{prefix}-{key}.{ext}" for key, ext in
             (("summary","json"),("resources","csv"),("results","json"),("samples","ndjson"),("policy","yaml"))}
    record = dict(run_id=run_id, config=asdict(config), context=runner.CONTEXT, namespace="default",
                  started_at=runner.now(), ended_at=None, error=None)

    def stage(status):
        record["status"] = status
        record["artifacts"] = {key:path.name for key,path in files.items() if path.exists()}
        runner.save(folder / f"{prefix}-run.json", record)
        notify(status, record.get("load_ended_at" if status=="recovering" else "load_started_at"))

    def checkpoint(seconds=0):
        if stop.wait(seconds):
            raise Cancelled()

    try:
        with nullcontext() if locked else runner.exclusive(folder.parent):
            stage("checking")
            if not runner.LAB_CONFIG.is_file():
                raise RuntimeError("Missing dashboard/backend/data/kind.yaml. Check the lab environment.")
            with cluster.connect(runner.LAB_CONFIG):
                pass
            runner.preflight(config)
            before = existing()
            replicas = runner.kubectl("get", "deployment", runner.APP, "-o", "jsonpath={.spec.replicas}")
            files["policy"].write_text(yaml.safe_dump_all(resources(plan)), encoding="utf-8")
            checkpoint()
            stage("resetting")
            restore = True
            try:
                runner.reset(config, checkpoint)
                checkpoint()
                stage("activating")
                if fixed:
                    count = plan.settings.min
                    runner.kubectl("scale","deployment/"+runner.APP,f"--replicas={count}")
                    query = 'kube_deployment_spec_replicas{namespace="default",deployment="autoscale-demo"}'
                    runner.wait_until(lambda:fixed_ready(count) and runner.metric(config,query)==count,
                                      "fixed replicas Ready and visible in Prometheus",checkpoint=checkpoint)
                    log(f"Fixed Replicas: {count} Ready, no autoscaler")
                else:
                    runner.activate(config, files["policy"], checkpoint)
                    current = existing()
                    expected = {"cpu":runner.APP,"requests":runner.APP+"-rps","forecast":runner.SCALER}
                    if len(current) != 1 or current[0]["metadata"]["name"] != expected[plan.policy]:
                        raise RuntimeError("Could not confirm a single scaling policy")
                    log("Active controller: " + expected[plan.policy])
                checkpoint()
                status = runner.local_run(config, record, files, stage, lambda cmd: launch(cmd, checkpoint, log))
                if status == "cancelled":
                    raise Cancelled()
                if fixed and not fixed_ready(count):
                    raise RuntimeError("Fixed replicas changed during the experiment")
                if fixed:
                    with files["resources"].open(encoding="utf-8-sig",newline="") as stream:
                        samples = list(csv.DictReader(stream))
                    if len(samples)<2 or any(int(r["replicas"])!=count for r in samples):
                        raise runner.MissingData("Fixed replica count does not match Prometheus samples")
                if plan.policy == "forecast" and status in ("passed","slo_failed"):
                    files["forecast"] = folder / f"{prefix}-forecast.json"
                    try:
                        trace = accuracy.collect(record, plan.settings.horizon, config.prometheus_url)
                        runner.save(files["forecast"], trace)
                        log(f"Forecast: {trace['count']} valid pairs")
                    except Exception as exc:
                        # Optional telemetry must not invalidate k6 or cost results.
                        record["forecast_warning"] = type(exc).__name__
                        log("Forecast evaluation unavailable: " + type(exc).__name__)
                if plan.recoverySeconds and status in ("passed","slo_failed"):
                    stage("recovering")
                    files["recovery"] = folder / f"{prefix}-recovery.json"
                    try:
                        observation = recovery.collect(record,plan,files["results"],stop)
                        if observation is None:
                            record["recovery_warning"] = "interrupted"
                        else:
                            runner.save(files["recovery"],observation)
                            log("Recovery: "+json.dumps(observation["summary"]))
                    except Exception as exc:
                        record["recovery_warning"] = type(exc).__name__
                        log("Recovery unavailable: "+type(exc).__name__)
                restore = fixed
            finally:
                if restore:
                    stage("restoring")
                    runner.kubectl("delete", "hpa", runner.APP, runner.APP+"-rps", "--ignore-not-found")
                    runner.kubectl("delete", "deployment", runner.SCALER, "--ignore-not-found", "--cascade=foreground")
                    runner.kubectl("scale", "deployment/"+runner.APP, "--replicas="+replicas)
                    if before:
                        previous = folder / f"{prefix}-previous.yaml"
                        previous.write_text(yaml.safe_dump_all(before), encoding="utf-8")
                        runner.kubectl("apply", "-f", str(previous))
    except Cancelled:
        status = "cancelled"
    except runner.MissingData as exc:
        status, record["error"] = "missing_data", str(exc)
    except Exception as exc:
        status = "infrastructure_error"
        record["error"] = str(exc)[:500] if isinstance(exc, (RuntimeError, TimeoutError)) else type(exc).__name__
    record["ended_at"] = runner.now()
    stage(status)
    return record
