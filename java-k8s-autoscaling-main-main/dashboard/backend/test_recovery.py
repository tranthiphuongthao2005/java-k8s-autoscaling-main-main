import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pydantic import ValidationError
from . import recovery
from .experiments import Plan
from .test_experiments import draft


def sample():
    return dict(load_start=100,load_end=140,seconds=60,policy="cpu",run_id="a",
                scenario=dict(startRate=1,stages=[dict(duration="10s",target=n) for n in [1,5,5,1]]),
                cost_assumptions=dict(cpu_price_per_core_hour=.04,memory_price_per_gib_hour=.004,
                                      cpu_request_cores=.2,memory_request_gib=.25),
                points=[dict(time=t,ready=3 if 125<=t<165 else 1,desired=3 if 115<=t<160 else 1,rps=2)
                        for t in range(100,201,5)])


class RecoveryTest(unittest.TestCase):
    def test_delays_and_cost(self):
        stats = recovery.evaluate(sample())
        self.assertEqual((stats["rise"],stats["fall"]),(110,130))
        self.assertEqual((stats["ready_delay_s"],stats["recovery_delay_s"]),(15,35))
        self.assertAlmostEqual(stats["pod_minutes"],100/60)
        self.assertAlmostEqual(stats["cost_usd"],.00025)

    def test_missing_gap_and_censored(self):
        trace=sample()
        trace["points"][4]["ready"]=None
        trace["points"][10]["desired"]=None
        stats=recovery.evaluate(trace)
        self.assertEqual(stats["reason"],"missing")
        for k in ("ready_delay_s","recovery_delay_s","cost_usd"):
            self.assertIsNone(stats[k])
        trace=sample()
        for p in trace["points"][5:]:
            p["ready"]=3
        stats=recovery.evaluate(trace)
        self.assertEqual(stats["reason"],"pending")
        self.assertIsNone(stats["recovery_delay_s"])
        trace["points"].pop()
        with self.assertRaises(ValueError):
            recovery.evaluate(trace)

    def test_fixed_flat_and_no_response(self):
        trace=sample()
        self.assertEqual(recovery.evaluate(dict(trace,policy="fixed"))["reason"],"fixed")
        for p in trace["points"]:
            p["ready"]=1
        self.assertEqual(recovery.evaluate(trace)["reason"],"no_scale")
        trace["scenario"]["stages"]=[dict(duration="40s",target=1)]
        self.assertEqual(recovery.evaluate(trace)["reason"],"no_rise")

    def test_periodic_and_fallback(self):
        stages=[dict(duration="10s",target=n) for n in [1,4,1,4,1]]
        self.assertEqual(recovery.transitions(dict(startRate=1,stages=stages),100,151),(110,140))
        self.assertEqual(recovery.transitions(dict(startRate=1,stages=stages[:-1]),100,141),(110,141))

    def test_window_validation_and_interrupt(self):
        with self.assertRaises(ValidationError):
            Plan(**draft(),recoverySeconds=240)
        plan=Plan(**draft(),recoverySeconds=60)
        record=dict(load_started_at="2026-01-01T00:00:00Z",load_ended_at="2026-01-01T00:00:31Z",run_id="test")
        stop=Mock()
        stop.wait.return_value=True
        self.assertIsNone(recovery.collect(record,plan,None,stop))
        stop.wait.return_value=False
        with tempfile.TemporaryDirectory() as temp,patch.object(recovery.metrics,"fetch",return_value={}):
            path=Path(temp)/"result.json"
            path.write_text(json.dumps(sample()))
            raw=recovery.collect(record,plan,path,stop)
            self.assertEqual(len(raw["points"]),20)
            self.assertIsNone(raw["summary"]["cost_usd"])
