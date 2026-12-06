from datetime import datetime
import math
from typing import Dict, Optional

MAX_SLOTS = 8


def _parse_float(value) -> Optional[float]:
    if value in (None, "", "unavailable", "unknown", "None"):
        return None
    try:
        val = float(value)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def _format_watts(watts: Optional[float], signed: bool = False) -> str:
    if watts is None:
        return "--"
    abs_w = abs(watts)
    if abs_w >= 1000:
        num = abs_w / 1000.0
        text = f"{num:.1f} kW"
    else:
        text = f"{int(round(abs_w))} W"
    if not signed:
        return text
    if watts > 0:
        return f"+{text}"
    if watts < 0:
        return f"-{text}"
    return "0 W"


def _format_eur(val: Optional[float], signed: bool = True) -> str:
    if val is None:
        return "--"
    if signed:
        sign = "+" if val > 0 else ("-" if val < 0 else "")
        return f"{sign}€{abs(val):.2f}"
    return f"€{val:.2f}"


def _local_hhmm(iso_str: str) -> str:
    if not iso_str:
        return ""
    try:
        cleaned = iso_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned).astimezone()
        return dt.strftime("%H:%M")
    except ValueError:
        return ""


def _format_windows(status: dict) -> str:
    if not status.get("windowsEnforced"):
        return "Allowed Anytime"
    windows = status.get("windowsToday") or []
    if not windows:
        return "No Play Windows Today"
    ranges = ", ".join(f"{w.get('start', '?')}–{w.get('end', '?')}" for w in windows)
    if status.get("inWindow"):
        return f"Allowed {ranges}"
    return f"Outside Hours ({ranges})"


def format_kidsflix_properties(status: Optional[dict], offline: bool = False) -> Dict[str, str]:
    """Transform /api/kodi-status JSON into Window(10000) Kidsflix.* properties."""
    if status is None:
        props = {
            "Kidsflix.Ready": "false",
            "Kidsflix.Offline": "true" if offline else "false",
            "Kidsflix.Enabled": "false",
            "Kidsflix.Used": "0",
            "Kidsflix.Limit": "0",
            "Kidsflix.Bonus": "0",
            "Kidsflix.Remaining": "0",
            "Kidsflix.TotalSlots": "0",
            "Kidsflix.OverflowCount": "0",
            "Kidsflix.HasOverflow": "false",
            "Kidsflix.StatusText": "Kidsflix Unavailable",
            "Kidsflix.WindowText": "--",
            "Kidsflix.InWindow": "false",
        }
        for idx in range(1, MAX_SLOTS + 1):
            props[f"Kidsflix.Slot.{idx}.State"] = ""
            props[f"Kidsflix.Slot.{idx}.Title"] = ""
            props[f"Kidsflix.Slot.{idx}.Thumb"] = ""
            props[f"Kidsflix.Slot.{idx}.Time"] = ""
        return props

    enabled = bool(status.get("enabled", True))
    limit = int(status.get("limit") or 0)
    used = int(status.get("used") or 0)
    bonus = int(status.get("bonusPlays") or 0)
    regular_remaining_raw = status.get("regularRemaining")
    regular_remaining = int(
        regular_remaining_raw if regular_remaining_raw is not None else max(0, limit - used)
    )
    total_remaining_raw = status.get("totalRemaining")
    total_remaining = int(
        total_remaining_raw if total_remaining_raw is not None else regular_remaining + bonus
    )
    total_slots_raw = status.get("totalSlots")
    total_slots = int(
        total_slots_raw if total_slots_raw is not None else max(limit, used) + bonus
    )
    overflow = max(0, total_slots - MAX_SLOTS)

    if not enabled:
        status_text = "Playback Paused"
    elif total_remaining <= 0:
        status_text = f"Limit Reached ({used}/{total_slots})"
    else:
        bonus_part = f" · +{bonus} Bonus" if bonus > 0 else ""
        status_text = f"{total_remaining} of {total_slots} plays left{bonus_part}"

    props: Dict[str, str] = {
        "Kidsflix.Ready": "true",
        "Kidsflix.Offline": "true" if offline else "false",
        "Kidsflix.Enabled": "true" if enabled else "false",
        "Kidsflix.Used": str(used),
        "Kidsflix.Limit": str(limit),
        "Kidsflix.Bonus": str(bonus),
        "Kidsflix.Remaining": str(total_remaining),
        "Kidsflix.TotalSlots": str(total_slots),
        "Kidsflix.OverflowCount": str(overflow),
        "Kidsflix.HasOverflow": "true" if overflow > 0 else "false",
        "Kidsflix.StatusText": status_text,
        "Kidsflix.WindowText": _format_windows(status),
        "Kidsflix.InWindow": "true" if status.get("inWindow", True) else "false",
    }

    plays = status.get("plays") or []
    for idx in range(1, MAX_SLOTS + 1):
        prefix = f"Kidsflix.Slot.{idx}"
        if idx <= len(plays) and idx <= used:
            play = plays[idx - 1]
            props[f"{prefix}.State"] = "played"
            props[f"{prefix}.Title"] = str(play.get("title") or play.get("id") or f"Episode {idx}")
            props[f"{prefix}.Thumb"] = str(play.get("thumbPath") or "")
            props[f"{prefix}.Time"] = _local_hhmm(str(play.get("playedAt") or ""))
        elif idx <= used + regular_remaining:
            props[f"{prefix}.State"] = "open"
            props[f"{prefix}.Title"] = f"Play {idx} Available"
            props[f"{prefix}.Thumb"] = ""
            props[f"{prefix}.Time"] = ""
        elif idx <= total_slots:
            props[f"{prefix}.State"] = "bonus"
            props[f"{prefix}.Title"] = "Bonus Slot"
            props[f"{prefix}.Thumb"] = ""
            props[f"{prefix}.Time"] = ""
        else:
            props[f"{prefix}.State"] = ""
            props[f"{prefix}.Title"] = ""
            props[f"{prefix}.Thumb"] = ""
            props[f"{prefix}.Time"] = ""

    return props


