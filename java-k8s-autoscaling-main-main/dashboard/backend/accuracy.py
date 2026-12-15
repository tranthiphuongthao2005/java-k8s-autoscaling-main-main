"""Evaluate recorded predictions at exact Prometheus target timestamps."""
import json
import math
from datetime import datetime

import httpx

from tools import experiment as runner


def valid(value):
    return type(value) in (int,float) and 0 <= value < 1e100


def evaluate(points, horizon, start, end):
    if type(horizon) is not int or not 1 <= horizon <= 120 or not 0 < start < end:
        raise ValueError("Invalid forecast interval")
    aligned = {}
    for p in points:
        if not isinstance(p,dict):
            continue
        origin, issued = p.get("origin_ms"), p.get("issued_ms")
        if type(origin) is not int or type(issued) is not int:
            continue
        target = origin + horizon*1000
        if not (start <= origin <= issued < target <= end):
            continue
        if not valid(p.get("predicted")) or p.get("horizon_s")!=horizon:
            continue
        if target in aligned and aligned[target]["issued_ms"]<=issued:
            continue
        actual = p.get("actual") if p.get("observed_ms")==target else None
        aligned[target] = dict(origin_ms=origin,issued_ms=issued,target_ms=target,horizon_s=horizon,
                               predicted=p["predicted"],actual=actual if valid(actual) else None,
                               observed_ms=target if valid(actual) else None)
    rows = [aligned[t] for t in sorted(aligned)]
    errors = [r["predicted"]-r["actual"] for r in rows if r["actual"] is not None]
    n = len(errors)
    return dict(points=rows,horizon_s=horizon,start_ms=start,end_ms=end,count=n,
                mae=math.fsum(map(abs,errors))/n if n else None,
                rmse=math.sqrt(math.fsum(e*e for e in errors)/n) if n else None)


def observe(client, target):
    try:
        response = client.get("/api/v1/query",params={"query":runner.RPS,"time":f"{target//1000}.{target%1000:03}"})
        payload = response.raise_for_status().json()
        rows = payload["data"]["result"]
        if payload["status"]=="success" and len(rows)==1:
            timestamp,value = rows[0]["value"]
            return round(float(timestamp)*1000),float(value)
    except (httpx.HTTPError,ValueError,TypeError,KeyError,OverflowError,IndexError):
        pass
    return None,None


def collect(record,horizon,url):
    start,end = [round(datetime.fromisoformat(record[k]).timestamp()*1000)
                 for k in ("load_started_at","load_ended_at")]
    logs = runner.kubectl("logs","deployment/"+runner.SCALER,"--tail=500")
    predictions = []
    for line in logs.splitlines():
        if line.startswith("LAB_FORECAST "):
            try:
                predictions.append(json.loads(line.split(" ",1)[1]))
            except ValueError:
                continue
    points = evaluate(predictions,horizon,start,end)["points"]
    with httpx.Client(base_url=url,timeout=2,trust_env=False) as client:
        for point in points:
            point["observed_ms"],point["actual"] = observe(client,point["target_ms"])
    return dict(run_id=record["run_id"],query=runner.RPS,**evaluate(points,horizon,start,end))
