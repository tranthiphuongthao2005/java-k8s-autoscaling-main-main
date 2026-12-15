"""Read completed run files and SQLite imports without trusting artifact paths."""
import hashlib
import json
import sqlite3
from math import isclose
from contextlib import closing
from statistics import median
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import Field, model_validator

from tools import experiment as runner
from .experiments import Model, Plan
from .comparison import comparisons, enrich
from . import exports, recovery

FILES = dict(run="run.json", results="results.json", summary="summary.json", forecast="forecast.json",recovery="recovery.json",
             samples="samples.ndjson", resources="resources.csv", policy="policy.yaml")
FIELDS = ("http_error_rate", "latency_p95_ms", "slo_violation_rate", "replica_hours",
          "estimated_resource_cost")
LEGACY = ("latency_p95_below_500ms", "http_error_rate_below_1_percent",
          "combined_violation_rate_below_5_percent")


class Prices(Model):
    cpu_price_per_core_hour: float = Field(ge=0, le=1e9)
    memory_price_per_gib_hour: float = Field(ge=0, le=1e9)
    cpu_request_cores: float = Field(gt=0, le=1e9)
    memory_request_gib: float = Field(gt=0, le=1e9)


class Report(Model):
    run_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    policy: Literal["cpu","requests","forecast","fixed"]
    profile: Literal["burst","periodic","ramp","custom","stress"]
    status: Literal["passed","slo_failed"]
    requests: int = Field(gt=0, le=10**12)
    latency_p95_ms: float = Field(ge=0, le=1e12)
    http_error_rate: float = Field(ge=0, le=1)
    slo_violation_rate: float = Field(ge=0, le=1)
    replica_hours: float = Field(gt=0, le=1e12)
    estimated_resource_cost: float = Field(ge=0, le=1e12)
    cpu_request_core_hours: float = Field(ge=0)
    memory_request_gib_hours: float = Field(ge=0)
    cost_assumptions: Prices
    slo_met: dict[str,bool]
    plan: Plan | None = None

    @model_validator(mode="after")
    def check(self):
        if (self.policy=="fixed" or self.profile=="stress") and not self.plan:
            raise ValueError("Extended reports require a plan")
        if self.plan and (self.plan.policy,self.plan.profile) != (self.policy,self.profile):
            raise ValueError("Plan mismatch")
        slo = self.plan.slo if self.plan else None
        keys = ("latency","errors","violations") if slo else LEGACY
        tests = (self.latency_p95_ms < (slo.latencyMs if slo else 500),
                 self.http_error_rate < (slo.errorRate if slo else .01),
                 self.slo_violation_rate < (slo.violationRate if slo else .05))
        if self.slo_met != dict(zip(keys,tests)) or (self.status=="passed" and not all(tests)):
            raise ValueError("Invalid SLO flags")
        price = self.cost_assumptions
        cpu = self.replica_hours * price.cpu_request_cores
        memory = self.replica_hours * price.memory_request_gib
        cost = cpu * price.cpu_price_per_core_hour + memory * price.memory_price_per_gib_hour
        if not (isclose(cpu,self.cpu_request_core_hours) and isclose(memory,self.memory_request_gib_hours)
                and isclose(cost,self.estimated_resource_cost,abs_tol=1e-12)):
            raise ValueError("Inconsistent resource cost")
        return self


def initialize(db, folder):
    db.execute("CREATE TABLE IF NOT EXISTS imports (id TEXT PRIMARY KEY, data TEXT, added TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS trial_logs (id TEXT PRIMARY KEY, data TEXT)")
    # Logs saved before the first migration from in-memory tasks.
    for path in folder.glob("jobs-before-5-*.json"):
        try:
            jobs = json.loads(path.read_text(encoding="utf-8-sig"))
            for job in jobs if isinstance(jobs,list) else [jobs]:
                if job["action"]=="experiment" and isinstance(job["logs"],list):
                    db.execute("INSERT OR IGNORE INTO trial_logs VALUES (?,?)",
                               (job["id"],json.dumps(job["logs"][-500:])))
        except (OSError,ValueError,TypeError,KeyError):
            continue


