"""Sequential campaign. Keep the runner lock through all cooldowns."""
from uuid import uuid4

from pydantic import Field, model_validator

from tools import experiment as runner
from . import experiments


class Batch(experiments.Model):
    plans: list[experiments.Plan] = Field(min_length=1, max_length=20)
    repeats: int = Field(ge=1, le=10)
    cooldown: int = Field(ge=0, le=600)

    @model_validator(mode="after")
    def consistent(self):
        policies, profiles, pairs = {}, {}, set()
        first = self.plans[0]
        for p in self.plans:
            if p.recoverySeconds != first.recoverySeconds:
                raise ValueError("Recovery windows must match")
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
        return [dict(policy=p.policy, profile=p.profile, repeat=i, status="pending",recovery=p.recoverySeconds or 0,
                     seconds=sum(int(s.duration[:-1]) for s in p.scenario.stages))
                for i in range(1, self.repeats+1) for p in self.plans]


VALID = {"passed", "slo_failed"}
RETRYABLE = {"infrastructure_error", "missing_data", "interrupted", "cancelled"}


def execute(batch, stop, publish, log, *, snapshot=None, wake=None, retry=None):
    directory = runner.ROOT / "results"
    directory.mkdir(exist_ok=True)
    rows = snapshot.copy() if snapshot else batch.queue()
    with runner.exclusive(directory):
        for index, row in enumerate(rows):
            if retry is not None and index != retry:
                continue
            if row["status"] in VALID:
                continue
            if row["status"] != "pending" and retry is None:
                return row["status"], row.get("error")
            if wake and wake.is_set():
                return ("cancelled" if stop.is_set() else "paused"), None
            plan = batch.plans[index % len(batch.plans)]
            if index and batch.cooldown and retry is None:
                publish(step="cooldown", current=index, phase_at=runner.now(), rows=rows.copy())
                log(f"Cooldown {batch.cooldown}s")
                if (wake or stop).wait(batch.cooldown):
                    return ("cancelled" if stop.is_set() else "paused"), None

            run_id = uuid4().hex
            history = row.get("attempts", [])
            if row.get("run_id"):
                history = history + [{k:row.get(k) for k in ("run_id","status","error")}]
            row = dict(row, attempts=history, error=None)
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
    if any(r["status"] not in VALID for r in rows):
        return ("cancelled" if stop.is_set() else "paused"), None
    return ("slo_failed" if any(r["status"]=="slo_failed" for r in rows) else "passed"), None
