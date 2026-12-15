from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from .comparison import rank, resources, comparisons
from .results import Report
from .test_results import report


def row(policy, cost, latency=40, valid=3, passed=3):
    return dict(policy=policy,estimated_resource_cost=cost,latency_p95_ms=latency,
                valid=valid,passed=passed,source="single",campaign="dashboard",profile="custom")


class ComparisonTest(TestCase):
    def test_weighted_means_and_invalid_samples(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"sample.csv"
            header="timestamp,replicas,cpu_cores,memory_gib\n"
            first="2026-01-01T00:00:00,1,0.1,0.25\n"
            second="2026-01-01T00:00:10,4,0.4,1\n"
            last="2026-01-01T00:00:30,5,0.6,1\n"
            path.write_text(header+first+second+last)
            self.assertEqual(resources(path),dict(cpu_m=300,ram_mib=768,replicas_avg=3,replicas_peak=5))
            for broken in (first,second+first,first+first,first+second.replace("0.4","nan")):
                path.write_text(header+broken)
                self.assertIsNone(resources(path))
        self.assertIsNone(resources(None))

    def test_ties_and_slo(self):
        rows=[row("cpu",4),row("requests",3,90),row("forecast",3,70)]
        self.assertEqual(rank(rows,3,set()),"ready")
        self.assertEqual([r["rank"] for r in rows],[3,2,1])
        self.assertEqual(rows[1]["saving_pct"],25)
        rows[1]["latency_p95_ms"]=70
        rank(rows,3,set())
        self.assertEqual([r["rank"] for r in rows],[3,1,1])
        rows[2]["passed"]=2
        rank(rows,3,set())
        self.assertEqual([r["rank"] for r in rows],[2,1,None])
        for r in rows:
            r["passed"]=0
        self.assertEqual(rank(rows,3,set()),"none")

    def test_incomplete_and_baseline(self):
        rows=[row("cpu",2,valid=2,passed=2),row("forecast",3)]
        self.assertEqual(rank(rows,3,set()),"incomplete")
        self.assertIsNone(rows[1]["saving_pct"])
        self.assertEqual(rank(rows,2,{"requests"}),"incomplete")
        self.assertEqual(rows[1]["saving_pct"],-50)
        rows[0]["estimated_resource_cost"]=0
        rank(rows,2,set())
        self.assertIsNone(rows[1]["saving_pct"])
        self.assertEqual(rank(rows[1:],3,set()),"single")

    def test_fixed_baseline_only_competes_with_its_extended_controls(self):
        rows=[dict(row(policy,cost),group=key,extended=key!="original")
              for key,policy,cost in [("original","cpu",4),("control","cpu",4),("baseline","fixed",3)]]
        data=report("baseline")
        data["policy"]=data["plan"]["policy"]="fixed"
        data["plan"]["settings"]={"min":2,"max":2}
        examples={"baseline":Report(**data),"original":Report(**report()),"control":Report(**report("ctrl"))}
        sets=comparisons(rows,examples,{})
        self.assertEqual([s["status"] for s in sets],["single","ready"])
        self.assertEqual(sets[1]["groups"],["control","baseline"])
        self.assertEqual(rows[2]["saving_pct"],25)

    def test_different_workload_and_slo_are_separate(self):
        rows=[dict(row("cpu",1),group=k) for k in "abc"]
        examples={k:Report(**report(k)) for k in "abc"}
        examples["b"].plan.cpuMillis=100
        examples["c"].plan.slo.latencyMs=600
        self.assertEqual(len(comparisons(rows,examples,{})),3)
