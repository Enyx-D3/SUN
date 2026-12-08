"""SEREN-7 reusable joint-and-shadow software factory CP001.
Standard-library only. No attached project is selected or modified.
"""
from __future__ import annotations


from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from enum import Enum
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Iterable
import hashlib
import json
import math
import re
import sqlite3
import subprocess
import time
import urllib.parse
import urllib.request
import zipfile




class EvidenceLevel(str, Enum):
    DESIGN = "DESIGN"
    SIMULATED = "SIMULATED"
    HOST_EXECUTED = "HOST_EXECUTED"
    DEVICE_EXECUTED = "DEVICE_EXECUTED"




class FactoryError(Exception):
    pass




@dataclass
class Joint:
    id: str
    name: str
    function: Callable[[dict[str, Any], dict[str, Any]], Any]
    input_contract: tuple[str, ...] = ()
    output_contract: str = "any"
    dependencies: tuple[str, ...] = ()
    dials: dict[str, Any] = field(default_factory=dict)
    dial_bounds: dict[str, tuple[float, float]] = field(default_factory=dict)
    constraints: tuple[str, ...] = ()
    reference_implementation: str = ""
    independent_test: str = ""
    expected_output: Any = None
    actual_output: Any = None
    failure_conditions: tuple[str, ...] = ()
    calibration_history: list[dict[str, Any]] = field(default_factory=list)
    integration_status: str = "REGISTERED"




@dataclass
class ShadowReceipt:
    joint_id: str
    shadow_id: str
    inputs: dict[str, Any]
    expected: Any
    actual: Any
    residual: float
    elapsed_ms: float
    outcome: str
    evidence_level: EvidenceLevel
    failure_class: str = ""
    proposed_dials: dict[str, Any] = field(default_factory=dict)
    timestamp_utc: float = field(default_factory=time.time)


    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["evidence_level"] = self.evidence_level.value
        return data




def residual(expected: Any, actual: Any) -> float:
    """Zero means exact match, or numeric match with only floating noise."""
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if not math.isfinite(float(expected)) or not math.isfinite(float(actual)):
            return 0.0 if expected == actual else math.inf
        return abs(float(expected) - float(actual))
    if isinstance(expected, dict) and isinstance(actual, dict):
        if set(expected) != set(actual):
            return float(len(set(expected) ^ set(actual)) or 1)
        return sum(residual(expected[k], actual[k]) for k in expected)
    if isinstance(expected, (list, tuple)) and isinstance(actual, (list, tuple)):
        return abs(len(expected) - len(actual)) + sum(
            residual(a, b) for a, b in zip(expected, actual)
        )
    return 0.0 if expected == actual else 1.0




class JointRegistry:
    def __init__(self):
        self.joints: dict[str, Joint] = {}


    def add(self, joint: Joint) -> None:
        if not re.fullmatch(r"J-[A-Z0-9][A-Z0-9-]*", joint.id):
            raise FactoryError("joint ID must start J- and contain A-Z/0-9/-")
        if joint.id in self.joints:
            raise FactoryError("duplicate joint: " + joint.id)
        self.joints[joint.id] = joint


    def schedule(self, targets: Iterable[str] | None = None) -> list[str]:
        requested = tuple(targets) if targets is not None else tuple(self.joints)
        ordered: list[str] = []
        visiting: set[str] = set()
        visited: set[str] = set()


        def visit(jid: str) -> None:
            if jid not in self.joints:
                raise FactoryError("missing dependency: " + jid)
            if jid in visiting:
                raise FactoryError("dependency cycle at " + jid)
            if jid in visited:
                return
            visiting.add(jid)
            for dep in self.joints[jid].dependencies:
                visit(dep)
            visiting.remove(jid)
            visited.add(jid)
            ordered.append(jid)


        for key in requested:
            visit(key)
        return ordered




