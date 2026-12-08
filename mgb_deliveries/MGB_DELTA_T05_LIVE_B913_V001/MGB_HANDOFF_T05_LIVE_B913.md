# MGB HANDOFF — T05_LIVE_B913 V001

## Baseline and integration decision
SUN CP008 SHA-256 `53b2a2bcf2f04f7c619dd792dd11b3065161e2deee043d186e69c6d5c2c25564` verified against Drive. Lane 5 maintenance boundary, no canonical MASTER or baseline files modified. Claim already published. Native CP064 PagedObjects and federation.Store reused from CP008 donor. A008/A220/Tick decision authority is an explicitly provisional local implementation, not original native services. No external deployment.

## Added files
- `maintenance_t05.py`: 251 lines, additive callable module, uses CP008 `sun`, `capsule_studio`, `compiler`, `graph_bridge`, `asif_bridge`; no third-party installation added.
- `maintenance_t05_checks.py`: 21 executable unittest cases; `verification/initial-failure.txt`, `verification/final-results.txt`, `verification/cp008-regression.txt`.
- `MGB_CONTRACT_MAINTENANCE_T05_LIVE_B913.json`, `MGB_RESIDUAL_T05_LIVE_B913.json`; donor archive `archaeology/Brain2_Tick_ASIF_CP007_B2D_CONNECTIVITY_PATCH.zip` is recovered original source, **not attached** to control path.

## Actual connected path
CP008 exact approved root → `Maintenance.initialize` → native CP064 content-addressed archive of every indexed member + package root → `propose_patch` (CP008 `sun.patch_page`) / `propose_refresh` / `propose_rollback` → exact Tick → `decide` recomputes structural gate, stages and verifies native archive, reserves SQLite write lock, pins package and approved source bytes and checks original plan receipt → atomically writes revision approval + accepted head + generation history + decision receipt. Repeated approval returns same receipt. Stale generation or revoked epoch cannot advance state. No automatic approval or publication. `recover_member` replays exact bytes from native historical manifest even if the CP008 member is damaged. Rollback is an approved new generation pointing to an older accepted same-project package; not history deletion.

## Callable interface and how to integrate
Copy only the two Python files into the CP008 root (or merged successor), preserving inherited donors; use `python -m unittest maintenance_t05_checks -v`. Standard Python and existing donor dependencies. See JSON contract for all callable signatures. Set `sun.DB` to the existing local state path. Example:
```python
from maintenance_t05 import Maintenance
m = Maintenance()
m.initialize('project1', approved_package_key)
t = m.propose_patch('project1', 0, 'New title', 'New body')
# Present t to authenticated owner. Call only after exact explicit decision:
receipt = m.decide(t['id'], t['candidate'], 'approve')
page_bytes = m.recover_member('project1', page_path)
```
The explicit trusted caller must authenticate owner, gate and project access. Do not wire existing CP008 `/patch` or `/revision-approve` directly to accepted maintenance head; replace promotion flow with this socket. Existing routes remain unchanged and can still approve a non-head revision outside this local authority. Master must resolve that bypass at integration. Native archive path derives from `sun.DB`: sibling `<db-name>.maintenance-asif`. No test state shipped. Use `pending` for UI Tick list; `detect_changes` accepts full observed name→bytes inventory and returns direct page hints, not a complete semantic impact graph. Rebrief and reapprove fresh manufacture first when source bytes change, then propose refresh. A separately authenticated independent A101 gate and production Tick adapter remain required.

## Executed evidence
- Initial 13 cases: 9 errors, traced to in-memory GraphOS tuple vs persisted JSON list comparison, not incorrect bytes. Fixed with canonical JSON normalization; subsequent 13/13 passed.
- Expanded 18/18 passed; final 21/21 passed in 4.569 s (local fixture runtime only, no performance claim). Includes no premature approval, exact archive replay and reopening, independent archive replay after CP008 member corruption, wrong archive root, native corruption, missing native provider, scope across multiple pages, concurrent proposals, stale/revoked decisions, replay, source add/remove/modify, fresh refresh, rollback, cross-project rejection, receipt conflict and injected local member tampering after archive stage.
- Inherited suites: 19 unittest cases passed in 8.135 s, CP005 10/10 script checks and 8 focused script checks printed PASS. No physical Android or production, visual quality or independent certification claimed. Earlier baseline logs not counted as current tests.

## Archaeology and provenance
- [CP008](https://drive.google.com/file/d/13ZYxs2iW3QUFo47DKsLq2KS_yCIjP_yo/view), [MASTER](https://drive.google.com/file/d/189JR4m2SP78HKgozg7ekFK-DFTVBHZGL/view). CP008 donor upstream `B2_UI_PRINTER_CP009_INTEGRATED_EDITOR_ASIF.zip`, SHA256 `7aedcf14e819e9f6b993b1678e22829f6d41d760dc18f03ea6509d89d68ac4e7`; actual inherited `donors/printer/vendor/asifdb/paged.py` SHA256 `12eab4371817fc557e600e89c4dfd62ae480275fd5babcc23e9eddfe3ab84844`, `federation/store.py` SHA256 `a7b0ae507658f911fa18245a7bb895eadeaf431d2dd161f4654fc8dd1db1607a`.
- [A008](https://drive.google.com/file/d/1RQRndCCBDfnUkn85XCb_DgCAGJM8YnNo/view): CAS, epochs, read/write sets, append-only authority; [A220](https://drive.google.com/file/d/1e4ftGv1_Cn1TQsevtDSBd9kSE6-gRggj/view): change/impact/candidate/lineage; requirements not runnable donor.
- [P1 Living Store checkpoint](https://docs.google.com/document/d/1Zvp3G_NJZNdqDzF1uFMgJimCSz7IloNr0PkX4q5wIxY/edit): historical process-local WAL and immutable segment implementation, not production DB. Exact [P1 archive](https://drive.google.com/file/d/1kLXeYPE2xenVL-hhIhQDqq2CTAoNGIHo/view) metadata confirms SHA256 `a74ff28149ad86f26809fcfcbf04d8b78e2727b894c5775a42f330be68360e21`; bytes not materialized this pass (shared-drive path not located).
- [Tick CP007 patch](https://drive.google.com/file/d/1wVlgvDvKd3aHOABUo7bclGPAfT5ssyB9/view): exact local SHA256 `d4db0c73d9d69b914f56f872e8c39ab9afbc05b5279edc58889b8b7b1774acad`; device enrollment/connectivity and team UI, not verified owner-maintenance decision transport. [B2Build S07](https://drive.google.com/file/d/1qD0Y3E8iz8BrRvbE0l8gtRSPICGnxrkY/view) historical separate sender/receiver design handoff, no production interoperability. GitHub repository search scoped to Enyx-D3 for asif/tick/B2Build/living returned no matches through connector; not proof repos absent. Prior conversation and source-map recovery retained distinction between DataBox snapshot and live database. No Double Delta.

## Remaining residuals
See JSON. Same-process gate is not independent A101; no native B2Build/Tick authentication or live monitoring, no P1 native Living Store attachment; source refresh uses full fresh manufacture rather than incremental semantic regeneration; native byte archive and SQLite authority staged separately, not a distributed atomic transaction; crash/power-loss and multi-host writes unqualified. Legacy CP008 approval routes and local trusted caller can bypass maintenance service; master integration must close that seam. No all-lanes completion claim. No independent agents launched by this thread.
