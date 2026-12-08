# SUN CP007 — MGB reconciliation

Status: merged and locally tested; not production complete. Both CP006 contributions and the later integration patch are preserved intact under upstream/. The lead's earlier missing-support disposition is superseded by the delivered support archive, handoff and patch. Advice from Claude.md was read from the canonical folder, not treated as independent certification.

## Inputs
- Lead CP006: https://drive.google.com/file/d/1eeq9g5f3so5K8NGSjsl6rK_SCY5HqeAs/view ; SHA256 855e3697c4e7857eadd5da4e1c2cb18f3320ff4fee989df830f1e2aa9c1dbf03
- Supporting final: https://drive.google.com/file/d/1GkQgqTUwz9IJqMJNWG3G5LL3YFoVA3Qx/view ; SHA256 226a08aeb4a6f6fe8b727e7608bb363782bfce021f6363f09bf72d78e628b0a0
- Integration patch: https://drive.google.com/file/d/1jsXhgYA2_YwHODqjPQK3rQKFOl6N6n71/view
- Advice: https://drive.google.com/file/d/1r8ZjlESDymDy00RrYk_jM6REv6cb73oh/view

The shared donor HTML matches exactly (SHA256 519d74a18dcc16900a513a6ca35ef014eee6f2557a00204fb7e07500697e4697); three original support scripts match the integration patch byte-for-byte. The support checks accept the baseline path via argv and were run against the merged tree without editing the script. Tests ran in a disposable copy, preserving checkpoint example bytes.

## Executed once on merged tree
- focused_checks.py: 8 PASS lines, exit 0
- red_team_checks.py: 14/14
- cp005_checks.py: 10/10
- cp006_checks.py: 6/6
- capsule_bridge_checks.py: 5/5
- donors/capsule_support/checks.py: 11 PASS lines, exit 0
54 observed passing checks across six suites; overlapping checks not unique coverage. Logs in verification/cp007-*.log. No additional browser, physical mobile, donor test suite or independent acceptance run.

## Authority and scope
The optional CLI accepts only original locally manufactured approved package keys; validates exact brief, endpoint and package/member identity; exports a byte snapshot; verifies native Capsule replay with a separately trusted index digest. This is not a signature, permission grant or security boundary against local database administrators. No changes to canonical ZIP export, CP064 ASIF store, existing UI, or visual evidence lane. Imported packages and revisions rejected by the CLI even though the lower-level converter can translate revision ZIP bytes in controlled fixtures. Existing raw budget 6 MiB including index, 4 MiB member limit, UTF-8 only, full in-memory parse. Native browser wiring, revision-specific approval, partitioning, binary/multimedia and mobile acceptance remain open. UI Printer CP009 is screenshot evidence comparison/editor, not native visual generation.

## Owner decisions not assumed
Keep Capsule optional until approved as default; preserve bounded cap and do not invent partitioned stores. Silent R1 CP008/009 and Visual Generator CP002 remain separate archaeology leads, not verified integration. No Double Delta or production certification.
