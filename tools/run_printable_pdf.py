#!/usr/bin/env python3
"""
Generate a portable HTML bundle (optional) + one PDF from any episode directory.

Requires: ReportLab (for generate_printable.py), Chrome for PDF (--engine chrome).

Example — whole show tree (all seasons under folder), default alpha → NFS mapping:

  python3 tools/run_printable_pdf.py \\
    --input-dir "/path/to/media/ShowName" \\
    --out-dir "out/prints/sesamstraat-all"

Example — another library path (adjust --host-root / --kodi-root if your NFS prefix differs):

  python3 tools/run_printable_pdf.py \\
    --input-dir "/path/to/media/ShowName/Season01" \\
    --out-dir "out/prints/some-show-s01" \\
    --host-root "$MEDIA_HOST_ROOT" \\
    --kodi-root "$KODI_MEDIA_ROOT"
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = Path(sys.executable)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--input-dir",
        type=Path,
        required=True,
        help="Folder containing videos + matching *.grid.jpg per episode.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        required=True,
        help="Output folder: index.html, manifest.json, images/, and the PDF.",
    )
    parser.add_argument("--host-root", type=Path, default=Path(os.environ.get("MEDIA_HOST_ROOT", "/Volumes/alpha/")), help="Local path prefix for Kodi mapping (or MEDIA_HOST_ROOT).")
    parser.add_argument(
        "--kodi-root",
        default=os.environ.get("KODI_MEDIA_ROOT", "nfs://your-nas/export/media/"),
        help="Kodi/NFS prefix corresponding to --host-root.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Max cards (0 = all pairs with .grid.jpg).",
    )
    parser.add_argument(
        "--qr-base-url",
        default=os.environ.get("SCAN_TO_PLAY_QR_BASE_URL", f"http://{os.environ.get('COREELEC_IP', 'coreelec.local')}:8099/play/"),
        help="If set, QR encodes this prefix + media id. Empty = raw id only.",
    )
    parser.add_argument("--qr-size-mm", type=float, default=52.0)
    parser.add_argument("--symbol", choices=("qr", "code128"), default="qr")
    parser.add_argument(
        "--html-title",
        default="",
        help="Browser/PDF document title (default: derived from --input-dir name).",
    )
    parser.add_argument("--pdf-name", default="cards.pdf", help="PDF filename inside --out-dir.")
    parser.add_argument(
        "--pdf-engine",
        choices=("chrome", "pandoc"),
        default="chrome",
        help="Passed to html_to_pdf.py (chrome recommended for layout fidelity).",
    )
    parser.add_argument(
        "--skip-pdf",
        action="store_true",
        help="Only run generate_printable (HTML + images + manifest).",
    )
    parser.add_argument(
        "--no-repo-manifest",
        action="store_true",
        help="Do not merge into out/manifest.json (passes --no-repo-manifest to generator).",
    )
    args = parser.parse_args()

    out_dir = (ROOT / args.out_dir).resolve() if not args.out_dir.is_absolute() else args.out_dir.resolve()
    input_dir = args.input_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "index.html"
    manifest_path = out_dir / "manifest.json"
    pdf_path = out_dir / args.pdf_name

    title = args.html_title.strip() or f"Printable cards — {input_dir.name}"

    gen_cmd = [
        str(PY),
        str(ROOT / "tools" / "generate_printable.py"),
        "--input-dir",
        str(input_dir),
        "--host-root",
        str(args.host_root),
        "--kodi-root",
        args.kodi_root,
        "--limit",
        str(args.limit),
        "--bundle-dir",
        str(out_dir),
        "--output-html",
        str(html_path),
        "--output-manifest",
        str(manifest_path),
        "--symbol",
        args.symbol,
        "--qr-size-mm",
        str(args.qr_size_mm),
        "--html-title",
        title,
    ]
    if args.qr_base_url.strip():
        gen_cmd.extend(["--qr-base-url", args.qr_base_url])
    if args.no_repo_manifest:
        gen_cmd.append("--no-repo-manifest")

    gen = subprocess.run(gen_cmd, cwd=str(ROOT))
    if gen.returncode != 0:
        raise SystemExit(gen.returncode)

    if args.skip_pdf:
        print(f"Skipped PDF. Open: {html_path}")
        return

    conv = subprocess.run(
        [
            str(PY),
            str(ROOT / "tools" / "html_to_pdf.py"),
            "--html",
            str(html_path),
            "--pdf",
            str(pdf_path),
            "--engine",
            args.pdf_engine,
        ],
        cwd=str(ROOT),
    )
    if conv.returncode != 0:
        raise SystemExit(conv.returncode)
    print(f"PDF: {pdf_path}")
    print(f"HTML: {html_path}")


if __name__ == "__main__":
    main()
