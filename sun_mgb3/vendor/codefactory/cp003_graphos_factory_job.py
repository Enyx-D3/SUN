"""Trusted Brain2 runner job: build and verify a real dual-language GraphOS project."""
import hashlib
import json
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

MOD, SEED, SIZE, CASES = 65521, 7112026, 2400, 720
OPS = ("add", "sub", "mul", "xor", "min", "max", "lt", "select")


def operation(op, a):
    if op == "add": return (a[0] + a[1]) % MOD
    if op == "sub": return (a[0] - a[1]) % MOD
    if op == "mul": return (a[0] * a[1]) % MOD
    if op == "xor": return (a[0] ^ a[1]) % MOD
    if op == "min": return min(a)
    if op == "max": return max(a)
    if op == "lt": return int(a[0] < a[1])
    if op == "select": return a[1] if a[0] else a[2]
    raise ValueError(op)


def graph_create():
    rng = random.Random(SEED)
    graph = [{"id": f"c{i}", "op": "const", "value": x} for i, x in enumerate((0, 1, 2, 65520))]
    graph += [{"id": f"x{i}", "op": "input", "index": i} for i in range(6)]
    ids = [v["id"] for v in graph]
    spine, checkpoints = "x0", []
    for i in range(SIZE):
        op = OPS[rng.randrange(len(OPS))]
        args = [spine if i % 5 else rng.choice(ids), rng.choice(ids)]
        if op == "select": args.append(rng.choice(ids))
        ident = f"g{i:05d}"
        graph.append({"id": ident, "op": op, "args": args})
        ids.append(ident)
        if i % 11: spine = ident
        if i % 59 == 0: checkpoints.append(spine)
        if i % 13 == 0:
            ident = f"d{i:05d}"
            graph.append({"id": ident, "op": op, "args": args})
            ids.append(ident)
    return {"schema": "brain2.graphos.ir.v1", "nodes": graph, "outputs": [spine] + checkpoints[::3]}


def graph_validate(graph):
    seen = set()
    for node in graph["nodes"]:
        if node["id"] in seen: raise ValueError("duplicate id")
        if node["op"] not in ("const", "input"):
            if any(a not in seen for a in node["args"]): raise ValueError("forward reference or cycle")
        seen.add(node["id"])
    if any(o not in seen for o in graph["outputs"]): raise ValueError("unknown output")


def reference(graph, xs):
    """Unoptimized original-IR interpreter, independent of either generated backend."""
    vals = {}
    for n in graph["nodes"]:
        op = n["op"]
        if op == "const": v = n["value"]
        elif op == "input": v = xs[n["index"]] % MOD
        else: v = operation(op, [vals[x] for x in n["args"]])
        vals[n["id"]] = v
    return [vals[o] for o in graph["outputs"]]


def optimize(graph):
    aliases, interned, nodes, consts = {}, {}, [], {}
    def intern(op, args=(), value=None, index=None):
        args = tuple(sorted(args)) if op in {"add", "mul", "min", "max", "xor"} else tuple(args)
        key = (op, args, value, index)
        if key in interned: return interned[key]
        ident = f"v{len(nodes):05d}"
        row = {"id": ident, "op": op}
        if op == "const": row["value"] = value; consts[ident] = value
        elif op == "input": row["index"] = index
        else: row["args"] = list(args)
        interned[key] = ident; nodes.append(row)
        return ident
    for n in graph["nodes"]:
        op = n["op"]
        if op == "const": new = intern(op, value=n["value"])
        elif op == "input": new = intern(op, index=n["index"])
        else:
            args = [aliases[x] for x in n["args"]]
            v = [consts.get(a) for a in args]
            if all(x is not None for x in v): new = intern("const", value=operation(op, v))
            elif op == "select" and v[0] is not None: new = args[1] if v[0] else args[2]
            elif op == "select" and args[1] == args[2]: new = args[1]
            elif op in ("min", "max", "xor", "sub", "lt") and args[0] == args[1]:
                new = args[0] if op in ("min", "max") else intern("const", value=0)
            elif op in ("add", "sub", "xor") and v[1] == 0: new = args[0]
            elif op == "add" and v[0] == 0: new = args[1]
            elif op == "mul" and 0 in v: new = intern("const", value=0)
            elif op == "mul" and v[0] == 1: new = args[1]
            elif op == "mul" and v[1] == 1: new = args[0]
            else: new = intern(op, args=args)
        aliases[n["id"]] = new
    roots = [aliases[o] for o in graph["outputs"]]
    lookup = {n["id"]: n for n in nodes}
    live, pending = set(roots), roots[:]
    while pending:
        for arg in lookup[pending.pop()].get("args", []):
            if arg not in live: live.add(arg); pending.append(arg)
    return {"schema": graph["schema"], "nodes": [n for n in nodes if n["id"] in live], "outputs": roots}


