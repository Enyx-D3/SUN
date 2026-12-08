# CP006 — Final-stop construction and verification
Same-thread verification passes, not independent agents. No worker acknowledgment or contribution seen in D1 readback.

- Forward: native CP009 `Printer.ingest`, `Printer.compare`, and `EvidenceVault.read` invoked via isolated worker. SUN package/page/hash validated before operation. Strict pixel comparison, exact replay of input PNGs and native overlay/receipt, separate immutable-page-bound receipt. Native donor files unmodified. User-supplied PNG provenance is not independently verified capture. No automatic screen rendering or editor UI wiring.
- Backward: stale page hashes, invalid page index, invalid PNG, mismatched dimensions, and imported/nonlocal package rejected; source page bytes unchanged. Functional and human verdict always unevaluated. CLI only, not a production endpoint.
- Red team found inherited SQLite connection leak: changed `sun.db()` into context-managed transaction with close in finally; ran inherited suites after fix. Resource warnings disappeared in new suite.
- 6/6 new integration tests; 10/10 CP005 and 14/14 targeted SUN checks; 29/29 native CP009 tests (same-author replay; 59 total checks across suites). Browser/physical Android not retested. No external publication.
- Source verifier: original CP005, exact UI Printer CP009 and Capsule CP009 ZIP retained; CRC checks and SHA-256 manifest. Complete UI Printer source tree compared byte-for-byte excluding new adapter; no native source mutation. Capsule recovered but not connected. Original root MASTER preserved.
- Second verifier: root D1 listed twice; D1.01 empty; no supporting output visible. A104, A009, A107 and A220 canonical subfolders contained specifications rather than runnable archives; expand search via historical lineage. No Double Delta claimed.

- Transfer verifier found three inherited tests regenerated example ZIPs; restored exact original example archive bytes before packaging. Only intended sun.py, README.md and MASTER.md changes remain among CP005 files.
