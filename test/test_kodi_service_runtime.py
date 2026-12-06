import importlib
import os
import sys
import tempfile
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
    def _load_service(self):
        orig_path = sys.path[:]
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), orig_path))

        sentinel = object()
        saved_modules = {
            name: sys.modules.get(name, sentinel)
            for name in ("xbmc", "xbmcgui", "service")
        }

        def _restore_modules():
            for name, mod in saved_modules.items():
                if mod is sentinel:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = mod

        self.addCleanup(_restore_modules)

        props = _install_kodi_stubs()
        if ADDON_DIR not in sys.path:
            sys.path.insert(0, ADDON_DIR)
        sys.modules.pop("service", None)
        service = importlib.import_module("service")
        return service, props

    def test_service_loop_publishes_initial_properties_and_player_trigger(self):
        service, props = self._load_service()

        with tempfile.TemporaryDirectory() as clock_dir, tempfile.TemporaryDirectory() as bg_dir, patch.object(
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
        ), patch.object(
            service,
            "fetch_bing_background",
            return_value=os.path.join(bg_dir, "bing_20261206.jpg"),
        ):
            runner = service.KidsflixStatusService(clock_dir=clock_dir, bg_dir=bg_dir)
            runner.player.onPlayBackStopped()
            self.assertTrue(runner.refresh_event.is_set())
            runner.run()

            self.assertEqual(props["Kidsflix.Ready"], "true")
            self.assertEqual(props["Kidsflix.Slot.1.Thumb"], "nfs://x/a.grid.jpg")
            self.assertEqual(props["Kidsflix.HA.Price"], "€0.21/kWh")
            self.assertEqual(props["Kidsflix.HA.Offline"], "false")
            self.assertEqual(props["Kidsflix.BackgroundImage"], os.path.join(bg_dir, "bing_20261206.jpg"))
            self.assertTrue(os.path.isfile(props["Kidsflix.ClockImage"]))

    def test_service_preserves_last_good_values_when_poller_fails(self):
        service, props = self._load_service()

        with tempfile.TemporaryDirectory() as clock_dir:
            runner = service.KidsflixStatusService(clock_dir=clock_dir)
            runner.last_kidsflix = {"enabled": True, "limit": 2, "used": 0, "bonusPlays": 0, "plays": []}
            with patch.object(service, "fetch_kidsflix_status", side_effect=OSError("conn refused")):
                runner.refresh_kidsflix()

            self.assertEqual(props["Kidsflix.Offline"], "true")
            self.assertEqual(props["Kidsflix.Limit"], "2")
            self.assertTrue(os.path.isfile(props["Kidsflix.ClockImage"]))

    def test_service_handles_missing_ha_credentials_and_all_player_events(self):
        service, props = self._load_service()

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

    def test_service_bing_falls_back_to_cached_image_on_error(self):
        service, props = self._load_service()

        with tempfile.TemporaryDirectory() as bg_dir:
            cached = os.path.join(bg_dir, "bing_20261205.jpg")
            with open(cached, "wb") as fh:
                fh.write(b"jpeg-bytes")

            runner = service.KidsflixStatusService(bg_dir=bg_dir)
            with patch.object(service, "fetch_bing_background", side_effect=OSError("offline")):
                runner.refresh_bing()

            self.assertEqual(props["Kidsflix.BackgroundImage"], cached)


if __name__ == "__main__":
    unittest.main()
