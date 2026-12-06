import os
import sys
import unittest

LIB_DIR = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "kodi",
        "service.kidsflix.status",
        "resources",
        "lib",
    )
)
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from formatter import MAX_SLOTS, format_ha_properties, format_kidsflix_properties


class TestFormatter(unittest.TestCase):
    def test_format_kidsflix_properties_played_open_bonus_and_clear_tail(self):
        props = format_kidsflix_properties(
            {
                "enabled": True,
                "limit": 3,
                "used": 2,
                "bonusPlays": 1,
                "regularRemaining": 1,
                "totalRemaining": 2,
                "totalSlots": 4,
                "windowsEnforced": True,
                "windowsToday": [{"start": "16:00", "end": "19:00"}],
                "inWindow": True,
                "plays": [
                    {
                        "id": "ep1",
                        "title": "Bluey - Hammerbarn",
                        "playedAt": "2026-12-06T09:15:00Z",
                        "thumbPath": "nfs://192.168.0.238/export/alpha/bluey.grid.jpg",
                    },
                    {
                        "id": "ep2",
                        "title": "Peppa Pig - Muddy Puddles",
                        "playedAt": "2026-12-06T09:45:00Z",
                        "thumbPath": "nfs://192.168.0.238/export/alpha/peppa.grid.jpg",
                    },
                ],
            }
        )

        self.assertEqual(props["Kidsflix.Ready"], "true")
        self.assertEqual(props["Kidsflix.Offline"], "false")
        self.assertEqual(props["Kidsflix.Remaining"], "2")
        self.assertEqual(props["Kidsflix.LimitReached"], "false")
        self.assertEqual(props["Kidsflix.DisplaySlots"], "4")
        self.assertEqual(props["Kidsflix.OverflowCount"], "0")
        self.assertEqual(props["Kidsflix.HasOverflow"], "false")
        self.assertEqual(props["Kidsflix.StatusText"], "2 of 4 plays left · +1 Bonus")
        self.assertEqual(props["Kidsflix.WindowText"], "Allowed 16:00–19:00")

        self.assertEqual(props["Kidsflix.Slot.1.State"], "played")
        self.assertEqual(props["Kidsflix.Slot.1.Title"], "Bluey - Hammerbarn")
        self.assertEqual(
            props["Kidsflix.Slot.1.Thumb"],
            "nfs://192.168.0.238/export/alpha/bluey.grid.jpg",
        )
        self.assertEqual(props["Kidsflix.Slot.2.State"], "played")
        self.assertEqual(props["Kidsflix.Slot.3.State"], "open")
        self.assertEqual(props["Kidsflix.Slot.3.Title"], "Play 3 Available")
        self.assertEqual(props["Kidsflix.Slot.4.State"], "bonus")
        self.assertEqual(props["Kidsflix.Slot.4.Title"], "Bonus Slot")
        self.assertEqual(props["Kidsflix.Slot.5.State"], "")
        self.assertEqual(props[f"Kidsflix.Slot.{MAX_SLOTS}.State"], "")

    def test_format_kidsflix_properties_overflow_and_outside_window(self):
        props = format_kidsflix_properties(
            {
                "enabled": True,
                "limit": 10,
                "used": 0,
                "bonusPlays": 0,
                "regularRemaining": 10,
                "totalRemaining": 10,
                "totalSlots": 10,
                "windowsEnforced": True,
                "windowsToday": [{"start": "16:00", "end": "19:00"}],
                "inWindow": False,
                "plays": [],
            }
        )
        self.assertEqual(props["Kidsflix.OverflowCount"], "2")
        self.assertEqual(props["Kidsflix.HasOverflow"], "true")
        self.assertEqual(props["Kidsflix.WindowText"], "Outside Hours (16:00–19:00)")

    def test_format_ha_properties_formats_units_and_handles_unavailable(self):
        states = {
            "sensor.unit_load_cost": {
                "state": "0.184",
                "attributes": {
                    "unit_load_cost_forecasts": [
                        {"date": "2026-12-06T15:00:00+01:00", "unit_load_cost": "0.184"},
                        {"date": "2026-12-06T15:15:00+01:00", "unit_load_cost": "0.24"},
                        {"date": "2026-12-06T15:30:00+01:00", "unit_load_cost": "0.26"},
                        {"date": "2026-12-06T15:45:00+01:00", "unit_load_cost": "0.12"},
                    ]
                },
            },
            "sensor.emhass_price_rank_now": {"state": "mid"},
            "sensor.sigen_0_plant_battery_soc": {"state": "78.2"},
            "sensor.sigen_0_plant_battery_power": {"state": "1240"},
            "sensor.emhass_plan_active_step": {"state": "charge_pv"},
            "sensor.emhass_net_electricity_profit_today": {"state": "2.45"},
            "sensor.zonneplan_electricity_consumption_today": {"state": "8.599"},
            "sensor.zonneplan_electricity_returned_today": {"state": "0.04"},
            "sensor.gas_today": {"state": "1.800"},
            "sensor.zonneplan_gas_delivery_costs_today": {"state": "3.0614"},
            "sensor.electricity_meter_power_net": {"state": "-320"},
            "sensor.emhass_pv_power_w": {"state": "2400"},
            "sensor.emhass_house_load_sample_w": {"state": "unavailable"},
        }
        props = format_ha_properties(states)
        self.assertEqual(props["Kidsflix.HA.Offline"], "false")
        self.assertEqual(props["Kidsflix.HA.Price"], "€0.18/kWh")
        self.assertEqual(props["Kidsflix.HA.PriceRank"], "Mid until 15:30")
        self.assertEqual(props["Kidsflix.HA.NextLowPrice"], "15:45–16:00+ (€0.12)")
        self.assertEqual(props["Kidsflix.HA.BatterySoc"], "78%")
        self.assertEqual(props["Kidsflix.HA.BatterySocNum"], "78")
        self.assertEqual(props["Kidsflix.HA.BatteryPower"], "+1.2 kW Charging")
        self.assertEqual(props["Kidsflix.HA.PlanStep"], "charge_pv")
        self.assertEqual(props["Kidsflix.HA.NetProfit"], "+€2.45")
        self.assertEqual(props["Kidsflix.HA.ElecIn"], "8.6 kWh")
        self.assertEqual(props["Kidsflix.HA.ElecOut"], "0.04 kWh")
        self.assertEqual(props["Kidsflix.HA.GasToday"], "1.80 m³ (€3.06)")
        self.assertEqual(props["Kidsflix.HA.GridPower"], "-320 W Export")
        self.assertEqual(props["Kidsflix.HA.PvPower"], "2.4 kW")
        self.assertEqual(props["Kidsflix.HA.HouseLoad"], "--")
        self.assertNotIn("Kidsflix.HA.Tariff", props)
        self.assertNotIn("Kidsflix.HA.PlannedProfit", props)

    def test_format_kidsflix_properties_none_paused_and_limit_reached(self):
        offline_props = format_kidsflix_properties(None, offline=True)
        self.assertEqual(offline_props["Kidsflix.Ready"], "false")
        self.assertEqual(offline_props["Kidsflix.Offline"], "true")
        self.assertEqual(offline_props["Kidsflix.StatusText"], "Kidsflix Unavailable")
        self.assertEqual(offline_props["Kidsflix.WindowText"], "--")
        self.assertEqual(offline_props[f"Kidsflix.Slot.{MAX_SLOTS}.Time"], "")

        paused_props = format_kidsflix_properties(
            {
                "enabled": False,
                "limit": 3,
                "used": 1,
                "totalRemaining": 2,
                "totalSlots": 3,
                "windowsEnforced": False,
            }
        )
        self.assertEqual(paused_props["Kidsflix.Enabled"], "false")
        self.assertEqual(paused_props["Kidsflix.StatusText"], "Playback Paused")
        self.assertEqual(paused_props["Kidsflix.WindowText"], "Allowed Anytime")

        limit_props = format_kidsflix_properties(
            {
                "enabled": True,
                "limit": 2,
                "used": 2,
                "totalRemaining": 0,
                "totalSlots": 2,
                "windowsEnforced": True,
                "windowsToday": [],
                "inWindow": False,
                "plays": [],
            }
        )
        self.assertEqual(limit_props["Kidsflix.StatusText"], "Limit Reached (2/2)")
        self.assertEqual(limit_props["Kidsflix.LimitReached"], "true")
        self.assertEqual(limit_props["Kidsflix.DisplaySlots"], "3")
        self.assertEqual(limit_props["Kidsflix.WindowText"], "No Play Windows Today")

    def test_format_ha_properties_none_and_idle_discharging_import(self):
        offline_props = format_ha_properties(None, offline=True)
        self.assertEqual(offline_props["Kidsflix.HA.Offline"], "true")
        self.assertEqual(offline_props["Kidsflix.HA.Price"], "--")
        self.assertEqual(offline_props["Kidsflix.HA.BatterySocNum"], "0")

        props = format_ha_properties(
            {
                "sensor.sigen_0_plant_battery_power": {"state": "-850"},
                "sensor.electricity_meter_power_net": {"state": "1550"},
                "sensor.emhass_net_electricity_profit_today": {"state": "-1.2"},
                "sensor.gas_today": {"state": "2.35"},
                "sensor.sigen_0_plant_battery_soc": {"state": "105"},
            }
        )
        self.assertEqual(props["Kidsflix.HA.BatteryPower"], "-850 W Discharging")
        self.assertEqual(props["Kidsflix.HA.GridPower"], "+1.6 kW Import")
        self.assertEqual(props["Kidsflix.HA.NetProfit"], "-€1.20")
        self.assertEqual(props["Kidsflix.HA.GasToday"], "2.35 m³")
        self.assertEqual(props["Kidsflix.HA.BatterySoc"], "100%")
        self.assertEqual(props["Kidsflix.HA.BatterySocNum"], "100")

        idle_props = format_ha_properties(
            {
                "sensor.sigen_0_plant_battery_power": {"state": "5"},
                "sensor.electricity_meter_power_net": {"state": "-5"},
            }
        )
        self.assertEqual(idle_props["Kidsflix.HA.BatteryPower"], "0 W Idle")
        self.assertEqual(idle_props["Kidsflix.HA.GridPower"], "0 W Balanced")

    def test_format_ha_properties_string_price_rank_and_non_finite_floats(self):
        props = format_ha_properties(
            {
                "sensor.emhass_price_rank_now": {"state": "mid"},
                "sensor.unit_load_cost": {"state": "nan"},
                "sensor.emhass_pv_power_w": {"state": "inf"},
                "sensor.sigen_0_plant_battery_soc": {"state": "-inf"},
            }
        )
        self.assertEqual(props["Kidsflix.HA.PriceRank"], "Mid")
        self.assertEqual(props["Kidsflix.HA.Price"], "--")
        self.assertEqual(props["Kidsflix.HA.PvPower"], "--")
        self.assertEqual(props["Kidsflix.HA.BatterySoc"], "--")
        self.assertEqual(props["Kidsflix.HA.BatterySocNum"], "0")

        empty_rank_props = format_ha_properties(
            {"sensor.emhass_price_rank_now": {"state": "unknown"}}
        )
        self.assertEqual(empty_rank_props["Kidsflix.HA.PriceRank"], "--")
        self.assertEqual(empty_rank_props["Kidsflix.HA.NextLowPrice"], "--")

        low_now_props = format_ha_properties(
            {
                "sensor.emhass_price_rank_now": {"state": "low"},
                "sensor.unit_load_cost": {
                    "state": "0.10",
                    "attributes": {
                        "unit_load_cost_forecasts": [
                            {"date": "2026-12-06T15:00:00+01:00", "unit_load_cost": "0.10"},
                            {"date": "2026-12-06T15:15:00+01:00", "unit_load_cost": "0.11"},
                            {"date": "2026-12-06T15:30:00+01:00", "unit_load_cost": "0.22"},
                            {"date": "2026-12-06T15:45:00+01:00", "unit_load_cost": "0.23"},
                            {"date": "2026-12-06T16:00:00+01:00", "unit_load_cost": "0.24"},
                            {"date": "2026-12-06T16:15:00+01:00", "unit_load_cost": "0.25"},
                            {"date": "2026-12-06T16:30:00+01:00", "unit_load_cost": "0.28"},
                            {"date": "2026-12-06T16:45:00+01:00", "unit_load_cost": "0.30"},
                        ]
                    },
                },
            }
        )
        self.assertEqual(low_now_props["Kidsflix.HA.PriceRank"], "Low until 15:30")
        self.assertEqual(low_now_props["Kidsflix.HA.NextLowPrice"], "Now until 15:30")

        midnight_bridge_props = format_ha_properties(
            {
                "sensor.emhass_price_rank_now": {"state": "mid"},
                "sensor.unit_load_cost": {
                    "state": "0.46",
                    "attributes": {
                        "unit_load_cost_forecasts": [
                            {"date": "2026-12-06T21:45:00+01:00", "unit_load_cost": "0.49"},
                            {"date": "2026-12-06T22:00:00+01:00", "unit_load_cost": "0.50"},
                            {"date": "2026-12-06T22:15:00+01:00", "unit_load_cost": "0.51"},
                            {"date": "2026-12-06T22:30:00+01:00", "unit_load_cost": "0.54"},
                            {"date": "2026-12-06T22:45:00+01:00", "unit_load_cost": "0.48"},
                            {"date": "2026-12-06T23:00:00+01:00", "unit_load_cost": "0.47"},
                            {"date": "2026-12-06T23:15:00+01:00", "unit_load_cost": "0.52"},
                            {"date": "2026-12-06T23:30:00+01:00", "unit_load_cost": "0.53"},
                            {"date": "2026-12-06T23:45:00+01:00", "unit_load_cost": "0.42"},
                            {"date": "2026-12-07T00:00:00+01:00", "unit_load_cost": "0.44"},
                            {"date": "2026-12-07T00:15:00+01:00", "unit_load_cost": "0.41"},
                            {"date": "2026-12-07T00:30:00+01:00", "unit_load_cost": "0.40"},
                        ]
                    },
                },
            }
        )
        self.assertEqual(
            midnight_bridge_props["Kidsflix.HA.NextLowPrice"],
            "23:45–00:45+ (€0.40)",
        )

    def test_format_kidsflix_properties_handles_none_integer_fields(self):
        props = format_kidsflix_properties(
            {
                "enabled": True,
                "limit": None,
                "used": None,
                "bonusPlays": None,
                "regularRemaining": None,
                "totalRemaining": None,
                "totalSlots": None,
                "plays": None,
            }
        )
        self.assertEqual(props["Kidsflix.Used"], "0")
        self.assertEqual(props["Kidsflix.Limit"], "0")
        self.assertEqual(props["Kidsflix.Bonus"], "0")
        self.assertEqual(props["Kidsflix.Remaining"], "0")
        self.assertEqual(props["Kidsflix.TotalSlots"], "0")
        self.assertEqual(props["Kidsflix.OverflowCount"], "0")
        self.assertEqual(props["Kidsflix.StatusText"], "Limit Reached (0/0)")


if __name__ == "__main__":
    unittest.main()
