"""Failure paths through the API, task worker and runner, isolated from kind."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import yaml

from . import experiments as ex, main
from .test_experiments import draft
from .test_tasks import HEADERS


class TrialFailures(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.config = root / "kind.yaml"
        self.config.touch()
        self.enterContext(patch.multiple(ex.runner, ROOT=root, LAB_CONFIG=self.config))
        self.kube = self.enterContext(patch.object(ex.runner, "kubectl", return_value="1"))
        self.enterContext(patch.object(ex.runner, "k6_executable", return_value="test-k6"))
        self.enterContext(patch.object(ex.runner, "read_json", return_value={"status": "UP"}))
        self.metric = self.enterContext(patch.object(ex.runner, "metric", return_value=None))
        self.launch = self.enterContext(patch.object(ex, "launch", return_value=7))
        app = main.create_app(root / "test.db")
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.http = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000", headers=HEADERS))

    async def trial(self, expected):
        reply = await self.http.post("/api/tasks/experiment", json=draft())
        self.assertEqual(reply.status_code, 202)
        path = "/api/tasks/" + reply.json()["id"]
        await self.http.get(path + "/logs")
        job = (await self.http.get(path)).json()
        self.assertEqual(job["status"], expected, job)
        self.assertEqual(job["step"], expected)
        return job["error"]

    async def test_wrong_cluster_blocked_before_kubectl(self):
        name = ex.runner.CONTEXT
        self.config.write_text(yaml.safe_dump({
            "contexts": [{"name": name, "context": {"cluster": "kind-other"}}],
            "clusters": [], "users": [], "current-context": name,
        }), encoding="utf-8")
        with self.assertRaisesRegex(ex.cluster.ConfigException, "wrong_cluster"):
            ex.cluster.connect(self.config)
        self.assertEqual(await self.trial("infrastructure_error"), "ConfigException")
        self.kube.assert_not_called()
        self.launch.assert_not_called()

    async def test_missing_prometheus_metric_before_reset(self):
        with patch.object(ex.cluster, "connect"):
            self.assertIn("Prometheus", await self.trial("missing_data"))
        self.metric.assert_called_once()
        self.assertEqual([call.args[0] for call in self.kube.call_args_list], ["get", "api-resources"])
        self.launch.assert_not_called()

    async def test_k6_failure_restores_original_policy_and_unlocks(self):
        previous = [{"metadata": {"name": ex.runner.APP + "-rps"}}]
        cpu = [{"metadata": {"name": ex.runner.APP}}]
        self.metric.return_value = 1
        with patch.object(ex.cluster, "connect"), patch.object(ex, "resources", return_value=cpu), \
                patch.object(ex, "existing", side_effect=[previous, cpu]), \
                patch.object(ex.runner, "reset"), patch.object(ex.runner, "activate"):
            self.assertEqual(await self.trial("infrastructure_error"), "k6 exited with code 7")
            self.launch.assert_called_once()
            restore = self.kube.call_args_list[-4:]
            self.assertEqual([c.args[0] for c in restore], ["delete", "delete", "scale", "apply"])
            self.assertEqual(restore[2].args[-1], "--replicas=1")
            saved = Path(restore[-1].args[-1]).read_text(encoding="utf-8")
            self.assertEqual(list(yaml.safe_load_all(saved)), previous)
            self.metric.return_value = None
            self.assertIn("Prometheus", await self.trial("missing_data"))
