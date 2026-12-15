"""Local API for Autoscaling Lab."""
import json
import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .cluster import snapshot
from .environment import inspect_environment
from .tasks import Tasks
from . import results
from .metrics import history
from .live import events

DB = Path(__file__).parent / "data" / "lab.sqlite3"
ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173",
           "http://localhost:8000", "http://127.0.0.1:8000")


def create_app(database=DB):
    tasks = Tasks()
    @asynccontextmanager
    async def lifespan(app):
        database.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(database)) as db, db:
            results.initialize(db,database.parent)
            db.execute("""CREATE TABLE IF NOT EXISTS environment (
                id INTEGER PRIMARY KEY CHECK(id=1), report TEXT NOT NULL)""")
        tasks.restore(database)
        try:
            yield
        finally:
            tasks.pool.shutdown(wait=True)

    api = FastAPI(title="Autoscaling Lab", lifespan=lifespan, docs_url=None, redoc_url=None)
    api.include_router(tasks.router())
    api.include_router(results.router(database))
    api.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["GET", "POST"],
                       allow_headers=["X-Lab-Action", "Last-Event-ID"])
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @api.middleware("http")
    async def local_only(request: Request, call_next):
        if not request.client or request.client.host not in ("127.0.0.1", "::1"):
            return JSONResponse({"detail": "Loopback only"}, 403)
        origin = request.headers.get("origin")
        if origin is not None and origin not in ORIGINS:
            return JSONResponse({"detail": "Origin not allowed"}, 403)
        if request.method == "POST" and (request.url.path.startswith("/api/tasks/") or request.url.path=="/api/results/import"):
            if origin not in ORIGINS or request.headers.get("x-lab-action") != "confirm":
                return JSONResponse({"detail": "Local origin and action header required"}, 403)
        elif request.method not in ("GET", "OPTIONS"):
            return JSONResponse({"detail": "Method not allowed"}, 405)
        if request.query_params:
            return JSONResponse({"detail": "No parameters accepted"}, 400)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @api.get("/api/health")
    def health():
        with closing(sqlite3.connect(database)) as db:
            db.execute("SELECT id FROM environment LIMIT 1")
        return {"status": "ok", "database": "ready"}

    @api.get("/api/cluster")
    def cluster():
        return snapshot()

    @api.get("/api/metrics/{minutes}")
    def metrics(minutes: int):
        if minutes not in (15, 30, 60):
            return JSONResponse({"detail": "Unsupported time range"}, 400)
        return history(minutes)

    @api.get("/api/environment")
    def environment():
        report = inspect_environment()
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("INSERT OR REPLACE INTO environment(id, report) VALUES(1, ?)",
                       (json.dumps(report),))
        return report

    @api.get("/api/live/{minutes}")
    async def live(minutes: int):
        if minutes not in (15, 30, 60):
            return JSONResponse({"detail": "Unsupported time range"}, 400)
        return StreamingResponse(events(minutes), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no"})

    @api.get("/api/environment/last")
    def last():
        with closing(sqlite3.connect(database)) as db:
            row = db.execute("SELECT report FROM environment WHERE id=1").fetchone()
        return json.loads(row[0]) if row else None

    return api


app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, proxy_headers=False)
