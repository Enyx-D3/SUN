"""Extend the real CP003 GraphOS compiler with a third language: JS BigInt.

Generates an independently grounded, self-verifying JS job for the recovered
Brain2 Code Runner v0.3.0 JavaScript executor.  The fixture inputs are synthetic;
the native Node execution and its receipt are real.
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

import cp003_graphos_factory_job as core

ROOT = Path(__file__).resolve().parent.parent
CP003 = ROOT / "cp003_runner_state" / "b2job_1bd15f69d1f94598"
DEST = Path(__file__).resolve().parent / "cp004_emitted"
MOD = core.MOD


def emit_expr(op, args):
    a, b = args[:2]
    if op == "add": return f"(({a} + {b}) % {MOD}n)"
    if op == "sub": return f"(({a} + {MOD}n - {b}) % {MOD}n)"
    if op == "mul": return f"(({a} * {b}) % {MOD}n)"
    if op == "xor": return f"(({a} ^ {b}) % {MOD}n)"
    if op == "min": return f"({a} < {b} ? {a} : {b})"
    if op == "max": return f"({a} > {b} ? {a} : {b})"
    if op == "lt": return f"({a} < {b} ? 1n : 0n)"
    if op == "select": return f"({a} !== 0n ? {args[1]} : {args[2]})"
    raise ValueError(op)


def emit_source(graph, cases, expected):
    lines = ["'use strict';", "const crypto = require('node:crypto');", "function evaluate(x) {"]
    for node in graph["nodes"]:
        op = node["op"]
        if op == "const": expr = f"{node['value']}n"
        elif op == "input": expr = f"(BigInt(x[{node['index']}]) % {MOD}n)"
        else: expr = emit_expr(op, node["args"])
        lines.append(f"  const {node['id']} = {expr};")
    lines.append("  return [" + ", ".join(graph["outputs"]) + "].map(String);")
    lines.append("}")
    fixture = {"inputs": [[str(x) for x in row] for row in cases],
               "expected": [[str(x) for x in row] for row in expected]}
    lines.append("const fixture = " + json.dumps(fixture, separators=(",", ":")) + ";")
    lines += [
        "const sha = crypto.createHash('sha256');",
        "for (let i=0; i<fixture.inputs.length; i++) {",
        "  const got = evaluate(fixture.inputs[i]);",
        "  const truth = fixture.expected[i];",
        "  if (got.length !== truth.length || got.some((v,j)=>v!==truth[j])) {",
        "    console.error(JSON.stringify({failed_case:i, inputs:fixture.inputs[i], expected:truth, actual:got}));",
        "    process.exit(3);",
        "  }",
        "  sha.update(got.join(' ')+'\\n');",
        "}",
        "console.log(JSON.stringify({status:'PASS_SCOPED_JS_BIGINT', cases:fixture.inputs.length,",
        "  outputs:fixture.expected[0].length, stdout_equivalence_sha256:sha.digest('hex')}));",
    ]
    return "\n".join(lines) + "\n"


def main():
    original = json.loads((CP003 / "graphos_original.json").read_text(encoding="utf-8"))
    optimized = json.loads((CP003 / "graphos_optimized.json").read_text(encoding="utf-8"))
    core.graph_validate(original)
    core.graph_validate(optimized)
    rng = random.Random(core.SEED ^ 0x7F2C844)
    uint64 = (1 << 64) - 1
    boundary = [
        [0]*6, [MOD-1]*6, [MOD]*6, [MOD+1]*6,
        [uint64]*6, [1 << 63, 1 << 32, 0, MOD, MOD+1, MOD-1],
        [0, uint64, 1, MOD, 2*MOD, (1 << 63)-1],
    ]
    cases = boundary + [[rng.getrandbits(64) for _ in range(6)] for _ in range(993)]
    expected = [core.reference(original, inputs) for inputs in cases]
    source = emit_source(optimized, cases, expected)
    DEST.mkdir(parents=True, exist_ok=True)
    js_file = DEST / "generated_graphos_bigint.js"
    js_file.write_text(source, encoding="utf-8")
    manifest = {"schema":"brain2.cp004.trilanguage.v1", "job_language": "javascript",
                "cases": len(cases), "input_type":"uint64_decimal_strings", "expected_outputs":"original_ir_interpreter",
                "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                "source_path": str(js_file), "graphos_outputs": len(optimized["outputs"])}
    (DEST / "emission_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, sort_keys=True))


if __name__ == "__main__": main()
