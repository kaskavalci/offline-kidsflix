# Catalog and printables

**Date:** 2026-05-06  
**Author:** Composer (Cursor Agent)

## Purpose

Python tools in `tools/` build **printable HTML** (QR and/or Code 128), copy **grid images**, emit **per-bundle `manifest.json`**, and optionally merge everything into a single **`out/manifest.json`** for the CoreELEC daemon.

## Outputs

Typical generated artifacts (exact filenames depend on flags):

- Printable HTML under `out/` or a bundle directory you choose.
- **Combined catalog:** `out/manifest.json` — merged when you run `generate_printable.py` or `run_printable_pdf.py` unless you pass `--no-repo-manifest`. To rebuild only from existing print bundles:  
  `tools/.venv/bin/python3 tools/publish_combined_manifest.py`
- Per-bundle folder layout from `run_printable_pdf.py`: `index.html`, `images/`, optional `cards.pdf`, `manifest.json`.

Open generated HTTP-style HTML in a browser and print **A4 portrait** if you want phone or laptop QR scans to hit the LAN play URL on the box.

## Python environment (once per clone)

The printable tools need **ReportLab**. From the repo root:

```bash
python3 -m venv tools/.venv
tools/.venv/bin/pip install -r tools/requirements-printable.txt
```

Use **`tools/.venv/bin/python3`** for `generate_printable.py`, `run_printable_pdf.py`. The `tools/.venv/` directory is gitignored.

## Portable bundle (another machine)

- **Bundled HTML + copied images:** use `--bundle-dir` as the folder that will contain `--output-html`, e.g. `out/s42-print/index.html`. Grid images are copied to `images/<media-id>.jpg` with relative `<img>` paths. The JSON manifest still lists **Kodi** paths (often `nfs://...`) — copy **`manifest.json`** to the box separately when you deploy.
- **PDF:** good for print shops; this repo uses **Chrome headless** (`--print-to-pdf`) via `tools/html_to_pdf.py` so layout matches the browser. Optional `--engine pandoc` can be used if you install a PDF engine.

Use `--limit 0` for all episodes that have a matching **`<stem>.grid.jpg`** next to the video file. Default layout is four cards per sheet; adjust `--cards-per-sheet` if you change the design.

### Example: large QR, HTTP play URL, full season, portable folder

```bash
tools/.venv/bin/python3 tools/generate_printable.py \
  --limit 0 \
  --bundle-dir "$(pwd)/out/s42-print" \
  --output-html "$(pwd)/out/s42-print/index.html" \
  --output-manifest "$(pwd)/out/s42-print/manifest.json" \
  --qr-base-url 'http://${COREELEC_IP}:8099/play/' \
  --symbol qr \
  --qr-size-mm 52
```

Replace the sample IP with your CoreELEC host.

## PDF pipeline

Plain `pandoc file.html -o out.pdf` often fails without a backend or does not match print CSS. This project prefers Chrome’s `--print-to-pdf` via `tools/html_to_pdf.py`.

**Recursive input:** `run_printable_pdf.py` scans `--input-dir` for videos; each video needs a **`<stem>.grid.jpg`** in the **same** folder. Sorted by relative path then filename.

```bash
tools/.venv/bin/python3 tools/run_printable_pdf.py \
  --input-dir "${MEDIA_HOST_ROOT}Diziler/YourShow" \
  --out-dir "out/prints/your-show" \
  --limit 0
```

If your library lives on another mount, set `--host-root` and `--kodi-root` like `generate_printable.py`. Use `--skip-pdf` for HTML + images + manifest only. Set `CHROME_PATH` if Chrome is non-standard.

Output: `out-dir/index.html`, `images/`, `cards.pdf`, `manifest.json`.

## Publish merged manifest to CoreELEC

Merge all `out/prints/*/manifest.json` into `out/manifest.json`, then copy (adjust host and path as needed):

```bash
tools/.venv/bin/python3 tools/publish_combined_manifest.py --scp
# or explicit destination:
tools/.venv/bin/python3 tools/publish_combined_manifest.py --scp root@${COREELEC_IP}:/storage/.config/scan-to-play/manifest.json
```

Set `SCAN_TO_PLAY_MANIFEST_SCP` to change the default `--scp` target. Use `--dry-run` to preview counts without writing.

## Path conversion (host → Kodi)

The generator converts paths on your workstation to paths **Kodi understands**, via configurable prefix replacement. Example:

```text
${MEDIA_HOST_ROOT} -> nfs://${KODI_MEDIA_SERVER_IP}/export/alpha/
```

Example file:

```text
${MEDIA_HOST_ROOT}Diziler/YourShow/Sesamstraat s40e21 - Geluid (1080p).mp4
```

becomes in the manifest:

```text
nfs://${KODI_MEDIA_SERVER_IP}/export/alpha/Diziler/Sesamstraat/S42/Sesamstraat s40e21 - Geluid (1080p).mp4
```

## IDs vs LAN URLs

- **Scanner-only** payload (QR or barcode): often just the stable id, e.g. `sesamstraat-s40e21-geluid`. The daemon maps that id using `manifest.json`.
- **LAN-trigger QR** payload: full URL, e.g. `http://${COREELEC_IP}:8099/play/sesamstraat-s40e21-geluid`. The HTTP service on CoreELEC applies the same limits, then opens Kodi.
- If the **same** URL is typed by a **USB wedge** on CoreELEC, the daemon normalizes it back to the id and continues the same code path.

## Related

- Deploy the merged catalog: [coreelec-deployment.md](coreelec-deployment.md)
- Admin and limits: [admin-api.md](admin-api.md)
