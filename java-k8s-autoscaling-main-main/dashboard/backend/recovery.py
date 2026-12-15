"""Post-load observation, independent of the k6 SLO and load-window cost."""
import json
import math
import time
from datetime import datetime

from . import metrics

STEP = 5
DESIRED = 'kube_deployment_spec_replicas{namespace="default",deployment="autoscale-demo"}'


def transitions(scenario, start, end):
    rate = scenario["startRate"]
    rise = fall = None
    t = start
    for stage in scenario["stages"]:
        if t >= end:
            break
        target = stage["target"]
        if target > rate:
            if rise is None:
                rise = t
            fall = None
        elif target < rate and rise is not None and fall is None:
            fall = t
        rate = target
        t += int(stage["duration"][:-1])
    return rise, fall if fall is not None else end


def evaluate(raw):
    points = raw["points"]
    start, end, seconds = raw["load_start"], raw["load_end"], raw["seconds"]
    if seconds not in (60,120,180) or not 0 < end-start <= 300:
        raise ValueError("Invalid observation window")
    rise, fall = transitions(raw["scenario"],start,end)
    expected = list(range(start,end,STEP)) + list(range(end,end+seconds+1,STEP))
    if [p["time"] for p in points] != expected:
        raise ValueError("Invalid sample grid")
    for p in points:
        for key in ("ready","desired"):
            n = p[key]
            if n is not None and (type(n) not in (int,float) or not 0<=n<=10000 or not float(n).is_integer()):
                raise ValueError("Invalid replica count")
    baseline = up = down = None
    reason = "fixed" if raw["policy"]=="fixed" else "no_rise" if rise is None else None
    if not reason:
        baseline = next(p["ready"] for p in reversed(points) if p["time"]<=rise)
        if baseline is None:
            reason = "missing"
        else:
            # Stop at a gap rather than reporting a later sample as the first transition.
            reason = "no_scale"
            for p in points:
                if p["time"]<=rise:
                    continue
                if p["ready"] is None or (p["time"]>=fall and p["desired"] is None):
                    reason = "missing"
                    break
                if up is None and p["ready"]>baseline:
                    up = p["time"]
                    reason = "pending"
                if up is not None and p["time"]>=fall and max(p["ready"],p["desired"])<=baseline:
                    down = p["time"]
                    reason = None
                    break
    post = [p["desired"] for p in points if p["time"]>=end]
    price = raw["cost_assumptions"]
    hourly = (price["cpu_request_cores"]*price["cpu_price_per_core_hour"]+
              price["memory_request_gib"]*price["memory_price_per_gib_hour"])
    if not math.isfinite(hourly) or hourly<0:
        raise ValueError("Invalid unit price")
    pod_seconds = None if None in post else sum(post[:-1])*STEP
    return dict(rise=rise,fall=fall,baseline=baseline,up_at=up,down_at=down,reason=reason,
                ready_delay_s=None if up is None else up-rise,
                recovery_delay_s=None if down is None else down-fall,
                pod_minutes=None if pod_seconds is None else pod_seconds/60,
                cost_usd=None if pod_seconds is None else pod_seconds*hourly/3600)


def collect(record, plan, result_path, stop):
    start,end = [datetime.fromisoformat(record[k]).timestamp()
                 for k in ("load_started_at","load_ended_at")]
    # Use whole-second evaluation timestamps as in the resource collector.
    start,end = int(start),int(end)
    seconds = plan.recoverySeconds
    if stop.wait(max(0,end+seconds-time.time())):
        return None
    series = {}
    for key,query in (("ready",metrics.QUERIES["pods"]),("desired",DESIRED),("rps",metrics.QUERIES["rps"])):
        series[key] = metrics.fetch(query,start,end-1,STEP)
        series[key].update(metrics.fetch(query,end,end+seconds,STEP))
    times = list(range(start,end,STEP)) + list(range(end,end+seconds+1,STEP))
    points = [dict(time=t,**{k:v.get(t) for k,v in series.items()}) for t in times]
    result = json.loads(result_path.read_text(encoding="utf-8"))
    raw = dict(run_id=record["run_id"],load_start=start,load_end=end,seconds=seconds,
               policy=plan.policy,scenario=plan.scenario.model_dump(),points=points,
               cost_assumptions=result["cost_assumptions"],step=STEP)
    return {**raw,"summary":evaluate(raw)}


def stored(paths,uid,read):
    if "recovery" not in paths:
        return None
    try:
        raw = read(paths["recovery"])
        if raw["run_id"]==uid:
            return {**raw,"summary":evaluate(raw)}
    except (ValueError,TypeError,KeyError,OSError,OverflowError,AttributeError):
        pass
    return None
