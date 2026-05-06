"""Shared manifest JSON merge helpers (no ReportLab dependency)."""
from __future__ import annotations

import json
from pathlib import Path


def read_manifest_file(path: Path):
    """Return parsed manifest dict or None if missing/invalid."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return None
    return data


def merge_manifest_dicts(*parts: dict) -> dict:
    """Later parts overwrite earlier items with the same id. Output items sorted by id."""
    by_id = {}
    for part in parts:
        if not part:
            continue
        for item in part.get("items", []):
            if not isinstance(item, dict):
                continue
            mid = item.get("id")
            if not mid:
                continue
            by_id[str(mid)] = {k: v for k, v in item.items()}
    return {"version": 1, "items": [by_id[k] for k in sorted(by_id.keys())]}


def merge_into_repo_manifest(repo_path: Path, addition: dict) -> dict:
    """Load repo_path if present, merge addition, return merged dict (does not write)."""
    base = read_manifest_file(repo_path) or {"version": 1, "items": []}
    return merge_manifest_dicts(base, addition)
