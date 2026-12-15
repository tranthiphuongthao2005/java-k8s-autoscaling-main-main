"""Sequential campaign. Keep the runner lock through all cooldowns."""
from uuid import uuid4

from pydantic import Field, model_validator

from tools import experiment as runner
from . import experiments


class Batch(experiments.Model):
    plans: list[experiments.Plan] = Field(min_length=1, max_length=12)
    repeats: int = Field(ge=1, le=10)
    cooldown: int = Field(ge=0, le=600)

    @model_validator(mode="after")
    def consistent(self):
        policies, profiles, pairs = {}, {}, set()
        first = self.plans[0]
        for p in self.plans:
            if (p.cpuMillis, p.slo) != (first.cpuMillis, first.slo):
                raise ValueError("CPU work and SLO must match")
            if policies.setdefault(p.policy, p.settings) != p.settings:
                raise ValueError("Inconsistent policy settings")
            if profiles.setdefault(p.profile, p.scenario) != p.scenario:
                raise ValueError("Inconsistent load profile")
            pairs.add((p.policy, p.profile))
        if len(pairs) != len(self.plans) or len(pairs) != len(policies)*len(profiles):
            raise ValueError("Expected one plan per policy and profile pair")
        return self

    def queue(self):
        return [dict(policy=p.policy, profile=p.profile, repeat=i, status="pending",
                     seconds=sum(int(s.duration[:-1]) for s in p.scenario.stages))
                for i in range(1, self.repeats+1) for p in self.plans]


def execute(batch, stop, publish, log):
    directory = runner.ROOT / "results"
    directory.mkdir(exist_ok=True)
    rows = batch.queue()
    outcome = "passed"
    with runner.exclusive(directory):
        for index, row in enumerate(rows):
            plan = batch.plans[index % len(batch.plans)]
            if index and batch.cooldown:
                publish(step="cooldown", current=index, phase_at=runner.now(), rows=rows.copy())
                log(f"Cooldown {batch.cooldown}s")
                if stop.wait(batch.cooldown):
                    return "cancelled", None

            run_id = uuid4().hex
            log(f"{index+1}/{len(rows)} · {plan.policy} · {plan.profile} · {run_id}")

            def progress(step, started):
                rows[index] = dict(row, run_id=run_id, status=step)
                publish(step=step, current=index, phase_at=started or runner.now(), rows=rows.copy())

            progress("checking", None)
            result = experiments.execute(plan, run_id, stop, progress, log, locked=True)
            status = result["status"]
            rows[index] = dict(row, run_id=run_id, status=status, error=result["error"])
            publish(rows=rows.copy(), step=status, current=index)
            log(status)
            if status not in ("passed", "slo_failed"):
                return status, result["error"]
            if status == "slo_failed":
                outcome = status
    return outcome, None
