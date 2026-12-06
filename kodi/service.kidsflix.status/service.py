from datetime import datetime
import os
import sys
import tempfile
import threading
import time

import xbmc
import xbmcgui

LIB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from clock_renderer import write_clock_png
from formatter import format_ha_properties, format_kidsflix_properties
from ha_config import load_ha_credentials
from pollers import (
    HA_ENTITY_IDS,
    fetch_bing_background,
    fetch_ha_states,
    fetch_kidsflix_status,
    latest_cached_bing_background,
    read_bing_caption,
)

HOME_WINDOW_ID = 10000
KIDSFLIX_POLL_INTERVAL = 15.0
HA_POLL_INTERVAL = 30.0
BING_POLL_INTERVAL = 3600.0


def _default_temp_subdir(name: str) -> str:
    kodi_temp = "/storage/.kodi/temp"
    if os.path.isdir(kodi_temp):
        return os.path.join(kodi_temp, name)
    return os.path.join(tempfile.gettempdir(), name)


def _default_clock_dir() -> str:
    return _default_temp_subdir("kidsflix_clock")


def _default_bg_dir() -> str:
    return _default_temp_subdir("kidsflix_bg")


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
    def __init__(self, clock_dir: str = None, bg_dir: str = None):
        self.window = xbmcgui.Window(HOME_WINDOW_ID)
        self.monitor = xbmc.Monitor()
        self.refresh_event = threading.Event()
        self.player = _PlayerWatcher(self.refresh_event)
        self.last_kidsflix = None
        self.last_ha = None
        self.clock_dir = clock_dir or _default_clock_dir()
        self.bg_dir = bg_dir or _default_bg_dir()

    def refresh_clock(self, now_dt: datetime = None) -> None:
        try:
            current_dt = now_dt or datetime.now()
            status = self.last_kidsflix or {}
            windows = status.get("windowsToday") or []
            enforced = bool(status.get("windowsEnforced", False))
            in_window = bool(status.get("inWindow", True))
            clock_path = write_clock_png(
                output_dir=self.clock_dir,
                now_dt=current_dt,
                windows=windows,
                enforced=enforced,
                in_window=in_window,
            )
            self.window.setProperty("Kidsflix.ClockImage", clock_path)
        except Exception as exc:
            xbmc.log(f"[service.kidsflix.status] Clock render error: {exc}", xbmc.LOGWARNING)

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
        self.refresh_clock()

    def refresh_ha(self) -> None:
        try:
            ha_server, ha_key = load_ha_credentials()
            states = fetch_ha_states(ha_server, ha_key, entity_ids=HA_ENTITY_IDS)
            self.last_ha = states
            _publish_properties(self.window, format_ha_properties(states, offline=False))
        except Exception as exc:
            xbmc.log(f"[service.kidsflix.status] HA poll error: {exc}", xbmc.LOGWARNING)
            _publish_properties(self.window, format_ha_properties(self.last_ha, offline=True))

    def refresh_bing(self) -> None:
        try:
            bg_path = fetch_bing_background(self.bg_dir)
            self.window.setProperty("Kidsflix.BackgroundImage", bg_path)
            self.window.setProperty("Kidsflix.BackgroundCaption", read_bing_caption(bg_path))
        except Exception as exc:
            xbmc.log(f"[service.kidsflix.status] Bing background error: {exc}", xbmc.LOGWARNING)
            cached = latest_cached_bing_background(self.bg_dir)
            if cached:
                self.window.setProperty("Kidsflix.BackgroundImage", cached)
                self.window.setProperty("Kidsflix.BackgroundCaption", read_bing_caption(cached))

    def run(self) -> None:
        next_kidsflix = 0.0
        next_ha = 0.0
        next_bing = 0.0
        last_clock_minute = None
        while True:
            now = time.monotonic()
            if self.refresh_event.is_set() or now >= next_kidsflix:
                self.refresh_event.clear()
                self.refresh_kidsflix()
                next_kidsflix = time.monotonic() + KIDSFLIX_POLL_INTERVAL
                last_clock_minute = datetime.now().strftime("%Y%m%d%H%M")
            else:
                current_dt = datetime.now()
                minute_key = current_dt.strftime("%Y%m%d%H%M")
                if minute_key != last_clock_minute:
                    self.refresh_clock(current_dt)
                    last_clock_minute = minute_key
            if now >= next_ha:
                self.refresh_ha()
                next_ha = time.monotonic() + HA_POLL_INTERVAL
            if now >= next_bing:
                self.refresh_bing()
                next_bing = time.monotonic() + BING_POLL_INTERVAL
            if self.monitor.waitForAbort(1.0):
                break


if __name__ == "__main__":
    KidsflixStatusService().run()
