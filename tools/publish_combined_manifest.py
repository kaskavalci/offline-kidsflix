#!/usr/bin/env python3
"""
Combine out/manifest.json (if present) with every out/prints/*/manifest.json,
write out/manifest.json, optionally scp to CoreELEC.

  tools/.venv/bin/python3 tools/publish_combined_manifest.py
  tools/.venv/bin/python3 tools/publish_combined_manifest.py --scp
  tools/.venv/bin/python3 tools/publish_combined_manifest.py --scp user@host:/path/manifest.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_TOOLS_DIR = str(ROOT / "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from manifest_util import merge_manifest_dicts, read_manifest_file  # noqa: E402


def collect_print_manifests(prints_dir: Path) -> list[dict]:
    parts = []
    if not prints_dir.is_dir():
        return parts
    for child in sorted(prints_dir.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir():
            continue
        m = child / "manifest.json"
        data = read_manifest_file(m)
        if data:
            parts.append(data)
            print(f"  + {m.relative_to(ROOT)} ({len(data['items'])} items)", file=sys.stderr)
    return parts


def main():
    default_scp = os.environ.get(
        "SCAN_TO_PLAY_MANIFEST_SCP",
        f"root@{os.environ.get('COREELEC_IP', 'coreelec.local')}:/storage/.config/scan-to-play/manifest.json",
    )
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("out/manifest.json"),
        help="Combined manifest path (relative to repo root if not absolute).",
    )
    parser.add_argument(
        "--prints-dir",
        type=Path,
        default=Path("out/prints"),
        help="Only immediate subfolders named */manifest.json are merged.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print merge summary only; do not write or scp.",
    )
    parser.add_argument(
        "--scp",
        nargs="?",
        const=True,
        default=None,
        metavar="DEST",
        help=f"After write, run scp OUTPUT DEST. DEST defaults to {default_scp!r} or env SCAN_TO_PLAY_MANIFEST_SCP.",
    )
    parser.add_argument(
        "--no-scp",
        action="store_true",
        help="Do not scp even if --scp was implied (useful with shell aliases).",
    )
    args = parser.parse_args()

    os.chdir(ROOT)
    out_path = args.output if args.output.is_absolute() else ROOT / args.output
    prints_dir = args.prints_dir if args.prints_dir.is_absolute() else ROOT / args.prints_dir

    base = read_manifest_file(out_path)
    if base:
        print(f"  base {out_path.relative_to(ROOT)} ({len(base['items'])} items)", file=sys.stderr)
    else:
        print(f"  (no base {out_path.relative_to(ROOT)})", file=sys.stderr)

    print_manifests = collect_print_manifests(prints_dir)
    merged = merge_manifest_dicts(*([base] if base else []), *print_manifests)
    print(f"Combined total: {len(merged['items'])} items", file=sys.stderr)

    if args.dry_run:
        print(json.dumps({"itemCount": len(merged["items"]), "output": str(out_path)}, indent=2))
        return

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")

    if args.no_scp or args.scp is None:
        return
    dest = default_scp if args.scp is True else str(args.scp)
    cmd = ["scp", str(out_path), dest]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
