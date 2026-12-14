import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import httpx
from kubernetes import client

from dashboard.backend import cluster, environment, main


class ApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.kubeconfig = Path(temp.name) / "config"
        self.enterContext(patch.object(cluster, "LAB_CONFIG", self.kubeconfig))
        self.enterContext(patch.dict(os.environ, {"KUBECONFIG": str(self.kubeconfig)}))
        self.app = main.create_app(Path(temp.name) / "lab.sqlite3")
        await self.enterAsyncContext(self.app.router.lifespan_context(self.app))
        self.http = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://127.0.0.1:8000"))

    async def test_boundaries(self):
        self.assertEqual((await self.http.post("/api/cluster")).status_code, 405)
        self.assertEqual((await self.http.get("/api/cluster?context=other")).status_code, 400)
        for key, val, expected in [("Origin", "https://other.invalid", 403),
                                   ("Host", "other.invalid", 400)]:
            self.assertEqual((await self.http.get("/api/health", headers={key: val})).status_code, expected)
        origin = "http://localhost:5173"
        reply = await self.http.get("/api/health", headers={"Origin": origin})
        self.assertEqual(reply.headers["access-control-allow-origin"], origin)
        self.assertEqual(reply.json()["database"], "ready")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(
                app=self.app, client=("192.0.2.1", 1234)), base_url="http://localhost") as remote:
            self.assertEqual((await remote.get("/api/health")).status_code, 403)

    async def test_snapshot_storage(self):
        self.assertIsNone((await self.http.get("/api/environment/last")).json())
        with patch.object(main, "inspect_environment", return_value={"tools": {"k6": "missing"}}):
            result = await self.http.get("/api/environment")
        self.assertEqual(result.json(), {"tools": {"k6": "missing"}})
        self.assertEqual((await self.http.get("/api/environment/last")).json(), result.json())

    async def test_fixed_metric_windows_and_missing_data(self):
        with patch("dashboard.backend.metrics.fetch", return_value={}) as fetch:
            self.assertEqual((await self.http.get("/api/metrics/120")).status_code, 400)
            fetch.assert_not_called()
            for minutes in (15, 30, 60):
                points = (await self.http.get(f"/api/metrics/{minutes}")).json()["points"]
                self.assertEqual(len(points), 61)
                self.assertEqual(points[-1]["time"] - points[0]["time"], minutes * 60)
                self.assertIsNone(points[-1]["rps"])
                self.assertIsNone(points[-1]["pods"])

    async def test_metrics_preserve_zero(self):
        payload = {"status": "success", "data": {"result": [
            {"values": [[1787999970, "NaN"], [1788000000, "0"]]}]}}
        response = httpx.Response(200, request=httpx.Request("GET", "http://localhost"), json=payload)
        with patch("dashboard.backend.metrics.time.time", return_value=1788000000), \
                patch("dashboard.backend.metrics.httpx.get", return_value=response):
            points = (await self.http.get("/api/metrics/30")).json()["points"]
        self.assertIsNone(points[-2]["cpu"])
        self.assertEqual(points[-1]["cpu"], 0)

    async def test_no_fallback(self):
        wrong = {"name": cluster.CONTEXT, "context": {"cluster": "other"}}
        with patch.object(cluster, "KubeConfigLoader") as load:
            for contexts, reason in [([], "missing_context"), ([wrong], "wrong_cluster")]:
                self.kubeconfig.write_text(json.dumps({"contexts": contexts, "clusters": [], "users": []}))
                self.assertEqual((await self.http.get("/api/cluster")).json()["reason"], reason)
            load.assert_not_called()

    async def test_endpoint_guard(self):
        lab = {"name": cluster.CONTEXT, "context": {"cluster": cluster.CONTEXT}}
        entry = {"name": cluster.CONTEXT, "cluster": {"server": "https://other.invalid"}}
        cfg = {"contexts": [lab], "clusters": [entry], "users": [], "current-context": "stale"}
        self.kubeconfig.write_text(json.dumps(cfg))
        self.assertEqual((await self.http.get("/api/cluster")).json()["reason"], "unexpected_endpoint")
        entry["cluster"]["server"] = "https://127.0.0.1:55555"
        self.kubeconfig.write_text(json.dumps(cfg))
        with cluster.connect() as api:
            self.assertEqual(api.configuration.host, entry["cluster"]["server"])
        self.assertEqual(json.loads(self.kubeconfig.read_text()), cfg)


class ProbeTest(unittest.TestCase):
    def test_cpu_hpa_shares_deployment_name(self):
        from types import SimpleNamespace
        condition = SimpleNamespace(type="ScalingActive", status="True")
        hpa = SimpleNamespace(status=SimpleNamespace(conditions=[condition]))
        self.assertEqual(cluster.check_resource(lambda *a, **kw: hpa, cluster.APP), {"status": "active"})

    def test_prometheus(self):
        for rows, result in [([], "missing_data"), ([{"value": [0, "1"]}], "ready")]:
            reply = httpx.Response(200, request=httpx.Request("GET", "http://localhost"),
                                   json={"status": "success", "data": {"result": rows}})
            with patch.object(environment.socket, "create_connection"), patch.object(httpx, "get", return_value=reply):
                self.assertEqual(environment.probe("prometheus")["status"], result)
        with patch.object(environment.socket, "create_connection", side_effect=ConnectionRefusedError):
            self.assertEqual(environment.probe("prometheus")["status"], "unreachable")

    def test_kubernetes_client_reads_only_lab(self):
        paths = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                paths.append(self.path)
                status = 200
                data = {"items": []}
                if self.path.startswith("/api/v1/"):
                    data["items"] = [{"metadata": {"name": "autoscale-demo-a"},
                                      "status": {"phase": "Running", "conditions": [
                                          {"type": "Ready", "status": "True"}]}}]
                elif "/deployments/autoscale-demo" in self.path:
                    data = {"spec": {"replicas": 2, "selector": {}, "template": {}},
                            "status": {"readyReplicas": 1, "replicas": 2}}
                elif "/metrics.k8s.io/" in self.path:
                    data["items"] = [{"usage": {}}]
                elif "/external.metrics.k8s.io/" not in self.path:
                    status = 404
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            settings = client.Configuration()
            settings.host = f"http://127.0.0.1:{server.server_port}"
            settings.proxy = None
            try:
                with client.ApiClient(settings) as api:
                    result = cluster.read_cluster(api)
            finally:
                server.shutdown()
        self.assertEqual(len(paths), 7)
        self.assertTrue(all("/namespaces/default/" in p for p in paths))
        self.assertIn("labelSelector=app%3Dautoscale-demo", paths[0])
        self.assertTrue(result["pods"][0]["ready"])
        self.assertEqual(result["application"]["desired"], 2)
        self.assertEqual(result["policies"]["cpu"]["status"], "absent")
        self.assertEqual(result["metrics_server"], "ready")
        self.assertEqual(result["adapter"], "missing_data")
