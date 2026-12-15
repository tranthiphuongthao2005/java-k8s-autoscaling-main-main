import contextlib
import io
import json
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import experiment as exp


class RunnerTest(unittest.TestCase):
    def test_retry_busy_windows_manifest(self):
        path = self.root/"sample.json"
        with patch.object(exp.sys,"platform","win32"), patch.object(
                Path,"replace",side_effect=[PermissionError(),None]) as replace:
            exp.save(path,{"test":1})
            self.assertEqual(replace.call_count,2)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=exp.ROOT)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = exp.Config("cpu", "burst", local=True)
        self.real_run = subprocess.run
        self.source = exp.ROOT
        self.commands = []
        self.code = 0
        self.rate = 0
        self.empty = False
        self.samples = [2, 1]
        self.active = False
        self.pod_checks = 0
        for mock in (
            patch.object(exp, "ROOT", self.root),
            patch.object(exp, "LAB_CONFIG", self.root / "kind.yaml"),
            patch.object(exp.shutil, "which", return_value="k6"),
            patch.object(exp.time, "sleep"),
            patch.object(exp, "read_json", return_value={"status": "UP"}),
            patch.object(exp, "metric", return_value=0),
            patch.object(exp, "urlopen"),
            patch.object(exp.subprocess, "run", side_effect=self.command),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def command(self, args, **kwargs):
        if args[0] == "kubectl":
            self.assertEqual(args[1:5], ["--context", "kind-autoscale-demo", "--namespace", "default"])
            cmd = args[6:]
            self.commands.append(cmd)
            out = ""
            if cmd[0] == "api-resources":
                out = "testruns.k6.io"
            if cmd[:2] == ["get", "testruns.k6.io"]:
                item = {"metadata": {"name": "autoscale-burst"}, "status": {"stage": "started"}}
                out = json.dumps({"items": [item] if self.active else []})
            if cmd[:2] == ["get", "pods"]:
                self.pod_checks += 1
                ready = "True" if self.pod_checks > 1 else "False"
                out = json.dumps({"items": [{"metadata": {}, "status": {
                    "conditions": [{"type": "Ready", "status": ready}]}}]})
            if cmd[:2] == ["get", "hpa"]:
                out = json.dumps({"status": {"currentMetrics": [{}], "conditions": [
                    {"type": "ScalingActive", "status": "True"}]}})
            if cmd[:3] == ["get", "deployment", exp.SCALER]:
                out = '{"status":{"availableReplicas":1}}'
            return subprocess.CompletedProcess(args, 0, stdout=out)
        if args[0] == "k6":
            summary = {"http_req_duration": {"p(95)": 100}, "http_reqs": {"count": 100},
                       "http_req_failed": {"value": 0}, "slo_violations": {"value": self.rate}}
            if self.code == 99:
                summary = {k: {"values": {"rate": v["value"]} if "value" in v else v}
                           for k, v in summary.items()}
            args[3].write_text(json.dumps({"metrics": {} if self.empty else summary}))
            return subprocess.CompletedProcess(args, self.code)
        args[1] = self.source / "tools" / args[1].name
        if args[1].name == "collect-resource-samples.py":
            def response(series):
                values = [[1735689600 + i * 60, str(value)] for i, value in enumerate(series)]
                return io.StringIO(json.dumps({"status": "success", "data": {
                    "result": [{"values": values}]}}))

            replies = [response(seq) for seq in (self.samples, [0.4, 0.2], [0.5, 0.25])]
            errors = io.StringIO()
            argv = list(map(str, args[1:]))
            argv[argv.index("--start") + 1] = "2025-01-01T00:00:00Z"
            argv[argv.index("--end") + 1] = "2025-01-01T00:01:00Z"
            with patch.object(exp.sys, "argv", argv), patch("urllib.request.urlopen", side_effect=replies), contextlib.redirect_stderr(errors):
                try:
                    runpy.run_path(str(args[1]), run_name="__main__")
                except SystemExit as exc:
                    return subprocess.CompletedProcess(args, exc.code, stderr=errors.getvalue())
            return subprocess.CompletedProcess(args, 0)
        return self.real_run(args, stdout=subprocess.PIPE, **kwargs)

    def execute(self, config=None):
        with contextlib.redirect_stdout(io.StringIO()):
            record = exp.run(config or self.config)
        state = next(self.root.rglob(f"*{record['run_id']}-run.json"))
        self.assertEqual(json.loads(state.read_text()), record)
        return record

    def test_cli_and_threshold_failure(self):
        argv = ["experiment.py", "--policy", "cpu", "--profile", "burst", "--local"]
        with patch.object(exp.sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(exp.main(), 0)
        self.assertGreaterEqual(self.pod_checks, 5)
        self.code, self.rate = 99, 0.05
        record = self.execute()
        self.assertEqual(record["status"], "slo_failed")
        self.assertEqual(set(record["artifacts"]), {"summary", "resources", "results"})
        folder = self.root / "results/comparison"
        row = json.loads((folder / "comparison.json").read_text())[0]
        self.assertEqual((row["runs"], row["runs_meeting_all_slos"]), (2, 1))
        self.assertAlmostEqual(row["median_estimated_resource_cost"], 0.0003)
        self.assertAlmostEqual(row["median_slo_violation_rate"], 0.025)

    def test_no_summary_metrics(self):
        self.empty = True
        self.assertEqual(self.execute()["status"], "missing_data")
        self.assertFalse(list(self.root.rglob("*-results.json")))

    def test_incomplete_resource_samples(self):
        for samples in ([1], [1, "NaN"]):
            self.samples = samples
            record = self.execute()
            self.assertEqual(record["status"], "missing_data")
            self.assertEqual(set(record["artifacts"]), {"summary"})

    def test_cancel_and_error(self):
        for code, expected in [(105, "cancelled"), (1, "infrastructure_error")]:
            self.code = code
            self.assertEqual(self.execute()["status"], expected)
        self.assertFalse(list(self.root.rglob("*-results.json")))

    def test_preflight(self):
        with patch.object(exp.shutil, "which", return_value=None):
            self.assertEqual(self.execute()["status"], "infrastructure_error")
        self.assertFalse(self.commands)
        self.active = True
        self.assertEqual(self.execute()["status"], "infrastructure_error")
        self.assertFalse(any(c[0] in ("delete", "apply", "scale") for c in self.commands))

    def test_no_prometheus_data(self):
        with patch.object(exp, "metric", return_value=None):
            self.assertEqual(self.execute()["status"], "missing_data")
        self.assertFalse(any(c[0] == "delete" for c in self.commands))

    def test_lock(self):
        folder = self.root / "results"
        folder.mkdir()
        with exp.exclusive(folder):
            self.assertIn("lock", self.execute()["error"])
        self.assertFalse(self.commands)
        self.assertEqual(self.execute()["status"], "passed")

    def test_operator_submission(self):
        for policy in ("requests", "forecast"):
            record = self.execute(exp.Config(policy, "ramp"))
            self.assertEqual(record["status"], "submitted")
            self.assertEqual(record["test_run"], "autoscale-ramp")
            self.assertEqual(record["artifacts"], {})

    def test_invalid_config(self):
        for name in ("..", "a/b", "../x", "."):
            with self.assertRaises(ValueError):
                exp.Config("cpu", "burst", name)

    def test_windows_portable_k6(self):
        portable = self.root / "dashboard/backend/data/bin/k6.exe"
        portable.parent.mkdir(parents=True)
        portable.touch()
        with patch.object(exp.sys, "platform", "win32"):
            self.assertEqual(exp.k6_executable(), "k6")
            with patch.object(exp.shutil, "which", return_value=None):
                self.assertEqual(exp.k6_executable(), str(portable))


if __name__ == "__main__":
    unittest.main()