def format_ha_properties(states: Optional[Dict[str, dict]], offline: bool = False) -> Dict[str, str]:
    """Transform filtered Home Assistant states into Window(10000) Kidsflix.HA.* properties."""
    if states is None:
        return {
            "Kidsflix.HA.Offline": "true" if offline else "false",
            "Kidsflix.HA.Price": "--",
            "Kidsflix.HA.Tariff": "--",
            "Kidsflix.HA.PriceRank": "--",
            "Kidsflix.HA.BatterySoc": "--",
            "Kidsflix.HA.BatterySocNum": "0",
            "Kidsflix.HA.BatteryPower": "--",
            "Kidsflix.HA.PlanStep": "--",
            "Kidsflix.HA.NetProfit": "--",
            "Kidsflix.HA.PlannedProfit": "--",
            "Kidsflix.HA.PvPower": "--",
            "Kidsflix.HA.HouseLoad": "--",
            "Kidsflix.HA.GridPower": "--",
        }

    def raw(entity_id: str) -> str:
        entry = states.get(entity_id) or {}
        val = str(entry.get("state", "")).strip()
        if not val or val in ("unavailable", "unknown", "None"):
            return ""
        return val

    price = _parse_float(raw("sensor.unit_load_cost"))
    tariff = raw("sensor.zonneplan_current_tariff_group")
    rank_raw = raw("sensor.emhass_price_rank_now")
    rank_val = _parse_float(rank_raw)
    soc_val = _parse_float(raw("sensor.sigen_0_plant_battery_soc"))
    batt_w = _parse_float(raw("sensor.sigen_0_plant_battery_power"))
    plan_step = raw("sensor.emhass_plan_active_step")
    net_profit = _parse_float(raw("sensor.emhass_net_electricity_profit_today"))
    planned_profit = _parse_float(raw("sensor.emhass_planned_profit_today"))
    grid_w = _parse_float(raw("sensor.electricity_meter_power_net"))
    pv_w = _parse_float(raw("sensor.emhass_pv_power_w"))
    load_w = _parse_float(raw("sensor.emhass_house_load_sample_w"))

    if batt_w is None:
        batt_text = "--"
    elif batt_w > 10:
        batt_text = f"{_format_watts(batt_w, signed=True)} Charging"
    elif batt_w < -10:
        batt_text = f"{_format_watts(batt_w, signed=True)} Discharging"
    else:
        batt_text = "0 W Idle"

    if grid_w is None:
        grid_text = "--"
    elif grid_w < -10:
        grid_text = f"{_format_watts(grid_w, signed=True)} Export"
    elif grid_w > 10:
        grid_text = f"{_format_watts(grid_w, signed=True)} Import"
    else:
        grid_text = "0 W Balanced"

    soc_num = max(0, min(100, int(round(soc_val)))) if soc_val is not None else 0

    if rank_val is not None:
        price_rank = f"#{int(round(rank_val))}"
    elif rank_raw:
        price_rank = rank_raw.capitalize()
    else:
        price_rank = "--"

    return {
        "Kidsflix.HA.Offline": "true" if offline else "false",
        "Kidsflix.HA.Price": f"€{price:.2f}/kWh" if price is not None else "--",
        "Kidsflix.HA.Tariff": tariff.capitalize() if tariff else "--",
        "Kidsflix.HA.PriceRank": price_rank,
        "Kidsflix.HA.BatterySoc": f"{soc_num}%" if soc_val is not None else "--",
        "Kidsflix.HA.BatterySocNum": str(soc_num),
        "Kidsflix.HA.BatteryPower": batt_text,
        "Kidsflix.HA.PlanStep": plan_step or "--",
        "Kidsflix.HA.NetProfit": _format_eur(net_profit, signed=True),
        "Kidsflix.HA.PlannedProfit": _format_eur(planned_profit, signed=True),
        "Kidsflix.HA.PvPower": _format_watts(pv_w, signed=False),
        "Kidsflix.HA.HouseLoad": _format_watts(load_w, signed=False),
        "Kidsflix.HA.GridPower": grid_text,
    }
