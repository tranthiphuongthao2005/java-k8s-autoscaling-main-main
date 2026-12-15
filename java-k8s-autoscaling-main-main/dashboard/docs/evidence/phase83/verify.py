"""Independently reconcile k6 summaries, replica CSVs and exported reports."""
import csv, hashlib, io, json, math, statistics, urllib.request
from datetime import datetime
from pathlib import Path
root=Path.cwd()
data=Path(__file__).parent
uid=(data/"id.txt").read_text().strip()
def get(path,kind="json"):
    with urllib.request.urlopen("http://127.0.0.1:8000/api"+path,timeout=45) as r: raw=r.read()
    return json.loads(raw) if kind=="json" else raw
job=get("/tasks/"+uid)
assert len(job["rows"])==27
assert all(r["status"] in ("passed","slo_failed") for r in job["rows"])
catalog=get("/results")
runs=[r for r in catalog["history"] if r["campaign"]==uid]
assert len(runs)==27
ids={r["id"] for r in runs}
groups=[g for g in catalog["groups"] if g["campaign"]==uid]
assert len(groups)==9 and all(g["valid"]==3 for g in groups)
checks=[]
hashes={}
for entry in runs:
    rid=entry["id"]
    prefix=root/"results/dashboard"/(entry["policy"]+"-"+entry["profile"]+"-"+rid)
    paths={k:Path(str(prefix)+"-"+s) for k,s in
        dict(run="run.json",result="results.json",summary="summary.json",resources="resources.csv").items()}
    raw={k:json.loads(p.read_text()) for k,p in paths.items() if k!="resources"}
    result=raw["result"]
    metrics=raw["summary"]["metrics"]
    def metric(name,key):
        m=metrics[name]
        return m.get("values",m)[key]
    for key,value in dict(requests=metric("http_reqs","count"),latency_p95_ms=metric("http_req_duration","p(95)"),
        http_error_rate=metric("http_req_failed","value"),slo_violation_rate=metric("slo_violations","value")).items():
        assert math.isclose(result[key],value,rel_tol=1e-10), (rid,key)
    samples=list(csv.DictReader(paths["resources"].open()))
    times=[datetime.fromisoformat(s["timestamp"]).timestamp() for s in samples]
    assert len(times)>=2 and all(a<b for a,b in zip(times,times[1:]))
    hours=sum(float(s["replicas"])*(b-a)/3600 for s,a,b in zip(samples,times,times[1:]))
    price=result["cost_assumptions"]
    cost=hours*(price["cpu_request_cores"]*price["cpu_price_per_core_hour"]+
        price["memory_request_gib"]*price["memory_price_per_gib_hour"])
    assert math.isclose(result["estimated_resource_cost"],cost,rel_tol=1e-10)
    assert result["run_id"]==rid and result["status"]==entry["status"]
    for k,p in paths.items(): hashes[p.relative_to(root).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    checks.append(dict(id=rid,policy=entry["policy"],profile=entry["profile"],samples=len(samples),
        requests=result["requests"],p95=result["latency_p95_ms"],violation=result["slo_violation_rate"],cost=cost))
for group in groups:
    rows=[r for r in checks if (r["policy"],r["profile"])==(group["policy"],group["profile"])]
    assert math.isclose(group["latency_p95_ms"],statistics.median(r["p95"] for r in rows),rel_tol=1e-10)
    assert math.isclose(group["estimated_resource_cost"],statistics.median(r["cost"] for r in rows),rel_tol=1e-10)
comparisons=[c for c in catalog["comparisons"] if set(c["groups"])&{g["group"] for g in groups}]
assert len(comparisons)==3
for c in comparisons:
    for ext in ["json","csv","pdf"]:
        raw=get("/results/export/"+c["id"]+"/"+ext,"raw")
        (data/(c["id"]+"."+ext)).write_bytes(raw)
        if ext=="pdf": assert raw.startswith(b"%PDF")
        expected={e["id"] for e in runs if e["group"] in c["groups"]}
        if ext in ("csv","json"):
            exported=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))) if ext=="csv" else json.loads(raw)["runs"]
            assert {r["run_id"] for r in exported}==expected and len(exported)==9
            for row in exported:
                original=next(r for r in checks if r["id"]==row["run_id"])
                for key,source in (("requests","requests"),("run_latency_p95_ms" if ext=="csv" else "latency_p95_ms","p95"),
                    ("run_estimated_resource_cost" if ext=="csv" else "estimated_resource_cost","cost")):
                    assert math.isclose(float(row[key]),original[source],rel_tol=1e-10)
(data/"audit.json").write_text(json.dumps(dict(campaign=uid,job=job,runs=checks,groups=groups,
    comparisons=comparisons,sha256=hashes),indent=2))
print(json.dumps(dict(campaign=uid,verified=len(checks),groups=9,exports=9)))

