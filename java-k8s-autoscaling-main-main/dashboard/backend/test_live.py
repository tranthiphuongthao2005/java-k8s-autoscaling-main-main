import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from dashboard.backend import live


class LiveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "test"
        self.folder.mkdir()
        self.t = 1800000000
        self.record = {"context": live.CONTEXT, "namespace": "default", "run_id": "test",
                       "config": {"local": True, "policy": "cpu", "profile": "burst",
                                  "prometheus_url": "http://localhost:9090"},
                       "status": "running", "load_started_at": self.iso(0)}

    def iso(self, offset):
        return datetime.fromtimestamp(self.t + offset, timezone.utc).isoformat()

    def read(self, seconds):
        (self.folder / "test-run.json").write_text(json.dumps(self.record))
        return live.latest_run(self.root, self.t + seconds)

    def samples(self):
        file = self.folder / "test-samples.ndjson"
        rows = [json.dumps({"type": "Point", "metric": metric, "data": {"value": value}})
                for metric, value in [("http_req_duration", 100), ("http_req_duration", 200),
                                      ("slo_violations", 0), ("slo_violations", 1)]]
        file.write_text("\n".join(rows) + '\n{"partial"')
        os.utime(file, (self.t, self.t))

    def test_live_points(self):
        self.samples()
        values = {self.t: 1, self.t + 10: 3, self.t + 20: 5}
        with patch.object(live.metrics, "fetch", return_value=values):
            result = self.read(21)
        self.assertEqual(result["p95"], 195)
        self.assertEqual(result["rate"], 0.5)
        self.assertAlmostEqual(result["cost"], 0.0001)

    def test_missing_or_stale(self):
        with patch.object(live.metrics, "fetch", return_value={self.t: 2, self.t + 20: 3}):
            result = self.read(20)
        for key in ("cost", "p95", "rate"):
            self.assertIsNone(result[key])
        self.samples()
        self.assertEqual(self.read(26)["status"], "stale")
        self.assertIsNone(self.read(500)["cost"])

    def test_summary_wins(self):
        self.samples()
        self.record.update(status="passed", load_ended_at=self.iso(140))
        report = dict(run_id="test", latency_p95_ms=136, slo_violation_rate=0, estimated_resource_cost=0.001)
        (self.folder / "test-results.json").write_text(json.dumps(report))
        result = self.read(500)
        self.assertEqual((result["p95"], result["rate"], result["cost"]), (136, 0, 0.001))
        self.assertEqual(result["end"] - result["start"], 140)

    def test_isolation(self):
        self.record["config"]["local"] = False
        self.assertIsNone(self.read(100))
        self.record["config"]["local"] = True
        self.record["context"] = "other"
        self.assertIsNone(self.read(100))

    def test_aligned_pod_and_prometheus_snapshot(self):
        current = {"status": "connected", "application": {"ready": 3, "desired": 4}}
        values = {"cpu": 0.62, "ram": 0.74, "pods": 3, "rps": 0}
        queries = {query: values[key] for key, query in live.metrics.QUERIES.items()}

        def read(query, start, end, step):
            return {end: queries[query]}

        with patch.object(live.cluster, "snapshot", return_value=current), \
                patch.object(live, "ROOT", self.root), \
                patch.object(live.metrics, "fetch", side_effect=read), \
                patch.object(live.time, "time", return_value=self.t):
            frame = live.snapshot(30)
        self.assertEqual(frame["points"][-1], {"time": self.t, **values})
        self.assertEqual(frame["cluster"]["application"]["ready"], frame["points"][-1]["pods"])
        self.assertIsNone(frame["points"][-2]["rps"])


class StreamTest(unittest.IsolatedAsyncioTestCase):
    async def test_reconnect_gets_full_frame(self):
        with patch.object(live, "snapshot", side_effect=[{"at": 1}, {"at": 2}]):
            for i in (1, 2):
                stream = live.events(15)
                self.assertIn("retry: 3000", await anext(stream))
                event = await anext(stream)
                self.assertIn("event: snapshot", event)
                self.assertEqual(json.loads(event.split("data: ")[1])["at"], i)
                await stream.aclose()
