"""Group comparable measurements and rank only complete SLO-compliant policies."""
import csv
import hashlib
import json
from datetime import datetime
from math import isfinite
from statistics import median


def resources(path):
    if not path:
        return None
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            points = [(datetime.fromisoformat(r["timestamp"]), float(r["replicas"]),
                       float(r["cpu_cores"]), float(r["memory_gib"])) for r in csv.DictReader(stream)]
        if len(points)<2 or any(not isfinite(v) or v<0 for p in points for v in p[1:]):
            return None
        intervals = [(b[0]-a[0]).total_seconds() for a,b in zip(points,points[1:])]
        if min(intervals)<=0:
            return None
        def average(column):
            return sum(p[column]*dt for p,dt in zip(points,intervals))/sum(intervals)
        return dict(cpu_m=average(2)*1000, ram_mib=average(3)*1024,
                    replicas_avg=average(1), replicas_peak=max(p[1] for p in points))
    except (ValueError,KeyError,TypeError,OSError,csv.Error,OverflowError):
        return None


def enrich(values, items, paths):
    samples = [resources(paths.get(r.run_id,{}).get("resources")) for r in items]
    values["resource_runs"] = sum(s is not None for s in samples)
    for field in ("cpu_m","ram_mib","replicas_avg","replicas_peak"):
        values[field] = median(s[field] for s in samples) if all(samples) else None


def rank(rows, required, expected):
    complete = [r for r in rows if r["valid"]>=required]
    baseline = [r["estimated_resource_cost"] for r in complete if r["policy"]=="cpu"]
    cpu = baseline[0] if len(baseline)==1 else None
    eligible = []
    for r in rows:
        r["rank"] = None
        r["saving_pct"] = None
        if r["valid"]>=required:
            if cpu:
                r["saving_pct"] = 100*(cpu-r["estimated_resource_cost"])/cpu
            if r["passed"]==r["valid"]:
                eligible.append(r)
    def order(r):
        return (round(r["estimated_resource_cost"],15),r["latency_p95_ms"])
    previous = None
    for i,r in enumerate(sorted(eligible,key=order),1):
        r["rank"] = previous["rank"] if previous and order(previous)==order(r) else i
        previous = r
    if len(complete)<len(rows) or expected.difference(r["policy"] for r in complete):
        return "incomplete"
    if not eligible:
        return "none"
    if len({r["policy"] for r in complete})<2:
        return "single"
    return "ready"


def comparisons(groups, examples, campaigns):
    buckets = {}
    for row in groups:
        report = examples[row["group"]]
        plan = report.plan
        load = plan.model_dump(exclude={"policy","settings","recoverySeconds"}) if plan else None
        identity = [row["source"],row["campaign"],report.profile,load,report.cost_assumptions.model_dump()]
        if row.get("extended"):
            identity.append("extended")
        key = json.dumps(identity,sort_keys=True)
        buckets.setdefault(key,[]).append(row)
    result = []
    for key,rows in buckets.items():
        first = rows[0]
        plan = examples[first["group"]].plan
        batch = campaigns.get(first["campaign"],{}) if first["source"]=="benchmark" else {}
        required = batch.get("repeats",3)
        expected = {p["policy"] for p in batch.get("plans",[]) if p["profile"]==first["profile"]}
        status = rank(rows,required,expected)
        if not plan and first["source"]=="import":
            status = "unknown"
            for row in rows:
                row.update(rank=None,saving_pct=None)
        result.append(dict(id=hashlib.sha256(key.encode()).hexdigest()[:12],
                           groups=[r["group"] for r in rows],required=required,status=status,
                           missing=sorted(expected.difference(r["policy"] for r in rows)),
                           cpu_ms=plan.cpuMillis if plan else None,
                           seconds=sum(int(s.duration[:-1]) for s in plan.scenario.stages) if plan else None,
                           slo=plan.slo.model_dump() if plan else dict(latencyMs=500,errorRate=.01,violationRate=.05)))
    return result
