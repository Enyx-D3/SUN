#!/usr/bin/env python3
""".ASIF V1 reference implementation.

A seekable, content-addressed AI asset container with exact reconstruction,
shared chunks, base+residual encoding, and residual-of-residual encoding.

V1 deliberately operates on already-usable binary artifacts (GGUF, ONNX,
executables, tokenizers, etc.). It does not require SafeTensors backtracking.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import tempfile
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

MAGIC = b"ASIFV1\x00\x01"  # 8 bytes
HEADER_LEN = struct.Struct("<Q")
DEFAULT_CHUNK = 256 * 1024
FORMAT_VERSION = 1


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path, block: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(block)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def xor_bytes(a: bytes, b: bytes) -> bytes:
    if len(a) != len(b):
        raise ValueError("xor requires equal lengths")
    # int route is much faster than Python byte loops for 256 KiB blocks.
    return (int.from_bytes(a, "little") ^ int.from_bytes(b, "little")).to_bytes(len(a), "little")


def encode_literal(data: bytes, level: int = 6) -> Tuple[str, bytes]:
    """Return the cheapest exact literal representation among fill/store/zlib."""
    if not data:
        return "empty", b""
    first = data[0]
    if data.count(first) == len(data):
        return f"fill:{first}", b""
    comp = zlib.compress(data, level)
    if len(comp) + 8 < len(data):
        return "zlib", comp
    return "store", data


def decode_literal(codec: str, payload: bytes, logical_size: int) -> bytes:
    if codec == "empty":
        return b""
    if codec.startswith("fill:"):
        v = int(codec.split(":", 1)[1])
        return bytes([v]) * logical_size
    if codec == "zlib":
        out = zlib.decompress(payload)
    elif codec == "store":
        out = payload
    else:
        raise ValueError(f"unknown literal codec {codec}")
    if len(out) != logical_size:
        raise ValueError("decoded literal length mismatch")
    return out


def parse_asset_arg(s: str) -> Tuple[str, Path]:
    # alias=/path form, but allow normal paths containing '=' if they exist.
    p = Path(s)
    if p.exists():
        return p.name, p
    if "=" in s:
        alias, raw = s.split("=", 1)
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(raw)
        return alias, p
    raise FileNotFoundError(s)


@dataclass
class PayloadWriter:
    f: object
    offset: int = 0

    def append(self, data: bytes) -> Dict[str, int]:
        off = self.offset
        self.f.write(data)
        self.offset += len(data)
        return {"offset": off, "length": len(data)}


class ASIFPacker:
    def __init__(self, chunk_size: int = DEFAULT_CHUNK, zlib_level: int = 6):
        self.chunk_size = chunk_size
        self.zlib_level = zlib_level
        self.header = {
            "format": "ASIF",
            "version": FORMAT_VERSION,
            "profile": "MRS_AI_OBJECT_V1",
            "created_unix": int(time.time()),
            "chunk_size": chunk_size,
            "hash": "sha256",
            "literal_codecs": ["store", "zlib", "fill"],
            "transforms": ["EXACT_REF", "BASE_XOR_RESIDUAL", "RESIDUAL_XOR_RESIDUAL2"],
            "assets": [],
            "chunks": {},
            "residuals": {},
            "payload_bytes": 0,
        }
        self._chunk_bytes: Dict[str, bytes] = {}  # pack-time only; modest for current V1 family
        self._residual_bytes: Dict[str, bytes] = {}
        self._last_residual_by_index: Dict[int, str] = {}
        self._asset_chunk_ids: Dict[str, List[str]] = {}
        self.stats = {
            "raw_input_bytes": 0,
            "exact_ref_chunks": 0,
            "literal_chunks": 0,
            "delta_chunks": 0,
            "residual_raw": 0,
            "residual_second_order": 0,
        }

    def _store_literal_node(self, node_table: Dict, node_id: str, data: bytes, pw: PayloadWriter) -> None:
        codec, encoded = encode_literal(data, self.zlib_level)
        entry = {
            "kind": "literal",
            "logical_size": len(data),
            "sha256": sha256_bytes(data),
            "codec": codec,
        }
        if encoded:
            entry["payload"] = pw.append(encoded)
        node_table[node_id] = entry

    def _store_residual(self, delta: bytes, index: int, pw: PayloadWriter) -> str:
        rid = sha256_bytes(delta)
        if rid in self.header["residuals"]:
            self._residual_bytes.setdefault(rid, delta)
            return rid

        raw_codec, raw_encoded = encode_literal(delta, self.zlib_level)
        best = (len(raw_encoded), "literal", raw_codec, raw_encoded, None)

        prev = self._last_residual_by_index.get(index)
        if prev is not None:
            prev_bytes = self._residual_bytes[prev]
            if len(prev_bytes) == len(delta):
                d2 = xor_bytes(delta, prev_bytes)
                d2_codec, d2_encoded = encode_literal(d2, self.zlib_level)
                # Small header cost guard: require a real payload win.
                if len(d2_encoded) + 24 < best[0]:
                    best = (len(d2_encoded), "xor_residual", d2_codec, d2_encoded, prev)

        _, kind, codec, encoded, base_rid = best
        entry = {
            "kind": kind,
            "logical_size": len(delta),
            "sha256": rid,
            "codec": codec,
        }
        if base_rid is not None:
            entry["base_residual"] = base_rid
        if encoded:
            entry["payload"] = pw.append(encoded)
        self.header["residuals"][rid] = entry
        self._residual_bytes[rid] = delta
        self._last_residual_by_index[index] = rid
        if kind == "xor_residual":
            self.stats["residual_second_order"] += 1
        else:
            self.stats["residual_raw"] += 1
        return rid

    def _add_asset(self, alias: str, path: Path, role: str, base_alias: Optional[str], pw: PayloadWriter) -> None:
        size = path.stat().st_size
        file_sha = sha256_file(path)
        chunks: List[str] = []
        base_chunks = self._asset_chunk_ids.get(base_alias, []) if base_alias else []

        with path.open("rb") as f:
            idx = 0
            while True:
                target = f.read(self.chunk_size)
                if not target:
                    break
                self.stats["raw_input_bytes"] += len(target)
                cid = sha256_bytes(target)
                chunks.append(cid)

                if cid in self.header["chunks"]:
                    self.stats["exact_ref_chunks"] += 1
                    self._chunk_bytes.setdefault(cid, target)
                    idx += 1
                    continue

                # Literal fallback cost.
                lit_codec, lit_encoded = encode_literal(target, self.zlib_level)
                literal_cost = len(lit_encoded)

                chosen_delta = None
                if idx < len(base_chunks):
                    base_cid = base_chunks[idx]
                    base_bytes = self._chunk_bytes.get(base_cid)
                    if base_bytes is not None and len(base_bytes) == len(target):
                        delta = xor_bytes(target, base_bytes)
                        # Estimate residual cost, including possible second-order residual.
                        d_codec, d_encoded = encode_literal(delta, self.zlib_level)
                        delta_cost = len(d_encoded)
                        prev = self._last_residual_by_index.get(idx)
                        if prev is not None:
                            prev_bytes = self._residual_bytes[prev]
                            if len(prev_bytes) == len(delta):
                                d2 = xor_bytes(delta, prev_bytes)
                                _, d2_encoded = encode_literal(d2, self.zlib_level)
                                delta_cost = min(delta_cost, len(d2_encoded) + 24)
                        # Require a modest win after metadata cost.
                        if delta_cost + 48 < literal_cost:
                            chosen_delta = (base_cid, delta)

                if chosen_delta is not None:
                    base_cid, delta = chosen_delta
                    rid = self._store_residual(delta, idx, pw)
                    self.header["chunks"][cid] = {
                        "kind": "delta",
                        "logical_size": len(target),
                        "sha256": cid,
                        "base_chunk": base_cid,
                        "residual": rid,
                    }
                    self.stats["delta_chunks"] += 1
                else:
                    entry = {
                        "kind": "literal",
                        "logical_size": len(target),
                        "sha256": cid,
                        "codec": lit_codec,
                    }
                    if lit_encoded:
                        entry["payload"] = pw.append(lit_encoded)
                    self.header["chunks"][cid] = entry
                    self.stats["literal_chunks"] += 1

                self._chunk_bytes[cid] = target
                idx += 1

        self._asset_chunk_ids[alias] = chunks
        self.header["assets"].append({
            "id": alias,
            "name": path.name,
            "role": role,
            "base_asset": base_alias,
            "size": size,
            "sha256": file_sha,
            "chunk_count": len(chunks),
            "chunks": chunks,
        })

    def pack(self, output: Path, seed: Tuple[str, Path], assets: List[Tuple[str, Path]]) -> Dict:
        aliases = [seed[0]] + [a for a, _ in assets]
        if len(set(aliases)) != len(aliases):
            raise ValueError("asset aliases must be unique")

        with tempfile.NamedTemporaryFile(prefix="asif_payload_", delete=False) as tf:
            temp_name = tf.name
            pw = PayloadWriter(tf)
            self._add_asset(seed[0], seed[1], "seed", None, pw)
            for alias, path in assets:
                self._add_asset(alias, path, "asset", seed[0], pw)
            self.header["payload_bytes"] = pw.offset

        self.header["packing_stats"] = self.stats
        header_bytes = json.dumps(self.header, separators=(",", ":"), sort_keys=True).encode("utf-8")
        with output.open("wb") as out, open(temp_name, "rb") as payload:
            out.write(MAGIC)
            out.write(HEADER_LEN.pack(len(header_bytes)))
            out.write(header_bytes)
            while True:
                b = payload.read(8 * 1024 * 1024)
                if not b:
                    break
                out.write(b)
        os.unlink(temp_name)
        return self.header


class ASIFReader:
    def __init__(self, path: Path):
        self.path = path
        self.f = path.open("rb")
        magic = self.f.read(len(MAGIC))
        if magic != MAGIC:
            raise ValueError("not an ASIF V1 file")
        (hlen,) = HEADER_LEN.unpack(self.f.read(HEADER_LEN.size))
        self.header = json.loads(self.f.read(hlen).decode("utf-8"))
        self.payload_start = len(MAGIC) + HEADER_LEN.size + hlen
        self.assets = {a["id"]: a for a in self.header["assets"]}
        self.chunk_cache: Dict[str, bytes] = {}
        self.residual_cache: Dict[str, bytes] = {}

    def close(self):
        self.f.close()

    def _payload(self, p: Optional[Dict[str, int]]) -> bytes:
        if not p:
            return b""
        self.f.seek(self.payload_start + p["offset"])
        b = self.f.read(p["length"])
        if len(b) != p["length"]:
            raise IOError("truncated ASIF payload")
        return b

    def residual(self, rid: str) -> bytes:
        if rid in self.residual_cache:
            return self.residual_cache[rid]
        e = self.header["residuals"][rid]
        data = decode_literal(e["codec"], self._payload(e.get("payload")), e["logical_size"])
        if e["kind"] == "xor_residual":
            base = self.residual(e["base_residual"])
            data = xor_bytes(base, data)
        elif e["kind"] != "literal":
            raise ValueError(f"unknown residual kind {e['kind']}")
        if sha256_bytes(data) != e["sha256"]:
            raise ValueError(f"residual hash mismatch {rid}")
        self.residual_cache[rid] = data
        return data

    def chunk(self, cid: str) -> bytes:
        if cid in self.chunk_cache:
            return self.chunk_cache[cid]
        e = self.header["chunks"][cid]
        if e["kind"] == "literal":
            data = decode_literal(e["codec"], self._payload(e.get("payload")), e["logical_size"])
        elif e["kind"] == "delta":
            base = self.chunk(e["base_chunk"])
            delta = self.residual(e["residual"])
            data = xor_bytes(base, delta)
        else:
            raise ValueError(f"unknown chunk kind {e['kind']}")
        if sha256_bytes(data) != e["sha256"]:
            raise ValueError(f"chunk hash mismatch {cid}")
        self.chunk_cache[cid] = data
        return data

    def iter_asset_bytes(self, asset_id: str) -> Iterable[bytes]:
        a = self.assets[asset_id]
        for cid in a["chunks"]:
            yield self.chunk(cid)

    def extract(self, asset_id: str, output: Path) -> str:
        a = self.assets[asset_id]
        h = hashlib.sha256()
        remaining = a["size"]
        with output.open("wb") as out:
            for b in self.iter_asset_bytes(asset_id):
                if remaining <= 0:
                    break
                part = b[:remaining]
                out.write(part)
                h.update(part)
                remaining -= len(part)
        if remaining != 0:
            raise ValueError("asset reconstruction length mismatch")
        digest = h.hexdigest()
        if digest != a["sha256"]:
            raise ValueError(f"asset hash mismatch: expected {a['sha256']} got {digest}")
        return digest

    def read_range(self, asset_id: str, offset: int, length: int) -> bytes:
        a = self.assets[asset_id]
        if offset < 0 or length < 0 or offset + length > a["size"]:
            raise ValueError("range outside asset")
        if length == 0:
            return b""
        cs = self.header["chunk_size"]
        start_i = offset // cs
        end_i = (offset + length - 1) // cs
        pieces = []
        for i in range(start_i, end_i + 1):
            pieces.append(self.chunk(a["chunks"][i]))
        joined = b"".join(pieces)
        inner = offset - start_i * cs
        return joined[inner:inner + length]


    def payload_plan_for_range(self, asset_id: str, offset: int, length: int) -> List[Dict[str, int]]:
        """Return absolute package byte ranges needed to reconstruct an asset byte range.

        V1 packs fixed-size logical chunks, so a remote HTTP Range client can fetch the
        header first and then only these payload ranges. Duplicate ranges are coalesced.
        """
        a = self.assets[asset_id]
        if offset < 0 or length < 0 or offset + length > a["size"]:
            raise ValueError("range outside asset")
        if length == 0:
            return []
        cs = self.header["chunk_size"]
        start_i = offset // cs
        end_i = (offset + length - 1) // cs
        spans = []
        seen_chunks = set()
        seen_residuals = set()

        def add_payload(e):
            pp = e.get("payload")
            if pp and pp["length"]:
                spans.append((self.payload_start + pp["offset"], pp["length"]))

        def visit_residual(rid):
            if rid in seen_residuals:
                return
            seen_residuals.add(rid)
            e = self.header["residuals"][rid]
            if e["kind"] == "xor_residual":
                visit_residual(e["base_residual"])
            add_payload(e)

        def visit_chunk(cid):
            if cid in seen_chunks:
                return
            seen_chunks.add(cid)
            e = self.header["chunks"][cid]
            if e["kind"] == "delta":
                visit_chunk(e["base_chunk"])
                visit_residual(e["residual"])
            else:
                add_payload(e)

        for i in range(start_i, end_i + 1):
            visit_chunk(a["chunks"][i])

        # Sort + coalesce adjacent/overlapping byte ranges for efficient HTTP Range fetch.
        spans.sort()
        merged = []
        for off, ln in spans:
            if not merged or off > merged[-1][0] + merged[-1][1]:
                merged.append([off, ln])
            else:
                end = max(merged[-1][0] + merged[-1][1], off + ln)
                merged[-1][1] = end - merged[-1][0]
        return [{"offset": o, "length": l} for o, l in merged]

    def verify(self, asset_id: Optional[str] = None) -> List[Tuple[str, bool, str]]:
        ids = [asset_id] if asset_id else list(self.assets)
        results = []
        for aid in ids:
            a = self.assets[aid]
            h = hashlib.sha256()
            remaining = a["size"]
            try:
                for b in self.iter_asset_bytes(aid):
                    part = b[:remaining]
                    h.update(part)
                    remaining -= len(part)
                digest = h.hexdigest()
                ok = remaining == 0 and digest == a["sha256"]
                results.append((aid, ok, digest))
            except Exception as ex:
                results.append((aid, False, f"ERROR:{ex}"))
        return results


def cmd_pack(args):
    seed = parse_asset_arg(args.seed)
    assets = [parse_asset_arg(x) for x in args.asset]
    out = Path(args.output)
    p = ASIFPacker(chunk_size=args.chunk_size, zlib_level=args.zlib_level)
    h = p.pack(out, seed, assets)
    raw = sum(a[1].stat().st_size for a in [seed] + assets)
    actual = out.stat().st_size
    print(json.dumps({
        "output": str(out),
        "raw_input_bytes": raw,
        "asif_bytes": actual,
        "ratio_asif_over_raw": actual / raw if raw else 0,
        "reduction_percent": (1 - actual / raw) * 100 if raw else 0,
        "packing_stats": h["packing_stats"],
        "assets": [{"id": a["id"], "size": a["size"], "sha256": a["sha256"]} for a in h["assets"]],
    }, indent=2))


def cmd_list(args):
    r = ASIFReader(Path(args.package))
    try:
        print(json.dumps({
            "format": r.header["format"],
            "version": r.header["version"],
            "profile": r.header.get("profile"),
            "chunk_size": r.header["chunk_size"],
            "payload_bytes": r.header["payload_bytes"],
            "package_bytes": Path(args.package).stat().st_size,
            "assets": r.header["assets"],
            "chunk_nodes": len(r.header["chunks"]),
            "residual_nodes": len(r.header["residuals"]),
            "packing_stats": r.header.get("packing_stats", {}),
        }, indent=2))
    finally:
        r.close()


def cmd_verify(args):
    r = ASIFReader(Path(args.package))
    try:
        rows = r.verify(args.asset)
        for aid, ok, digest in rows:
            print(f"{'PASS' if ok else 'FAIL'}\t{aid}\t{digest}")
        if not all(x[1] for x in rows):
            sys.exit(2)
    finally:
        r.close()


def cmd_extract(args):
    r = ASIFReader(Path(args.package))
    try:
        digest = r.extract(args.asset, Path(args.output))
        print(f"PASS\t{args.asset}\t{digest}\t{args.output}")
    finally:
        r.close()


def cmd_range(args):
    r = ASIFReader(Path(args.package))
    try:
        b = r.read_range(args.asset, args.offset, args.length)
        Path(args.output).write_bytes(b)
        print(json.dumps({"asset": args.asset, "offset": args.offset, "length": len(b), "sha256": sha256_bytes(b), "output": args.output}))
    finally:
        r.close()


def cmd_plan(args):
    r = ASIFReader(Path(args.package))
    try:
        spans = r.payload_plan_for_range(args.asset, args.offset, args.length)
        print(json.dumps({
            "asset": args.asset, "logical_offset": args.offset, "logical_length": args.length,
            "package_ranges": spans, "range_count": len(spans),
            "payload_bytes_to_fetch": sum(x["length"] for x in spans),
            "header_bytes": r.payload_start,
        }, indent=2))
    finally:
        r.close()

def cmd_stats(args):
    r = ASIFReader(Path(args.package))
    try:
        raw = sum(a["size"] for a in r.header["assets"])
        pkg = Path(args.package).stat().st_size
        print(json.dumps({
            "raw_logical_bytes": raw,
            "package_bytes": pkg,
            "payload_bytes": r.header["payload_bytes"],
            "reduction_percent": (1 - pkg / raw) * 100 if raw else 0,
            "assets": len(r.header["assets"]),
            "chunk_nodes": len(r.header["chunks"]),
            "residual_nodes": len(r.header["residuals"]),
            "packing_stats": r.header.get("packing_stats", {}),
        }, indent=2))
    finally:
        r.close()


def build_parser():
    ap = argparse.ArgumentParser(prog="asif", description=".ASIF V1 MRS AI object container")
    sp = ap.add_subparsers(dest="cmd", required=True)

    p = sp.add_parser("pack", help="pack seed + related assets")
    p.add_argument("output")
    p.add_argument("--seed", required=True, help="alias=path or path")
    p.add_argument("--asset", action="append", default=[], help="alias=path or path; repeatable")
    p.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK)
    p.add_argument("--zlib-level", type=int, default=6, choices=range(0, 10))
    p.set_defaults(func=cmd_pack)

    p = sp.add_parser("list", help="show manifest")
    p.add_argument("package")
    p.set_defaults(func=cmd_list)

    p = sp.add_parser("verify", help="exact SHA-256 verification")
    p.add_argument("package")
    p.add_argument("--asset")
    p.set_defaults(func=cmd_verify)

    p = sp.add_parser("extract", help="reconstruct one asset")
    p.add_argument("package")
    p.add_argument("asset")
    p.add_argument("output")
    p.set_defaults(func=cmd_extract)

    p = sp.add_parser("range", help="reconstruct only a byte range")
    p.add_argument("package")
    p.add_argument("asset")
    p.add_argument("offset", type=int)
    p.add_argument("length", type=int)
    p.add_argument("output")
    p.set_defaults(func=cmd_range)


    p = sp.add_parser("plan-range", help="plan package byte ranges needed for remote/direct streaming")
    p.add_argument("package")
    p.add_argument("asset")
    p.add_argument("offset", type=int)
    p.add_argument("length", type=int)
    p.set_defaults(func=cmd_plan)

    p = sp.add_parser("stats", help="storage statistics")
    p.add_argument("package")
    p.set_defaults(func=cmd_stats)
    return ap


def main():
    ap = build_parser()
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
