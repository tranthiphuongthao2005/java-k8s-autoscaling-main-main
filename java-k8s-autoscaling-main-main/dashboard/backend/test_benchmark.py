import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pydantic import ValidationError

from . import benchmark as b
from .test_experiments import draft
from .tasks import Tasks


def matrix():
    plans = []
    for policy in ("cpu", "requests", "forecast"):
        for name, lengths, targets in (
            ("burst", [30,10,60,10,30], [2,6,6,2,2]),
            ("periodic", [20]*7, [2,4,2,4,2,4,2]),
            ("ramp", [20,60,30,30], [2,6,6,2]),
        ):
            p = draft(policy)
            p["profile"] = name
            p["scenario"]["stages"] = [dict(duration=f"{s}s", target=t) for s,t in zip(lengths,targets)]
            plans.append(p)
    return dict(plans=plans, repeats=3, cooldown=60)


class QueueTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(b.runner,"ROOT",Path(temp.name)))
        self.batch = b.Batch(**matrix())

    def test_bounds_and_shape(self):
        plans = matrix()["plans"]
        for change in (dict(repeats=0), dict(cooldown=601), dict(repeats=1.5),
                       dict(plans=plans[:-1]), dict(plans=plans+[plans[0]]),
                       dict(plans=[plans[0],dict(plans[1],cpuMillis=20)])):
            with self.assertRaises(ValidationError):
                b.Batch(**{**matrix(), **change})

    def test_27_sequential(self):
        ids = set()
        events = []
        def run(p, uid, stop, progress, log, locked):
            self.assertTrue(locked)
            ids.add(uid)
            events.append((p.policy,p.profile))
            progress("resetting", None)
            return dict(status="slo_failed" if len(ids)==1 else "passed", error=None)
        def wait(seconds):
            with self.assertRaises(RuntimeError), b.runner.exclusive(b.runner.ROOT/"results"):
                pass
            events.append(seconds)
            return False
        stop = Mock(wait=wait)
        publish = Mock()
        with patch.object(b.experiments,"execute",run):
            self.assertEqual(b.execute(self.batch,stop,publish,Mock()),("slo_failed",None))
        self.assertEqual(len(ids),27)
        self.assertEqual(events,[item for p in self.batch.plans*3 for item in [(p.policy,p.profile),60]][:-1])
        rows = publish.call_args.kwargs["rows"]
        self.assertEqual([r["repeat"] for r in rows],[1]*9+[2]*9+[3]*9)
        self.assertEqual(sum(r["seconds"] for r in rows)+26*60,5340)

    def test_failure_stops_worker(self):
        tasks = Tasks()
        with patch.object(b.experiments,"execute",return_value=dict(status="missing_data",error="No RPS")) as run:
            job = tasks.submit("benchmark",self.batch)
            tasks.pool.shutdown()
            run.assert_called_once()
        current = tasks.jobs[job["id"]]
        self.assertEqual(current["error"],"No RPS")
        self.assertEqual(current["rows"][1]["status"],"pending")
        self.assertEqual(job["rows"][0]["status"],"pending")
        with b.runner.exclusive(b.runner.ROOT/"results"):
            pass
