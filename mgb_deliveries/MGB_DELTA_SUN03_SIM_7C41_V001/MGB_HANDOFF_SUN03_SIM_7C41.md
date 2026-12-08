# MGB HANDOFF — SUN03_SIM_7C41 V001

Lane 3 — Simulation and Manufacturing. **Scoped executable delta; lane not complete.** Baseline CP008, SHA256 `53b2a2bcf2f04f7c619dd792dd11b3065161e2deee043d186e69c6d5c2c25564`. Canonical MASTER untouched. Claim published before development. No other lane modified.

## Recovered and connected
- RuntimeX CP003 native core: actual job lifecycle around existing CP008 renderer; one observation, no in-flight jobs at completion. Ledger ephemeral, structural quality only.
- Native CP004 Codefactory optimizer + JS BigInt emitter: independent modulo-65521 oracle and actual recovered v0.4 Code Runner. All eight ops, 256 numeric fixtures, 8 outputs (2,048 checked values per execution); 12 nodes → 11. Repeated source and stable receipt identical. Separate callable, not integrated into SUN website flow.
- CP008 already supplied GraphOS backward ordering and workforce render batches. Retained and wrapped, not reinvented.

## Executed directive
Backward: approved endpoint → exact page obligations → source/provider sockets → bounded acceptance. Forward: existing renderer → actual member bytes → per-role and final hashes → scoped receipt. Mismatches yield typed BLOCK residuals; missing ledger yields explicit OPEN and local-only output. Integer pathway: validated IR → native optimize → independent oracle → native emitter → native runner → identity and output checks. No external deployment.

## Files and callable interfaces
New package `sun_mgb3/`: manufacturing.py, integer_factory.py, test_manufacturing.py, vendor/ (unchanged native source files plus namespace markers), evidence/ and upstream provenance. `integration/sun.py.patch` changes one import in CP008 `sun.manufacture`, downstream of approval. Exact callable inputs, outputs, bounds and replacement path: `MGB_CONTRACT_MANUFACTURING_SUN03_SIM_7C41.json`. Full residuals: `MGB_RESIDUAL_SUN03_SIM_7C41.json`.

## Reproduction / assembly
1. Verify CP008 ZIP hash. Extract CP008 separately. Extract this delta into its root. Apply `patch -p1 < integration/sun.py.patch` from that root. If another agent changed the same seam, integrate the import manually and preserve the approval gate; do not replace their file.
2. `python -m pytest -q sun_mgb3/test_manufacturing.py` (requires pytest; Codefactory requires Node and Linux user+net namespace supported by native runner). Run `python cp005_checks.py`, `python focused_checks.py`, `python red_team_checks.py`, `python cp006_checks.py`, `python cp008_checks.py`, `python capsule_bridge_checks.py`, `python visual_studio_checks.py` (visual native tests need their CP008 dependencies).
3. Existing `sun.manufacture` retains its exact approval check; do not expose direct adapter as a public authorization gate. Candidate hashes may differ from original CP008 because workforce receipt now contains manufacturing evidence. Within identical environment/input, repeated builds are stable. Retain original package IDs and old versions.
4. Adjacent agents may call `sun_mgb3.manufacturing.preflight`, `run`, or `sun_mgb3.integer_factory.manufacture` per contract. No claim that static renderer can implement dynamic behavior.

## Actual results
32/32 new pytest checks passed; 51/51 inherited checks across seven suites passed. Original initial failure (incorrect hand-calculated XOR expectation) and corrected result both included. Earlier receipt-envelope mismatch fixed at adapter; recovered source unchanged. Tested malformed schemas, invalid sockets, duplicate paths, missing provider, missing output, forged group receipt, size bounds, stale approval, state preservation, native ledger fallback, exact arithmetic and repeated execution. Native visual CP008 regressions passed (3); not a design-quality benchmark. Test time is not a speedup benchmark.

Evidence includes real static package and workforce receipt, exact fixture graph/cases, generated JavaScript, stable mathematical receipt, native runner receipt and logs. Native runner is INTERNAL_TRUSTED_ONLY (network namespace, host filesystem visible), not a hostile-code sandbox. No independent reviewer claimed.

## Provenance / search boundary
- SUN CP008 — SHA256 `53b2a2bcf2f04f7c619dd792dd11b3065161e2deee043d186e69c6d5c2c25564` — [original](https://drive.google.com/file/d/13ZYxs2iW3QUFo47DKsLq2KS_yCIjP_yo/view) — immutable baseline, local workforce/compiler/GraphOS and approval seam
- RuntimeX CP003 — SHA256 `7571b30461928e8c59afd88ffe2f73576c6b8552df7ff0aec1069bc6072efc0c` — [original](https://drive.google.com/file/d/1SskWFtwmgAmSes1p7t65W1U82KL17l5n/view) — unchanged core.py and __init__.py, actual ephemeral job ledger
- GraphOS Seren7 Codefactory CP004 — SHA256 `4efbc4ad8213e190f0b2ad5f0799effdcfcd9bbe93741ee02a51a3228452f9fd` — [original](https://drive.google.com/file/d/1XSh1erQvUIDP1eijxSit7pCPG_OA9j81/view) — unchanged CP003 optimizer/reference and CP004 JS emitter
- Brain2 Code Runner v0.4.0 — SHA256 `32dfdb4eb6a342bb3eb6c57435c736eb907c0f6f417ba1979a6eaa8771e00e9e` — CP008 `donors/brain2_inhouse_code_runner_v0_4_0.zip` — unchanged runner, policy and receipts

Original archives remain in their existing Drive locations, unmodified. Exact needed donor source included with pinned hashes; unrelated historical state and large RuntimeX archive not duplicated. Archaeology reached D1, Alphabet, Train2, R3-09, A107/A204, historical conversation and internal GitHub donor archive tree; no external GitHub search or Double Delta claim. Native Stress Lab V1/V2, universal simulator, universal autocorrect, general component synthesis, persistent RuntimeX coordination and full product integration remain open. See residual register.
