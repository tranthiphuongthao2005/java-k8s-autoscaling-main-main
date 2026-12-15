import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from . import experiments as ex
from .benchmark import Batch
from .test_experiments import draft


def stress(policy="fixed",peak=12,seconds=20):
    data=draft(policy)
    if policy=="fixed":
        data["settings"]={"min":2,"max":2}
    data["profile"]="stress"
    data["scenario"]["stages"]=[dict(duration=f"{seconds}s",target=t)
                                for t in [2,(peak+3)//2,peak,peak,2]]
    return data


class ExtendedTest(unittest.TestCase):
    def test_caps_and_shape(self):
        ex.Plan(**dict(stress(peak=20,seconds=24),cpuMillis=200))
        bad=stress()
        bad["scenario"]["stages"][1]["target"]=12
        for data in [bad,stress(peak=21),stress(seconds=25),dict(stress(),cpuMillis=201),
                     dict(stress(),settings=dict(min=1,max=2)),dict(stress(),settings=dict(min=6,max=6)),
                     dict(stress(),settings=draft()["settings"]),dict(stress(),policy="cpu")]:
            with self.assertRaises(ValidationError):
                ex.Plan(**data)

    def test_extended_matrix_and_cli(self):
        batch=Batch(plans=[stress(k) for k in ("cpu","requests","forecast","fixed")],repeats=3,cooldown=60)
        self.assertEqual(len(batch.queue()),12)
        self.assertNotIn("fixed",ex.runner.POLICIES)
        self.assertNotIn("stress",ex.runner.PROFILES)
        with self.assertRaises(ValueError):
            ex.runner.Config("fixed","stress",local=True)

    def test_fixed_ready(self):
        deployment=dict(metadata=dict(generation=3),spec=dict(replicas=2),
                        status=dict(observedGeneration=3,replicas=2,availableReplicas=2,readyReplicas=2))
        with patch.object(ex.runner,"kubectl",side_effect=lambda *args:json.dumps(deployment)), \
             patch.object(ex,"existing",return_value=[]) as controllers:
            self.assertTrue(ex.fixed_ready(2))
            controllers.return_value=[{}]
            self.assertFalse(ex.fixed_ready(2))
            controllers.return_value=[]
            deployment["status"]["readyReplicas"]=1
            self.assertFalse(ex.fixed_ready(2))

    def test_restore_on_success_drift_and_cancellation(self):
        for outcome in ("passed","missing_data","cancelled"):
            with self.subTest(outcome=outcome),tempfile.TemporaryDirectory(dir=ex.runner.ROOT) as temp:
                root=Path(temp)
                cfg=root/"kind.yaml"
                cfg.touch()
                def load(config,record,files,*args):
                    self.assertEqual(config.campaign,"extended")
                    if outcome=="cancelled":
                        raise ex.Cancelled()
                    files["resources"].write_text("replicas\n2\n"+("3" if outcome=="missing_data" else "2"))
                    return "passed"
                with patch.multiple(ex.runner,ROOT=root,LAB_CONFIG=cfg),patch.object(ex.cluster,"connect"), \
                     patch.object(ex.runner,"preflight"),patch.object(ex.runner,"reset"), \
                     patch.object(ex,"existing",return_value=[{"metadata":{"name":ex.runner.APP}}]), \
                     patch.object(ex,"fixed_ready",return_value=True),patch.object(ex.runner,"metric",return_value=2), \
                     patch.object(ex.runner,"local_run",side_effect=load),patch.object(ex.runner,"activate") as activate, \
                     patch.object(ex.runner,"kubectl",return_value="1") as kube:
                    result=ex.execute(ex.Plan(**stress()),"test",threading.Event(),lambda *a:None,lambda s:None)
                    self.assertEqual(result["status"],outcome)
                    activate.assert_not_called()
                    self.assertEqual(kube.call_args.args[0],"apply")
                    self.assertTrue(kube.call_args.args[-1].endswith("previous.yaml"))