def expression(op, a, lang):
    x, y = a[:2]
    if op == "add": return f"({x} + {y}) % {MOD}"
    if op == "sub": return f"({x} + {MOD} - {y}) % {MOD}"
    if op == "mul": return f"({x} * {y}) % {MOD}"
    if op == "xor": return f"({x} ^ {y}) % {MOD}"
    if op in ("min", "max"):
        return f"{'' if lang == 'python' else 'std::'}{op}({x}, {y})"
    if op == "lt": return f"int({x} < {y})" if lang == "python" else f"({x} < {y} ? 1ULL : 0ULL)"
    if op == "select":
        return f"({a[1]} if {x} else {a[2]})" if lang == "python" else f"({x} ? {a[1]} : {a[2]})"
    raise ValueError(op)


def generate(graph, lang, path):
    if lang == "python":
        lines = ["import sys", "def evaluate(x):"]
        prefix, suffix = "    ", ""
    else:
        lines = ["#include <algorithm>", "#include <iostream>", "#include <vector>",
                 "using U = unsigned long long;", "std::vector<U> evaluate(const std::vector<U>& x) {"]
        prefix, suffix = "    const U ", ";"
    for n in graph["nodes"]:
        if n["op"] == "const": rhs = str(n["value"])
        elif n["op"] == "input": rhs = f"x[{n['index']}] % {MOD}"
        else: rhs = expression(n["op"], n["args"], lang)
        lines.append(f"{prefix}{n['id']} = {rhs}{suffix}")
    if lang == "python":
        lines += ["    return [" + ", ".join(graph["outputs"]) + "]",
                  "if __name__ == '__main__':", "    for line in sys.stdin:",
                  "        if line.strip():", "            print(*evaluate([int(y) for y in line.split()]))"]
    else:
        lines += ["    return {" + ", ".join(graph["outputs"]) + "};", "}",
                  "int main() {", "    std::vector<U> x(6);",
                  "    while (std::cin >> x[0] >> x[1] >> x[2] >> x[3] >> x[4] >> x[5]) {",
                  "        auto y = evaluate(x);",
                  "        for (size_t i=0; i<y.size(); ++i) std::cout << (i ? \" \" : \"\") << y[i];",
                  "        std::cout << '\\n';", "    }", "}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_and_compare(cmd, data, truth, label):
    start = time.monotonic()
    result = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=65)
    if result.returncode != 0:
        raise RuntimeError(f"{label}: process failed: {result.stderr[-3000:]!r}")
    lines = result.stdout.splitlines()
    if len(lines) != len(truth): raise RuntimeError(f"{label} returned {len(lines)} rows, expected {len(truth)}")
    for i, line in enumerate(lines):
        got = [int(s) for s in line.split()]
        if got != truth[i]:
            raise RuntimeError(f"{label} case {i} actual={got} independent_expected={truth[i]}")
    return {"pass": len(truth), "seconds": round(time.monotonic() - start, 4),
            "stdout_sha256": hashlib.sha256(result.stdout).hexdigest()}


def main():
    start = time.monotonic()
    cwd = Path.cwd()
    original = graph_create()
    graph_validate(original)
    cleaned = optimize(original)
    graph_validate(cleaned)
    for filename, data in (("graphos_original.json", original), ("graphos_optimized.json", cleaned)):
        (cwd / filename).write_text(json.dumps(data, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    generate(cleaned, "python", cwd / "generated.py")
    generate(cleaned, "cpp", cwd / "generated.cpp")
    compiler = shutil.which("g++")
    if not compiler: raise RuntimeError("g++ unavailable")
    compiled = subprocess.run([compiler, "-O2", "-std=c++17", "-Wall", "-Wextra", "generated.cpp", "-o", "generated_cpp"],
                              cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=65)
    if compiled.returncode: raise RuntimeError("C++ compilation failed: " + compiled.stderr[-2500:].decode(errors="replace"))
    rng = random.Random(SEED ^ 0xB2C0DE)
    cases = [[0] * 6, [MOD - 1] * 6, [0, 1, 2, 3, 4, 5], [MOD-1, 0, MOD-1, 0, MOD-1, 0]]
    cases += [[rng.randrange(MOD) for _ in range(6)] for _ in range(CASES-len(cases))]
    t = time.monotonic()
    truth = [reference(original, xs) for xs in cases]
    reference_seconds = time.monotonic() - t
    stdin = "".join(" ".join(map(str, xs)) + "\n" for xs in cases).encode("utf-8")
    native = run_and_compare([str(cwd / "generated_cpp")], stdin, truth, "native_cpp")
    py = run_and_compare([sys.executable, "-I", str(cwd / "generated.py")], stdin, truth, "generated_python")
    if py["stdout_sha256"] != native["stdout_sha256"]:
        raise RuntimeError("byte parity failed")
    files = ("graphos_original.json", "graphos_optimized.json", "generated.py", "generated.cpp", "generated_cpp")
    manifest = {"status": "PASS_SCOPED_DUAL_LANGUAGE", "seed": SEED, "cases": len(cases),
                "raw_nodes": len(original["nodes"]), "optimized_nodes": len(cleaned["nodes"]),
                "outputs": len(cleaned["outputs"]), "reference_seconds": round(reference_seconds, 4),
                "native_cpp": native, "generated_python": py, "wall_seconds": round(time.monotonic()-start, 4),
                "source_sha256": {name: hashlib.sha256((cwd/name).read_bytes()).hexdigest() for name in files}}
    (cwd / "cp003_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(manifest, sort_keys=True))


if __name__ == "__main__": main()
