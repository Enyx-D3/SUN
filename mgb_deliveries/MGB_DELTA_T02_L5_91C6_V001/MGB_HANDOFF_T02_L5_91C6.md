# MGB T02_L5_91C6 — Lane 5 delta v001

Baseline: SUN CP008, SHA256 53b2a2bcf2f04f7c619dd792dd11b3065161e2deee043d186e69c6d5c2c25564. Claim file uploaded to D1 before construction; MASTER untouched.

## Delivered
- `mgb_maintenance_t02.py`: additive maintenance port, persistent accepted head, exact pinned pending proposals, reject/approve, CAS sequence/epoch, idempotent decisions, scoped revision and rollback, actual CP008 export gate, read-only source change detection using native GraphOS blast radius. It uses the recovered P1 Living .ASIF compatibility store for grouped WAL writes and segment flush, not a fabricated native store.
- `mgb_maintenance_checks_t02.py`: 15 new executable unittest cases against CP008.
- `donors/living_p1/asif/{living_store,asif_runtime}.py`: unmodified files from exact P1 donor archive.
- `upstream/`: exact original P1 donor and Tick CP007 connectivity patch (latter recovered, NOT executed or connected).
- `test-results.txt`, `inherited-focused-results.txt`, `donor-replay.txt`: newly executed logs. Contract and residual JSON in delta and separately uploaded.

## Recovery/provenance
- [A008 transactional authority](https://drive.google.com/file/d/1RQRndCCBDfnUkn85XCb_DgCAGJM8YnNo/view): canonical proposed CAS/epoch/rollback specification; not runtime.
- [A220 living editions](https://drive.google.com/file/d/1e4ftGv1_Cn1TQsevtDSBd9kSE6-gRggj/view): canonical proposed source-change/impact specification; not runtime.
- [P1 checkpoint](https://docs.google.com/document/d/1Zvp3G_NJZNdqDzF1uFMgJimCSz7IloNr0PkX4q5wIxY/edit), [P1 exact donor](https://drive.google.com/file/d/1kLXeYPE2xenVL-hhIhQDqq2CTAoNGIHo/view): SHA256 a74ff28149ad86f26809fcfcbf04d8b78e2727b894c5775a42f330be68360e21 matched Drive and checkpoint. Historical compatibility implementation, not production native database.
- [Tick CP007 patch](https://drive.google.com/file/d/1wVlgvDvKd3aHOABUo7bclGPAfT5ssyB9/view) SHA256 d4db0c73d9d69b914f56f872e8c39ab9afbc05b5279edc58889b8b7b1774acad; [release boundary](https://drive.google.com/file/d/1InbuwzsfILZBNAToJfE2wfmYydjFtI5d/view): heartbeat-only device credential, NOT task approval authorization. Do not bind heartbeat bearer to owner decisions.
- CP008 existing `sun.py`, `capsule_studio.py`, `capsule_bridge.py`, `donors/r1_graphos.py` reused without changes.

## Integration
Unzip this delta additively into a fresh CP008 directory (files relative to CP008 root; no baseline file overwritten). Execute `python -m unittest -v mgb_maintenance_checks_t02 cp008_checks` then `python focused_checks.py`. The donor suite can be rerun in a separate scratch extraction of `upstream/B2_ASIF_FINISHING_STRETCH_P1_V1.zip` using `python tests/p1_living_store_durability_test.py`.

Example in trusted local Python process with existing sun.DB: `m=Maintenance(Path('maintenance-state'),'project1'); m.initialize(root); p=m.stage_patch(root,0,'Title','Body','request1'); m.decide(p['id'],p['pin'],'approve'); data=m.export_current(p['candidate']); m.flush()`. `decide` must be called ONLY after explicit trusted owner decision, never on mere suggestion or remote heartbeat. Interface in contract JSON. No HTTP/JS routes added; Master Error Corrector should integrate approved owner actions and accepted export in coordination with Lane 4.

## Results
15/15 new tests, 5/5 inherited CP008 Capsule tests, 8 inherited focused checks, original P1 donor durability test script passed. Donor replay includes original bounded crash/restart tests (see actual log), not production durability. No visual quality or performance benchmark. Discovered donor malformed final WAL append issue: adapter rejects malformed tails before writing; no silent truncation. CAS tests thread-level; no formal multiprocess/platform qualification. Existing immutable CP008 and standalone legacy routes unchanged.

## Residuals
See `MGB_RESIDUAL_T02_L5_91C6.json`. No native shared Tick, automatic A220 regeneration, global accepted head enforcement, or external deployment. No independent verifier or Double Delta claim. Source archaeology: canonical D1/CP008, A008/A220, Living P1 exact checkpoint, Tick CP007 original and release; GitHub/historical conversation/Train 2 full recovery not completed. This is an actual construction delta, not a finished lane or release.
