#!/usr/bin/env python3
import argparse
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from manifest_util import merge_into_repo_manifest  # noqa: E402

from reportlab.graphics import renderSVG
from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing


VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".m4v"}


def slugify(title):
    slug = title.lower()
    slug = re.sub(r"\s*\([^)]*\)\s*$", "", slug)
    slug = slug.replace("／", "-").replace("/", "-")
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    slug = re.sub(r"-+", "-", slug).strip("-")
    return slug


def display_title(video_path):
    return re.sub(r"\s*\((?:[0-9]{3,4}p|[0-9]+k|hd|fhd|uhd|4k)\)\s*$", "", video_path.stem, flags=re.IGNORECASE)


def kodi_path_for(local_path, host_root, kodi_root):
    local = str(local_path)
    host = str(host_root)
    if not host.endswith("/"):
        host += "/"
    if not kodi_root.endswith("/"):
        kodi_root += "/"
    if not local.startswith(host):
        raise ValueError(f"{local_path} is not under host root {host_root}")
    suffix = local[len(host):]
    return kodi_root + suffix


def qr_svg(payload):
    qr = QrCodeWidget(payload, barLevel="H")
    x1, y1, x2, y2 = qr.getBounds()
    width = x2 - x1
    height = y2 - y1
    drawing = Drawing(width, height, transform=[1, 0, 0, 1, -x1, -y1])
    drawing.add(qr)
    svg = renderSVG.drawToString(drawing)
    svg = re.sub(r"<\?xml[^>]*>\s*", "", svg)
    svg = re.sub(r"<!DOCTYPE[^>]*(?:\[[\s\S]*?\])?>\s*", "", svg)
    return svg


def _code128_bar_width_for(length):
    """Narrower modules for longer payloads (URL); printed size comes from CSS width:100%."""
    return max(0.12, min(0.32, 240.0 / (length * 11.0 + 1)))


def code128_svg(payload):
    """Code 128 (ASCII). Wedge scanner emits the encoded string; middleware accepts URL or raw id."""
    drawing = createBarcodeDrawing(
        "Code128",
        value=payload,
        barHeight=26,
        barWidth=_code128_bar_width_for(len(payload)),
        humanReadable=False,
    )
    svg = renderSVG.drawToString(drawing)
    svg = re.sub(r"<\?xml[^>]*>\s*", "", svg)
    svg = re.sub(r"<!DOCTYPE[^>]*(?:\[[\s\S]*?\])?>\s*", "", svg)
    return svg


def center_icon_svg(media_id):
    icons = [rainbow_icon_svg, unicorn_icon_svg, star_icon_svg, heart_icon_svg, rocket_icon_svg]
    index = sum(ord(char) for char in media_id) % len(icons)
    return icons[index]()


def rainbow_icon_svg():
    return """
            <svg class="qr-icon rainbow-icon" viewBox="0 0 64 64" aria-hidden="true">
              <path d="M8 48a24 24 0 0 1 48 0" fill="none" stroke="#e53935" stroke-width="8" stroke-linecap="round"/>
              <path d="M16 48a16 16 0 0 1 32 0" fill="none" stroke="#f9a825" stroke-width="8" stroke-linecap="round"/>
              <path d="M24 48a8 8 0 0 1 16 0" fill="none" stroke="#43a047" stroke-width="8" stroke-linecap="round"/>
              <path d="M31 47h2" fill="none" stroke="#1e88e5" stroke-width="8" stroke-linecap="round"/>
            </svg>"""


def unicorn_icon_svg():
    return """
            <svg class="qr-icon" viewBox="0 0 64 64" aria-hidden="true">
              <path d="M32 8 24 28h16z" fill="#ffd54f" stroke="#111" stroke-width="2" stroke-linejoin="round"/>
              <circle cx="32" cy="38" r="18" fill="#fff" stroke="#111" stroke-width="3"/>
              <path d="M20 28c3-9 13-10 19-4" fill="none" stroke="#ec407a" stroke-width="5" stroke-linecap="round"/>
              <circle cx="25" cy="37" r="2.5" fill="#111"/>
              <circle cx="39" cy="37" r="2.5" fill="#111"/>
              <path d="M27 46c3 3 7 3 10 0" fill="none" stroke="#111" stroke-width="3" stroke-linecap="round"/>
            </svg>"""


def star_icon_svg():
    return """
            <svg class="qr-icon" viewBox="0 0 64 64" aria-hidden="true">
              <path d="m32 7 7 16 17 2-13 11 4 17-15-9-15 9 4-17L8 25l17-2z" fill="#ffca28" stroke="#111" stroke-width="3" stroke-linejoin="round"/>
            </svg>"""


