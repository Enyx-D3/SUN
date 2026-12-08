from __future__ import annotations

import json
import os
import resource
import shutil
import signal
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from .policy import Limits, POLICIES, Policy
from .receipts import canonical_json, sha256_bytes, sha256_text, write_receipt


class RunnerError(RuntimeError):
    pass


@dataclass
class RunSpec:
    language: str
    code: str
    policy: str = "INTERNAL_OFFLINE"
    packages: tuple[str, ...] = ()
    limits: Limits = Limits()
    args: tuple[str, ...] = ()
    env: dict[str, str] | None = None
    keep_workspace: bool = False


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _which(name: str) -> str | None:
    return shutil.which(name)


def sandbox_capabilities() -> dict:
    return {
        "unshare": bool(_which("unshare")),
        "prlimit": bool(_which("prlimit")),
        "bubblewrap": bool(_which("bwrap") or _which("bubblewrap")),
        "firejail": bool(_which("firejail")),
        "nsjail": bool(_which("nsjail")),
        "python": _which("python3"),
        "node": _which("node"),
        "npm": _which("npm"),
    }


def _preexec(limits: Limits):
    def apply() -> None:
        os.setsid()
        resource.setrlimit(resource.RLIMIT_CPU, (limits.cpu_s, limits.cpu_s + 1))
        mem = limits.memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        fsize = limits.file_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize, fsize))
        try:
            resource.setrlimit(resource.RLIMIT_NPROC, (limits.max_processes, limits.max_processes))
        except (ValueError, OSError):
            pass
        resource.setrlimit(resource.RLIMIT_NOFILE, (limits.max_open_files, limits.max_open_files))
        os.umask(0o077)
    return apply


def _trim(data: bytes, max_kb: int) -> tuple[str, bool]:
    cap = max_kb * 1024
    clipped = len(data) > cap
    if clipped:
        data = data[:cap]
    return data.decode("utf-8", errors="replace"), clipped


def _sanitized_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    keep = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONUNBUFFERED": "1",
        "HOME": "/nonexistent",
    }
    # Explicit allow-list only. Secrets from host environment are not inherited.
    if extra:
        for k, v in extra.items():
            if not k or "\x00" in k or "\x00" in v:
                raise RunnerError("invalid environment entry")
            keep[k] = v
    return keep


def _run(cmd: Sequence[str], cwd: Path, limits: Limits, env: dict[str, str], network: bool) -> dict:
    actual = list(cmd)
    network_backend = "HOST_NETWORK"
    if not network:
        if not _which("unshare"):
            raise RunnerError("network isolation requested but unshare is unavailable")
        actual = ["unshare", "--user", "--map-root-user", "--net", "--"] + actual
        network_backend = "LINUX_USER+NET_NAMESPACE"
    start = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            actual,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=limits.timeout_s,
            preexec_fn=_preexec(limits),
            check=False,
        )
        rc = proc.returncode
        stdout_b, stderr_b = proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as e:
        timed_out = True
        rc = 124
        stdout_b = e.stdout or b""
        stderr_b = (e.stderr or b"") + b"\nBRAIN2_RUNNER_TIMEOUT\n"
    duration_ms = round((time.monotonic() - start) * 1000, 3)
    stdout, stdout_truncated = _trim(stdout_b, limits.output_kb)
    stderr, stderr_truncated = _trim(stderr_b, limits.output_kb)
    return {
        "command": actual,
        "exit_code": rc,
        "timed_out": timed_out,
        "duration_ms": duration_ms,
        "stdout": stdout,
        "stderr": stderr,
        "stdout_truncated": stdout_truncated,
        "stderr_truncated": stderr_truncated,
        "stdout_sha256": sha256_bytes(stdout_b),
        "stderr_sha256": sha256_bytes(stderr_b),
        "network_backend": network_backend,
    }



def _package_fingerprints(packages: tuple[str, ...]) -> list[dict]:
    out=[]
    for spec in packages:
        path=Path(spec)
        if path.is_file():
            data=path.read_bytes()
            out.append({"spec": spec, "kind":"local_file", "sha256": sha256_bytes(data), "size": len(data)})
        elif path.is_dir():
            # Directory packages are allowed but not byte-stable as one object in V0.
            out.append({"spec": spec, "kind":"local_directory", "sha256": None})
        else:
            out.append({"spec": spec, "kind":"registry_or_unresolved", "sha256": None})
    return out

def _install_python(packages: tuple[str, ...], ws: Path, policy: Policy, limits: Limits, env: dict[str, str]) -> tuple[str, list[dict]]:
    py = _which("python3")
    if not py:
        raise RunnerError("python3 unavailable")
    logs: list[dict] = []
    if not packages:
        return py, logs
    if not policy.allow_packages:
        raise RunnerError("packages denied by policy")
    if len(packages) > policy.max_packages:
        raise RunnerError("too many packages")
    venv = ws / ".venv"
    setup_limits = Limits(timeout_s=max(limits.timeout_s, 120), cpu_s=max(limits.cpu_s, 120), memory_mb=max(limits.memory_mb, 3072), output_kb=limits.output_kb, file_mb=max(limits.file_mb, 256), max_processes=limits.max_processes, max_open_files=limits.max_open_files).bounded(policy)
    r = _run([py, "-m", "venv", str(venv)], ws, setup_limits, env, network=False)
    logs.append({"phase": "venv", **r})
    if r["exit_code"] != 0:
        raise RunnerError(f"venv creation failed: {r['stderr'][-1000:]}")
    pip = str(venv / "bin" / "pip")
    r = _run([pip, "install", "--disable-pip-version-check", "--no-input", *packages], ws, setup_limits, env, network=policy.allow_setup_network)
    logs.append({"phase": "pip_install", **r})
    if r["exit_code"] != 0:
        raise RunnerError(f"pip install failed: {r['stderr'][-2000:]}")
    return str(venv / "bin" / "python"), logs