class ShadowRunner:
    def run(self, joint: Joint, inputs: dict[str, Any], *, expected: Any,
            evidence_level: EvidenceLevel = EvidenceLevel.SIMULATED,
            dials_override: dict[str, Any] | None = None) -> ShadowReceipt:
        for key in joint.input_contract:
            if key not in inputs:
                raise FactoryError("missing input contract: " + key)
        dials = dict(joint.dials)
        dials.update(dials_override or {})
        for key, value in dials.items():
            if key in joint.dial_bounds:
                lo, hi = joint.dial_bounds[key]
                if not isinstance(value, (int, float)) or not lo <= value <= hi:
                    raise FactoryError("dial out of bounds: " + key)
        start = time.perf_counter()
        failure = ""
        try:
            actual = joint.function(dict(inputs), dials)
            error = residual(expected, actual)
            outcome = "PASS" if error == 0 else "RESIDUAL"
        except Exception as exc:
            actual = {"error": str(exc)}
            error = math.inf
            failure = type(exc).__name__
            outcome = "ERROR"
        elapsed = (time.perf_counter() - start) * 1000
        receipt = ShadowReceipt(
            joint_id=joint.id, shadow_id="SJ-" + joint.id[2:],
            inputs=dict(inputs), expected=expected, actual=actual,
            residual=error, elapsed_ms=elapsed, outcome=outcome,
            evidence_level=evidence_level, failure_class=failure,
            proposed_dials=dict(dials_override or {}),
        )
        return receipt