def heart_icon_svg():
    return """
            <svg class="qr-icon" viewBox="0 0 64 64" aria-hidden="true">
              <path d="M32 53S10 39 10 23c0-8 6-13 13-13 4 0 8 2 9 6 2-4 5-6 10-6 7 0 12 5 12 13 0 16-22 30-22 30z" fill="#ef5350" stroke="#111" stroke-width="3" stroke-linejoin="round"/>
            </svg>"""


def rocket_icon_svg():
    return """
            <svg class="qr-icon" viewBox="0 0 64 64" aria-hidden="true">
              <path d="M39 8c9 3 14 8 17 17L37 44 20 27z" fill="#90caf9" stroke="#111" stroke-width="3" stroke-linejoin="round"/>
              <circle cx="41" cy="23" r="5" fill="#fff" stroke="#111" stroke-width="3"/>
              <path d="m20 27-8 4 9 4zM37 44l-4 8-4-9z" fill="#ff8a65" stroke="#111" stroke-width="3" stroke-linejoin="round"/>
              <path d="M21 43c-4 4-10 5-10 5s1-6 5-10" fill="none" stroke="#ffca28" stroke-width="5" stroke-linecap="round"/>
            </svg>"""


def find_pairs(input_dir):
    """All video files under input_dir (recursive) that have a sibling *.grid.jpg next to the video."""
    root = Path(input_dir).resolve()
    if not root.is_dir():
        raise ValueError(f"Not a directory: {input_dir}")
    seen = set()
    videos = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in VIDEO_EXTENSIONS:
            continue
        key = path.resolve()
        if key in seen:
            continue
        seen.add(key)
        videos.append(path)
    videos.sort(key=lambda p: (str(p.relative_to(root)).lower(), p.name.lower()))
    pairs = []
    missing = []
    for video in videos:
        image = video.with_name(video.stem + ".grid.jpg")
        if image.exists():
            pairs.append((video, image))
        else:
            missing.append(video)
    return pairs, missing


def unique_media_id(used, base_id):
    """Ensure manifest / QR ids stay unique when the same title appears in multiple subfolders."""
    if base_id not in used:
        used.add(base_id)
        return base_id
    n = 2
    while True:
        candidate = f"{base_id}-{n}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        n += 1


def build_manifest(cards):
    return {
        "version": 1,
        "items": [
            {
                "id": card["id"],
                "title": card["title"],
                "imagePath": card["imagePath"],
                "kodiPath": card["kodiPath"],
            }
            for card in cards
        ],
    }


def _img_src_for_card(card):
    if card.get("htmlImageSrc"):
        return card["htmlImageSrc"]
    return Path(card["imagePath"]).as_uri()


def _card_article_html(card, *, symbol, img_src):
    if symbol == "qr":
        symbol_block = f"""
        <div class="qr-wrap">
          <div class="qr" aria-label="QR code for {html.escape(card['qrPayload'])}">
            {card['symbolSvg']}
            <div class="qr-badge">
              {center_icon_svg(card['id'])}
            </div>
          </div>
        </div>"""
    else:
        symbol_block = f"""
        <div class="code128-wrap" aria-label="Code 128 for {html.escape(card['qrPayload'])}">
          <div class="code128-box">
            {card['symbolSvg']}
          </div>
          <p class="code128-hint">Wedge scanner types the same URL as the QR variant.</p>
        </div>"""
    return f"""
      <article class="card">
        <h2>{html.escape(card['title'])}</h2>
        <div class="image-wrap">
          <img src="{html.escape(img_src)}" alt="{html.escape(card['title'])}">
        </div>{symbol_block}
      </article>"""


