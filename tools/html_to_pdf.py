#!/usr/bin/env python3
"""
Render print-oriented HTML to one PDF.

Why not Pandoc alone?
  Pandoc's native HTML→PDF route uses a PDF engine (TeX, wkhtmltopdf, WeasyPrint,
  etc.). A plain `pandoc file.html -o file.pdf` fails if none are installed, and
  TeX-based engines usually do not reproduce our CSS grid / @page A4 layout.

This tool defaults to Chrome headless (`--print-to-pdf`), which respects print
CSS similarly to the browser.

Optional: `--engine pandoc` tries `pandoc` with common `--pdf-engine` values
(useful once you install e.g. `brew install --cask basictex` or `tectonic`).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


def _chrome_candidates():
    yield from (
        os.environ.get("CHROME_PATH", ""),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        shutil.which("google-chrome-stable"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
    )


def find_chrome() -> str:
    for candidate in _chrome_candidates():
        if candidate and Path(candidate).is_file():
            return candidate
    raise SystemExit(
        "No Chrome/Chromium/Edge binary found. Set CHROME_PATH or install Google Chrome."
    )


def pdf_via_chrome(html_path: Path, pdf_path: Path) -> None:
    chrome = find_chrome()
    html_uri = html_path.resolve().as_uri()
    pdf_path = pdf_path.resolve()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path.exists():
        pdf_path.unlink()
    cmd = [
        chrome,
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path}",
        html_uri,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not pdf_path.is_file():
        msg = proc.stderr or proc.stdout or f"exit {proc.returncode}"
        raise SystemExit(f"Chrome print-to-pdf failed: {msg}")


def pdf_via_pandoc(html_path: Path, pdf_path: Path) -> None:
    engines = (
        "pdflatex",
        "xelatex",
        "lualatex",
        "tectonic",
        "wkhtmltopdf",
        "weasyprint",
        "typst",
    )
    pandoc = shutil.which("pandoc")
    if not pandoc:
        raise SystemExit("pandoc not found in PATH")
    last_err = ""
    pdf_path = pdf_path.resolve()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    for engine in engines:
        if pdf_path.exists():
            pdf_path.unlink()
        cmd = [pandoc, str(html_path), "-o", str(pdf_path), f"--pdf-engine={engine}"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 0 and pdf_path.is_file():
            print(f"pandoc OK (--pdf-engine={engine})", file=sys.stderr)
            return
        last_err = proc.stderr or proc.stdout or f"exit {proc.returncode}"
    raise SystemExit(
        "pandoc could not produce a PDF. Install a PDF engine, for example:\n"
        "  macOS: brew install --cask basictex   # then pandoc … --pdf-engine=pdflatex\n"
        "  or:    brew install tectonic\n"
        "Note: TeX engines often mangle complex HTML/CSS; prefer --engine chrome for these cards.\n"
        f"Last error: {last_err.strip()}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--html", type=Path, required=True, help="Input HTML (file path).")
    parser.add_argument("--pdf", type=Path, required=True, help="Output PDF path.")
    parser.add_argument(
        "--engine",
        choices=("chrome", "pandoc"),
        default="chrome",
        help="chrome: headless print-to-pdf (default). pandoc: try common PDF engines.",
    )
    args = parser.parse_args()
    html_path = args.html.expanduser().resolve()
    pdf_path = args.pdf.expanduser()
    if not html_path.is_file():
        raise SystemExit(f"HTML not found: {html_path}")

    if args.engine == "chrome":
        pdf_via_chrome(html_path, pdf_path)
    else:
        pdf_via_pandoc(html_path, pdf_path)

    print(f"Wrote {pdf_path.resolve()}")


if __name__ == "__main__":
    main()
