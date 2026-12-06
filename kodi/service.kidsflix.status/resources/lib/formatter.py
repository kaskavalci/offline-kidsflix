from datetime import datetime, timedelta
import math
from typing import Dict, List, Optional, Tuple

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


def _format_kwh(kwh: Optional[float]) -> str:
    if kwh is None:
        return "--"
    if abs(kwh) >= 1.0:
        return f"{kwh:.1f} kWh"
    return f"{kwh:.2f} kWh"


def _format_eur(val: Optional[float], signed: bool = True) -> str:
    if val is None:
        return "--"
    if signed:
        sign = "+" if val > 0 else ("-" if val < 0 else "")
        return f"{sign}€{abs(val):.2f}"
    return f"€{val:.2f}"


def _local_dt(iso_str: str) -> Optional[datetime]:
    if not iso_str:
        return None
    try:
        cleaned = iso_str.replace("Z", "+00:00")
        return datetime.fromisoformat(cleaned).astimezone()
    except ValueError:
        return None


def _local_hhmm(iso_str: str) -> str:
    dt = _local_dt(iso_str)
    return dt.strftime("%H:%M") if dt is not None else ""


def _format_price_rank_forecast(
    rank_raw: str,
    unit_load_entry: Optional[dict],
) -> Tuple[str, str]:
    """Return (current_rank_until_text, next_low_window_text) from HA forecasts."""
    rank_val = _parse_float(rank_raw)
    if rank_val is not None:
        rank_label = f"#{int(round(rank_val))}"
    elif rank_raw:
        rank_label = rank_raw.capitalize()
    else:
        return "--", "--"

    now_rank = rank_raw.strip().lower()
    attrs = (unit_load_entry or {}).get("attributes") or {}
    raw_forecasts = attrs.get("unit_load_cost_forecasts")
    if not isinstance(raw_forecasts, list) or len(raw_forecasts) < 2:
        return rank_label, "--"

    points: List[Tuple[datetime, float]] = []
    for item in raw_forecasts:
        if not isinstance(item, dict):
            continue
        dt = _local_dt(str(item.get("date") or ""))
        price = _parse_float(item.get("unit_load_cost"))
        if dt is not None and price is not None:
            points.append((dt, price))

    if len(points) < 2:
        return rank_label, "--"

    sorted_prices = sorted(p for _, p in points)
    q25 = sorted_prices[len(sorted_prices) // 4]
    q75 = sorted_prices[(3 * len(sorted_prices)) // 4]
    flat = q25 >= q75

    def classify(idx: int, price: float) -> str:
        if idx == 0 and now_rank in ("low", "mid", "high"):
            return now_rank
        if flat:
            return now_rank
        if price < q25:
            return "low"
        if price >= q75:
            return "high"
        return "mid"

    ranks = [classify(i, p) for i, (_, p) in enumerate(points)]

    until_dt: Optional[datetime] = None
    for i in range(1, len(points)):
        if ranks[i] != ranks[0]:
            until_dt = points[i][0]
            break

    if until_dt is not None:
        rank_until = f"{rank_label} until {until_dt.strftime('%H:%M')}"
    else:
        rank_until = f"{rank_label} (to {points[-1][0].strftime('%H:%M')})"

    if ranks[0] == "low":
        low_end = until_dt or (points[-1][0] + timedelta(minutes=15))
        return rank_until, f"Now until {low_end.strftime('%H:%M')}"

    low_start_idx: Optional[int] = None
    for i in range(1, len(points)):
        if ranks[i] == "low":
            low_start_idx = i
            break

    if low_start_idx is None:
        best_dt, best_price = min(points[1:], key=lambda pair: pair[1])
        return rank_until, f"Best {best_dt.strftime('%H:%M')} (€{best_price:.2f})"

    low_end_idx = low_start_idx
    while low_end_idx + 1 < len(points):
        if ranks[low_end_idx + 1] == "low":
            low_end_idx += 1
            continue
        # Bridge a brief <=2-slot (30 min) mid-price blip when low resumes right after
        if (
            low_end_idx + 2 < len(points)
            and ranks[low_end_idx + 1] != "high"
            and ranks[low_end_idx + 2] == "low"
        ):
            low_end_idx += 2
            continue
        if (
            low_end_idx + 3 < len(points)
            and ranks[low_end_idx + 1] != "high"
            and ranks[low_end_idx + 2] != "high"
            and ranks[low_end_idx + 3] == "low"
        ):
            low_end_idx += 3
            continue
        break

    start_hhmm = points[low_start_idx][0].strftime("%H:%M")
    min_low_price = min(
        points[i][1] for i in range(low_start_idx, low_end_idx + 1) if ranks[i] == "low"
    )
    if low_end_idx + 1 < len(points):
        end_hhmm = points[low_end_idx + 1][0].strftime("%H:%M")
        return rank_until, f"{start_hhmm}–{end_hhmm} (€{min_low_price:.2f})"
    step = points[1][0] - points[0][0]
    if step <= timedelta(0):
        step = timedelta(minutes=15)
    horizon_end_hhmm = (points[low_end_idx][0] + step).strftime("%H:%M")
    return rank_until, f"{start_hhmm}–{horizon_end_hhmm}+ (€{min_low_price:.2f})"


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
            "Kidsflix.LimitReached": "false",
            "Kidsflix.DisplaySlots": "0",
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
    limit_reached = total_remaining <= 0
    display_slots = total_slots + 1 if limit_reached else total_slots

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
        "Kidsflix.LimitReached": "true" if limit_reached else "false",
        "Kidsflix.DisplaySlots": str(display_slots),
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
            "Kidsflix.HA.PriceRank": "--",
            "Kidsflix.HA.NextLowPrice": "--",
            "Kidsflix.HA.BatterySoc": "--",
            "Kidsflix.HA.BatterySocNum": "0",
            "Kidsflix.HA.BatteryPower": "--",
            "Kidsflix.HA.PlanStep": "--",
            "Kidsflix.HA.NetProfit": "--",
            "Kidsflix.HA.ElecIn": "--",
            "Kidsflix.HA.ElecOut": "--",
            "Kidsflix.HA.GasToday": "--",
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

    unit_load_entry = states.get("sensor.unit_load_cost")
    price = _parse_float(raw("sensor.unit_load_cost"))
    rank_raw = raw("sensor.emhass_price_rank_now")
    price_rank, next_low_price = _format_price_rank_forecast(rank_raw, unit_load_entry)
    soc_val = _parse_float(raw("sensor.sigen_0_plant_battery_soc"))
    batt_w = _parse_float(raw("sensor.sigen_0_plant_battery_power"))
    plan_step = raw("sensor.emhass_plan_active_step")
    net_profit = _parse_float(raw("sensor.emhass_net_electricity_profit_today"))
    elec_in = _parse_float(raw("sensor.zonneplan_electricity_consumption_today"))
    elec_out = _parse_float(raw("sensor.zonneplan_electricity_returned_today"))
    gas_m3 = _parse_float(raw("sensor.gas_today"))
    gas_cost = _parse_float(raw("sensor.zonneplan_gas_delivery_costs_today"))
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

    if gas_m3 is None:
        gas_today = "--"
    elif gas_cost is not None:
        gas_today = f"{gas_m3:.2f} m³ (€{gas_cost:.2f})"
    else:
        gas_today = f"{gas_m3:.2f} m³"

    soc_num = max(0, min(100, int(round(soc_val)))) if soc_val is not None else 0

    return {
        "Kidsflix.HA.Offline": "true" if offline else "false",
        "Kidsflix.HA.Price": f"€{price:.2f}/kWh" if price is not None else "--",
        "Kidsflix.HA.PriceRank": price_rank,
        "Kidsflix.HA.NextLowPrice": next_low_price,
        "Kidsflix.HA.BatterySoc": f"{soc_num}%" if soc_val is not None else "--",
        "Kidsflix.HA.BatterySocNum": str(soc_num),
        "Kidsflix.HA.BatteryPower": batt_text,
        "Kidsflix.HA.PlanStep": plan_step or "--",
        "Kidsflix.HA.NetProfit": _format_eur(net_profit, signed=True),
        "Kidsflix.HA.ElecIn": _format_kwh(elec_in),
        "Kidsflix.HA.ElecOut": _format_kwh(elec_out),
        "Kidsflix.HA.GasToday": gas_today,
        "Kidsflix.HA.PvPower": _format_watts(pv_w, signed=False),
        "Kidsflix.HA.HouseLoad": _format_watts(load_w, signed=False),
        "Kidsflix.HA.GridPower": grid_text,
    }