def render_html(
    cards,
    output_path,
    *,
    symbol="qr",
    qr_size_mm=48.0,
    html_title="Printable cards",
    cards_per_sheet=4,
):
    q = float(qr_size_mm)
    badge_mm = round(q * (8.0 / 36.0), 3)
    icon_mm = round(q * (6.5 / 36.0), 3)
    pad_badge_mm = round(0.9 * (q / 36.0), 3)
    qr_wrap_min_mm = round(q + 6.0, 1)

    output_path = Path(output_path)
    sheet_blocks = []
    for start in range(0, len(cards), cards_per_sheet):
        chunk = cards[start : start + cards_per_sheet]
        articles = []
        for card in chunk:
            img_src = _img_src_for_card(card)
            articles.append(_card_article_html(card, symbol=symbol, img_src=img_src))
        sheet_class = "sheet" + (" sheet--break" if start > 0 else "")
        sheet_blocks.append(f'  <main class="{sheet_class}">\n{"".join(articles)}\n  </main>')

    if symbol == "qr":
        symbol_css = f"""
    .qr-wrap {{
      display: flex;
      justify-content: center;
      align-items: center;
      min-height: {qr_wrap_min_mm}mm;
    }}

    .qr {{
      width: {q}mm;
      height: {q}mm;
      position: relative;
    }}

    .qr svg {{
      width: {q}mm;
      height: {q}mm;
      display: block;
    }}

    .qr-badge {{
      width: {badge_mm}mm;
      height: {badge_mm}mm;
      position: absolute;
      left: 50%;
      top: 50%;
      transform: translate(-50%, -50%);
      border-radius: 50%;
      background: white;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: {pad_badge_mm}mm;
    }}

    .qr-icon {{
      width: {icon_mm}mm;
      height: {icon_mm}mm;
      display: block;
    }}"""
    else:
        symbol_css = """
    .code128-wrap {
      display: flex;
      flex-direction: column;
      align-items: stretch;
      justify-content: center;
      min-height: 34mm;
      gap: 1.5mm;
    }

    .code128-box {
      width: 100%;
    }

    .code128-box svg {
      width: 100%;
      height: auto;
      display: block;
    }

    .code128-hint {
      margin: 0;
      font-size: 6.5pt;
      line-height: 1.1;
      color: #444;
      text-align: center;
    }"""

    document = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(html_title)}</title>
  <style>
    @page {{
      size: A4 portrait;
      margin: 8mm;
    }}

    * {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      background: #f4f4f4;
      color: #111;
      font-family: Arial, Helvetica, sans-serif;
    }}

    .sheet {{
      width: 194mm;
      height: 281mm;
      margin: 0 auto;
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      grid-template-rows: repeat(2, 1fr);
      gap: 6mm;
      background: white;
      padding: 0;
    }}

    .sheet--break {{
      page-break-before: always;
      break-before: page;
    }}

    .card {{
      border: 0.25mm dashed #888;
      display: grid;
      grid-template-rows: auto 1fr auto;
      min-width: 0;
      min-height: 0;
      overflow: hidden;
      break-inside: avoid;
      padding: 4mm;
      gap: 3mm;
    }}

    .image-wrap {{
      min-height: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }}

    img {{
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
    }}

    h2 {{
      margin: 0;
      min-height: 17mm;
      font-size: 13pt;
      line-height: 1.15;
      font-weight: 700;
      text-align: center;
      overflow-wrap: anywhere;
      display: flex;
      align-items: center;
      justify-content: center;
    }}
{symbol_css}

    @media screen {{
      body {{
        padding: 16px;
      }}

      .sheet {{
        box-shadow: 0 2px 16px rgba(0, 0, 0, 0.18);
      }}

      .sheet--break {{
        margin-top: 28px;
      }}
    }}

    @media print {{
      body {{
        background: white;
      }}

      .sheet {{
        margin: 0;
        box-shadow: none;
      }}
    }}
  </style>
