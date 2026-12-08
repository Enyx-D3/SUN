#!/usr/bin/env python3
"""Runnable .ASIF compatibility substrate for the finishing-stretch package.

IMPORTANT LINEAGE NOTE
----------------------
This file is a new compatibility implementation reconstructed from the verified
.ASIF contracts and checkpoints. It is NOT represented as the original
04_RUNTIME_VNEXT/reader_vnext.py whose recorded SHA-256 is preserved separately.

Container goals:
- single-file .asif object
- manifest-first open
- independently compressed/addressable blocks
- exact per-block and source SHA-256 verification
- selective block retrieval
- progressive byte-window materialization ("printing type" open)
- Reader vNext-compatible prefetch(partial_query) / ask(final_query)
- observable bytes/reuse/latency telemetry
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import time
import zlib
import threading
from dataclasses import dataclass
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

MAGIC = b"ASIFC1\x00\x01"
HEADER = struct.Struct(">8sQ")  # magic + manifest length
FORMAT = "ASIF_COMPAT_V1"
WORD_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{1,63}")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def terms(text: str) -> List[str]:
    return [m.group(0).lower() for m in WORD_RE.finditer(text)]


def compact_terms(block: bytes, max_terms: int = 256) -> List[str]:
    # Deterministic lexical routing directory. This is deliberately transparent,
    # not a claim to reproduce the original Silent R1 index.
    txt = block.decode("utf-8", errors="ignore")
    counts: Dict[str, int] = {}
    for t in terms(txt):
        counts[t] = counts.get(t, 0) + 1
    ranked = sorted(counts, key=lambda t: (-counts[t], t))
    return ranked[:max_terms]


def convert(source: Path, out: Path, block_size: int = 64 * 1024, level: int = 9) -> Dict[str, Any]:
    raw = source.read_bytes()
    blocks = []
    payload_parts: List[bytes] = []
    payload_offset = 0
    for i, start in enumerate(range(0, len(raw), block_size)):
        chunk = raw[start:start + block_size]
        stored = zlib.compress(chunk, level)
        rec = {
            "id": i,
            "source_start": start,
            "source_end": start + len(chunk),
            "raw_size": len(chunk),
            "stored_size": len(stored),
            "payload_offset": payload_offset,
            "sha256": sha256_bytes(chunk),
            "route_terms": compact_terms(chunk),
        }
        blocks.append(rec)
        payload_parts.append(stored)
        payload_offset += len(stored)

    manifest: Dict[str, Any] = {
        "format": FORMAT,
        "version": 1,
        "created_at_ns": time.time_ns(),
        "source_name": source.name,
        "source_size": len(raw),
        "source_sha256": sha256_bytes(raw),
        "block_size": block_size,
        "codec": "zlib",
        "block_count": len(blocks),
        "blocks": blocks,
    }
    m = json.dumps(manifest, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    header = HEADER.pack(MAGIC, len(m))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        f.write(header)
        f.write(m)
        for p in payload_parts:
            f.write(p)
    manifest["asif_size"] = out.stat().st_size
    manifest["container_sha256"] = sha256_bytes(out.read_bytes())
    return manifest


@dataclass
class BlockHit:
    block_id: int
    score: float
    bytes_materialized: int
    text: str
    sha256: str
    source_start: int
    source_end: int


@dataclass
class CacheEntry:
    block_id: int
    raw: bytes
    sha256: str
    size: int
    hits: int = 0


class SegmentedVerifiedCache:
    """Bounded decoded-block cache with protected + dynamic LRU segments.

    Only bytes that have already passed the block SHA-256 gate may enter.
    A second hit promotes a dynamic entry into the protected segment.
    Budgets are enforced in bytes, not page count.
    """
    def __init__(self, budget_bytes: int, protected_fraction: float = 0.80):
        self.budget_bytes = max(0, int(budget_bytes))
        self.protected_fraction = min(0.9, max(0.1, float(protected_fraction)))
        self.protected: "OrderedDict[int, CacheEntry]" = OrderedDict()
        self.dynamic: "OrderedDict[int, CacheEntry]" = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.promotions = 0
        self.evictions = 0
        self.bytes_admitted = 0
        self.bytes_evicted = 0
        self._lock = threading.RLock()

    @property
    def protected_budget(self) -> int:
        return int(self.budget_bytes * self.protected_fraction)

    @property
    def dynamic_budget(self) -> int:
        return max(0, self.budget_bytes - self.protected_budget)

    @staticmethod
    def _bytes(d: "OrderedDict[int, CacheEntry]") -> int:
        return sum(e.size for e in d.values())

    @property
    def resident_bytes(self) -> int:
        return self._bytes(self.protected) + self._bytes(self.dynamic)

    def _dynamic_target(self) -> int:
        # Borrow currently-unused protected capacity. As hot entries are promoted,
        # the dynamic segment automatically shrinks back toward its base share.
        unused_protected = max(0, self.protected_budget - self._bytes(self.protected))
        return min(self.budget_bytes, self.dynamic_budget + unused_protected)

    def get(self, block_id: int) -> Optional[CacheEntry]:
        with self._lock:
            return self._get_locked(block_id)

    def _get_locked(self, block_id: int) -> Optional[CacheEntry]:
        if block_id in self.protected:
            e = self.protected.pop(block_id)
            e.hits += 1
            self.protected[block_id] = e
            self.hits += 1
            return e
        if block_id in self.dynamic:
            e = self.dynamic.pop(block_id)
            e.hits += 1
            self.hits += 1
            if e.hits >= 2 and self.protected_budget >= e.size:
                self.protected[block_id] = e
                self.promotions += 1
                self._trim(self.protected, self.protected_budget)
                self._trim(self.dynamic, self._dynamic_target())
            else:
                self.dynamic[block_id] = e
            return e
        self.misses += 1
        return None

    def put(self, block_id: int, raw: bytes, expected_sha256: str) -> bool:
        with self._lock:
            return self._put_locked(block_id, raw, expected_sha256)

    def _put_locked(self, block_id: int, raw: bytes, expected_sha256: str) -> bool:
        if self.budget_bytes <= 0 or len(raw) > self.budget_bytes:
            return False
        actual = sha256_bytes(raw)
        if actual != expected_sha256:
            raise ValueError(f"cache admission sha256 mismatch block {block_id}")
        if block_id in self.protected or block_id in self.dynamic:
            return True
        e = CacheEntry(block_id=block_id, raw=raw, sha256=actual, size=len(raw), hits=0)
        self.dynamic[block_id] = e
        self.bytes_admitted += e.size
        self._trim(self.dynamic, self._dynamic_target())
        # If dynamic target is tiny but protected budget can fit the item, keep it in protected.
        if block_id not in self.dynamic and self.protected_budget >= e.size:
            self.protected[block_id] = e
            self._trim(self.protected, self.protected_budget)
        return block_id in self.dynamic or block_id in self.protected

    def _trim(self, d: "OrderedDict[int, CacheEntry]", target: int) -> None:
        while d and self._bytes(d) > max(0, target):
            _, e = d.popitem(last=False)
            self.evictions += 1
            self.bytes_evicted += e.size

    def clear(self) -> None:
        with self._lock:
            self.protected.clear(); self.dynamic.clear()

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            return self._stats_locked()

    def _stats_locked(self) -> Dict[str, Any]:
        total = self.hits + self.misses
        return {
            "budget_bytes": self.budget_bytes,
            "resident_bytes": self.resident_bytes,
            "resident_fraction_pct": round(100.0 * self.resident_bytes / max(1, self.budget_bytes), 2) if self.budget_bytes else 0.0,
            "protected_entries": len(self.protected),
            "dynamic_entries": len(self.dynamic),
            "protected_bytes": self._bytes(self.protected),
            "dynamic_bytes": self._bytes(self.dynamic),
            "dynamic_target_bytes": self._dynamic_target(),
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate_pct": round(100.0 * self.hits / total, 2) if total else 0.0,
            "promotions": self.promotions,
            "evictions": self.evictions,
            "bytes_admitted": self.bytes_admitted,
            "bytes_evicted": self.bytes_evicted,
        }


class ASIFReader:
    def __init__(self, path: Path, cache_budget_bytes: Optional[int] = None, protected_fraction: float = 0.80):
        self.path = Path(path)
        self._f = self.path.open("rb")
        head = self._f.read(HEADER.size)
        if len(head) != HEADER.size:
            raise ValueError("truncated .asif header")
        magic, mlen = HEADER.unpack(head)
        if magic != MAGIC:
            raise ValueError("not ASIF_COMPAT_V1")
        mraw = self._f.read(mlen)
        if len(mraw) != mlen:
            raise ValueError("truncated .asif manifest")
        self.manifest = json.loads(mraw)
        if self.manifest.get("format") != FORMAT:
            raise ValueError("unsupported .asif format")
        self.payload_base = HEADER.size + mlen
        if cache_budget_bytes is None:
            # Conservative default: 10% of source, bounded to at least one block and at most 64 MiB.
            cache_budget_bytes = min(64 * 1024 * 1024, max(int(self.manifest.get("block_size", 65536)) * 4, int(self.manifest["source_size"] * 0.10)))
        self.cache = SegmentedVerifiedCache(cache_budget_bytes, protected_fraction=protected_fraction)
        self._io_lock = threading.RLock()
        self._state_lock = threading.RLock()
        self.io_stored_bytes = 0
        self.decompressions = 0
        self.prefetched: Dict[int, BlockHit] = {}
        self.last_prefetch: Optional[Dict[str, Any]] = None
        self.last_ask: Optional[Dict[str, Any]] = None
        self.prefetch_generation = 0
        self.obsolete_prefetch_blocks = 0
        self.obsolete_prefetch_bytes = 0

    def close(self) -> None:
        try: self._f.close()
        except Exception: pass

    def __enter__(self): return self
    def __exit__(self, *exc): self.close()

    def metadata(self) -> Dict[str, Any]:
        out = dict(self.manifest)
        out["asif_size"] = self.path.stat().st_size
        out["compression_ratio"] = (self.path.stat().st_size / max(1, self.manifest["source_size"]))
        return out

    def _record(self, block_id: int) -> Dict[str, Any]:
        try: return self.manifest["blocks"][block_id]
        except Exception: raise KeyError(block_id)

    def _read_block(self, block_id: int) -> Tuple[bytes, Dict[str, Any], int]:
        rec = self._record(block_id)
        with self._io_lock:
            self._f.seek(self.payload_base + int(rec["payload_offset"]))
            stored = self._f.read(int(rec["stored_size"]))
        if len(stored) != int(rec["stored_size"]):
            raise ValueError(f"truncated block {block_id}")
        raw = zlib.decompress(stored)
        if len(raw) != int(rec["raw_size"]):
            raise ValueError(f"raw-size mismatch block {block_id}")
        actual = sha256_bytes(raw)
        if actual != rec["sha256"]:
            raise ValueError(f"sha256 mismatch block {block_id}")
        return raw, rec, len(stored)

    def _read_block_cached(self, block_id: int) -> Tuple[bytes, Dict[str, Any], int, bool]:
        rec = self._record(block_id)
        cached = self.cache.get(block_id)
        if cached is not None:
            if cached.sha256 != rec["sha256"] or sha256_bytes(cached.raw) != rec["sha256"]:
                raise ValueError(f"cached sha256 mismatch block {block_id}")
            return cached.raw, rec, 0, True
        raw, rec, stored_n = self._read_block(block_id)
        with self._state_lock:
            self.io_stored_bytes += stored_n
            self.decompressions += 1
        self.cache.put(block_id, raw, rec["sha256"])
        return raw, rec, stored_n, False

    def cache_stats(self) -> Dict[str, Any]:
        out = self.cache.stats()
        with self._state_lock:
            out.update({
                "stored_bytes_read": self.io_stored_bytes,
                "decompressions": self.decompressions,
                "prefetch_generation": self.prefetch_generation,
                "obsolete_prefetch_blocks": self.obsolete_prefetch_blocks,
                "obsolete_prefetch_bytes": self.obsolete_prefetch_bytes,
            })
        return out

    def route(self, query: str, limit: int = 8) -> List[Tuple[int, float]]:
        q = terms(query)
        if not q:
            return [(0, 0.0)] if self.manifest["block_count"] else []
        qset = set(q)
        rows = []
        for rec in self.manifest["blocks"]:
            rt = set(rec.get("route_terms") or [])
            overlap = len(qset & rt)
            # route directory only. Exact block text is scored after selective materialization.
            score = overlap / max(1, len(qset))
            if overlap:
                rows.append((int(rec["id"]), score))
        if not rows:
            # Fail-safe widening: route all blocks, bounded by limit for initial candidate materialization.
            rows = [(int(r["id"]), 0.0) for r in self.manifest["blocks"]]
        rows.sort(key=lambda x: (-x[1], x[0]))
        return rows[:max(1, limit)]

    def _materialize_hits(self, query: str, candidate_ids: Iterable[int], top_k: int) -> Tuple[List[BlockHit], int]:
        q = terms(query)
        qset = set(q)
        hits: List[BlockHit] = []
        bytes_read = 0
        for bid in candidate_ids:
            raw, rec, stored_n, _cache_hit = self._read_block_cached(bid)
            bytes_read += stored_n
            text = raw.decode("utf-8", errors="replace")
            tl = terms(text)
            counts: Dict[str, int] = {}
            for t in tl: counts[t] = counts.get(t, 0) + 1
            exact = sum(counts.get(t, 0) for t in qset)
            coverage = sum(1 for t in qset if counts.get(t, 0)) / max(1, len(qset))
            score = exact + 5.0 * coverage
            if score > 0 or not qset:
                hits.append(BlockHit(
                    block_id=bid, score=score, bytes_materialized=stored_n,
                    text=text, sha256=rec["sha256"], source_start=rec["source_start"], source_end=rec["source_end"]
                ))
        hits.sort(key=lambda h: (-h.score, h.block_id))
        return hits[:top_k], bytes_read

    def prefetch(self, partial_query: str, route_limit: int = 6, top_k: int = 4) -> Dict[str, Any]:
        t0 = time.perf_counter_ns()
        candidates = self.route(partial_query, route_limit)
        hits, bytes_read = self._materialize_hits(partial_query, [x[0] for x in candidates], top_k)
        # Synchronous v1 accounting: a newer prefetch generation marks old speculative
        # evidence that is no longer selected as obsolete. This does not claim async CPU cancellation yet.
        new_prefetched = {h.block_id: h for h in hits}
        with self._state_lock:
            old_ids = set(self.prefetched)
            new_ids = set(new_prefetched)
            obsolete = old_ids - new_ids
            obsolete_bytes = sum(len(self.prefetched[i].text.encode("utf-8")) for i in obsolete)
            self.obsolete_prefetch_blocks += len(obsolete)
            self.obsolete_prefetch_bytes += obsolete_bytes
            self.prefetch_generation += 1
            generation = self.prefetch_generation
            self.prefetched = new_prefetched
        elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
        out = {
            "mode": "prefetch",
            "query": partial_query,
            "generation": generation,
            "obsolete_blocks_this_generation": sorted(obsolete),
            "obsolete_bytes_this_generation": obsolete_bytes,
            "candidate_blocks": [x[0] for x in candidates],
            "prefetched_blocks": [h.block_id for h in hits],
            "bytes_read": bytes_read,
            "active_context_bytes": sum(len(h.text.encode("utf-8")) for h in hits),
            "retrieval_ms": round(elapsed_ms, 4),
            "cache": self.cache_stats(),
        }
        self.last_prefetch = out
        return out

    def ask(self, final_query: str, route_limit: int = 10, top_k: int = 6) -> Dict[str, Any]:
        t0 = time.perf_counter_ns()
        candidates = self.route(final_query, route_limit)
        candidate_ids = [x[0] for x in candidates]
        old_prefetched = set(self.prefetched)
        hits, bytes_read = self._materialize_hits(final_query, candidate_ids, top_k)
        selected = {h.block_id for h in hits}
        reused = selected & old_prefetched
        active_bytes = sum(len(h.text.encode("utf-8")) for h in hits)
        prefetched_bytes = sum(len(self.prefetched[i].text.encode("utf-8")) for i in old_prefetched)
        reused_bytes = sum(len(self.prefetched[i].text.encode("utf-8")) for i in reused)
        elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
        out = {
            "mode": "ask",
            "query": final_query,
            "candidate_blocks": candidate_ids,
            "selected_blocks": [h.block_id for h in hits],
            "reused_prefetch_blocks": sorted(reused),
            "reused_prefetch_bytes": reused_bytes,
            "prefetch_reuse_pct": round((100.0 * reused_bytes / prefetched_bytes), 2) if prefetched_bytes else 0.0,
            "bytes_read_new": bytes_read,
            "active_context_bytes": active_bytes,
            "active_context_fraction_pct": round(100.0 * active_bytes / max(1, self.manifest["source_size"]), 4),
            "retrieval_ms": round(elapsed_ms, 4),
            "cache": self.cache_stats(),
            "databox": [
                {
                    "block_id": h.block_id,
                    "score": h.score,
                    "source_start": h.source_start,
                    "source_end": h.source_end,
                    "sha256": h.sha256,
                    "text": h.text,
                } for h in hits
            ],
        }
        self.last_ask = out
        return out

    def read_window(self, source_start: int, length: int) -> Dict[str, Any]:
        """Progressively materialize only blocks intersecting a byte window."""
        if source_start < 0 or length < 0:
            raise ValueError("negative window")
        end = min(self.manifest["source_size"], source_start + length)
        selected = [r for r in self.manifest["blocks"] if r["source_end"] > source_start and r["source_start"] < end]
        pieces = []
        stored_bytes = 0
        cache_hits = 0
        for rec in selected:
            raw, _, n, hit = self._read_block_cached(int(rec["id"]))
            stored_bytes += n
            cache_hits += 1 if hit else 0
            a = max(source_start, rec["source_start"]) - rec["source_start"]
            b = min(end, rec["source_end"]) - rec["source_start"]
            pieces.append(raw[a:b])
        data = b"".join(pieces)
        return {
            "source_start": source_start,
            "source_end": end,
            "blocks": [r["id"] for r in selected],
            "stored_bytes_read": stored_bytes,
            "materialized_bytes": len(data),
            "cache_hits": cache_hits,
            "cache": self.cache_stats(),
            "text": data.decode("utf-8", errors="replace"),
        }

    def reconstruct(self, out: Optional[Path] = None) -> Dict[str, Any]:
        t0 = time.perf_counter_ns()
        parts = []
        stored = 0
        for rec in self.manifest["blocks"]:
            raw, _, n = self._read_block(int(rec["id"]))
            parts.append(raw); stored += n
        data = b"".join(parts)
        actual = sha256_bytes(data)
        ok = actual == self.manifest["source_sha256"] and len(data) == self.manifest["source_size"]
        if not ok:
            raise ValueError("full source verification failed")
        if out:
            out.write_bytes(data)
        return {
            "verified": True,
            "source_sha256": actual,
            "source_size": len(data),
            "stored_payload_bytes_read": stored,
            "reconstruction_ms": round((time.perf_counter_ns() - t0) / 1e6, 4),
            "output": str(out) if out else None,
        }


def cli() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("convert"); c.add_argument("source"); c.add_argument("out"); c.add_argument("--block-size", type=int, default=65536)
    m = sub.add_parser("meta"); m.add_argument("asif_file")
    p = sub.add_parser("prefetch"); p.add_argument("asif_file"); p.add_argument("query")
    a = sub.add_parser("ask"); a.add_argument("asif_file"); a.add_argument("query")
    w = sub.add_parser("window"); w.add_argument("asif_file"); w.add_argument("start", type=int); w.add_argument("length", type=int)
    r = sub.add_parser("reconstruct"); r.add_argument("asif_file"); r.add_argument("out")
    args = ap.parse_args()
    if args.cmd == "convert":
        out = convert(Path(args.source), Path(args.out), args.block_size); print(json.dumps(out, indent=2))
    else:
        cache_env = os.environ.get("ASIF_CACHE_BYTES")
        cache_budget = int(cache_env) if cache_env else None
        with ASIFReader(Path(args.asif_file), cache_budget_bytes=cache_budget) as rd:
            if args.cmd == "meta": out = rd.metadata()
            elif args.cmd == "prefetch": out = rd.prefetch(args.query)
            elif args.cmd == "ask": out = rd.ask(args.query)
            elif args.cmd == "window": out = rd.read_window(args.start, args.length)
            elif args.cmd == "reconstruct": out = rd.reconstruct(Path(args.out))
            print(json.dumps(out, indent=2, ensure_ascii=False))

if __name__ == "__main__": cli()
