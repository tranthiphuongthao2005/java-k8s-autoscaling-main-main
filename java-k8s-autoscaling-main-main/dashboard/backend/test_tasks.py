import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from kubernetes.config.config_exception import ConfigException

from dashboard.backend import main, operations as ops

HEADERS = {"Origin": "http://localhost:5173", "X-Lab-Action": "confirm"}


class TasksTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        app = main.create_app(Path(temp.name) / "lab.db")
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.http = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"))

    async def test_action_guard(self):
        with patch.object(ops, "execute") as execute:
            for path, headers, body, code in [
                ("setup", {}, b"", 403), ("setup", {**HEADERS, "Origin": "http://other"}, b"", 403),
                ("setup?context=other", HEADERS, b"", 400), ("setup", HEADERS, b"{}", 400),
                ("delete", HEADERS, b"", 404)]:
                reply = await self.http.post("/api/tasks/" + path, headers=headers, content=body)
                self.assertEqual(reply.status_code, code)
            execute.assert_not_called()

    async def test_background_and_logs(self):
        gate = threading.Event()
        def worker(action, log, step):
            step("Building")
            gate.wait(5)
            log("Loaded image")

        with patch.object(ops, "execute", side_effect=worker):
            reply = await self.http.post("/api/tasks/rebuild", headers=HEADERS)
            self.assertEqual(reply.status_code, 202)
            path = "/api/tasks/" + reply.json()["id"]
            try:
                self.assertEqual((await self.http.post("/api/tasks/setup", headers=HEADERS)).status_code, 409)
                self.assertEqual((await self.http.get("/api/tasks")).json()[0]["status"], "running")
            finally:
                gate.set()
            events = await self.http.get(path + "/logs", headers={"Last-Event-ID": "1"})
            self.assertNotIn("id: 1\n", events.text)
            self.assertIn("Loaded image", events.text)
            self.assertIn("event: done", events.text)
            job = (await self.http.get(path)).json()
            self.assertEqual(job["status"], "succeeded")
            self.assertEqual(len(job["logs"]), 3)

    async def test_failure(self):
        with patch.object(ops, "execute", side_effect=RuntimeError("missing kind")):
            reply = await self.http.post("/api/tasks/deploy", headers=HEADERS)
            path = "/api/tasks/" + reply.json()["id"]
            await self.http.get(path + "/logs")
            task = (await self.http.get(path)).json()
            self.assertEqual((task["status"], task["error"]), ("failed", "missing kind"))


class OperationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.object(ops, "ROOT", root))
        self.enterContext(patch.object(ops, "LAB_CONFIG", root / "data" / "lab.yaml"))
        self.enterContext(patch.object(ops.shutil, "which", return_value="tool"))
        self.calls = []
        self.state = "running"
        self.names = ops.APP
        self.enterContext(patch.object(ops, "command", side_effect=self.command))

    def command(self, args, log, **kwargs):
        self.calls.append(args)
        if args[:2] == ["docker", "inspect"]:
            return self.state
        if args[:2] == ["kind", "get"]:
            return self.names
        if args[:2] in (["kind", "export"], ["kind", "create"]):
            path = Path(args[args.index("--kubeconfig") + 1])
            path.write_text("contexts: [{name: kind-autoscale-demo, context: {cluster: other}}]")
        return ""

    def run_action(self, action):
        ops.execute(action, lambda line: None, lambda step: None)

    def test_wrong_cluster(self):
        with self.assertRaisesRegex(ConfigException, "wrong_cluster"):
            self.run_action("deploy")
        self.assertFalse(any(c[0] in ("kubectl", "helm") for c in self.calls))

    def test_stopped_cluster(self):
        self.state = "exited"
        with self.assertRaisesRegex(RuntimeError, "exited"):
            self.run_action("setup")
        self.assertFalse(any("create" in c or "delete" in c for c in self.calls))

    def test_paths(self):
        for action in ops.ACTIONS:
            self.calls.clear()
            self.names = "" if action == "setup" else ops.APP
            with patch.object(ops.cluster, "connect"):
                self.run_action(action)
            for cmd in self.calls:
                if ops.METRICS in cmd:
                    self.assertIn("kube-system", cmd)
                if ops.OPERATOR in cmd:
                    self.assertNotIn("--namespace", cmd)
                if cmd[0] in ("kubectl", "helm"):
                    self.assertIn(ops.CONTEXT, cmd)
                    self.assertIn(str(ops.LAB_CONFIG), cmd)
            self.assertTrue(any("k8s/deployment.yaml" in cmd for cmd in self.calls))
            self.assertEqual(any("build" in cmd for cmd in self.calls), action != "deploy")
            self.assertEqual(any("helm" in cmd for cmd in self.calls), action == "setup")
            self.assertEqual(any("restart" in cmd for cmd in self.calls), action != "deploy")

    def test_active_load(self):
        def active(args, log, **kwargs):
            self.calls.append(args)
            return "testruns.k6.io" if "api-resources" in args else '{"items":[{"status":{"stage":"started"}}]}'
        with patch.object(ops, "prepare"), patch.object(ops, "command", side_effect=active):
            with self.assertRaisesRegex(RuntimeError, "active"):
                self.run_action("rebuild")
        self.assertEqual(len(self.calls), 2)


class ProcessTest(unittest.TestCase):
    def test_stream_process(self):
        lines = []
        ops.command([sys.executable, "-c", "print('progress')"], lines.append)
        self.assertEqual(lines, ["progress"])
        with self.assertRaisesRegex(RuntimeError, "exit 7"):
            ops.command([sys.executable, "-c", "raise SystemExit(7)"], lines.append)