def files():
    root = (runner.ROOT / "results").resolve()
    for path in root.glob("*/*-run.json"):
        if path.resolve().parent != path.parent or path.is_symlink():
            continue
        prefix = path.name[:-len("run.json")]
        paths = {k:path.with_name(prefix+suffix) for k,suffix in FILES.items()}
        yield {k:p for k,p in paths.items() if p.is_file() and not p.is_symlink() and p.resolve().parent==path.parent}


def read(path):
    if path.stat().st_size > 1024*1024:
        raise ValueError("Oversized record")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    json.dumps(data,allow_nan=False)
    if not isinstance(data,dict):
        raise ValueError("Invalid record")
    return data


def catalog(db):
    campaigns, examples = {}, {}
    extended_batches = set()
    batches, previous, reports = {}, set(), {}
    for (raw,) in db.execute("SELECT data FROM benchmarks"):
        batch = json.loads(raw)
        campaigns[batch["id"]] = batch.get("batch",{})
        if any(p["policy"]=="fixed" or p["profile"]=="stress" for p in campaigns[batch["id"]].get("plans",[])):
            extended_batches.add(batch["id"])
        for row in batch["rows"]:
            previous.update(a["run_id"] for a in row.get("attempts",[]))
            if row.get("run_id"):
                batches[row["run_id"]] = (batch["id"], row["status"])
    history, paths, warnings = {}, {}, 0
    for artifacts in files():
        try:
            record = read(artifacts["run"])
            uid, config = record["run_id"], record["config"]
            if not isinstance(uid,str) or not isinstance(config,dict) or uid in history or not all(
                    isinstance(v,str) for v in (record["started_at"],record["status"],config["policy"],config["profile"])):
                raise ValueError("Invalid run")
            batch, state = batches.get(uid,(None,record["status"]))
            campaign = artifacts["run"].parent.name
            source = "benchmark" if batch else "single" if config.get("plan") else "cli"
            entry = dict(id=uid, policy=config["policy"],profile=config["profile"],source=source,
                         extended=batch in extended_batches or config["policy"]=="fixed" or config["profile"]=="stress",
                         campaign=batch or campaign, started=record.get("started_at"),status=state,
                         error=record.get("error"), files=list(artifacts), replaced=uid in previous)
            history[uid], paths[uid] = entry, artifacts
            if config.get("plan"):
                plan = Plan.model_validate(config["plan"])
                if (plan.policy,plan.profile)!=(entry["policy"],entry["profile"]):
                    raise ValueError("Inconsistent plan")
                entry["plan"] = plan.model_dump(exclude_none=True)
            if state in ("passed","slo_failed") and uid not in previous:
                report = Report.model_validate(read(artifacts["results"]))
                if (report.run_id,report.status,report.policy,report.profile,report.plan) != (
                        uid,state,entry["policy"],entry["profile"],Plan.model_validate(entry["plan"]) if entry.get("plan") else None):
                    raise ValueError("Inconsistent result")
                reports[uid] = report
        except (KeyError,ValueError,TypeError,OSError,RecursionError):
            warnings += 1
    for uid, raw, added in db.execute("SELECT id,data,added FROM imports"):
        if uid in history or uid in previous or uid in batches:
            continue
        r = Report.model_validate_json(raw)
        history[uid] = dict(id=uid, policy=r.policy, profile=r.profile, source="import", campaign="import",
                            extended=r.policy=="fixed" or r.profile=="stress",
                            started=added,status=r.status,files=["results"],plan=r.plan.model_dump(exclude_none=True) if r.plan else None)
        reports[uid] = r
    groups = {}
    for uid, r in reports.items():
        entry = history[uid]
        load_plan = r.plan.model_dump(exclude_none=True,exclude={"recoverySeconds"}) if r.plan else None
        key = json.dumps([entry["source"],entry["campaign"],r.policy,r.profile,
                          load_plan,r.cost_assumptions.model_dump()],sort_keys=True)
        entry["group"] = hashlib.sha256(key.encode()).hexdigest()[:12]
        groups.setdefault(key,[]).append(r)
    summary = []
    for items in groups.values():
        first = history[items[0].run_id]
        examples[first["group"]] = items[0]
        values = {k:median(getattr(r,k) for r in items) for k in FIELDS}
        enrich(values,items,paths)
        values["pod_minutes"] = values.pop("replica_hours") * 60
        summary.append(dict(**{k:first[k] for k in ("group","source","campaign","policy","profile","extended")},
                            valid=len(items),passed=sum(r.status=="passed" and all(r.slo_met.values()) for r in items),
                            **values))
    return dict(history=sorted(history.values(),key=lambda e:str(e["started"]),reverse=True),
                groups=summary,comparisons=comparisons(summary,examples,campaigns),warnings=warnings), paths, reports