def _install_js(packages: tuple[str, ...], ws: Path, policy: Policy, limits: Limits, env: dict[str, str]) -> list[dict]:
    if not packages:
        return []
    if not policy.allow_packages:
        raise RunnerError("packages denied by policy")
    if len(packages) > policy.max_packages:
        raise RunnerError("too many packages")
    npm = _which("npm")
    if not npm:
        raise RunnerError("npm unavailable")
    setup_limits = Limits(timeout_s=max(limits.timeout_s, 120), cpu_s=max(limits.cpu_s, 120), memory_mb=max(limits.memory_mb, 3072), output_kb=limits.output_kb, file_mb=max(limits.file_mb, 256), max_processes=limits.max_processes, max_open_files=limits.max_open_files).bounded(policy)
    logs=[]
    (ws / "package.json").write_text('{"name":"brain2-job","private":true}', encoding="utf-8")
    r = _run([npm, "install", "--ignore-scripts", "--no-audit", "--no-fund", *packages], ws, setup_limits, env, network=policy.allow_setup_network)
    logs.append({"phase":"npm_install", **r})
    if r["exit_code"] != 0:
        raise RunnerError(f"npm install failed: {r['stderr'][-2000:]}")
    return logs


def run_job(spec: RunSpec, base_dir: Path | None = None) -> dict:
    if spec.policy not in POLICIES:
        raise RunnerError(f"unknown policy: {spec.policy}")
    policy = POLICIES[spec.policy]
    caps = sandbox_capabilities()
    strong_fs = caps["bubblewrap"] or caps["firejail"] or caps["nsjail"]
    if policy.require_strong_filesystem_isolation and not strong_fs:
        raise RunnerError("STRICT_HOSTILE denied: no strong filesystem sandbox backend available")

    lang = spec.language.lower().strip()
    if lang in {"js", "javascript", "node"}:
        lang = "javascript"
        if not policy.allow_javascript:
            raise RunnerError("javascript denied by policy")
    elif lang in {"py", "python", "python3"}:
        lang = "python"
        if not policy.allow_python:
            raise RunnerError("python denied by policy")
    else:
        raise RunnerError("language must be python or javascript")

    limits = spec.limits.bounded(policy)
    root = Path(base_dir) if base_dir else Path(tempfile.gettempdir()) / "brain2-code-runner"
    root.mkdir(parents=True, exist_ok=True)
    job_id = f"b2job_{uuid.uuid4().hex[:16]}"
    ws = root / job_id
    ws.mkdir(mode=0o700)
    started = _utc_now()
    env = _sanitized_env(spec.env)

    setup_logs: list[dict] = []
    if lang == "python":
        script = ws / "main.py"
        script.write_text(spec.code, encoding="utf-8")
        exe, setup_logs = _install_python(tuple(spec.packages), ws, policy, limits, env)
        cmd = [exe, "-I", str(script), *spec.args]
    else:
        script = ws / "main.js"
        script.write_text(spec.code, encoding="utf-8")
        setup_logs = _install_js(tuple(spec.packages), ws, policy, limits, env)
        node = _which("node")
        if not node:
            raise RunnerError("node unavailable")
        cmd = [node, str(script), *spec.args]

    run = _run(cmd, ws, limits, env, network=policy.execution_network)
    ended = _utc_now()
    manifest = {
        "job_id": job_id,
        "language": lang,
        "policy": policy.name,
        "packages": list(spec.packages),
        "package_sources": _package_fingerprints(tuple(spec.packages)),
        "args": list(spec.args),
        "limits": limits.to_dict(),
        "execution_network": policy.execution_network,
        "allow_setup_network": policy.allow_setup_network,
    }
    receipt = {
        "schema": "brain2.code_runner.receipt.v1",
        "job_id": job_id,
        "started_at": started,
        "ended_at": ended,
        "code_sha256": sha256_text(spec.code),
        "manifest_sha256": sha256_bytes(canonical_json(manifest)),
        "manifest": manifest,
        "sandbox": {
            "security_grade": "INTERNAL_TRUSTED_ONLY" if not strong_fs else "STRONG_FS_BACKEND_PRESENT",
            "capabilities": caps,
            "network_backend": run["network_backend"],
            "host_filesystem_hidden": False,
        },
        "setup": [{k:v for k,v in x.items() if k not in {"stdout","stderr"}} for x in setup_logs],
        "result": {k:v for k,v in run.items() if k != "command"},
    }
    receipt_path = ws / "receipt.json"
    receipt_sha = write_receipt(receipt_path, receipt)

    result = {
        "job_id": job_id,
        "ok": run["exit_code"] == 0 and not run["timed_out"],
        "stdout": run["stdout"],
        "stderr": run["stderr"],
        "exit_code": run["exit_code"],
        "timed_out": run["timed_out"],
        "duration_ms": run["duration_ms"],
        "receipt_sha256": receipt_sha,
        "receipt_path": str(receipt_path),
        "workspace": str(ws) if spec.keep_workspace else None,
        "security_grade": receipt["sandbox"]["security_grade"],
    }
    if not spec.keep_workspace:
        # Preserve only receipt under a separate durable receipt directory.
        receipts = root / "receipts"
        receipts.mkdir(mode=0o700, exist_ok=True)
        durable = receipts / f"{job_id}.json"
        shutil.copy2(receipt_path, durable)
        result["receipt_path"] = str(durable)
        shutil.rmtree(ws, ignore_errors=True)
    return result
