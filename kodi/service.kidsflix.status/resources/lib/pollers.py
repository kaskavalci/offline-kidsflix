import json
import urllib.request
from typing import Dict, Iterable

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
