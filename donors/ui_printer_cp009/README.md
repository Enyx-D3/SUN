# Brain2 UI Printer CP009 — Local Editing Carriage + Direct `.ASIF` Evidence

**Type:** additive checkpoint for Software Train / Carriage 04 UI Printer, paired with B2 LiveLab CP004 (not an Android APK). The CP007 and CP008 originals are preserved in `upstream/UPSTREAM_CP008_ORIGINAL.zip` and in Google Drive. CP009 does not modify their authoritative releases.

## Start

Requires Python 3.11+ and Pillow (`python -m pip install pillow`). Uses only Python standard library, Pillow, and the recovered `.ASIF` CP064 source modules bundled under `vendor/` (the same engines included in LiveLab CP004). No external CDN, editor server, or cloud image upload is necessary.

```bash
unzip B2_UI_PRINTER_CP009_INTEGRATED_EDITOR_ASIF.zip
cd B2_UI_PRINTER_CP009
python -m unittest -q test_cp008 test_cp009 test_shared_store
python printer_server.py --data ./workspace --port 8770
# open http://127.0.0.1:8770/
```

To store screenshot evidence into the **same existing** `.ASIF` database and sparse 1,500 TB *logical mapping* as LiveLab CP004:

```bash
python printer_server.py --data ./workspace --port 8770 \
  --asif-root /path/to/B2_LiveLab_CP004/rootfs/work/lab \
  --livelab http://127.0.0.1:8765
```

Point `--asif-root` at the **directory that contains the existing `asif/` store**, not at the `asif/` directory itself. Without that flag, a separate local `.ASIF` store is created under `workspace/asif_lab/asif`; this is also canonical CP064 storage, just not shared with LiveLab.

## Operator experience

1. Open `http://127.0.0.1:8770/`, capture a localhost page or upload a PNG.
2. Click **Edit locally → .ASIF**. A same-origin editor page opens in a new tab; no downloading/reimporting PNG files.
3. Use brush, eraser, rectangle, line, arrow, text, undo/redo, flip or rotate. Enter an operator note.
4. Click **Save to .ASIF & compare**. The server persists the new PNG using the existing canonical `.ASIF` CP064 object store, verifies exact byte replay, computes a baseline-to-edit pixel difference when dimensions match, and stores both the red overlay and the comparison receipt in `.ASIF`. It also preserves a separate editor journal and the source screenshot.
5. The dashboard receives the saved image through a same-origin BroadcastChannel and selects it as the observed image for comparison. If popup/blocking prevents the channel, reload the dashboard; the evidence remains in the store.
6. Source audit: `/api/edits` lists latest edits; `/api/health` identifies LOCAL vs SHARED `.ASIF`. Source image `name` is not overwritten and modified pixels are never silently promoted as functional QA success. Human review remains separate.

If a rotation changes image dimensions, the edit is still saved but strict pixel comparison explicitly returns `NOT_COMPARABLE_DIMENSIONS`. It is not considered a pass.

## Evidence & security

- Real `.ASIF` CP064 byte objects, source metadata, sparse logical addresses and 3-repeat `ASIF_EXACT_RANGE_REPLAY` benchmarks via the recovered LiveLab code; never a substitute codec or invented capacity.
- Screenshot, overlay, compare receipt and editor journal persist into `.ASIF`; storage re-open and source immutability are regression tested.
- Local-loopback-only service; state-changing endpoints require a process token. Do not expose to the public internet or treat this as multi-user authentication.
- Image uploads are size/dimension constrained; base64 payload bounded; PNG signatures and contents validated.
- No automatic network publishing or external image transfer.
- Optional [Pikado](https://github.com/koneb71/pikado), MIT browser editor, remains a separately documented upstream option. **Pikado itself is not bundled in CP009**: the sandbox blocked retrieving its complete source/built release. This checkpoint includes a functional, original lightweight local pixel editor instead. Do not call the editor Pikado or claim PSD/layer compatibility.

## Tests and limits

- CP007 original tests: 21/21 passed independently.
- CP008 carried-forward HTTP tests: 12/12 passed.
- CP009 new endpoint/`.ASIF` tests: 16/16 passed.
- Shared `.ASIF` reopen test: 1/1 passed.
- **Total: 50 Python tests.** HTML inline scripts additionally syntax-checked with Node; this is *not* a full browser interactivity test.
- Managed Chromium in the execution environment timed out during actual screenshot browsing; end-to-end human visual/browser acceptance is still **OPEN**.
- No measured Android APK size, browser resident memory ceiling, or automatically traced tap-to-pixel latency is claimed. The package is a tiny Linux-side addon paired with the existing TinyLinux LiveLab runtime.
- External Drive authenticated watch/push is not part of this checkpoint; this archive can be uploaded as a permanent versioned recovery point.

## Files

`UI_PRINTER_LIVELAB.html` (consolidated dashboard), `B2_LOCAL_EDITOR.html` (actual local tool), `printer_server.py` (loopback API), `asif_bridge.py`, `train_timecard.py`, `vendor/` (recovered canonical CP064 storage modules), `test_cp008.py`, `test_cp009.py`, `test_shared_store.py`, `catalog_snapshot.json` (labeled snapshot), and `upstream/UPSTREAM_CP008_ORIGINAL.zip`.