def router(database):
    api = APIRouter(prefix="/api/results")

    @api.get("")
    def list_results():
        with closing(sqlite3.connect(database)) as db:
            return catalog(db)[0]

    @api.get("/export/{scope}/{kind}")
    def export(scope:str,kind:Literal["csv","json","pdf"]):
        with closing(sqlite3.connect(database)) as db:
            doc = exports.snapshot(*catalog(db),scope,read)
        return exports.download(doc,kind)

    @api.post("/import",status_code=201)
    async def add(request: Request):
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data)>1024*1024:
                raise HTTPException(413,"JSON quá lớn")
        try:
            report = Report.model_validate_json(bytes(data))
        except ValueError:
            raise HTTPException(422,"Cần một file *-results.json hợp lệ, có run_id và đủ số đo.")
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if (any(item["id"]==report.run_id for item in catalog(db)[0]["history"])
                    or db.execute("SELECT 1 FROM imports WHERE id=?", (report.run_id,)).fetchone()
                    or db.execute("SELECT 1 FROM benchmarks,json_tree(data) WHERE key='run_id' AND value=?",
                                  (report.run_id,)).fetchone()):
                raise HTTPException(409,"Mã lượt đã tồn tại.")
            db.execute("INSERT INTO imports VALUES (?,?,?)",(report.run_id,bytes(data),runner.now()))
        return {"id":report.run_id}

    @api.get("/{uid}")
    def detail(uid:str):
        with closing(sqlite3.connect(database)) as db:
            data, paths, reports = catalog(db)
            entry = next((e for e in data["history"] if e["id"]==uid),None)
            if not entry:
                raise HTTPException(404)
            if entry["source"]=="benchmark":
                raw = db.execute("SELECT data FROM benchmarks WHERE id=?",(entry["campaign"],)).fetchone()
                logs = json.loads(raw[0])["logs"] if raw else []
            else:
                raw = db.execute("SELECT data FROM trial_logs WHERE id=?",(uid,)).fetchone()
                logs = json.loads(raw[0]) if raw else []
            trace = None
            if "forecast" in paths.get(uid,{}) and entry["policy"]=="forecast":
                try:
                    from .accuracy import evaluate
                    raw = read(paths[uid]["forecast"])
                    if raw["run_id"]==uid:
                        trace = evaluate(raw["points"],raw["horizon_s"],raw["start_ms"],raw["end_ms"])
                except (ValueError,TypeError,KeyError,OSError,OverflowError):
                    pass
            return dict(record=read(paths[uid]["run"]) if uid in paths else None,forecast=trace,
                        recovery=recovery.stored(paths.get(uid,{}),uid,read),
                        result=reports.get(uid), logs=logs)

    @api.get("/{uid}/files/{kind}")
    def download(uid:str,kind:str):
        with closing(sqlite3.connect(database)) as db:
            _, paths, _ = catalog(db)
            if uid in paths and kind in paths[uid]:
                path = paths[uid][kind]
                return FileResponse(path,filename=path.name,media_type="application/octet-stream")
            if kind=="results" and uid not in paths:
                raw = db.execute("SELECT data FROM imports WHERE id=?",(uid,)).fetchone()
                if raw:
                    return Response(raw[0],media_type="application/json",
                                    headers={"Content-Disposition":f'attachment; filename="{uid}-results.json"'})
            raise HTTPException(404)
    return api
