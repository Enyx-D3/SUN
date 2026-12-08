#!/usr/bin/env python3
"""Read-only SDK Archaeology v2.3 + bounded MRS ReasonGraph accuracy planner.

This is a precision sidecar. It cannot commit, wake agents, execute protected
work, or replace the active CP010 dispatcher/longevity controller.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "sdk_archaeology_v2"))
from sdk_archaeology import EvidenceCoordinate, Reality, run as sdk_run, result_hash

DONE = {"VERIFIED", "DONE_VERIFIED", "ADVANCED"}
SEARCH_OPERATIONS = {"SEARCH_PLAN", "TARGETED_SEARCH"}


def compact(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def digest(data: Any) -> str:
    return hashlib.sha256(compact(data)).hexdigest()


def validated_aim(task: dict) -> bool:
    aim = task.get("aim")
    if not isinstance(aim, dict):
        return False
    difference, conditions, budget = (aim.get("target_difference"),
                                      aim.get("conditions"), aim.get("budget"))
    return (bool(aim.get("reference")) and isinstance(conditions, dict)
            and bool(conditions) and aim.get("normalized") is True
            and isinstance(difference, dict) and bool(difference.get("slot"))
            and bool(difference.get("contrast")) and isinstance(budget, dict)
            and any(type(v) in (float, int) and math.isfinite(v) and v > 0
                    for v in budget.values()))


def graph_state(state: dict, actor: str, start: float,
                max_seconds: float = 30.0) -> dict:
    if max_seconds <= 0 or max_seconds > 30:
        raise ValueError("slice budget must be in (0,30] seconds")
    if state.get("schema") != "MGB.Cascade.1":
        raise ValueError("unknown existing queue schema")
    tasks = state.get("tasks", [])
    by_id = {t["id"]: t for t in tasks}
    if len(by_id) != len(tasks):
        raise ValueError("duplicate graph node ID")
    graph: dict[str, set[str]] = defaultdict(set)
    missing_deps = defaultdict(list)
    for task in tasks:
        for dep in task.get("depends_on", []):
            if dep in by_id:
                graph[dep].add(task["id"])
            else:
                missing_deps[task["id"]].append(dep)

    marks: dict[str, int] = {}
    def walk(node: str, stack: tuple[str, ...] = ()) -> set[str]:
        if node in stack:
            raise ValueError(f"reasoning graph dependency cycle: {'/'.join(stack + (node,))}")
        result = set(graph[node])
        for child in tuple(result):
            result.update(walk(child, stack + (node,)))
        return result

    reach = {name: len(walk(name)) for name in by_id}
    ready, blocked = [], []
    for task in tasks:
        if time.monotonic() - start >= max_seconds:
            return {"status": "SLICE_EXHAUSTED", "resume": "RECHECK_GRAPH_ON_NEXT_WAKE",
                    "graph_digest": digest(tasks), "wake_required": True}
        if task.get("status") in DONE:
            continue
        reasons = []
        if state.get("founder_pause", False):
            reasons.append("FOUNDER_PAUSE")
        if task.get("status") != "READY":
            reasons.append("NOT_READY")
        if missing_deps[task["id"]]:
            reasons.append("UNKNOWN_DEPENDENCY")
        for dep in task.get("depends_on", []):
            if dep not in by_id:
                continue
            parent = by_id[dep]
            if parent.get("status") not in DONE:
                reasons.append(f"DEPENDENCY_NOT_DONE:{dep}")
            elif not parent.get("receipt_sha256"):
                reasons.append(f"UNPINNED_PARENT_RECEIPT:{dep}")
        if task.get("mutation") == "PATCH":
            if actor != task.get("owner"):
                # The planner cannot assume a delegated lease; owner can separately
                # submit an accepted fenced lease to the canonical dispatcher.
                reasons.append("OWNER_PATCH_ONLY")
        elif actor != task.get("owner") and actor not in task.get("observers", []):
            reasons.append("OWNER_OBSERVER_SCOPE")
        if task.get("sealed_gold") and actor != "W5":
            reasons.append("W5_SEALED_GOLD")
        if task.get("frozen_source_mutation"):
            reasons.append("FROZEN_SOURCE")
        if (task.get("operation") in SEARCH_OPERATIONS or task.get("requires_aim")) \
                and not validated_aim(task):
            reasons.append("D0018_AIM_NOT_CALIBRATED")
        min_spans = task.get("minimum_verified_spans", 0)
        coords = task.get("verified_source_coordinates", [])
        if type(min_spans) not in (int, float) or min_spans < 0 or not math.isfinite(min_spans):
            raise ValueError("invalid lower evidence floor")
        if len(coords) < min_spans:
            reasons.append("D0017_BELOW_VERIFIED_EVIDENCE_FLOOR")
        if reasons:
            blocked.append({"id": task["id"], "reasons": sorted(set(reasons))})
        else:
            ready.append(task)

    # Calibratable dials; neutral factors are transparently experimental.
    dial_weights = state.get("graph_accuracy_dials") or {
        "downstream": 1.0, "evidence": 1.0, "critical": 1.0,
        "verified_gain": 1.0, "waiting": 1.0, "cost": 1.0,
    }
    if any(type(v) not in (float, int) or not math.isfinite(v) or v < 0
           for v in dial_weights.values()):
        raise ValueError("invalid graph-accuracy dial")
    def scale(attr: str, fn):
        vals = {t["id"]: float(fn(t)) for t in ready}
        lo, hi = (min(vals.values(), default=0), max(vals.values(), default=0))
        return {k: ((v - lo) / (hi - lo) if hi > lo else 0.5)
                for k, v in vals.items()}
    features = {
        "downstream": scale("downstream", lambda t: reach[t["id"]]),
        "evidence": scale("evidence", lambda t: t.get("evidence_confidence", 0)),
        "critical": scale("critical", lambda t: t.get("criticality", 0)),
        "verified_gain": scale("verified_gain", lambda t: t.get("expected_verified_gain", 0)),
        "waiting": scale("waiting", lambda t: t.get("waiting_windows", 0)),
        "cost": scale("cost", lambda t: -float(t.get("cost_units", 1))),
    }
    rankings = []
    for task in ready:
        score = sum(float(dial_weights.get(name, 1)) * values[task["id"]]
                    for name, values in features.items())
        rankings.append({"id": task["id"], "owner": task["owner"],
                         "score": round(score, 8), "descendants": reach[task["id"]],
                         "operation": task.get("operation")})
    rankings.sort(key=lambda entry: (-entry["score"], entry["id"]))
    # Graph motions are structural joints (owner route, retrieval, evidence
    # verification, aim rotation), not numeric dials. These are suggestions,
    # never an authorization or a source mutation.
    joint_actions = []
    residuals = {"missing_verified_parents": 0, "unmet_evidence_floors": 0,
                 "unowned_patches": 0, "unaimed_searches": 0}
    for b in blocked:
        reasons = b["reasons"]
        joint = "RECHECK_AT_NEXT_VERIFIED_EVENT"
        if any(x.startswith("UNPINNED_PARENT_RECEIPT") for x in reasons):
            joint = "ROTATE_TO_SOURCE_RECEIPT_VERIFICATION"
            residuals["missing_verified_parents"] += 1
        elif "D0017_BELOW_VERIFIED_EVIDENCE_FLOOR" in reasons:
            joint = "ROTATE_TO_TARGETED_EVIDENCE_RETRIEVAL"
            residuals["unmet_evidence_floors"] += 1
        elif "D0018_AIM_NOT_CALIBRATED" in reasons:
            joint = "ROTATE_TO_CALIBRATION_AIM"
            residuals["unaimed_searches"] += 1
        elif "OWNER_PATCH_ONLY" in reasons:
            joint = "ROTATE_TO_AUTHORIZED_OWNER"
            residuals["unowned_patches"] += 1
        elif any(x.startswith("DEPENDENCY_NOT_DONE") for x in reasons):
            joint = "ROTATE_TO_INDEPENDENT_READY_BRANCH"
        joint_actions.append({"task": b["id"], "joint": joint,
                              "reasons": reasons})
    return {"status": "ADVISORY_READY" if rankings else "AWAIT_VERIFIED_INPUT_OR_AUTHORITY",
            "role": "GRAPH_PRECISION_READ_ONLY",
            "graph_digest": digest({"nodes": tasks, "edges": {
                k: sorted(v) for k, v in sorted(graph.items())}}),
            "node_count": len(tasks), "edge_count": sum(map(len, graph.values())),
            "dependency_edges": [{"from": parent, "to": child, "kind": "REQUIRES_VERIFIED_PARENT"}
                                 for parent, children in sorted(graph.items())
                                 for child in sorted(children)],
            "next_advisory": rankings[0]["id"] if rankings else None,
            "ranked": rankings, "blocked": sorted(blocked, key=lambda x: x["id"]),
            "motion_joints": sorted(joint_actions, key=lambda x: x["task"]),
            "residuals": residuals,
            "dial_status": "UNCALIBRATED_NEUTRAL_UNLESS_PINNED",
            "wake_required": True, "commit_performed": False,
            "executor": "EXTERNAL_OWNER_OR_SCHEDULER_REQUIRED"}


def archaeology_evidence(path: Path) -> list[EvidenceCoordinate]:
    if not path.exists():
        return []
    evidence = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        evidence.append(EvidenceCoordinate(
            source_id=item["source_id"], project=item.get("project", "BRAIN2_WRITER"),
            event_type=item.get("event_type", "observation"),
            reality=Reality(item.get("reality", "UNKNOWN")),
            content=item.get("content", ""),
            aliases=tuple(item.get("aliases", [])),
            ancestors=tuple(item.get("ancestors", [])),
            descendants=tuple(item.get("descendants", [])),
            failures=tuple(item.get("failures", [])),
            later_completion=tuple(item.get("later_completion", [])),
            timestamp=item.get("timestamp", "UNKNOWN")))
    return evidence


def plan(state: dict, actor: str, object_name: str, corpus: list,
         slice_seconds: float = 30.0) -> dict:
    start = time.monotonic()
    graph = graph_state(state, actor, start, slice_seconds)
    if graph["status"] == "SLICE_EXHAUSTED":
        return graph
    if time.monotonic() - start >= slice_seconds:
        return {**graph, "status": "SLICE_EXHAUSTED", "archaeology": None}
    a = sdk_run(object_name, corpus)
    graph["archaeology"] = {
        "engine": "SDK_ARCHAEOLOGY_V2_3_VERIFIED_KERNEL",
        "object_name": a.object_name, "disposition": a.disposition.value,
        "inference_guard": "INSUFFICIENT_CORPUS_NO_NEW_CLAIM" if not corpus else "SOURCE_COORDINATES_REQUIRED",
        "matched_source_ids": a.matched_source_ids,
        "negative_memory": a.negative_memory,
        "completion_links": a.completion_links,
        "saturation_zero_waves": a.saturation_zero_waves,
        "result_hash": result_hash(a),
        "source_count": len(corpus),
    }
    graph["anti_repeat_constraints"] = a.negative_memory
    graph["planning_digest"] = digest(graph)
    return graph


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--queue", required=True, type=Path)
    p.add_argument("--evidence", required=True, type=Path)
    p.add_argument("--actor", default="MGB-QCRT")
    p.add_argument("--object-name", default="Brain2 Deterministic Writer")
    p.add_argument("--slice-seconds", type=float, default=30.0)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    state = json.loads(a.queue.read_text(encoding="utf-8"))
    corpus = archaeology_evidence(a.evidence)
    outcome = plan(state, a.actor, a.object_name, corpus, a.slice_seconds)
    raw = json.dumps(outcome, sort_keys=True, indent=2) + "\n"
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        temp = a.out.with_name(a.out.name + f".pending.{os.getpid()}")
        temp.write_text(raw, encoding="utf-8")
        os.replace(temp, a.out)
    print(raw)


if __name__ == "__main__":
    main()
