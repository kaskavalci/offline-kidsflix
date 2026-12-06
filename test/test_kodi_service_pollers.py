import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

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

from ha_config import load_ha_credentials
from pollers import HA_ENTITY_IDS, fetch_ha_states, fetch_kidsflix_status


class _StubHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/kodi-status":
            body = json.dumps({"limit": 3, "used": 1, "plays": []}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/api/states":
            auth = self.headers.get("Authorization")
            if auth != "Bearer test-token-123":
                self.send_response(401)
                self.end_headers()
                return
            payload = [
                {"entity_id": "sensor.unit_load_cost", "state": "0.18"},
                {"entity_id": "sensor.emhass_pv_power_w", "state": "2400"},
                {"entity_id": "sensor.unrelated_entity", "state": "999"},
            ]
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        return


class TestHaConfigAndPollers(unittest.TestCase):
    def test_load_ha_credentials_parses_and_normalizes_server_url(self):
        xml = """<settings version="2">
            <setting id="ha_server">http://192.168.0.75:8123/</setting>
            <setting id="ha_key">secret-abc</setting>
        </settings>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as fp:
            fp.write(xml)
            path = fp.name
        try:
            server, key = load_ha_credentials(path)
            self.assertEqual(server, "http://192.168.0.75:8123")
            self.assertEqual(key, "secret-abc")
        finally:
            os.unlink(path)

    def test_load_ha_credentials_raises_on_missing_fields(self):
        xml = """<settings version="2"><setting id="ha_server"></setting></settings>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as fp:
            fp.write(xml)
            path = fp.name
        try:
            with self.assertRaises(ValueError):
                load_ha_credentials(path)
        finally:
            os.unlink(path)

    def test_pollers_fetch_kidsflix_and_filtered_ha_states(self):
        server = HTTPServer(("127.0.0.1", 0), _StubHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status = fetch_kidsflix_status(f"http://127.0.0.1:{port}", timeout=2.0)
            self.assertEqual(status["limit"], 3)
            self.assertEqual(status["used"], 1)

            states = fetch_ha_states(
                f"http://127.0.0.1:{port}",
                "test-token-123",
                entity_ids=HA_ENTITY_IDS,
                timeout=2.0,
            )
            self.assertEqual(set(states.keys()), {"sensor.unit_load_cost", "sensor.emhass_pv_power_w"})
            self.assertEqual(states["sensor.unit_load_cost"]["state"], "0.18")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
