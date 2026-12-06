import xml.etree.ElementTree as ET
from typing import Tuple

DEFAULT_WEATHER_HA_SETTINGS = "/storage/.kodi/userdata/addon_data/weather.ha/settings.xml"


def load_ha_credentials(settings_path: str = DEFAULT_WEATHER_HA_SETTINGS) -> Tuple[str, str]:
    """Read ha_server and ha_key from weather.ha settings.xml."""
    tree = ET.parse(settings_path)
    root = tree.getroot()
    values = {}
    for elem in root.findall(".//setting"):
        setting_id = elem.attrib.get("id")
        if setting_id in ("ha_server", "ha_key"):
            values[setting_id] = (elem.text or "").strip()

    ha_server = values.get("ha_server", "").rstrip("/")
    ha_key = values.get("ha_key", "")
    if not ha_server or not ha_key:
        raise ValueError(f"Missing ha_server or ha_key in {settings_path}")
    return ha_server, ha_key
