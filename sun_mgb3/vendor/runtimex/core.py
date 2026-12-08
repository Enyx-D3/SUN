"""Portable RuntimeX registry, shadow graph, continuity and calibration.

Uses only Python's standard library. It DOES NOT execute imported ZIP contents.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import sqlite3
import time
from collections import defaultdict
from pathlib import Path


MODES = {
    "balanced": (0.40, 0.40, 0.20),
    "speed": (0.75, 0.20, 0.05),
    "precision": (0.15, 0.80, 0.05),
    "graph": (0.30, 0.60, 0.10),
    "longevity": (0.20, 0.65, 0.15),
    "crt": (0.35, 0.55, 0.10),
    "autonomous": (0.40, 0.45, 0.15),
    "search": (0.65, 0.30, 0.05),
    "memory": (0.25, 0.65, 0.10),
    "lite": (0.30, 0.30, 0.40),
    "research": (0.20, 0.70, 0.10),
    "builder": (0.45, 0.45, 0.10),
    "writing": (0.25, 0.65, 0.10),
    "experimental": (0.35, 0.55, 0.10),
}

CAPABILITY_TERMS = {
    "speed": ("speed", "fast", "accel", "boost", "kernel"),
    "accuracy": ("accuracy", "verify", "precision", "audit", "exact"),
    "graph": ("graphos", "graph", "reasoning", "r1_"),
    "continuity": ("longevity", "heartbeat", "resume", "reentry", "liveness", "survival", "checkpoint"),
    "crt": ("crt", "mgb", "rotating", "magnetic", "delta", "joint"),
    "search": ("search", "retrieve", "asif", "archive", "index"),
    "memory": ("mrs", "memory", "b2m", "context"),
    "build": ("sdk", "foundry", "build", "code", "rust", "compiler"),
    "agents": ("agent", "team", "worker", "harness", "supercomputer", "control"),
    "research": ("archaeology", "research", "experiment", "lab", "pattern"),
    "writing": ("writer", "predict", "autocomplete", "text", "digest"),
}

# Verification is an optional sidecar; it is not a blocking skeleton stage.
STAGES = ("intake", "index", "search", "extract", "plan", "execute", "memory", "checkpoint", "calibrate")
CAPABILITY_STAGE = {
    "speed": "execute", "accuracy": "verify", "graph": "plan", "continuity": "checkpoint",
    "crt": "calibrate", "search": "search", "memory": "memory", "build": "execute",
    "agents": "execute", "research": "extract", "writing": "extract", "general": "intake",
}


def capabilities(name: str) -> list[str]:
    lower = name.lower()
    detected = [key for key, terms in CAPABILITY_TERMS.items() if any(t in lower for t in terms)]
    return detected or ["general"]


def stable_id(name: str) -> str:
    return hashlib.sha256(name.casefold().encode("utf-8")).hexdigest()[:20]


def now() -> float:
    return time.time()


class RuntimeX:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path), timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self._schema()

    def close(self):
        self.db.close()

    def _schema(self):
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS archives (
          id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, origin TEXT, source_path TEXT,
          drive_link TEXT, bytes INTEGER, capabilities TEXT NOT NULL, available INTEGER NOT NULL,
          local_path TEXT, sha256 TEXT, adapter_state TEXT NOT NULL DEFAULT 'unbound', updated REAL);
        CREATE TABLE IF NOT EXISTS joints (
          id TEXT PRIMARY KEY, source TEXT NOT NULL, target TEXT NOT NULL,
          stage TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'shadow', updated REAL);
        CREATE TABLE IF NOT EXISTS projects (
          id TEXT PRIMARY KEY, mode TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'running',
          active_revision INTEGER NOT NULL DEFAULT 0, pending_revision INTEGER,
          created REAL NOT NULL, updated REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS revisions (
          project_id TEXT NOT NULL, revision INTEGER NOT NULL, dials TEXT NOT NULL,
          routes TEXT NOT NULL, reason TEXT NOT NULL, created REAL NOT NULL,
          PRIMARY KEY(project_id,revision), FOREIGN KEY(project_id) REFERENCES projects(id));
        CREATE TABLE IF NOT EXISTS jobs (
          id TEXT PRIMARY KEY, project_id TEXT NOT NULL, archive_id TEXT NOT NULL,
          worker_id TEXT NOT NULL, capability TEXT NOT NULL, started REAL NOT NULL,
          ended REAL, state TEXT NOT NULL DEFAULT 'running',
          FOREIGN KEY(project_id) REFERENCES projects(id));
        CREATE TABLE IF NOT EXISTS observations (
          id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL,
          archive_id TEXT NOT NULL, worker_id TEXT NOT NULL, capability TEXT NOT NULL,
          elapsed_ms REAL NOT NULL, quality REAL NOT NULL, tokens REAL NOT NULL,
          success INTEGER NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, kind TEXT NOT NULL,
          payload TEXT NOT NULL, created REAL NOT NULL);
        """)
        self.db.commit()

    def event(self, kind: str, payload: dict, project: str | None = None):
        self.db.execute("INSERT INTO events(project_id,kind,payload,created) VALUES (?,?,?,?)",
                        (project, kind, json.dumps(payload, sort_keys=True), now()))

    def ingest_csv(self, path: str | Path, include_unavailable: bool = False) -> dict:
        total = inserted = 0
        with Path(path).open(newline="", encoding="utf-8-sig") as fp, self.db:
            for row in csv.DictReader(fp):
                name = (row.get("filename") or "").strip()
                if not name.lower().endswith(".zip"):
                    continue
                total += 1
                available = row.get("exists_in_recovery_folder", "NO").upper() == "YES"
                if not available and not include_unavailable:
                    continue
                ref = stable_id(name)
                prior = self.db.execute("SELECT id FROM archives WHERE id=?", (ref,)).fetchone()
                self.db.execute("""INSERT INTO archives
                  (id,name,origin,source_path,drive_link,bytes,capabilities,available,updated)
                  VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                  available=MAX(archives.available,excluded.available),
                  drive_link=CASE WHEN excluded.drive_link != '' THEN excluded.drive_link ELSE archives.drive_link END,
                  updated=excluded.updated""",
                  (ref, name, row.get("source", ""), row.get("source_path", ""),
                   row.get("recovery_drive_link", ""), int(row.get("size_bytes") or 0),
                   json.dumps(capabilities(name)), int(available), now()))
                inserted += int(prior is None)
        return {"input_rows": total, "new_archives": inserted, "available_archives": self.archive_count()}

    def ingest_local_zip(self, path: str | Path) -> dict:
        path = Path(path).resolve()
        if not path.is_file() or path.suffix.lower() != ".zip":
            raise ValueError(f"Expected a local .zip file: {path}")
        ref = stable_id(path.name)
        with self.db:
            self.db.execute("""INSERT INTO archives
              (id,name,origin,source_path,drive_link,bytes,capabilities,available,local_path,sha256,updated)
              VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
              local_path=excluded.local_path,
              available=1,updated=excluded.updated""",
              (ref, path.name, "local", str(path), "", path.stat().st_size,
               json.dumps(capabilities(path.name)), 1, str(path), None, now()))
        return {"archive_id": ref, "filename": path.name, "registered": True}

    def archive_count(self):
        return self.db.execute("SELECT COUNT(*) FROM archives WHERE available=1").fetchone()[0]

    def shadow_graph(self, max_pairs_per_stage: int | None = None) -> dict:
        """Create non-executing graph edges. ZIPs remain unbound until adapted."""
        rows = self.db.execute("SELECT id,name,capabilities FROM archives WHERE available=1 ORDER BY name").fetchall()
        if max_pairs_per_stage is None:
            max_pairs_per_stage = max(1, math.ceil(math.sqrt(len(rows))))
        if max_pairs_per_stage < 1:
            raise ValueError("max_pairs_per_stage must be positive")
        stage_groups = defaultdict(list)
        joints = []
        for z in rows:
            for capability in json.loads(z["capabilities"]):
                stage = CAPABILITY_STAGE[capability]
                stage_groups[stage].append(z["id"])
                joints.append((f"archive:{z['id']}:{stage}", z["id"], f"stage:{stage}", stage, "candidate"))
        for stage, following in zip(STAGES, STAGES[1:]):
            joints.append((f"stage:{stage}->{following}", f"stage:{stage}", f"stage:{following}", following, "skeleton"))
            for source in stage_groups.get(stage, [])[:max_pairs_per_stage]:
                for target in stage_groups.get(following, [])[:max_pairs_per_stage]:
                    joints.append((f"shadow:{source}:{target}", source, target, following, "shadow_join"))
        with self.db:
            for jid, source, target, stage, kind in joints:
                self.db.execute("""INSERT INTO joints(id,source,target,stage,kind,state,updated)
                  VALUES (?,?,?,?,?,'shadow',?) ON CONFLICT(id) DO NOTHING""",
                  (jid, source, target, stage, kind, now()))
        count = self.db.execute("SELECT COUNT(*) FROM joints").fetchone()[0]
        return {"archive_nodes": len(rows), "stages": len(STAGES), "joints": count,
                "elastic_shadow_width": max_pairs_per_stage,
                "execution_enabled": False, "note": "Shadow joins are hypotheses; adapters are not yet bound."}

    def start_project(self, project: str, mode: str = "balanced") -> dict:
        if mode not in MODES:
            raise ValueError(f"Unknown mode: {mode}")
        dials = {"speed": MODES[mode][0], "precision": MODES[mode][1],
                 "resource_efficiency": MODES[mode][2], "wave_angle": 0.0,
                 "magnetic_bias": 0.5, "crt_intensity": 0.0,
                 "worker_elasticity": 1.0, "verification_depth": 0.0,
                 "wave_scale": round(max(1, math.sqrt(self.archive_count())), 3)}
        with self.db:
            if self.db.execute("SELECT 1 FROM projects WHERE id=?", (project,)).fetchone():
                raise ValueError("Project already exists")
            self.db.execute("INSERT INTO projects(id,mode,state,created,updated) VALUES (?,?,'running',?,?)",
                            (project, mode, now(), now()))
            self.db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?)",
                            (project, 0, json.dumps(dials), "{}", "baseline", now()))
            self.event("project_started", {"mode": mode}, project)
        return {"project_id": project, "active_revision": 0, "mode": mode, "dials": dials}

    def begin_job(self, job: str, project: str, archive: str, capability: str, worker: str = "deterministic"):
        row = self.db.execute("SELECT state FROM projects WHERE id=?", (project,)).fetchone()
        if not row or row["state"] != "running":
            raise ValueError("Project is not running")
        archive_id = archive if self.db.execute("SELECT 1 FROM archives WHERE id=?", (archive,)).fetchone() else stable_id(archive)
        if not self.db.execute("SELECT 1 FROM archives WHERE id=? AND available=1", (archive_id,)).fetchone():
            raise ValueError("Archive not registered as available")
        with self.db:
            self.db.execute("INSERT INTO jobs(id,project_id,archive_id,worker_id,capability,started) VALUES (?,?,?,?,?,?)",
                            (job, project, archive_id, worker, capability, now()))
            self.event("job_started", {"job": job, "archive": archive_id}, project)
        return {"job": job, "started": True, "active_revision": self.active_revision(project)}

    def end_job(self, job: str, quality: float, tokens: float = 0, success: bool = True, elapsed_ms: float | None = None):
        if not (0 <= quality <= 1) or tokens < 0 or (elapsed_ms is not None and elapsed_ms < 0):
            raise ValueError("Invalid outcome metrics")
        with self.db:
            row = self.db.execute("SELECT * FROM jobs WHERE id=? AND state='running'", (job,)).fetchone()
            if not row:
                raise ValueError("No running job with that ID")
            elapsed = elapsed_ms if elapsed_ms is not None else (now() - row["started"]) * 1000
            self.db.execute("UPDATE jobs SET state='complete',ended=? WHERE id=?", (now(), job))
            self.db.execute("""INSERT INTO observations
              (project_id,archive_id,worker_id,capability,elapsed_ms,quality,tokens,success,created)
              VALUES (?,?,?,?,?,?,?,?,?)""",
              (row["project_id"], row["archive_id"], row["worker_id"], row["capability"],
               elapsed, quality, tokens, int(success), now()))
            self.event("job_completed", {"job": job, "quality": quality, "elapsed_ms": elapsed}, row["project_id"])
        self.activate_pending(row["project_id"])
        return {"job": job, "elapsed_ms": round(elapsed, 2), "recorded": True}

    def active_revision(self, project: str) -> int:
        row = self.db.execute("SELECT active_revision FROM projects WHERE id=?", (project,)).fetchone()
        if not row:
            raise ValueError("Unknown project")
        return row[0]

    def _running_jobs(self, project: str) -> int:
        return self.db.execute("SELECT COUNT(*) FROM jobs WHERE project_id=? AND state='running'", (project,)).fetchone()[0]

    def calibrate(self, project: str, min_samples: int = 1, margin: float = 0) -> dict:
        """Offline sidecar: propose new routes, never interrupt running jobs."""
        row = self.db.execute("SELECT * FROM projects WHERE id=?", (project,)).fetchone()
        if not row:
            raise ValueError("Unknown project")
        observations = self.db.execute("SELECT * FROM observations WHERE project_id=?", (project,)).fetchall()
        mode = row["mode"]
        policy_revision = row["pending_revision"] if row["pending_revision"] is not None else row["active_revision"]
        latest = self.db.execute("SELECT * FROM revisions WHERE project_id=? AND revision=?",
                                 (project, policy_revision)).fetchone()
        dials = json.loads(latest["dials"])
        routes = json.loads(latest["routes"])
        if observations and dials.get("calibration_samples") == len(observations):
            return {"project": project, "observations": len(observations), "changed": False,
                    "reason": "No new receipts; sidecar idle"}
        # Gradual vertical -> angular -> CRT transition, driven by observed work.
        progress = 1 - math.exp(-len(observations) / max(1, dials["wave_scale"]))
        dials["wave_angle"] = round(progress, 4)
        dials["crt_intensity"] = round(max(0, (progress - .50) * 2), 4)
        dials["magnetic_bias"] = round(.4 + .4 * (sum(o["quality"] for o in observations) /
                                             len(observations) if observations else 0), 4)
        dials["worker_elasticity"] = max(1, min(os.cpu_count() or 1, self._running_jobs(project) + 1))
        dials["calibration_samples"] = len(observations)
        caps = defaultdict(lambda: defaultdict(list))
        for o in observations:
            caps[o["capability"]][o["archive_id"]].append(o)
        proposals = {}
        for capability, candidates in caps.items():
            valid = {a: events for a, events in candidates.items() if len(events) >= min_samples}
            if not valid:
                continue
            # Relative scales are calculated ONLY among comparable observed candidates.
            all_events = [o for events in valid.values() for o in events]
            max_latency = max(1, max(o["elapsed_ms"] for o in all_events))
            max_tokens = max(1, max(o["tokens"] for o in all_events))
            scores = {}
            for a, events in valid.items():
                scores[a] = sum(
                    MODES[mode][0] * (1 - o["elapsed_ms"] / max_latency) +
                    MODES[mode][1] * o["quality"] * o["success"] +
                    MODES[mode][2] * (1 - o["tokens"] / max_tokens)
                    for o in events) / len(events)
            winner = max(scores, key=lambda a: (scores[a], a))
            current = routes.get(capability, {}).get("archive_id")
            baseline = scores.get(current, -1)
            if current != winner and scores[winner] >= baseline + margin:
                proposals[capability] = {"archive_id": winner, "score": round(scores[winner], 5),
                                         "samples": len(valid[winner]), "state": "shadow"}
        if not proposals and not observations:
            return {"project": project, "stage": "vertical", "observations": 0,
                    "pending_revision": row["pending_revision"], "reason": "Awaiting real project metrics"}
        # Unbound joins remain shadow suggestions; only ready routes enter live policy.
        live_proposals = {}
        for c, v in proposals.items():
            adapter = self.db.execute("SELECT adapter_state FROM archives WHERE id=?", (v["archive_id"],)).fetchone()
            if adapter and adapter[0] == "ready":
                v["state"] = "ready"
                routes[c] = v
                live_proposals[c] = v
        candidate_rev = self.db.execute("SELECT COALESCE(MAX(revision),0)+1 FROM revisions WHERE project_id=?", (project,)).fetchone()[0]
        with self.db:
            self.db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?)",
                            (project, candidate_rev, json.dumps(dials), json.dumps(routes), "sidecar calibration", now()))
            self.db.execute("UPDATE projects SET pending_revision=?,updated=? WHERE id=?",
                            (candidate_rev, now(), project))
            self.event("calibration_shadow", {"revision": candidate_rev, "proposals": proposals,
                                               "live_ready": list(live_proposals)}, project)
        activation = self.activate_pending(project)
        stage = "vertical" if progress < .33 else "angular" if progress < .75 else "CRT"
        return {"project": project, "stage": stage, "observations": len(observations),
                "proposals": proposals, "pending_revision": None if activation["activated"] else candidate_rev,
                "activated": activation["activated"], "dials": dials}

    def activate_pending(self, project: str) -> dict:
        """Atomic control-plane swap only at a job-free boundary."""
        with self.db:
            row = self.db.execute("SELECT pending_revision FROM projects WHERE id=?", (project,)).fetchone()
            if not row or row[0] is None:
                return {"activated": False, "reason": "nothing pending"}
            if self._running_jobs(project):
                return {"activated": False, "reason": "active jobs remain; continuity preserved"}
            new = self.db.execute("SELECT routes FROM revisions WHERE project_id=? AND revision=?",
                                  (project, row[0])).fetchone()
            routes = json.loads(new[0])
            # Shadow-only routes remain as proposed candidates; they are not dispatched.
            if any(r.get("state") != "ready" for r in routes.values()):
                return {"activated": False, "reason": "unbound shadow joint requires adapter"}
            self.db.execute("UPDATE projects SET active_revision=?,pending_revision=NULL,updated=? WHERE id=?",
                            (row[0], now(), project))
            self.event("atomic_promotion", {"revision": row[0]}, project)
            return {"activated": True, "revision": row[0]}

    def bind_adapter(self, archive: str, state: str = "ready") -> dict:
        """Acknowledges a separately implemented/tested adapter. Does not execute it."""
        if state not in ("ready", "unbound"):
            raise ValueError("Adapter state must be ready or unbound")
        archive_id = archive if self.db.execute("SELECT 1 FROM archives WHERE id=?", (archive,)).fetchone() else stable_id(archive)
        with self.db:
            res = self.db.execute("UPDATE archives SET adapter_state=? WHERE id=?", (state, archive_id))
            if not res.rowcount:
                raise ValueError("Unknown archive")
        return {"archive_id": archive_id, "adapter_state": state,
                "note": "The calling application is responsible for implementing and testing this adapter."}

    def end_project(self, project: str) -> dict:
        if self._running_jobs(project):
            raise ValueError("Cannot finish project with running jobs")
        with self.db:
            if not self.db.execute("SELECT 1 FROM projects WHERE id=?", (project,)).fetchone():
                raise ValueError("Unknown project")
            self.db.execute("UPDATE projects SET state='completed',updated=? WHERE id=?", (now(), project))
            self.event("project_completed", {}, project)
        return {"project": project, "state": "completed"}

    def status(self, project: str | None = None) -> dict:
        bound_count = self.db.execute("SELECT COUNT(*) FROM archives WHERE available=1 AND adapter_state='ready'").fetchone()[0]
        base = {"available_archives": self.archive_count(),
                "joint_count": self.db.execute("SELECT COUNT(*) FROM joints").fetchone()[0],
                "modes": list(MODES), "bound_adapter_count": bound_count,
                "archive_execution": "explicit ready adapters only; arbitrary ZIP execution disabled"}
        if project:
            row = self.db.execute("SELECT * FROM projects WHERE id=?", (project,)).fetchone()
            if not row:
                raise ValueError("Unknown project")
            revision = self.db.execute("SELECT dials,routes FROM revisions WHERE project_id=? AND revision=?",
                                       (project, row["active_revision"])).fetchone()
            base.update({"project": project, "state": row["state"], "mode": row["mode"],
                         "active_revision": row["active_revision"], "pending_revision": row["pending_revision"],
                         "in_flight_jobs": self._running_jobs(project), "dials": json.loads(revision["dials"]),
                         "active_routes": json.loads(revision["routes"]),
                         "observations": self.db.execute("SELECT COUNT(*) FROM observations WHERE project_id=?", (project,)).fetchone()[0],
                         "worker_deltas": self.worker_deltas(project)})
        return base

    def worker_deltas(self, project: str) -> list[dict]:
        """Relative changes from early to recent performance, per worker and capability."""
        groups = defaultdict(list)
        for row in self.db.execute("SELECT * FROM observations WHERE project_id=? ORDER BY id", (project,)):
            groups[(row["worker_id"], row["capability"])].append(row)
        result = []
        for (worker, capability), items in sorted(groups.items()):
            early, latest = items[0], items[-1]
            result.append({"worker": worker, "capability": capability, "samples": len(items),
                           "quality_delta": round(latest["quality"] - early["quality"], 5),
                           "speed_delta_fraction": round(early["elapsed_ms"] / max(latest["elapsed_ms"], 1) - 1, 5),
                           "success_rate": round(sum(x["success"] for x in items) / len(items), 4)})
        return result

    def export_tables(self, folder: str | Path) -> dict:
        """Export the initialized graph as ordinary spreadsheet-compatible tables."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        tables = {
            "RuntimeX_ZIP_INPUT_TABLE.csv": ("archives", ["id", "name", "origin", "source_path",
                                                     "drive_link", "bytes", "capabilities", "available", "adapter_state"]),
            "RuntimeX_SHADOW_JOINT_TABLE.csv": ("joints", ["id", "source", "target", "stage", "kind", "state"]),
        }
        counts = {}
        for filename, (table, columns) in tables.items():
            with (folder / filename).open("w", newline="", encoding="utf-8") as fp:
                writer = csv.writer(fp)
                writer.writerow(columns)
                rows = self.db.execute(f"SELECT {','.join(columns)} FROM {table} ORDER BY id")
                count = 0
                for row in rows:
                    writer.writerow([row[col] for col in columns])
                    count += 1
                counts[filename] = count
        with (folder / "RuntimeX_MODE_TABLE.csv").open("w", newline="", encoding="utf-8") as fp:
            writer = csv.writer(fp)
            writer.writerow(["mode", "speed_dial", "precision_dial", "efficiency_dial"])
            for mode, dials in MODES.items():
                writer.writerow([mode, *dials])
        counts["RuntimeX_MODE_TABLE.csv"] = len(MODES)
        return counts

    def export_final_manifest(self, project: str) -> dict:
        s = self.status(project)
        if s["state"] != "completed" or s["in_flight_jobs"]:
            raise ValueError("Finalization requires completed project and zero in-flight jobs")
        records = [dict(x) for x in self.db.execute("SELECT id,name,drive_link,capabilities,adapter_state,sha256 FROM archives WHERE available=1 ORDER BY name")]
        return {"runtime": "RuntimeX", "project": project, "frozen_at": now(),
                "active_revision": s["active_revision"], "mode": s["mode"],
                "dials": s["dials"], "routes": s["active_routes"], "archive_registry": records,
                "observations": s["observations"], "pending_revision": s["pending_revision"],
                "optional_verification": "disabled by default",
                "limitations": "Source ZIPs remain external references; runtime payloads are not executed or included."}
