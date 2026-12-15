import json
import csv
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from . import main, results
from .test_experiments import draft
from .test_tasks import HEADERS


def report(uid="a", p95=40):
    return dict(run_id=uid, policy="cpu", profile="custom", requests=40,
                status="passed" if p95<500 else "slo_failed",
                latency_p95_ms=p95,http_error_rate=0,slo_violation_rate=0,
                plan=draft(),slo_met=dict(latency=p95<500,errors=True,violations=True),
                replica_hours=.1,cpu_request_core_hours=.02,memory_request_gib_hours=.025,
                estimated_resource_cost=.0009,
                cost_assumptions=dict(cpu_price_per_core_hour=.04,memory_price_per_gib_hour=.004,
                                      cpu_request_cores=.2,memory_request_gib=.25))


class ResultsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = root/"results"/"dashboard"
        self.folder.mkdir(parents=True)
        self.enterContext(patch.object(results.runner,"ROOT",root))
        self.db = root/"test.db"
        app = main.create_app(self.db)
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.http = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),base_url="http://127.0.0.1:8000/api/results/"))

    def write(self,r):
        uid = r["run_id"]
        manifest = dict(run_id=uid,started_at="2026-12-14",status=r["status"],
                        config=dict(policy="cpu",profile="custom",plan=r["plan"]),
                        artifacts={"samples":"../../test.db"})
        (self.folder/f"{uid}-run.json").write_text(json.dumps(manifest))
        (self.folder/f"{uid}-results.json").write_text(json.dumps(r))

    async def summary(self):
        return (await self.http.get("http://127.0.0.1:8000/api/results")).raise_for_status().json()

    async def test_forecast_details_recompute_and_download(self):
        uid = "forecast1"
        data = dict(report(uid),plan=draft("forecast"),policy="forecast")
        record = dict(run_id=uid,started_at="2026-12-15",status="passed",
                      config=dict(policy="forecast",profile="custom",plan=data["plan"]))
        for key,value in [("run",record),("results",data)]:
            (self.folder/f"{uid}-{key}.json").write_text(json.dumps(value))
        self.assertIsNone((await self.http.get(uid)).json()["forecast"])
        trace = dict(run_id=uid,start_ms=1000,end_ms=40000,horizon_s=20,mae=999,
                     points=[dict(origin_ms=5000,issued_ms=5050,horizon_s=20,
                                  predicted=3.5,actual=2,observed_ms=25000)])
        (self.folder/f"{uid}-forecast.json").write_text(json.dumps(trace))
        self.assertEqual((await self.http.get(uid)).json()["forecast"]["mae"],1.5)
        self.assertEqual((await self.http.get(uid+"/files/forecast")).json(),trace)

    async def test_recovery_export_and_load_isolation(self):
        from .test_recovery import sample
        self.write(report("b"))
        r=report("a")
        r["plan"]["recoverySeconds"]=60
        self.write(r)
        trace=sample()
        trace["summary"]={"cost_usd":100}
        (self.folder/"a-recovery.json").write_text(json.dumps(trace))
        data=await self.summary()
        self.assertEqual(len(data["groups"]),1)
        self.assertEqual(data["groups"][0]["estimated_resource_cost"],.0009)
        summary=(await self.http.get("a")).json()["recovery"]["summary"]
        self.assertAlmostEqual(summary["cost_usd"],.00025)
        self.assertEqual((await self.http.get("a/files/recovery")).json(),trace)
        doc=(await self.http.get("export/all/json")).json()
        self.assertEqual(next(r for r in doc["runs"] if r["run_id"]=="a")["ready_delay_s"],15)
        self.assertTrue((await self.http.get("export/all/pdf")).content.startswith(b"%PDF"))
        rows=list(csv.DictReader(io.StringIO((await self.http.get("export/all/csv")).content.decode("utf-8-sig"))))
        self.assertEqual(next(r for r in rows if r["run_id"]=="b")["post_load_cost_usd"],"")

    async def test_exports(self):
        self.write(report("a"))
        self.write(report("b",500))
        other=report("c")
        other["plan"]["cpuMillis"]=123
        self.write(other)
        (self.folder/"a-resources.csv").write_text(
            "timestamp,replicas,cpu_cores,memory_gib\n2026-01-01T00:00:00+00:00,1,1,1\n"
            "2026-01-01T00:00:10+00:00,2,1,1\n")
        doc=(await self.http.get("export/all/json")).raise_for_status().json()
        self.assertEqual(len(doc["runs"]),3)
        self.assertTrue(doc["limitations"])
        self.assertEqual(next(r for r in doc["runs"] if r["run_id"]=="a")["resource_end"],
                         "2026-01-01T00:00:10+00:00")
        scope=next(c["id"] for c in doc["comparisons"] if c["cpu_ms"]==50)
        response=await self.http.get(f"export/{scope}/csv")
        rows=list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual({r["run_id"] for r in rows},{"a","b"})
        self.assertEqual(float(rows[0]["latency_p95_ms"]),270)
        self.assertEqual(json.loads(rows[0]["plan"])["cpuMillis"],50)
        self.assertEqual(rows[0]["rank"],"")
        pdf=await self.http.get(f"export/{scope}/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertIn("attachment",pdf.headers["Content-Disposition"])
        self.assertEqual((await self.http.get("export/unknown/json")).status_code,404)

    async def test_import_validation(self):
        post = self.http.post
        self.assertEqual((await post("import",json=report())).status_code,403)
        self.assertEqual((await post("import",headers=HEADERS,content=b"x"*1048577)).status_code,413)
        for change in (dict(http_error_rate=None),dict(latency_p95_ms=500),
                       dict(estimated_resource_cost=0),dict(requests=0),dict(plan=None)):
            self.assertEqual((await post("import",headers=HEADERS,json={**report(),**change})).status_code,422)
        self.assertEqual((await post("import",headers=HEADERS,json=report())).status_code,201)
        self.assertEqual((await post("import",headers=HEADERS,json=report())).status_code,409)
        self.assertEqual((await self.http.get("a/files/results")).json(),report())
        self.assertEqual((await self.summary())["groups"][0]["valid"],1)

    async def test_medians_and_incompatible_configuration(self):
        for uid,p95 in (("a",40),("b",500),("c",100)):
            r = report(uid,p95)
            if uid=="c":
                r["plan"]["cpuMillis"]=99
            self.write(r)
        self.write({**report("bad"),"latency_p95_ms":None})
        data = await self.summary()
        self.assertEqual(data["warnings"],1)
        self.assertEqual(len(data["groups"]),2)
        pair = next(g for g in data["groups"] if g["valid"]==2)
        self.assertEqual((pair["passed"],pair["latency_p95_ms"],pair["pod_minutes"]),(1,270,6))
        self.assertEqual((await self.http.get("a/files/samples")).status_code,404)
        self.assertEqual((await self.http.get("a/files/results")).json(),report())
        self.assertEqual((await self.http.post("import",headers=HEADERS,json=report())).status_code,409)

    async def test_legacy_cli(self):
        r = report()
        r.pop("plan")
        r.update(profile="burst",slo_met=dict.fromkeys(results.LEGACY,True))
        self.assertEqual((await self.http.post("import",headers=HEADERS,json=r)).status_code,201)
        self.assertEqual((await self.summary())["groups"][0]["passed"],1)

    async def test_retry_and_logs(self):
        self.write(report("old"))
        self.write(report("new"))
        batch = dict(id="batch",rows=[dict(status="passed",run_id="new",attempts=[dict(run_id="old")])],
                     logs=[dict(message="completed")])
        db = sqlite3.connect(self.db)
        with db:
            db.execute("INSERT INTO benchmarks VALUES (?,?)",("batch",json.dumps(batch)))
        db.close()
        data = await self.summary()
        self.assertEqual(len(data["history"]),2)
        self.assertEqual([g["valid"] for g in data["groups"]],[1])
        self.assertEqual((await self.http.get("new")).json()["logs"],batch["logs"])
