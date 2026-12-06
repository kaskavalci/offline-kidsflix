import importlib
import os
import sys
import types
import unittest
from unittest.mock import patch

ADDON_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "kodi", "service.kidsflix.status")
)


def _install_kodi_stubs():
    props = {}

    class FakeWindow:
        def __init__(self, window_id):
            self.window_id = window_id

        def setProperty(self, key, value):
            props[key] = value

    class FakeMonitor:
        def __init__(self):
            self.wait_calls = 0

        def waitForAbort(self, timeout):
            self.wait_calls += 1
            return self.wait_calls >= 2

    class FakePlayer:
        pass

    xbmc_mod = types.ModuleType("xbmc")
    xbmc_mod.LOGWARNING = 3
    xbmc_mod.LOGINFO = 1
    xbmc_mod.Monitor = FakeMonitor
    xbmc_mod.Player = FakePlayer
    xbmc_mod.log = lambda msg, level=1: None

    xbmcgui_mod = types.ModuleType("xbmcgui")
    xbmcgui_mod.Window = FakeWindow

    sys.modules["xbmc"] = xbmc_mod
    sys.modules["xbmcgui"] = xbmcgui_mod
    return props


class TestServiceRuntime(unittest.TestCase):
    def test_service_loop_publishes_initial_properties_and_player_trigger(self):
        props = _install_kodi_stubs()
        if ADDON_DIR not in sys.path:
            sys.path.insert(0, ADDON_DIR)
        if "service" in sys.modules:
            del sys.modules["service"]
        service = importlib.import_module("service")

        with patch.object(
            service,
            "fetch_kidsflix_status",
            return_value={
                "enabled": True,
                "limit": 2,
                "used": 1,
                "bonusPlays": 0,
                "regularRemaining": 1,
                "totalRemaining": 1,
                "totalSlots": 2,
                "windowsEnforced": False,
                "windowsToday": [],
                "inWindow": True,
                "plays": [{"id": "a", "title": "Show A", "playedAt": "", "thumbPath": "nfs://x/a.grid.jpg"}],
            },
        ), patch.object(
            service,
            "load_ha_credentials",
            return_value=("http://192.168.0.75:8123", "tok"),
        ), patch.object(
            service,
            "fetch_ha_states",
            return_value={"sensor.unit_load_cost": {"state": "0.21"}},
        ):
            runner = service.KidsflixStatusService()
            runner.player.onPlayBackStopped()
            self.assertTrue(runner.refresh_event.is_set())
            runner.run()

        self.assertEqual(props["Kidsflix.Ready"], "true")
        self.assertEqual(props["Kidsflix.Slot.1.Thumb"], "nfs://x/a.grid.jpg")
        self.assertEqual(props["Kidsflix.HA.Price"], "€0.21/kWh")
        self.assertEqual(props["Kidsflix.HA.Offline"], "false")

    def test_service_preserves_last_good_values_when_poller_fails(self):
        props = _install_kodi_stubs()
        if ADDON_DIR not in sys.path:
            sys.path.insert(0, ADDON_DIR)
        if "service" in sys.modules:
            del sys.modules["service"]
        service = importlib.import_module("service")

        runner = service.KidsflixStatusService()
        runner.last_kidsflix = {"enabled": True, "limit": 2, "used": 0, "bonusPlays": 0, "plays": []}
        with patch.object(service, "fetch_kidsflix_status", side_effect=OSError("conn refused")):
            runner.refresh_kidsflix()

        self.assertEqual(props["Kidsflix.Offline"], "true")
        self.assertEqual(props["Kidsflix.Limit"], "2")

    def test_service_handles_missing_ha_credentials_and_all_player_events(self):
        props = _install_kodi_stubs()
        if ADDON_DIR not in sys.path:
            sys.path.insert(0, ADDON_DIR)
        if "service" in sys.modules:
            del sys.modules["service"]
        service = importlib.import_module("service")

        runner = service.KidsflixStatusService()
        runner.last_ha = {"sensor.unit_load_cost": {"state": "0.19"}}
        with patch.object(service, "load_ha_credentials", side_effect=FileNotFoundError("missing settings.xml")):
            runner.refresh_ha()

        self.assertEqual(props["Kidsflix.HA.Offline"], "true")
        self.assertEqual(props["Kidsflix.HA.Price"], "€0.19/kWh")

        for hook in ("onAVStarted", "onPlayBackStopped", "onPlayBackEnded"):
            runner.refresh_event.clear()
            getattr(runner.player, hook)()
            self.assertTrue(runner.refresh_event.is_set(), f"{hook} did not set refresh_event")


if __name__ == "__main__":
    unittest.main()
