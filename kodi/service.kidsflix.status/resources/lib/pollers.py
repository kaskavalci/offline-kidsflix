import json
import os
import re
import urllib.request
from typing import Dict, Iterable, Optional

BING_ARCHIVE_URL = "https://www.bing.com/HPImageArchive.aspx?format=js&idx=0&n=1&mkt={mkt}"

HA_ENTITY_IDS = (
    "sensor.unit_load_cost",
    "sensor.emhass_price_rank_now",
    "sensor.sigen_0_plant_battery_soc",
    "sensor.sigen_0_plant_battery_power",
    "sensor.emhass_plan_active_step",
    "sensor.emhass_net_electricity_profit_today",
    "sensor.zonneplan_electricity_consumption_today",
    "sensor.zonneplan_electricity_returned_today",
    "sensor.gas_today",
    "sensor.zonneplan_gas_delivery_costs_today",
    "sensor.electricity_meter_power_net",
    "sensor.emhass_pv_power_w",
    "sensor.emhass_house_load_sample_w",
)


def _get_json(url: str, headers: Dict[str, str], timeout: float):
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_kidsflix_status(
    base_url: str = "http://127.0.0.1:8099",
    timeout: float = 3.0,
) -> dict:
    """Fetch today's Kidsflix quota and played episodes from local middleware."""
    url = f"{base_url.rstrip('/')}/api/kodi-status"
    payload = _get_json(url, {"Accept": "application/json"}, timeout)
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object from {url}, got {type(payload).__name__}")
    return payload


def fetch_ha_states(
    ha_server: str,
    ha_key: str,
    entity_ids: Iterable[str] = HA_ENTITY_IDS,
    timeout: float = 5.0,
) -> Dict[str, dict]:
    """Fetch HA /api/states once and return a dict filtered to entity_ids."""
    wanted = set(entity_ids)
    url = f"{ha_server.rstrip('/')}/api/states"
    payload = _get_json(
        url,
        {
            "Authorization": f"Bearer {ha_key}",
            "Accept": "application/json",
        },
        timeout,
    )
    if not isinstance(payload, list):
        raise ValueError(f"Expected JSON list from {url}, got {type(payload).__name__}")
    return {
        item["entity_id"]: item
        for item in payload
        if isinstance(item, dict) and item.get("entity_id") in wanted
    }


def latest_cached_bing_background(output_dir: str) -> Optional[str]:
    """Return the most recently modified non-empty cached Bing wallpaper path, if any."""
    if not output_dir or not os.path.isdir(output_dir):
        return None
    candidates = []
    for name in os.listdir(output_dir):
        if name.startswith("bing_") and name.endswith(".jpg"):
            full_path = os.path.join(output_dir, name)
            try:
                stat = os.stat(full_path)
                if os.path.isfile(full_path) and stat.st_size > 0:
                    candidates.append((stat.st_mtime, full_path))
            except OSError:
                continue
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def format_bing_caption(image_info: dict) -> str:
    """Extract a clean location/description string from a Bing archive image entry."""
    raw_copy = str(image_info.get("copyright") or "").strip()
    location = re.sub(r"\s*\(©[^)]*\)\s*$", "", raw_copy).strip()
    title = str(image_info.get("title") or "").strip()
    if title and location and title.lower() not in location.lower():
        return f"{title} · {location}"
    return location or title


def read_bing_caption(bg_path: Optional[str]) -> str:
    """Read cached caption sidecar for a Bing wallpaper path, returning '' if missing."""
    if not bg_path:
        return ""
    meta_path = f"{os.path.splitext(bg_path)[0]}.json"
    if not os.path.isfile(meta_path):
        return ""
    try:
        with open(meta_path, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return str(data.get("caption") or "").strip()
    except (OSError, ValueError):
        pass
    return ""


def fetch_bing_background(
    output_dir: str,
    mkt: str = "en-US",
    timeout: float = 8.0,
) -> str:
    """Fetch today's Bing daily wallpaper and cache it locally in output_dir."""
    os.makedirs(output_dir, exist_ok=True)
    archive_url = BING_ARCHIVE_URL.format(mkt=mkt)
    payload = _get_json(archive_url, {"Accept": "application/json"}, timeout)
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object from {archive_url}, got {type(payload).__name__}")
    images = payload.get("images")
    if not isinstance(images, list) or not images or not isinstance(images[0], dict):
        raise ValueError("Bing archive response missing images[0]")

    image_info = images[0]
    rel_url = str(image_info.get("url") or "").strip()
    if not rel_url:
        raise ValueError("Bing archive response missing images[0].url")

    raw_date = str(image_info.get("startdate") or "today").strip()
    safe_date = re.sub(r"[^A-Za-z0-9_-]", "", raw_date) or "today"
    target_path = os.path.join(output_dir, f"bing_{safe_date}.jpg")
    meta_path = os.path.join(output_dir, f"bing_{safe_date}.json")
    caption = format_bing_caption(image_info)
    if caption and not os.path.isfile(meta_path):
        try:
            with open(meta_path, "w", encoding="utf-8") as fh:
                json.dump({"caption": caption}, fh)
        except OSError:
            pass
    if os.path.isfile(target_path) and os.path.getsize(target_path) > 0:
        return target_path

    img_url = rel_url if rel_url.startswith("http") else f"https://www.bing.com{rel_url}"
    req = urllib.request.Request(img_url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        img_bytes = resp.read()
    if not img_bytes:
        raise ValueError(f"Empty image response from {img_url}")

    tmp_path = f"{target_path}.tmp"
    with open(tmp_path, "wb") as fh:
        fh.write(img_bytes)
    os.replace(tmp_path, target_path)

    if caption:
        tmp_meta = f"{meta_path}.tmp"
        with open(tmp_meta, "w", encoding="utf-8") as fh:
            json.dump({"caption": caption}, fh)
        os.replace(tmp_meta, meta_path)

    for name in os.listdir(output_dir):
        if not name.startswith("bing_"):
            continue
        if (name.endswith(".jpg") and name != os.path.basename(target_path)) or (
            name.endswith(".json") and name != os.path.basename(meta_path)
        ):
            try:
                os.remove(os.path.join(output_dir, name))
            except OSError:
                pass
    return target_path
