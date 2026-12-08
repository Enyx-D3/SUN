from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class Limits:
    timeout_s: int = 20
    cpu_s: int = 15
    memory_mb: int = 1024
    output_kb: int = 512
    file_mb: int = 64
    max_processes: int = 32
    max_open_files: int = 128

    def bounded(self, policy: "Policy") -> "Limits":
        return Limits(
            timeout_s=max(1, min(self.timeout_s, policy.max_timeout_s)),
            cpu_s=max(1, min(self.cpu_s, policy.max_cpu_s)),
            memory_mb=max(128, min(self.memory_mb, policy.max_memory_mb)),
            output_kb=max(16, min(self.output_kb, policy.max_output_kb)),
            file_mb=max(1, min(self.file_mb, policy.max_file_mb)),
            max_processes=max(1, min(self.max_processes, policy.max_processes)),
            max_open_files=max(16, min(self.max_open_files, policy.max_open_files)),
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Policy:
    name: str
    allow_python: bool = True
    allow_javascript: bool = True
    allow_setup_network: bool = False
    execution_network: bool = False
    allow_packages: bool = True
    max_packages: int = 16
    max_timeout_s: int = 120
    max_cpu_s: int = 120
    max_memory_mb: int = 4096
    max_output_kb: int = 4096
    max_file_mb: int = 256
    max_processes: int = 64
    max_open_files: int = 256
    require_strong_filesystem_isolation: bool = False


INTERNAL_OFFLINE = Policy(
    name="INTERNAL_OFFLINE",
    allow_setup_network=False,
    execution_network=False,
    require_strong_filesystem_isolation=False,
)

INTERNAL_TRUSTED = Policy(
    name="INTERNAL_TRUSTED",
    allow_setup_network=True,
    execution_network=False,
    require_strong_filesystem_isolation=False,
)

STRICT_HOSTILE = Policy(
    name="STRICT_HOSTILE",
    allow_setup_network=False,
    execution_network=False,
    allow_packages=False,
    require_strong_filesystem_isolation=True,
)

POLICIES = {p.name: p for p in (INTERNAL_OFFLINE, INTERNAL_TRUSTED, STRICT_HOSTILE)}
