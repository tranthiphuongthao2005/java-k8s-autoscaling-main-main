"""One operation at a time, with bounded in-memory logs for reconnecting clients."""
import asyncio
import json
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

    def submit(self, action, plan=None):
        with self.lock:
            if any(j["status"] == "running" for j in self.jobs.values()):
                raise HTTPException(409, "Another operation is running")
            if len(self.jobs) >= 20:
                del self.jobs[next(iter(self.jobs))]
            job = dict(id=uuid4().hex, action=action, status="running", step="Starting",
                       started_at=now(), ended_at=None, error=None, sequence=0, logs=deque(maxlen=500))
            if action == "benchmark":
                job.update(batch=plan.model_dump(exclude_none=True), rows=plan.queue(),
                           stop=Event(), current=0, phase_at=now())
            elif plan:
                job.update(plan=plan.model_dump(exclude_none=True), stop=Event(), stopping=False, load_started_at=None)
            self.jobs[job["id"]] = job
            self.pool.submit(self.run, job, plan)
            return self.public(job)

    @staticmethod
    def public(job):
        return {k: v for k, v in job.items() if k not in ("logs", "stop")}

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
                job.update(step=step, load_started_at=started)
            append(step)

        def publish(**changes):
            with self.lock:
                job.update(changes)

        error = None
        status = "succeeded"
        try:
            if job["action"] == "benchmark":
                status, error = benchmark.execute(plan, job["stop"], publish, append)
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
            job.update(status="failed" if error and status=="succeeded" else status, error=error, ended_at=now())

    def router(self):
        api = APIRouter(prefix="/api/tasks")

        @api.post("/benchmark", status_code=202)
        def start_batch(batch: benchmark.Batch):
            return self.submit("benchmark", batch)

        @api.post("/experiment", status_code=202)
        def experiment(plan: experiments.Plan):
            return self.submit("experiment", plan)

        @api.post("/{task_id}/stop", status_code=202)
        def stop(task_id: str):
            with self.lock:
                job = lookup(task_id)
                if job["action"] != "experiment" or job["status"] != "running" or job["step"] not in (
                        "Starting", "checking", "resetting", "activating", "running"):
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
