import os
import sys
import threading
import time

import xbmc
import xbmcgui

LIB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from formatter import format_ha_properties, format_kidsflix_properties
from ha_config import load_ha_credentials
from pollers import HA_ENTITY_IDS, fetch_ha_states, fetch_kidsflix_status

HOME_WINDOW_ID = 10000
KIDSFLIX_POLL_INTERVAL = 15.0
HA_POLL_INTERVAL = 30.0


def _publish_properties(window, props: dict) -> None:
    for key, value in props.items():
        window.setProperty(key, str(value))


class _PlayerWatcher(xbmc.Player):
    def __init__(self, refresh_event: threading.Event):
        super().__init__()
        self._refresh_event = refresh_event

    def onAVStarted(self):
        self._refresh_event.set()

    def onPlayBackStopped(self):
        self._refresh_event.set()

    def onPlayBackEnded(self):
        self._refresh_event.set()


class KidsflixStatusService:
    def __init__(self):
        self.window = xbmcgui.Window(HOME_WINDOW_ID)
        self.monitor = xbmc.Monitor()
        self.refresh_event = threading.Event()
        self.player = _PlayerWatcher(self.refresh_event)
        self.last_kidsflix = None
        self.last_ha = None

    def refresh_kidsflix(self) -> None:
        try:
            payload = fetch_kidsflix_status()
            self.last_kidsflix = payload
            _publish_properties(self.window, format_kidsflix_properties(payload, offline=False))
        except Exception as exc:
            xbmc.log(f"[service.kidsflix.status] Kidsflix poll error: {exc}", xbmc.LOGWARNING)
            _publish_properties(
                self.window, format_kidsflix_properties(self.last_kidsflix, offline=True)
            )

    def refresh_ha(self) -> None:
        try:
            ha_server, ha_key = load_ha_credentials()
            states = fetch_ha_states(ha_server, ha_key, entity_ids=HA_ENTITY_IDS)
            self.last_ha = states
            _publish_properties(self.window, format_ha_properties(states, offline=False))
        except Exception as exc:
            xbmc.log(f"[service.kidsflix.status] HA poll error: {exc}", xbmc.LOGWARNING)
            _publish_properties(self.window, format_ha_properties(self.last_ha, offline=True))

    def run(self) -> None:
        next_kidsflix = 0.0
        next_ha = 0.0
        while True:
            now = time.monotonic()
            if self.refresh_event.is_set() or now >= next_kidsflix:
                self.refresh_event.clear()
                self.refresh_kidsflix()
                next_kidsflix = time.monotonic() + KIDSFLIX_POLL_INTERVAL
            if now >= next_ha:
                self.refresh_ha()
                next_ha = time.monotonic() + HA_POLL_INTERVAL
            if self.monitor.waitForAbort(1.0):
                break


if __name__ == "__main__":
    KidsflixStatusService().run()
