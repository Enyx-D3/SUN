# SUN MGB T04_VPLAY_8C42 — V001 handoff
Baseline: [SUN CP008](https://drive.google.com/file/d/13ZYxs2iW3QUFo47DKsLq2KS_yCIjP_yo/view), SHA256 `53b2a2bcf2f04f7c619dd792dd11b3065161e2deee043d186e69c6d5c2c25564`. Claim 19Ykg_Ua9VKyYceljxYMsUwYqYGl148Nt. Lane 4 sub-lane partitioned native Capsule playback. Additive only; no shared MASTER or existing code modified.

## Executable delivery
Copy four root Python files in this delta to extracted CP008 root. Existing CP008 donor dependencies unchanged. Python 3.13.5 and Node 22.16.0 executed; player tests need Playwright + Chromium. New format `sun.capsule.partition/1` wraps native B2-ASIF-SUITCASE/0.1; not CP064 ASIF. Full inner replay verifies each partition at creation. Pinned outer index maps exact original manifest and members (payload/ prefix inside native envelope). Metadata-only partition has synthetic transport anchor, excluded from original member map. No other package content is executed. Original source ZIP hash binds export snapshot, not a stable deterministic ZIP build across different timestamps.

## Integrate
```sh
python capsule_partition_t04.py create PACKAGE_KEY output.zip --state /path/to/sun-state.sqlite3
python capsule_partition_t04.py index output.zip TRUSTED_INDEX_SHA256
python capsule_partition_t04.py page output.zip TRUSTED_INDEX_SHA256 0 selected.html
python capsule_partition_player_t04.py output.zip TRUSTED_INDEX_SHA256
python capsule_partition_t04_checks.py
python capsule_partition_player_t04_checks.py
python cp008_checks.py
```
Use returned pin from trusted receipt, separately from ZIP. Launch player locally on 127.0.0.1:8766, then explicitly click Play. No default format or external deployment change. Current CP008 studio stays intact. Integrator can wire a new explicit partition export option and reuse `create`, `page`, `index`; do not replace native single-Capsule export automatically. Exact signatures and limit/error boundaries in `MGB_CONTRACT_PARTITIONED_CAPSULE_T04_VPLAY_8C42.json`. Preserve authorization in `capsule_studio.authorized_zip`.

## Evidence and execution
Actual manufactured 9-page approved reader: 7,265,486 raw bytes, 14 original members, 2 native partitions. Original donor rejects unpartitioned stored ZIP at six MiB. Final run 9,699,990-byte bundle, 1.965 s creation, selected page 802,220 bytes in 0.278 s. Instrumented ZIP reads index + exactly one partition. All original members verified byte-for-byte. 11 partition tests, 2 player tests, 5 CP008 regression tests passed; test durations and environment in logs. Initial direct Chromium localhost navigation blocked by administrator; both viewport subtests failed; preserved log, replaced with independent offline browser controls/render checks and real HTTP route checks. Not full browser/mobile certification. No claim of performance on phone or production native storage.

## Source archaeology
- Canonical [MASTER CP008](https://drive.google.com/file/d/10LmE16wtdA-HeEzlvapAAvhMZcnxApP3/view), baseline ARCHAEOLOGY.md, previous Capsule support HANDOFF, exact native CP009 archive and HTML verified. Native CP009 README warns A01/A02 storage release failures; no changes to donor.
- Drive angular searches: B2 Capsule, ASIF Magnetic Renderer, Visual Taste Lab. Related [CP008 elastic worker routing](https://docs.google.com/document/d/1h_IO7hgHM5oOazzP2Nk8HTWowbL8yAJdIrp7cqB1kVg/edit) and [magnetic renderer reference](https://drive.google.com/file/d/1D8BR5CfUe8o5ENpOhO9ydw-5PKkoHF6T/view) discovered by metadata only; not falsely claimed attached. Historical conversation recovered white opening/sun/explicit Play requirements. No complete recursive archaeology or Double Delta.

## Added files and SHA256
- `capsule_partition_t04.py` `c5785f6c2b654bdd73a88dca6b6f4cc993b587ecc4620f5fc87c50a700e93302`
- `capsule_partition_t04_checks.py` `07f86e54bdea132ede56007340e60b8b67870750f5b3f159242fb3b18dd4d02f`
- `capsule_partition_player_t04.py` `a3c3bd4367c878b477a5372b59f6890ee001af8b69f2a382cc998b9f7747118f`
- `capsule_partition_player_t04_checks.py` `7ca380f925f143459e6931f8c4c45a9499f5b4f6ddab0e1c5c74eb4c1a338562`

## Residuals
See `MGB_RESIDUAL_T04_VPLAY_8C42.json`. Lane remains open beyond the tested partition adapter. No MASTER edits, no other agent contribution overwritten.
