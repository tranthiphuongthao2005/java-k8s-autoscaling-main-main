"""One operation at a time, with bounded in-memory logs for reconnecting clients."""
import asyncio
import json
import sqlite3
from contextlib import closing
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from kubernetes.config.config_exception import ConfigException

from tools.experiment import now
from . import operations, experiments, benchmark


class Tasks:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.lock = Lock()
        self.jobs = {}
        self.database = None

    def save(self, job):
        if self.database and job["action"]=="experiment" and job["status"]!="running":
            with closing(sqlite3.connect(self.database)) as db, db:
                db.execute("INSERT OR REPLACE INTO trial_logs VALUES (?,?)",
                           (job["id"],json.dumps(list(job["logs"]))))
        if self.database and job["action"] == "benchmark":
            data = {**self.public(job), "logs":list(job["logs"])}
            with closing(sqlite3.connect(self.database)) as db, db:
                db.execute("INSERT OR REPLACE INTO benchmarks VALUES (?,?)",
                           (job["id"], json.dumps(data, allow_nan=False)))

    def restore(self, database):
        self.database = database
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS benchmarks (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            records = db.execute("""SELECT data FROM benchmarks
                WHERE rowid IN (SELECT rowid FROM benchmarks ORDER BY rowid DESC LIMIT 20)
                OR json_extract(data, '$.status') NOT IN ('passed','slo_failed','cancelled')
                ORDER BY rowid DESC""").fetchall()
        for (data,) in reversed(records):
            job = json.loads(data)
            job.update(logs=deque(job["logs"], maxlen=500), stop=Event(), wake=Event())
            if job["status"] == "running":
                row = job["rows"][job["current"]]
                if row["status"] not in benchmark.VALID | benchmark.RETRYABLE | {"pending"}:
                    row.update(status="interrupted", error="Backend interrupted")
                job.update(status="interrupted", step="interrupted", stopping=False, pausing=False,
                           ended_at=now(), error="Backend đã khởi động lại. Kiểm tra cụm trước khi tiếp tục.")
                self.save(job)
            self.jobs[job["id"]] = job

    def control(self, job, action, index=None):
        if job["action"] != "benchmark":
            raise HTTPException(409, "Not a benchmark")
        status = job["status"]
        if action in ("pause","stop") and status == "running":
            if job.get("stopping") or (action=="pause" and job.get("pausing")):
                raise HTTPException(409, "Already requested")
            if action == "stop":
                job["stop"].set()
            job.update(stopping=action=="stop", pausing=action=="pause")
            job["wake"].set()
        elif action == "stop" and status in ("paused","interrupted","failed","missing_data","infrastructure_error"):
            job.update(status="cancelled", step="cancelled", ended_at=now())
        elif action in ("resume","retry"):
            if any(j["status"]=="running" for j in self.jobs.values()):
                raise HTTPException(409, "Another operation is running")
            rows = job["rows"]
            if action == "retry":
                if index is None or not 0 <= index < len(rows) or rows[index]["status"] not in benchmark.RETRYABLE:
                    raise HTTPException(409, "Only failed runs can be retried")
            elif status not in ("paused","interrupted","failed") or any(
                    r["status"] not in benchmark.VALID | {"pending"} for r in rows):
                raise HTTPException(409, "Retry the failed run first")
            plan = benchmark.Batch.model_validate(job["batch"])
            job.update(status="running", step="Starting", error=None, ended_at=None, phase_at=now(),
                       stop=Event(), wake=Event(), stopping=False, pausing=False, retry=index,
                       current=index if index is not None else next(
                           (i for i,r in enumerate(rows) if r["status"]=="pending"), job["current"]))
            self.jobs.pop(job["id"])
            self.jobs[job["id"]] = job
            self.save(job)
            self.pool.submit(self.run, job, plan)
            return self.public(job)
        else:
            raise HTTPException(409, "Action unavailable")
        self.save(job)
        return self.public(job)

    def submit(self, action, plan=None):
        with self.lock:
            if any(j["status"] == "running" for j in self.jobs.values()):
                raise HTTPException(409, "Another operation is running")
            if len(self.jobs) >= 20:
                for key, old in self.jobs.items():
                    if old["action"] != "benchmark" or old["status"] in benchmark.VALID | {"cancelled"}:
                        del self.jobs[key]
                        break
            job = dict(id=uuid4().hex, action=action, status="running", step="Starting",
                       started_at=now(), ended_at=None, error=None, sequence=0, logs=deque(maxlen=500))
            if action == "benchmark":
                job.update(batch=plan.model_dump(exclude_none=True), rows=plan.queue(),
                           stop=Event(), wake=Event(), current=0, phase_at=now())
            elif plan:
                job.update(plan=plan.model_dump(exclude_none=True), stop=Event(), stopping=False, load_started_at=None)
            self.save(job)
            self.jobs[job["id"]] = job
            self.pool.submit(self.run, job, plan)
            return self.public(job)

    @staticmethod
    def public(job):
        return {k: v for k, v in job.items() if k not in ("logs", "stop", "wake")}

    def run(self, job, plan=None):
        def append(message, is_step=False):
            with self.lock:
                if is_step:
                    job["step"] = message
                job["sequence"] += 1
                job["logs"].append({"id": job["sequence"], "at": now(), "message": message})

        def progress(step, started):
            with self.lock:
                if step == "collecting" and job["stop"].is_set():
                    raise experiments.Cancelled()
                if step=="recovering":
                    job.update(step=step,load_ended_at=started)
                else:
                    job.update(step=step,load_started_at=started)
            append(step)

        def publish(**changes):
            with self.lock:
                job.update(changes)
                self.save(job)

        error = None
        status = "succeeded"
        try:
            if job["action"] == "benchmark":
                status, error = benchmark.execute(plan, job["stop"], publish, append,
                    snapshot=job["rows"], wake=job["wake"], retry=job.get("retry"))
            elif plan:
                record = experiments.execute(plan, job["id"], job["stop"], progress, append)
                status, error = record["status"], record["error"]
                with self.lock:
                    job["artifacts"] = record["artifacts"]
            else:
                operations.execute(job["action"], append, lambda msg: append(msg, True))
        except (RuntimeError, ConfigException) as exc:
            error = str(exc)[:500]
        except Exception as exc:
            # Never forward raw API responses or credentials to the browser.
            error = f"{type(exc).__name__} during {job['step']}"
        append(error or status)
        with self.lock:
            if job["action"] == "benchmark":
                if status == "paused" and job["stop"].is_set():
                    status = "cancelled"
                if error and status == "succeeded":
                    i = job["current"]
                    row = job["rows"][i]
                    if row["status"] not in benchmark.VALID | benchmark.RETRYABLE | {"pending"}:
                        job["rows"] = job["rows"].copy()
                        job["rows"][i] = dict(row,status="infrastructure_error",error=error)
                job.update(stopping=False, pausing=False, retry=None)
            job.update(status="failed" if error and status=="succeeded" else status, error=error, ended_at=now())
            self.save(job)

    def router(self):
        api = APIRouter(prefix="/api/tasks")

        @api.post("/benchmark", status_code=202)
        def start_batch(batch: benchmark.Batch):
            return self.submit("benchmark", batch)

        @api.post("/experiment", status_code=202)
        def experiment(plan: experiments.Plan):
            return self.submit("experiment", plan)

        @api.post("/{task_id}/retry/{index}", status_code=202)
        def retry(task_id: str, index: int):
            with self.lock:
                return self.control(lookup(task_id), "retry", index)

        @api.post("/{task_id}/pause", status_code=202)
        def pause(task_id: str):
            with self.lock:
                return self.control(lookup(task_id), "pause")

        @api.post("/{task_id}/resume", status_code=202)
        def resume(task_id: str):
            with self.lock:
                return self.control(lookup(task_id), "resume")

        @api.post("/{task_id}/stop", status_code=202)
        def stop(task_id: str):
            with self.lock:
                job = lookup(task_id)
                if job["action"] == "benchmark":
                    return self.control(job, "stop")
                if job["action"] != "experiment" or job["status"] != "running" or job["step"] not in (
                        "Starting", "checking", "resetting", "activating", "running", "recovering"):
                    raise HTTPException(409, "This task is no longer cancellable")
                job["stop"].set()
                job["stopping"] = True
                return self.public(job)

        @api.post("/{action}", status_code=202)
        async def start(action: str, request: Request):
            if action not in operations.ACTIONS:
                raise HTTPException(404, "Unknown operation")
            if await request.body():
                raise HTTPException(400, "Operations do not accept arguments")
            return self.submit(action)

        @api.get("")
        def recent():
            with self.lock:
                return [self.public(job) for job in reversed(self.jobs.values())]

        def lookup(task_id):
            if task_id not in self.jobs:
                raise HTTPException(404, "Unknown task")
            return self.jobs[task_id]

        @api.get("/{task_id}")
        def detail(task_id: str):
            with self.lock:
                job = lookup(task_id)
                return {**self.public(job), "logs": list(job["logs"])}

        @api.get("/{task_id}/logs")
        async def stream(task_id: str, request: Request):
            with self.lock:
                job = lookup(task_id)
            cursor = request.headers.get("last-event-id", "0")
            if not cursor.isdecimal() or len(cursor) > 12:
                raise HTTPException(400, "Invalid Last-Event-ID")

            async def events(last):
                while True:
                    with self.lock:
                        lines = [line for line in job["logs"] if line["id"] > last]
                        info = self.public(job)
                    for line in lines:
                        last = line["id"]
                        yield f"id: {last}\nevent: log\ndata: {json.dumps(line)}\n\n"
                    if info["status"] != "running":
                        yield f"event: done\ndata: {json.dumps(info)}\n\n"
                        break
                    await asyncio.sleep(0.4)

            return StreamingResponse(events(int(cursor)), media_type="text/event-stream")

        return api
