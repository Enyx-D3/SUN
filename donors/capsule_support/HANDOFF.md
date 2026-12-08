# MGB–D1–SUN · Supporting workforce · Final stop

Status: bounded Capsule bridge delivered; lead integration pending. Baseline: CP005. Lead ignition: https://drive.google.com/file/d/1VNizc5SWwXFjwFUli7SHhTVTUrx47V3H/view .

## Ownership and scope
Supporting thread owns Capsule/playback bridge per ignition; lead owns UI Printer and final source assembly. No changes to CP005 or lead files. No independent third-party verification implied.

## Backward endpoint obligations
- Preserve exact approved package member bytes, manifest, graph, and workforce receipts.
- Bind export to original ZIP SHA256; bind read to separately trusted index SHA256 and per-member SHA256. Receipt authenticates only relative to trusted digest; it is not a signature or permission grant.
- Selected member replay through donor readRange, no execution of HTML, no HTTP services. Revision export does not mutate parent.
- Reject unsupported archive layouts and budgets. Do not confuse experimental B2-ASIF-SUITCASE/0.1 with CP064 ASIF or physical storage.

## Actual donor
B2 Capsule CP009 original https://drive.google.com/file/d/1Us0vkroFU2azyjkBl2TyV-RifbXkZ7eW/view ; original SHA256 519d74a18dcc16900a513a6ca35ef014eee6f2557a00204fb7e07500697e4697. `capsule_native.cjs` extracts original pure path, extent, parseEnvelope, readRange and FNV functions, with module wrapper; no donor UI/network invocation. `capsule_export.py` translates bounded CP005 ZIP to suitcase; `replay.cjs` applies pinned index + SHA256 checks on native replay. Original donor included for lineage. `dashboard.asif`, `editorial.asif` and receipt files demonstrate exports. `checks.py` uses CP005 baseline in /mnt/data/SUN_CP005; change BASE to local extracted baseline if needed. `results.txt` holds executed results. To produce a suitcase, run `python capsule_export.py input.zip output.asif`; pin the trusted_index_sha256 from trusted output separately; `node replay.cjs output.asif <trusted_index_sha256> [member]`.

## Execution
11/11 same-author focused checks passed: three full package replays, three selected page replays, wrong-index rejection, changed-data rejection after refreshed FNV, parent and child revision replay, parent unchanged. Additional actual CP005 manufacture of 1,000 synthetic source pages produced 4,750,852 raw member bytes; Capsule selected-page replay passed for pages/p0500.html (2,240 bytes). The whole suitcase is parsed in memory; native parser checks raw extents up front. This is not proof of sublinear load, full 1,000-page replay, or memory/latency gains. Earlier attempt to use a pre-existing reader-1000.zip found no such file; regenerated via real CP005 manufacturing instead. No mobile/browser acceptance or integrated live UI claimed.

## Lead integration socket
Input: approved CP005 package ZIP bytes (lead must establish approval and project authority). Output: suitcase bytes + trusted index SHA256; native replay selected path -> checked byte receipt. Add optional offline export action behind current approved-package lookup, preserve original ZIP export and CP064 store. Do not automatically open imported active content. Do not replace canonical package store. Distinct formats remain separate. No changes to root MASTER until lead merges.

## Open residuals
6 MiB raw total including integrity index; 4 MiB member limit; static UTF-8-only members; full in-memory parsing; no native browser player wiring; no multimedia or physical Android qualification. Need lead decision on partitioned content stores and integration; native A104/R1, A111, A009/A202, Codefactory, Stress Labs and B2Build still need recovery/binding beyond prior baseline. Final stop concludes this supporting pass, not entire D1 mission. No further automatic train stop scheduled.
