import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from dashboard.backend import experiments as ex, main


def draft(policy="cpu"):
    settings = {"min": 1, "max": 5, "down": 60, "target": 70 if policy == "cpu" else 2}
    if policy == "forecast":
        settings.update(samples=4, horizon=20)
    else:
        settings.update(up=30 if policy == "cpu" else 0)
    return dict(version=1, policy=policy, settings=settings, profile="custom", cpuMillis=50,
                scenario=dict(executor="ramping-arrival-rate", startRate=2, timeUnit="1s",
                              stages=[dict(duration="30s", target=3)], preAllocatedVUs=100, maxVUs=300),
                slo=dict(latencyMs=500, errorRate=0.01, violationRate=0.05))


class ExperimentTest(unittest.TestCase):
    def test_log_drain_survives_legacy_console(self):
        lines = []
        def console(message):
            lines.append(message.encode("ascii"))
        command = [sys.executable,"-X","utf8","-c","print(chr(10003));print('complete')"]
        self.assertEqual(ex.launch(command,threading.Event().wait,console),0)
        self.assertEqual(lines[-1],b"complete")
        self.assertEqual(len(lines),2)

    def test_validation(self):
        for change in ({"cpuMillis": 2001}, {"profile": "burst"}, {"policy": "forecast"},
                       {"baseUrl": "other"}, {"scenario": {}}, {"version": 5}):
            with self.assertRaises(ValidationError):
                ex.Plan.model_validate({**draft(), **change})

    def test_resources(self):
        def docs(name):
            return ex.resources(ex.Plan.model_validate(draft(name)))
        self.assertEqual(docs("cpu")[0]["spec"]["metrics"][0]["resource"]["target"]["averageUtilization"], 70)
        self.assertEqual(docs("requests")[0]["spec"]["metrics"][0]["external"]["target"]["averageValue"], "2")
        container = docs("forecast")[-1]["spec"]["template"]["spec"]["containers"][0]
        values = {v["name"]: v.get("value") for v in container["env"]}
        self.assertEqual(values["FORECAST_SAMPLES"], "4")
        self.assertEqual(values["FORECAST_HORIZON_SECONDS"], "20")

    def test_cancel_restores_before_unlock(self):
        with tempfile.TemporaryDirectory(dir=ex.runner.ROOT) as tmp:
            root = Path(tmp)
            cfg = root / "kind.yaml"
            cfg.touch()
            previous = [{"metadata": {"name": "autoscale-demo"}}]
            with patch.object(ex.runner, "ROOT", root), patch.object(ex.runner, "LAB_CONFIG", cfg), \
                 patch.object(ex.cluster, "connect"), patch.object(ex.runner, "preflight"), \
                 patch.object(ex, "existing", return_value=previous), patch.object(ex, "resources", return_value=[]), \
                 patch.object(ex.runner, "reset", side_effect=ex.Cancelled), \
                 patch.object(ex.runner, "kubectl", return_value="1") as kube:
                run = ex.execute(ex.Plan.model_validate(draft()), "unit", threading.Event(), lambda *a: None, print)
                self.assertEqual(run["status"], "cancelled")
                self.assertEqual(kube.call_args.args[0], "apply")
                self.assertTrue(kube.call_args.args[-1].endswith("-previous.yaml"))
                with ex.runner.exclusive(root / "results"):
                    pass


class ApiTest(unittest.IsolatedAsyncioTestCase):
    async def test_refresh_lock_and_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = main.create_app(Path(tmp)/"test.db")
            headers = {"Origin":"http://localhost:5173", "X-Lab-Action":"confirm"}
            def worker(plan, task_id, stop, progress, log):
                progress("running", ex.runner.now())
                stop.wait(5)
                return dict(status="cancelled", error=None, artifacts={})
            with patch.object(ex, "execute", side_effect=worker):
                async with app.router.lifespan_context(app), httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000", headers=headers) as c:
                    url = "/api/tasks/experiment"
                    self.assertEqual((await c.post(url, json={})).status_code, 422)
                    r = await c.post(url, json=draft())
                    self.assertEqual(r.status_code, 202)
                    task = "/api/tasks/" + r.json()["id"]
                    self.assertEqual((await c.get(task)).json()["plan"]["settings"]["target"], 70)
                    self.assertEqual((await c.post(url, json=draft("requests"))).status_code, 409)
                    self.assertEqual((await c.post("/api/tasks/setup")).status_code, 409)
                    self.assertEqual((await c.post(task+"/stop")).status_code, 202)
                    await c.get(task+"/logs")
                    self.assertEqual((await c.get(task)).json()["status"], "cancelled")
                    self.assertEqual((await c.post(task+"/stop")).status_code, 409)
