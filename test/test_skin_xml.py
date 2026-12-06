import os
import unittest
import xml.etree.ElementTree as ET

SKIN_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "kodi", "skin.estuary.kidsflix")
)


def _expand_element(elem: ET.Element, templates: dict, params: dict | None = None) -> str:
    """Recursively expand parameterized <include content="..."> calls."""
    text = ET.tostring(elem, encoding="unicode")
    if params:
        for key, val in params.items():
            text = text.replace(f"$PARAM[{key}]", val)
    expanded_elem = ET.fromstring(text)
    chunks = [text]
    for call in expanded_elem.findall(".//include[@content]"):
        target = call.attrib["content"]
        tpl_elem = templates.get(target)
        if tpl_elem is None:
            continue
        call_params = {
            p.attrib["name"]: p.attrib["value"] for p in call.findall("./param")
        }
        chunks.append(_expand_element(tpl_elem, templates, call_params))
    return "\n".join(chunks)


def _expand_home_dashboard(inc_root: ET.Element) -> str:
    """Expand parameterized <include content="..."> calls inside KidsflixHomeDashboard."""
    templates = {
        inc.attrib["name"]: inc for inc in inc_root.findall("./include[@name]")
    }
    dashboard = templates.get("KidsflixHomeDashboard")
    if dashboard is None:
        return ""
    return _expand_element(dashboard, templates)


class TestSkinXml(unittest.TestCase):
    def test_addon_xml_has_kidsflix_skin_id_and_1080p_default(self):
        tree = ET.parse(os.path.join(SKIN_DIR, "addon.xml"))
        root = tree.getroot()
        self.assertEqual(root.attrib.get("id"), "skin.estuary.kidsflix")
        self.assertEqual(root.attrib.get("name"), "Estuary Kidsflix")
        res_nodes = root.findall("./extension[@point='xbmc.gui.skin']/res")
        self.assertTrue(
            any(
                r.attrib.get("width") == "1920"
                and r.attrib.get("height") == "1080"
                and r.attrib.get("default") == "true"
                for r in res_nodes
            )
        )

    def test_home_and_includes_parse_and_bind_required_properties(self):
        home_path = os.path.join(SKIN_DIR, "xml", "Home.xml")
        inc_path = os.path.join(SKIN_DIR, "xml", "Includes_Kidsflix.xml")

        home_tree = ET.parse(home_path)
        inc_tree = ET.parse(inc_path)

        default_ctrl = home_tree.findtext("./defaultcontrol")
        self.assertEqual(default_ctrl, "9100")

        with open(home_path, encoding="utf-8") as fh:
            home_text = fh.read()
        inc_root = inc_tree.getroot()
        expanded_text = _expand_home_dashboard(inc_root)

        self.assertIn("<include>KidsflixHomeDashboard</include>", home_text)
        self.assertIn("Window(Home).Property(Kidsflix.BackgroundImage)", home_text)
        self.assertIn("!Player.HasVideo", home_text)
        self.assertNotIn("!Player.HasMedia", home_text)
        self.assertIn("special://skin/extras/glass-panel.png", expanded_text)
        self.assertIn('colordiffuse="55FFFFFF"', expanded_text)
        self.assertIn('colordiffuse="40F1F5F9"', expanded_text)
        self.assertIn('colordiffuse="22FFFFFF"', expanded_text)
        self.assertIn('colordiffuse="FF0284C7"', expanded_text)
        self.assertIn("<textcolor>FF0F172A</textcolor>", expanded_text)
        self.assertIn("ActivateWindow(Videos,videodb://movies/titles/,return)", expanded_text)
        self.assertIn("ActivateWindow(Videos,videodb://tvshows/titles/,return)", expanded_text)
        self.assertIn("ActivateWindow(favouritesbrowser)", expanded_text)
        self.assertIn("Kidsflix.BackgroundCaption", expanded_text)
        for required in (
            "Weather.Temperature",
            "Weather.Conditions",
            "Daily.1.ShortDay",
            "Daily.2.ShortDay",
            "Daily.3.ShortDay",
            "Kidsflix.HA.Price",
            "Kidsflix.HA.PriceRank",
            "Kidsflix.HA.NextLowPrice",
            "Kidsflix.HA.BatterySocNum",
            "Kidsflix.HA.NetProfit",
            "Kidsflix.HA.ElecIn",
            "Kidsflix.HA.ElecOut",
            "Kidsflix.HA.GasToday",
            "Kidsflix.HA.PvPower",
            "Kidsflix.StatusText",
            "Kidsflix.ClockImage",
            "Kidsflix.LimitReached",
            "Kidsflix.Slot.1.Thumb",
            "Kidsflix.Slot.8.State",
            "special://skin/extras/nijntje-tv.png",
            "ActivateWindow(Videos,root)",
            "ActivateWindow(AddonBrowser)",
            "ActivateWindow(Settings)",
            "ActivateWindow(ShutdownMenu)",
            "fallback=\"resource://resource.images.weathericons.default/na.png\"",
            "!String.IsEmpty(Window(weather).Property(Current.OutlookIcon))",
            "!String.IsEmpty(Window(weather).Property(Daily.1.OutlookIcon))",
            "<width>1408</width>",
            "icons/infodialogs/play.png",
        ):
            self.assertIn(required, expanded_text)

        self.assertNotIn("Kidsflix.WindowText", expanded_text)

        self.assertNotIn("Kidsflix.Slot.1.Title", expanded_text)
        self.assertNotIn("Kidsflix.HA.Tariff", expanded_text)
        self.assertNotIn("Kidsflix.HA.PlannedProfit", expanded_text)

        self.assertIsNotNone(inc_root)

    def test_music_visualisation_binds_bing_background(self):
        vis_path = os.path.join(SKIN_DIR, "xml", "MusicVisualisation.xml")
        ET.parse(vis_path)
        with open(vis_path, encoding="utf-8") as fh:
            vis_text = fh.read()
        self.assertIn("Window(Home).Property(Kidsflix.BackgroundImage)", vis_text)
        self.assertIn("Window(Home).Property(Kidsflix.BackgroundCaption)", vis_text)
        self.assertIn("<include>ColoredBackgroundImages</include>", vis_text)


if __name__ == "__main__":
    unittest.main()
