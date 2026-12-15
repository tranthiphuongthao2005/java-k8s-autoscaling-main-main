import tempfile
import unittest
from threading import Event
from fastapi import HTTPException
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
        self.db = Path(temp.name)/"lab.sqlite3"

    def manager(self):
        tasks = Tasks()
        self.addCleanup(tasks.pool.shutdown)
        tasks.restore(self.db)
        return tasks

    def test_retry_only_failed_slot_after_restart(self):
        tasks = self.manager()
        self.batch.cooldown = 0
        good = dict(status="passed",error=None)
        with patch.object(b.experiments,"execute",side_effect=[good,dict(status="missing_data",error="RPS")]):
            uid = tasks.submit("benchmark",self.batch)["id"]
            tasks.pool.shutdown()
        tasks = self.manager()
        job = tasks.jobs[uid]
        original = job["rows"][:2]
        with self.assertRaises(HTTPException):
            tasks.control(job,"retry",0)
        with self.assertRaises(HTTPException):
            tasks.control(job,"resume")
        with patch.object(b.experiments,"execute",return_value=good) as run:
            with tasks.lock:
                tasks.control(job,"retry",1)
            tasks.pool.shutdown()
            run.assert_called_once()
        self.assertEqual(job["status"],"paused")
        self.assertEqual(job["rows"][0],original[0])
        self.assertNotEqual(job["rows"][1]["run_id"],original[1]["run_id"])
        self.assertEqual(job["rows"][1]["attempts"][0]["run_id"],original[1]["run_id"])
        tasks = self.manager()
        with patch.object(b.experiments,"execute",return_value=good) as run:
            with tasks.lock:
                tasks.control(tasks.jobs[uid],"resume")
            tasks.pool.shutdown()
            self.assertEqual(run.call_count,25)
        rows = tasks.jobs[uid]["rows"]
        self.assertEqual(len({r["run_id"] for r in rows}),27)
        self.assertEqual(tasks.jobs[uid]["status"],"passed")

    def test_interrupted_has_no_automatic_replay(self):
        tasks = self.manager()
        with patch.object(tasks.pool,"submit"):
            uid = tasks.submit("benchmark",self.batch)["id"]
        job = tasks.jobs[uid]
        job["rows"][0].update(status="running",run_id="old")
        tasks.save(job)
        restored = self.manager()
        self.assertEqual(restored.jobs[uid]["status"],"interrupted")
        self.assertEqual(restored.jobs[uid]["rows"][0]["status"],"interrupted")
        self.assertEqual(restored.jobs[uid]["rows"][1]["status"],"pending")

    def test_pause_and_stop(self):
        for action in ("pause","stop"):
            tasks = self.manager()
            entered, release = Event(), Event()
            def worker(plan, uid, stop, progress, log, locked):
                entered.set()
                release.wait(5)
                return dict(status="cancelled" if stop.is_set() else "passed",error=None)
            with patch.object(b.experiments,"execute",worker):
                uid = tasks.submit("benchmark",self.batch)["id"]
                self.assertTrue(entered.wait(5))
                job = tasks.jobs[uid]
                with tasks.lock:
                    tasks.control(job,action)
                release.set()
                tasks.pool.shutdown()
            self.assertEqual(job["status"],"paused" if action=="pause" else "cancelled")
            self.assertEqual(job["rows"][1]["status"],"pending")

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