</head>
<body>
{chr(10).join(sheet_blocks)}
</body>
</html>
"""
    output_path.write_text(document, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(
        description="Generate printable cards (QR and/or Code 128) plus manifest."
    )
    parser.add_argument(
        "--input-dir",
        default=os.environ.get("MEDIA_INPUT_DIR", "/Volumes/alpha/Diziler/YourShow"),
        help="Root folder to scan recursively for videos + matching <stem>.grid.jpg beside each video.",
    )
    parser.add_argument("--host-root", default=os.environ.get("MEDIA_HOST_ROOT", "/Volumes/alpha/"))
    parser.add_argument("--kodi-root", default=os.environ.get("KODI_MEDIA_ROOT", "nfs://your-nas/export/media/"))
    parser.add_argument("--output-html", default="out/printable-cards.html")
    parser.add_argument("--output-manifest", default="out/printable-cards.manifest.json")
    parser.add_argument(
        "--limit",
        type=int,
        default=4,
        help="Max episodes (with .grid.jpg). Use 0 for all.",
    )
    parser.add_argument(
        "--cards-per-sheet",
        type=int,
        default=4,
        help="Cards per printed page (default 4 on a 2×2 grid).",
    )
    parser.add_argument(
        "--bundle-dir",
        default="",
        help="If set, copy grid images here under images/ and use relative <img> paths. "
        "Must equal the parent directory of --output-html (e.g. out/foo/ and out/foo/index.html).",
    )
    parser.add_argument(
        "--symbol",
        choices=("qr", "code128"),
        default="qr",
        help="qr: square QR with center icon. code128: 1D Code 128 bars (same payload string as QR).",
    )
    parser.add_argument(
        "--qr-size-mm",
        type=float,
        default=48.0,
        help="Printed QR square size in millimeters (ignored for --symbol code128). Default 48.",
    )
    parser.add_argument(
        "--html-title",
        default="",
        help="Optional <title> text; default depends on --symbol.",
    )
    parser.add_argument(
        "--qr-base-url",
        default="",
        help="Optional URL prefix. If set, QR payload becomes <qr-base-url><media-id>.",
    )
    parser.add_argument(
        "--repo-manifest",
        type=Path,
        default=Path("out/manifest.json"),
        help="Merge this run's items into this catalog (scan-to-play source of truth).",
    )
    parser.add_argument(
        "--no-repo-manifest",
        action="store_true",
        help="Skip updating --repo-manifest (only write --output-manifest).",
    )
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    output_html = Path(args.output_html)
    output_manifest = Path(args.output_manifest)
    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_manifest.parent.mkdir(parents=True, exist_ok=True)

    pairs, missing = find_pairs(input_dir)
    if missing:
        missing_list = "\n".join(f"- {path}" for path in missing[:10])
        raise SystemExit(f"Missing .grid.jpg for {len(missing)} video(s):\n{missing_list}")
    if args.limit < 0:
        raise SystemExit("--limit must be >= 0 (0 = all paired episodes)")
    if args.limit == 0:
        selected = pairs
    else:
        if len(pairs) < args.limit:
            raise SystemExit(f"Need at least {args.limit} pairs, found {len(pairs)}")
        selected = pairs[: args.limit]
    if not selected:
        raise SystemExit("No video + .grid.jpg pairs to export.")

    bundle_path = Path(args.bundle_dir).resolve() if args.bundle_dir.strip() else None
    if bundle_path is not None:
        out_parent = output_html.resolve().parent
        if out_parent != bundle_path:
            raise SystemExit(
                "With --bundle-dir, --output-html must live inside that directory "
                f"(e.g. --bundle-dir {bundle_path} --output-html {bundle_path / 'index.html'}).\n"
                f"HTML parent is {out_parent}."
            )
        images_dir = bundle_path / "images"
        images_dir.mkdir(parents=True, exist_ok=True)

    cards = []
    used_media_ids = set()
    for video, image in selected:
        title = display_title(video)
        media_id = unique_media_id(used_media_ids, slugify(title))
        qr_payload = f"{args.qr_base_url}{media_id}" if args.qr_base_url else media_id
        symbol_svg = qr_svg(qr_payload) if args.symbol == "qr" else code128_svg(qr_payload)
        card = {
            "id": media_id,
            "title": title,
            "imagePath": str(image),
            "kodiPath": kodi_path_for(video, args.host_root, args.kodi_root),
            "qrPayload": qr_payload,
            "symbolSvg": symbol_svg,
        }
        if bundle_path is not None:
            dest = images_dir / f"{media_id}.jpg"
            shutil.copyfile(image, dest)
            card["htmlImageSrc"] = dest.relative_to(bundle_path).as_posix()
        cards.append(card)

    html_title = args.html_title.strip()
    if not html_title:
        html_title = (
            "Printable cards (Code 128)"
            if args.symbol == "code128"
            else "Printable cards (QR)"
        )

    if args.cards_per_sheet < 1:
        raise SystemExit("--cards-per-sheet must be at least 1")

    render_html(
        cards,
        output_html,
        symbol=args.symbol,
        qr_size_mm=args.qr_size_mm,
        html_title=html_title,
        cards_per_sheet=args.cards_per_sheet,
    )
    built = build_manifest(cards)
    output_manifest.write_text(json.dumps(built, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if not args.no_repo_manifest:
        repo_path = Path(args.repo_manifest)
        if not repo_path.is_absolute():
            repo_path = Path.cwd() / repo_path
        repo_path = repo_path.resolve()
        merged = merge_into_repo_manifest(repo_path, built)
        repo_path.parent.mkdir(parents=True, exist_ok=True)
        repo_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Merged into {repo_path} ({len(merged['items'])} total items)")

    sheets = (len(cards) + args.cards_per_sheet - 1) // args.cards_per_sheet
    print(f"Wrote {output_html} ({len(cards)} cards, {sheets} sheet(s))")
    print(f"Wrote {output_manifest}")
    if bundle_path is not None:
        print(f"Copied {len(cards)} images to {bundle_path / 'images'}")
    for card in cards:
        print(f"{card['id']} -> {card['kodiPath']}")


if __name__ == "__main__":
    main()