class Factory:
    def __init__(self, registry: JointRegistry | None = None):
        self.registry = registry or JointRegistry()
        self.shadow = ShadowRunner()
        self.receipts: list[ShadowReceipt] = []


    def execute(self, inputs: dict[str, Any], targets: Iterable[str] | None = None,
                mocks: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run a vertical sweep. A mocked dependency is explicitly simulated."""
        outputs: dict[str, Any] = {}
        mocks = mocks or {}
        for jid in self.registry.schedule(targets):
            joint = self.registry.joints[jid]
            if jid in mocks:
                outputs[jid] = mocks[jid]
                self.receipts.append(ShadowReceipt(
                    jid, "SJ-" + jid[2:], dict(inputs), None, mocks[jid],
                    math.nan, 0.0, "MOCK", EvidenceLevel.SIMULATED))
                continue
            context = {**inputs, "dependencies": {
                dep: outputs[dep] for dep in joint.dependencies}}
            for key in joint.input_contract:
                if key not in context:
                    raise FactoryError("missing input: " + key)
            outcome = self.shadow.run(joint, context, expected=joint.expected_output,
                                      evidence_level=EvidenceLevel.HOST_EXECUTED)
            self.receipts.append(outcome)
            if outcome.outcome == "ERROR":
                raise FactoryError("joint failed " + jid + ": " + outcome.failure_class)
            outputs[jid] = outcome.actual
        return outputs


    def calibrate(self, joint_id: str, inputs: dict[str, Any], expected: Any,
                  dial: str, candidates: Iterable[float]) -> ShadowReceipt:
        """Test candidates in shadow. Never mutates the production dials."""
        joint = self.registry.joints[joint_id]
        best: ShadowReceipt | None = None
        for candidate in candidates:
            report = self.shadow.run(joint, inputs, expected=expected,
                                     dials_override={dial: candidate})
            self.receipts.append(report)
            if best is None or report.residual < best.residual:
                best = report
        if best is None:
            raise FactoryError("no calibration candidates")
        joint.calibration_history.append({
            "dial": dial, "recommended": best.proposed_dials[dial],
            "residual": best.residual, "authorized": False,
        })
        return best


    def authorize_calibration(self, joint_id: str, dial: str, value: float) -> None:
        joint = self.registry.joints[joint_id]
        if dial not in joint.dial_bounds:
            raise FactoryError("unbounded dial cannot be authorized")
        lo, hi = joint.dial_bounds[dial]
        if not lo <= value <= hi:
            raise FactoryError("dial exceeds bounds")
        joint.dials[dial] = value
        joint.calibration_history.append({"dial": dial, "value": value,
                                          "authorized": True})




def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()




class KnowledgeStore:
    """SQLite deterministic memory with exact coordinates and source receipts."""
    def __init__(self, database: str = ":memory:"):
        self.db = sqlite3.connect(database, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS source (id TEXT PRIMARY KEY, category TEXT,"
                        " uri TEXT, sha256 TEXT, received REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS evidence (id TEXT PRIMARY KEY, source_id TEXT,"
                        " start_pos INTEGER, end_pos INTEGER, text TEXT, kind TEXT, joint_id TEXT)")
        self.db.execute("CREATE INDEX IF NOT EXISTS evidence_source_idx ON evidence(source_id)")
        self.db.commit()


    def ingest(self, uri: str, category: str, content: str,
               *, kind: str = "source", joint_id: str = "") -> str:
        raw = content.encode("utf-8")
        digest = sha256_bytes(raw)
        sid = hashlib.sha256((category + "|" + uri).encode()).hexdigest()[:24]
        self.db.execute("INSERT OR REPLACE INTO source VALUES (?,?,?,?,?)",
                        (sid, category, uri, digest, time.time()))
        eid = hashlib.sha256((sid + digest).encode()).hexdigest()[:24]
        self.db.execute("INSERT OR REPLACE INTO evidence VALUES (?,?,?,?,?,?,?)",
                        (eid, sid, 0, len(content), content, kind, joint_id))
        self.db.commit()
        return eid


    def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        words = [w.lower() for w in re.findall(r"\w+", query) if len(w) > 2]
        cursor = self.db.execute(
            "SELECT e.id,s.uri,s.category,e.start_pos,e.end_pos,e.text,e.kind,e.joint_id "
            "FROM evidence e JOIN source s ON e.source_id=s.id")
        scored = []
        for eid, uri, category, start, end, body, kind, jid in cursor:
            low = body.lower()
            score = sum(low.count(w) for w in words)
            if score:
                scored.append((score, {"evidence_id": eid, "source": uri,
                    "category": category, "start": start, "end": end,
                    "kind": kind, "joint_id": jid, "score": score,
                    "excerpt": body[:300]}))
        return [item for _, item in sorted(scored, key=lambda x: -x[0])[:limit]]


    def close(self) -> None:
        self.db.close()




class _TextHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks: list[str] = []
        self.ignored = 0


    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.ignored += 1


    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.ignored:
            self.ignored -= 1


    def handle_data(self, data):
        if not self.ignored:
            value = data.strip()
            if value:
                self.blocks.append(value)




def extract_html(html: str) -> str:
    parser = _TextHTMLParser()
    parser.feed(html)
    return "\n".join(parser.blocks)




def zip_inventory(archive: str) -> list[dict[str, Any]]:
    """Read only; never execute scripts or extract untrusted ZIP members."""
    entries = []
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            name = info.filename
            unsafe = (name.startswith("/") or ".." in Path(name).parts or
                      "\\" in name or "\x00" in name)
            entries.append({"name": name, "size": info.file_size,
                            "compressed": info.compress_size, "unsafe_path": unsafe})
    return entries




class BurstAcquirer:
    """800 *records* per wave; 32 bounded workers by default, never 800 sockets."""
    def __init__(self, *, wave_size: int = 800, workers: int = 32,
                 max_workers: int = 64):
        if wave_size < 1 or workers < 1 or workers > max_workers or max_workers > 64:
            raise FactoryError("invalid burst limits")
        self.wave_size, self.workers = wave_size, workers


    def waves(self, records: Iterable[Any]):
        current = []
        for record in records:
            current.append(record)
            if len(current) == self.wave_size:
                yield current
                current = []
        if current:
            yield current


    def process(self, records: Iterable[Any], fetcher: Callable[[Any], str],
                store: KnowledgeStore, category: str) -> dict[str, int]:
        seen: set[str] = set()
        count = successes = duplicates = errors = 0
        for wave in self.waves(records):
            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                futures = {pool.submit(fetcher, record): record for record in wave}
                for fut in as_completed(futures):
                    count += 1
                    try:
                        content = fut.result()
                        digest = sha256_bytes(content.encode())
                        if digest in seen:
                            duplicates += 1
                            continue
                        seen.add(digest)
                        rec = futures[fut]
                        uri = str(rec.get("uri", rec)) if isinstance(rec, dict) else str(rec)
                        store.ingest(uri, category, content)
                        successes += 1
                    except Exception:
                        errors += 1
        return {"records": count, "unique": successes,
                "duplicates": duplicates, "errors": errors}




class PublicWebFetcher:
    """Default network-disabled; caller must provide an explicit host allow-list."""
    def __init__(self, allowed_hosts: set[str] | None = None, max_bytes: int = 2_000_000):
        self.allowed_hosts = allowed_hosts or set()
        self.max_bytes = max_bytes


    def __call__(self, item: dict[str, str]) -> str:
        url = item["uri"]
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in self.allowed_hosts:
            raise FactoryError("source host not explicitly authorized")
        req = urllib.request.Request(url, headers={"User-Agent": "Seren7Acquirer/0.1"})
        with urllib.request.urlopen(req, timeout=15) as response:
            final_host = urllib.parse.urlparse(response.geturl()).hostname
            if final_host not in self.allowed_hosts:
                raise FactoryError("redirected to an unapproved host")
            blob = response.read(self.max_bytes + 1)
            if len(blob) > self.max_bytes:
                raise FactoryError("download exceeds source limit")
            return extract_html(blob.decode("utf-8", errors="replace"))




class InstantSuperExpert:
    """Evidence-grounded eight-pass investigation, not a free-form answer engine."""
    DIRECTIONS = ("direct", "mathematical", "cross_domain", "failures",
                  "terminology", "counterexamples", "shadow_experiments", "spiral")


    def __init__(self, store: KnowledgeStore):
        self.store = store


    def investigate(self, problem: str, *, variables: Iterable[str] = (),
                    failures: Iterable[str] = (), hypotheses: Iterable[str] = (),
                    minimum_gain: int = 1) -> dict[str, Any]:
        variables = tuple(variables)
        failures = tuple(failures)
        hypotheses = tuple(hypotheses)
        queries = [
            problem,
            " ".join(variables) or problem,
            " ".join(variables) + " mathematical algorithm",
            " ".join(failures) or problem + " failure",
            problem.replace("_", " "),
            problem + " counterexample alternative",
            problem + " test residual",
            problem + " calibration",
        ]
        seen: set[str] = set()
        passes = []
        for direction, query in zip(self.DIRECTIONS, queries):
            items = self.store.search(query)
            fresh = [item for item in items if item["evidence_id"] not in seen]
            seen.update(item["evidence_id"] for item in fresh)
            passes.append({"direction": direction, "query": query,
                           "new_evidence": len(fresh), "evidence": fresh,
                           "continue": len(fresh) >= minimum_gain})
        return {"problem": problem, "variables": variables,
                "hypotheses": hypotheses, "passes": passes,
                "unique_evidence": len(seen), "solution_status": "INVESTIGATING"}




class UIPrinterAdapter:
    """Source-backed HTML preview; screenshot synthesis awaits CP009 adapter."""
    @staticmethod
    def print_html(name: str, sections: Iterable[str], accent: str = "#67E8F9") -> str:
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
            raise FactoryError("invalid color dial")
        blocks = "".join("<section class='card'>" + escape(part) + "</section>"
                         for part in sections)
        return ("<!doctype html><html><head><meta name='viewport' "
                "content='width=device-width,initial-scale=1'>"
                "<style>:root{--accent:" + accent + "}"
                "body{font-family:system-ui;background:#f8fdff;color:#122036;"
                "margin:0;padding:24px}header{font-size:23px;font-weight:700;"
                "border-bottom:3px solid var(--accent);padding-bottom:16px}"
                ".card{padding:16px;margin-top:12px;background:white;"
                "border:1px solid #ddeaf0;border-radius:14px}</style>"
                "</head><body><header>" + escape(name) + "</header>" + blocks +
                "</body></html>")




class AndroidRunner:
    """Explicit-command Android build/QA adapter; no silent shell commands."""
    def __init__(self, *, execute: bool = False, timeout: int = 600):
        self.execute = execute
        self.timeout = timeout


    def invoke(self, args: list[str], cwd: str | None = None) -> dict[str, Any]:
        if not args or not all(isinstance(arg, str) for arg in args):
            raise FactoryError("invalid argv")
        if not self.execute:
            return {"argv": args, "cwd": cwd, "status": "UNEXECUTED"}
        try:
            run = subprocess.run(args, cwd=cwd, timeout=self.timeout,
                                 capture_output=True, text=True, check=False)
            return {"argv": args, "cwd": cwd, "status": "EXECUTED",
                    "return_code": run.returncode,
                    "stdout": run.stdout[-12000:], "stderr": run.stderr[-12000:]}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"argv": args, "cwd": cwd, "status": "ERROR",
                    "error": type(exc).__name__ + ": " + str(exc)}


    def build(self, flutter_project: str, *, release: bool = False) -> list[dict[str, Any]]:
        checks = [["flutter", "--version"], ["flutter", "doctor", "-v"],
                  ["flutter", "pub", "get"], ["flutter", "analyze"],
                  ["flutter", "test"]]
        checks.append(["flutter", "build", "apk", "--release" if release else "--debug"])
        results = []
        for argv in checks:
            report = self.invoke(argv, cwd=flutter_project)
            results.append(report)
            if report["status"] == "ERROR" or report.get("return_code", 0) != 0:
                break
        return results


    def device_qa(self, apk: str, package: str, *, seed: int = 20261117,
                  events: int = 500, throttle_ms: int = 30) -> list[dict[str, Any]]:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+", package):
            raise FactoryError("invalid Android package")
        if not (1 <= events <= 10000 and 1 <= throttle_ms <= 10000):
            raise FactoryError("QA limits exceeded")
        commands = [
            ["adb", "devices", "-l"],
            ["adb", "install", "-r", apk],
            ["adb", "shell", "monkey", "-p", package, "-s", str(seed),
             "--throttle", str(throttle_ms), str(events)],
            ["adb", "shell", "dumpsys", "meminfo", package],
            ["adb", "shell", "dumpsys", "gfxinfo", package],
            ["adb", "logcat", "-d", "-t", "2000"],
        ]
        return [self.invoke(argv) for argv in commands]




def default_joint_library() -> JointRegistry:
    library = JointRegistry()
    library.add(Joint("J-SRC-001", "Requirement normalization",
                      function=lambda i, d: sorted(set(i["requirements"])),
                      input_contract=("requirements",),
                      expected_output=[]))
    library.add(Joint("J-UI-001", "UI Printer preview",
                      function=lambda i, d: UIPrinterAdapter.print_html(
                          i["app_name"], i["ui_sections"], d["accent"]),
                      input_contract=("app_name", "ui_sections"),
                      dials={"accent": "#67E8F9"},
                      dependencies=("J-SRC-001",)))
    return library




def main():
    import argparse
    parser = argparse.ArgumentParser(description="SEREN-7 Factory reusable CP001")
    parser.add_argument("--inventory-zip", help="Read-only ZIP content inventory")
    parser.add_argument("--preview", action="store_true", help="Print generic UI preview")
    args = parser.parse_args()
    if args.inventory_zip:
        print(json.dumps(zip_inventory(args.inventory_zip), indent=2))
    elif args.preview:
        print(UIPrinterAdapter.print_html("SEREN-7 Factory",
                                         ["Joint registry", "Shadow tests", "Android QA"]))
    else:
        print("SEREN-7 factory CP001 ready; first product RESERVED.")




if __name__ == "__main__":
    main()
