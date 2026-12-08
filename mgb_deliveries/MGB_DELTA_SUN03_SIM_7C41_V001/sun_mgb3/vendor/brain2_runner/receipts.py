from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def write_receipt(path: Path, receipt: dict) -> str:
    payload = canonical_json(receipt)
    digest = sha256_bytes(payload)
    envelope = {"receipt": receipt, "receipt_sha256": digest}
    path.write_text(json.dumps(envelope, indent=2, sort_keys=True), encoding="utf-8")
    return digest
