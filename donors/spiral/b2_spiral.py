"""B2 Spiral: bounded, deterministic *simulation* of elastic expert work division.

This does not call a language model. Work outputs, errors, routing and token
costs are synthetic assumptions; verification uses an independent exact oracle.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from collections import Counter, deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from vendor.sdk_graph_accuracy_v23.graph_planner import graph_state


def stable_unit(seed: int, identity: str, purpose: str) -> float:
    data = f"{seed}:{identity}:{purpose}".encode("utf-8")
    return int.from_bytes(hashlib.blake2b(data, digest_size=8).digest(), "big") / 2**64


@dataclass(frozen=True)
class Config:
    initial_steps: int = 12
    min_work_per_step: int = 5
    max_work_per_step: int = 17
    vertical_seed_strength: float = 0.65
    exception_probability: float = 0.18
    expert_only_probability: float = 0.12
    branch_probability: float = 0.16
    plan_change_probability: float = 0.003
    medium_error_probability: float = 0.012
    max_depth: int = 4
    max_step_additions: int = 3
    max_created_tasks: int = 4000
    max_expert_lanes: int = 16
    tasks_per_expert_lane: int = 2
    automatic_capacity_per_tick: int = 32
    max_medium_attempts: int = 3
    smart_initial_tokens: int = 96
    smart_escalation_tokens: int = 180
    medium_seed_tokens_per_step: int = 20
    medium_work_tokens_per_attempt: int = 115
    medium_branch_tokens: int = 35
    baseline_smart_tokens_per_work: int = 360
    use_recovered_graph_planner: bool = True
    graph_replan_interval: int = 3

    def validate(self) -> None:
        if not 1 <= self.initial_steps <= 100000:
            raise ValueError("initial_steps must be positive and bounded")
        if not 1 <= self.min_work_per_step <= self.max_work_per_step:
            raise ValueError("invalid work-per-step range")
        if any(not 0 <= v <= 1 for v in (
            self.vertical_seed_strength, self.exception_probability,
            self.expert_only_probability, self.branch_probability,
            self.plan_change_probability, self.medium_error_probability
        )):
            raise ValueError("probability and seed strength must be in [0,1]")
        if any(v < 0 for v in (self.max_depth, self.max_step_additions)):
            raise ValueError("depth and step additions must be nonnegative")
        if any(v < 1 for v in (self.max_created_tasks, self.max_expert_lanes,
                               self.tasks_per_expert_lane, self.automatic_capacity_per_tick,
                               self.max_medium_attempts, self.graph_replan_interval)):
            raise ValueError("capacity, budget and retry limits must be positive")
        if self.initial_steps * self.min_work_per_step > self.max_created_tasks:
            raise ValueError("initial task count cannot fit in max_created_tasks")


@dataclass
class Task:
    id: str
    step: int
    depth: int
    x: int
    offset: int
    route: str
    parent: str | None = None
    attempts: int = 0

    @property
    def answer(self) -> int:
        return self.x - self.offset


class SpiralSimulator:
    """Plan governance (smart), main work (medium), verified rule execution.

    Virtual expert lanes are scheduling slots, not external AI instances.
    Only authorize_new_main_step can alter the top-level plan count.
    """

    def __init__(self, config: Config, seed: int = 1, initialize: bool = True):
        config.validate()
        self.config = config
        self.seed = seed
        self.main_steps = config.initial_steps
        self.tasks: dict[str, Task] = {}
        self.auto_queue: deque[str] = deque()
        self.expert_queue: deque[str] = deque()
        self.expansion_queue: deque[dict[str, Any]] = deque()
        self.accepted: dict[str, dict[str, Any]] = {}
        self.quarantined: dict[str, str] = {}
        self.branch_decided: set[str] = set()
        self.policy_decided: set[str] = set()
        self.seeded_by_step: dict[int, int] = {}
        self.initial_by_step: dict[int, int] = {}
        self.ticks = 0
        self.lane_peak = 0
        self.lane_changes = 0
        self.last_lanes = 0
        self.lane_sample: list[int] = []
        self.smart_calls = 1
        self.smart_tokens = config.smart_initial_tokens
        self.medium_tokens = 0
        self.medium_attempts = 0
        self.auto_calls = 0
        self.auto_mismatches = 0
        self.medium_mismatches = 0
        self.expanded_branches = 0
        self.smart_step_changes = 0
        self.events: deque[str] = deque(maxlen=20)
        self.exhausted = False
        self.graph_advisories = 0
        self.graph_blocked = 0
        self.graph_last_digest: str | None = None
        self.graph_failure: str | None = None
        self.graph_rank: dict[str, int] = {}
        self.scan_cursor = 0
        self.scan_redistributions = 0
        self.scan_angle_degrees = 0.0
        self.scan_angle_range = [0.0, 0.0]
        if initialize:
            self.events.append(f"SMART policy issued once; {self.main_steps} main steps")
            for step in range(self.main_steps):
                self._vertical_seed_step(step)

    def chance(self, identity: str, purpose: str) -> float:
        return stable_unit(self.seed, identity, purpose)

    def _task(self, identity: str, step: int, depth: int, parent: str | None) -> Task:
        x = int(self.chance(identity, "x") * 201) - 100
        offset = 10
        if self.chance(identity, "exception") < self.config.exception_probability:
            offset = (8, 9, 11, 12)[int(self.chance(identity, "offset") * 4)]
        route = "expert" if self.chance(identity, "expert") < self.config.expert_only_probability else "automatic"
        return Task(identity, step, depth, x, offset, route, parent)

    def _register(self, task: Task, enqueue: bool = True) -> bool:
        if task.id in self.tasks:
            raise AssertionError(f"duplicate task: {task.id}")
        if len(self.tasks) >= self.config.max_created_tasks:
            self.exhausted = True
            return False
        self.tasks[task.id] = task
        if enqueue:
            (self.expert_queue if task.route == "expert" else self.auto_queue).append(task.id)
        return True

    def _vertical_seed_step(self, step: int) -> None:
        """Medium team scans every top-level step; late stages may be unready."""
        c = self.config
        size = c.min_work_per_step + int(self.chance(f"main:{step}", "size") * (c.max_work_per_step - c.min_work_per_step + 1))
        stage_readiness = (1 - step / max(1, self.main_steps - 1)) ** 1.25
        seed_amount = min(size, int(size * c.vertical_seed_strength * stage_readiness))
        self.initial_by_step[step] = size
        self.seeded_by_step[step] = 0
        self.medium_tokens += c.medium_seed_tokens_per_step
        for index in range(size):
            task = self._task(f"s{step}:w{index}", step, 0, None)
            is_seed = index < seed_amount
            if not self._register(task, enqueue=not is_seed):
                break
            # Only the current step's starter tasks belong to this vertical
            # wave; retries left by earlier steps stay independently queued.
            if is_seed and self._medium_work(task):
                self.seeded_by_step[step] += 1
        self.events.append(f"VERTICAL step {step}: seeded {self.seeded_by_step[step]}/{size} units")

    def _accept(self, task: Task, candidate: int, route: str) -> bool:
        # Separate exact test oracle: no candidate becomes an accepted result
        # merely because an AI or an automatic rule produced it.
        if candidate != task.answer:
            return False
        if task.id in self.accepted:
            raise AssertionError(f"double acceptance: {task.id}")
        self.accepted[task.id] = {"value": candidate, "route": route, "step": task.step, "depth": task.depth}
        self._propose_branch(task)
        return True

    def _propose_branch(self, parent: Task) -> None:
        if parent.id in self.branch_decided:
            return
        self.branch_decided.add(parent.id)
        if parent.depth >= self.config.max_depth:
            return  # Frozen simulated scope ends at the configured depth.
        if self.chance(parent.id, "reveal_branch") >= self.config.branch_probability:
            return
        number = 1 + int(self.chance(parent.id, "child_count") * 3)
        self.expansion_queue.append({"parent": parent.id, "next": 0, "count": number, "charged": False})

    def _medium_work(self, task: Task) -> bool:
        c = self.config
        task.attempts += 1
        self.medium_attempts += 1
        self.medium_tokens += c.medium_work_tokens_per_attempt
        mistake = self.chance(task.id, f"medium_attempt:{task.attempts}") < c.medium_error_probability
        candidate = task.answer + (1 if mistake else 0)
        if self._accept(task, candidate, "medium"):
            self._maybe_request_main_step(task)
            return True
        self.medium_mismatches += 1
        if task.attempts >= c.max_medium_attempts:
            self.quarantined[task.id] = "medium exhausted verified retries"
            self.events.append(f"QUARANTINE {task.id}: no unverified acceptance")
        else:
            self.expert_queue.append(task.id)
        return False

    def _maybe_request_main_step(self, task: Task) -> None:
        if task.id in self.policy_decided:
            return
        self.policy_decided.add(task.id)
        if self.chance(task.id, "structural_need") >= self.config.plan_change_probability:
            return
        self._authorize_new_main_step(task.id)

    def _authorize_new_main_step(self, evidence_task_id: str) -> None:
        """Only smart-level policy method is allowed to modify main_steps."""
        if self.smart_step_changes >= self.config.max_step_additions:
            self.events.append(f"PLAN ADDITION REFUSED at policy limit: {evidence_task_id}")
            return
        c = self.config
        if len(self.tasks) + c.max_work_per_step > c.max_created_tasks:
            self.exhausted = True
            return
        self.smart_calls += 1
        self.smart_tokens += c.smart_escalation_tokens
        step = self.main_steps
        self.main_steps += 1
        self.smart_step_changes += 1
        self.events.append(f"SMART authorized top-level step {step} after {evidence_task_id}")
        self._vertical_seed_step(step)

    def _medium_expand(self, entry: dict[str, Any]) -> None:
        if not entry["charged"]:
            self.medium_tokens += self.config.medium_branch_tokens
            entry["charged"] = True
            self.events.append(f"MEDIUM opens child branch from {entry['parent']}")
        parent = self.tasks[entry["parent"]]
        for index in range(entry["next"], entry["count"]):
            child_id = f"{parent.id}/b{index}"
            task = self._task(child_id, parent.step, parent.depth + 1, parent.id)
            if not self._register(task):
                entry["next"] = index
                self.expansion_queue.appendleft(entry)
                return
            self.expanded_branches += 1

    def _graph_reprioritize(self) -> None:
        """Actually run the recovered SDK v2.3 ReasonGraph on the work graph.

        It advises ordering only. The simulator retains execution and oracle
        authority; a blocked graph result never authorizes a blind fallback.
        """
        if not self.config.use_recovered_graph_planner:
            return
        tasks = []
        for job in self.tasks.values():
            accepted = job.id in self.accepted
            status = "VERIFIED" if accepted else "QUARANTINED" if job.id in self.quarantined else "READY"
            entry = {"id": job.id, "owner": "MEDIUM_COORDINATOR", "status": status,
                     "mutation": "OBSERVE", "operation": "VERIFY" if job.route == "expert" else "DIRECT_RULE",
                     "depends_on": [job.parent] if job.parent else [],
                     "criticality": 1 + (job.step % 3),
                     "evidence_confidence": 1.0 if accepted else 0.5,
                     "expected_verified_gain": 1.0 / (1 + job.depth),
                     "waiting_windows": self.ticks,
                     "cost_units": 2 if job.route == "expert" else 1}
            if accepted:
                item = self.accepted[job.id]
                entry["receipt_sha256"] = hashlib.sha256(
                    f"{job.id}:{item['value']}".encode("utf-8")
                ).hexdigest()
            tasks.append(entry)
        outcome = graph_state({"schema":"MGB.Cascade.1", "tasks":tasks,
                               "founder_pause":False, "events":[]},
                              "MEDIUM_COORDINATOR", time.monotonic(), max_seconds=2.0)
        self.graph_advisories += 1
        self.graph_last_digest = outcome.get("graph_digest")
        self.graph_blocked += len(outcome.get("blocked", []))
        if outcome["status"] == "SLICE_EXHAUSTED":
            self.graph_failure = "recovered graph-planning time slice exhausted"
            self.exhausted = True
            return
        ranks = {e["id"]:i for i,e in enumerate(outcome["ranked"])}
        pending = set(self.auto_queue) | set(self.expert_queue)
        if any(k not in ranks for k in pending):
            self.graph_failure = "pending work lacks graph permission/evidence"
            self.exhausted = True
            return
        self.auto_queue = deque(sorted(self.auto_queue, key=lambda k:ranks[k]))
        self.expert_queue = deque(sorted(self.expert_queue, key=lambda k:ranks[k]))
        self.graph_rank = ranks

    def _angular_density_scan(self) -> None:
        """Redistribute *work* by live stage density, not a fixed visual angle.

        The recovered graph provides advisory priority and dependency gating.
        The medium coordinator uses the uneven stage queues to rotate work
        toward loaded stages. Its geometric slope is an observation of those
        queues, not an imposed trajectory or a claim of free computation.
        """
        pending = list(self.auto_queue) + list(self.expert_queue)
        counts = Counter(self.tasks[tid].step for tid in pending)
        stages = max(1, self.main_steps)
        if pending:
            # Least-squares density gradient over the plan's stage axis.
            mean_x = (stages - 1) / 2
            mean_y = len(pending) / stages
            numerator = sum((step - mean_x) * (counts[step] - mean_y)
                            for step in range(stages))
            denominator = sum((step - mean_x) ** 2 for step in range(stages))
            slope = numerator / denominator if denominator else 0.0
            self.scan_angle_degrees = round(math.degrees(math.atan(slope)), 3)
            self.scan_angle_range[0] = min(self.scan_angle_range[0], self.scan_angle_degrees)
            self.scan_angle_range[1] = max(self.scan_angle_range[1], self.scan_angle_degrees)

        def priority(tid: str) -> tuple[int, int, int, str]:
            step = self.tasks[tid].step
            return (-counts[step], (step - self.scan_cursor) % stages,
                    self.graph_rank.get(tid, len(self.graph_rank)), tid)

        for queue in (self.auto_queue, self.expert_queue):
            old = list(queue)
            revised = sorted(old, key=priority)
            self.scan_redistributions += sum(a != b for a,b in zip(old, revised))
            queue.clear()
            queue.extend(revised)
        self.scan_cursor = (self.scan_cursor + 1) % stages

    def tick(self) -> None:
        """One bounded scheduler tick, with dynamic medium-lane count."""
        if self.exhausted:
            return
        self.ticks += 1
        if (self.ticks - 1) % self.config.graph_replan_interval == 0:
            self._graph_reprioritize()
            if self.exhausted:
                return
        self._angular_density_scan()
        for _ in range(self.config.automatic_capacity_per_tick):
            if not self.auto_queue:
                break
            task = self.tasks[self.auto_queue.popleft()]
            self.auto_calls += 1
            if not self._accept(task, task.x - 10, "automatic"):
                self.auto_mismatches += 1
                self.expert_queue.append(task.id)
        # A medium expert lane can do actual work or authorize a new subbranch.
        waiting = len(self.expert_queue) + len(self.expansion_queue)
        lanes = min(self.config.max_expert_lanes, math.ceil(waiting / self.config.tasks_per_expert_lane))
        self.lane_peak = max(self.lane_peak, lanes)
        if lanes != self.last_lanes:
            self.lane_changes += 1
        self.last_lanes = lanes
        self.lane_sample.append(lanes)
        slots = lanes * self.config.tasks_per_expert_lane
        for _ in range(slots):
            if self.exhausted:
                break
            if self.expert_queue:
                task = self.tasks[self.expert_queue.popleft()]
                self._medium_work(task)
            elif self.expansion_queue:
                self._medium_expand(self.expansion_queue.popleft())
            else:
                break

    def has_work(self) -> bool:
        return bool(self.auto_queue or self.expert_queue or self.expansion_queue)

    def run(self, tick_budget: int = 5000) -> dict[str, Any]:
        if tick_budget < 0:
            raise ValueError("tick_budget cannot be negative")
        for _ in range(tick_budget):
            if self.exhausted or not self.has_work():
                break
            self.tick()
        self.assert_invariants()
        return self.summary()

    def assert_invariants(self) -> None:
        if not all(self.tasks[i].answer == row["value"] for i,row in self.accepted.items()):
            raise AssertionError("unverified output accepted")
        if set(self.accepted).intersection(self.quarantined):
            raise AssertionError("accepted and quarantined overlap")
        pending = set(self.auto_queue) | set(self.expert_queue)
        if any(k not in self.tasks for k in pending):
            raise AssertionError("pending task absent from registry")
        if len(self.accepted) + len(self.quarantined) + len(self.auto_queue) + len(self.expert_queue) != len(self.tasks):
            raise AssertionError("work disappeared or was counted twice")
        if self.main_steps != self.config.initial_steps + self.smart_step_changes:
            raise AssertionError("non-smart change to main step count")
        if self.lane_peak > self.config.max_expert_lanes:
            raise AssertionError("lane resource ceiling violated")
        if any(self.tasks[t].depth > self.config.max_depth for t in self.tasks):
            raise AssertionError("unbounded subspiral depth")
        if len(self.tasks) > self.config.max_created_tasks:
            raise AssertionError("task creation budget exceeded")

    def summary(self) -> dict[str, Any]:
        initial_remaining = [self.initial_by_step[i]-self.seeded_by_step[i]
                             for i in range(self.config.initial_steps)]
        completed = not self.has_work() and not self.exhausted
        baseline = self.config.smart_initial_tokens + len(self.accepted)*self.config.baseline_smart_tokens_per_work
        status = "VERIFIED_SYNTHETIC_SCOPE" if completed and not self.quarantined else (
            "BOUNDED_YIELD" if self.exhausted or self.has_work() else "QUARANTINED_RESIDUAL")
        return {
            "status": status,
            "seed": self.seed,
            "original_steps": self.config.initial_steps,
            "current_steps": self.main_steps,
            "smart_authorized_step_changes": self.smart_step_changes,
            "initial_remaining_range": [min(initial_remaining),max(initial_remaining)],
            "vertical_seeded_by_step": [self.seeded_by_step[i] for i in range(self.config.initial_steps)],
            "initial_work_by_step": [self.initial_by_step[i] for i in range(self.config.initial_steps)],
            "tasks_created": len(self.tasks),
            "verified": len(self.accepted),
            "quarantined": len(self.quarantined),
            "unresolved": len(self.auto_queue)+len(self.expert_queue),
            "pending_expansion_decisions": len(self.expansion_queue),
            "child_tasks_opened": self.expanded_branches,
            "virtual_ticks": self.ticks,
            "peak_medium_expert_lanes": self.lane_peak,
            "lane_count_changes": self.lane_changes,
            "recovered_graph_planner_advisories": self.graph_advisories,
            "recovered_graph_last_digest": self.graph_last_digest,
            "recovered_graph_failure": self.graph_failure,
            "density_scan_cursor": self.scan_cursor,
            "density_scan_redistributions": self.scan_redistributions,
            "density_scan_angle_degrees": self.scan_angle_degrees,
            "density_scan_angle_range": self.scan_angle_range,
            "smart_calls": self.smart_calls,
            "smart_tokens_assumed": self.smart_tokens,
            "medium_tokens_assumed": self.medium_tokens,
            "automatic_rule_calls": self.auto_calls,
            "automatic_errors_caught": self.auto_mismatches,
            "medium_errors_caught": self.medium_mismatches,
            "hypothetical_smart_only_tokens": baseline,
            "hypothetical_smart_token_reduction": round(1-self.smart_tokens/baseline,6) if baseline else 0,
            "rolling_commentary": list(self.events)[-10:]
        }

    def state(self) -> dict[str, Any]:
        return {"config": asdict(self.config), "seed": self.seed,
                "main_steps": self.main_steps, "tasks": {k:asdict(v) for k,v in self.tasks.items()},
                "auto_queue": list(self.auto_queue), "expert_queue": list(self.expert_queue),
                "expansion_queue": list(self.expansion_queue), "accepted": self.accepted,
                "quarantined": self.quarantined,
                "branch_decided": sorted(self.branch_decided), "policy_decided": sorted(self.policy_decided),
                "seeded_by_step": self.seeded_by_step, "initial_by_step": self.initial_by_step,
                "events": list(self.events),
                "counters": {name:getattr(self,name) for name in (
                    "ticks", "lane_peak", "lane_changes", "last_lanes", "smart_calls",
                    "smart_tokens", "medium_tokens", "medium_attempts", "auto_calls",
                    "auto_mismatches", "medium_mismatches", "expanded_branches",
                    "smart_step_changes", "exhausted", "graph_advisories",
                    "graph_blocked", "graph_last_digest", "graph_failure")},
                "scan": {"cursor": self.scan_cursor,
                         "redistributions": self.scan_redistributions,
                         "angle": self.scan_angle_degrees,
                         "angle_range": self.scan_angle_range,
                         "graph_rank": self.graph_rank},
                "lane_sample": self.lane_sample}

    @classmethod
    def from_state(cls, data: dict[str, Any]) -> "SpiralSimulator":
        obj = cls(Config(**data["config"]), int(data["seed"]), initialize=False)
        obj.main_steps = data["main_steps"]
        obj.tasks = {k:Task(**v) for k,v in data["tasks"].items()}
        obj.auto_queue = deque(data["auto_queue"])
        obj.expert_queue = deque(data["expert_queue"])
        obj.expansion_queue = deque(data["expansion_queue"])
        obj.accepted = data["accepted"]
        obj.quarantined = data["quarantined"]
        obj.branch_decided = set(data["branch_decided"])
        obj.policy_decided = set(data["policy_decided"])
        obj.seeded_by_step = {int(k):v for k,v in data["seeded_by_step"].items()}
        obj.initial_by_step = {int(k):v for k,v in data["initial_by_step"].items()}
        obj.events = deque(data["events"],maxlen=20)
        for k,v in data["counters"].items():
            setattr(obj,k,v)
        scan = data.get("scan", {})
        obj.scan_cursor = scan.get("cursor", 0)
        obj.scan_redistributions = scan.get("redistributions", 0)
        obj.scan_angle_degrees = scan.get("angle", 0.0)
        obj.scan_angle_range = scan.get("angle_range", [0.0,0.0])
        obj.graph_rank = scan.get("graph_rank", {})
        obj.lane_sample = data["lane_sample"]
        obj.assert_invariants()
        return obj


def cli() -> None:
    p=argparse.ArgumentParser(description="B2 Spiral virtual workload simulator; no actual LLMs are called")
    p.add_argument("--seed",type=int,default=1)
    p.add_argument("--steps",type=int,default=12)
    p.add_argument("--lanes",type=int,default=16)
    p.add_argument("--branch-prob",type=float,default=.16)
    p.add_argument("--exception-prob",type=float,default=.18)
    p.add_argument("--medium-error-prob",type=float,default=.012)
    p.add_argument("--max-created",type=int,default=4000)
    p.add_argument("--ticks",type=int,default=5000)
    p.add_argument("--disable-graph",action="store_true",help="Ablation: disable recovered SDK ReasonGraph")
    p.add_argument("--save-checkpoint",type=Path)
    p.add_argument("--resume",type=Path)
    opts=p.parse_args()
    if opts.resume:
        sim=SpiralSimulator.from_state(json.loads(opts.resume.read_text(encoding="utf-8")))
    else:
        cfg=Config(initial_steps=opts.steps,max_expert_lanes=opts.lanes,
                   branch_probability=opts.branch_prob,exception_probability=opts.exception_prob,
                   medium_error_probability=opts.medium_error_prob,max_created_tasks=opts.max_created,
                   use_recovered_graph_planner=not opts.disable_graph)
        sim=SpiralSimulator(cfg,seed=opts.seed)
    report=sim.run(opts.ticks)
    if opts.save_checkpoint:
        opts.save_checkpoint.write_text(json.dumps(sim.state(),indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))


if __name__ == "__main__":
    cli()
