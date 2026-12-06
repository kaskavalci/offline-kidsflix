# Kidsflix Kodi Home Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and deploy a custom default Kodi Home dashboard (`skin.estuary.kidsflix`) powered by a new Kidsflix middleware endpoint (`GET /api/kodi-status`) and a Kodi Python service addon (`service.kidsflix.status`) showing Weather + Forecast, Home Assistant EMHASS Energy telemetry, and Kidsflix Daily Limit episode boxes.

**Architecture:** `middleware/scan-to-play.js` serves `GET /api/kodi-status` with today's limits, bonus plays, play windows, and NAS `nfs://.../*.grid.jpg` thumbnail paths derived from `manifest.json`. Inside Kodi on CoreELEC, `kodi/service.kidsflix.status` polls `127.0.0.1:8099/api/kodi-status` (every 15s + on `xbmc.Player` start/stop/end) and Home Assistant `/api/states` (every 30s using `weather.ha/settings.xml`), publishing formatted values to `Window(10000)` properties. `kodi/skin.estuary.kidsflix` overlays `Home.xml` and `Includes_Kidsflix.xml` onto a clone of `/usr/share/kodi/addons/skin.estuary` to render Layout A natively.

**Tech Stack:** Node.js (`node:test`, `node:assert/strict`), Python 3.11 (`xbmc.python` 3.0.1, `urllib.request`, `xml.etree.ElementTree`, `unittest`), Kodi Estuary XML (`1920x1080`), POSIX shell (`tools/deploy-kodi-dashboard`, `tools/agent-ssh`).

## Global Constraints

- **Target platform:** CoreELEC `Amlogic-ng.arm-21.3-Omega`, Kodi `21.3` (`xbmc.python` `3.0.1` on Python `3.11.4`), `16:9` (`1920x1080` Estuary skin coordinates).
- **No secrets in repo:** Home Assistant URL and long-lived token must be read at runtime from `/storage/.kodi/userdata/addon_data/weather.ha/settings.xml` on CoreELEC; never hardcode tokens or secrets in git.
- **No external runtime dependencies:** Middleware uses Node built-ins only; `service.kidsflix.status` uses Python stdlib + Kodi `xbmc`/`xbmcgui` modules only.
- **Overlay skin pattern:** Only modified/added skin files (`addon.xml`, `xml/Home.xml`, `xml/Includes_Kidsflix.xml`) live in git; `tools/deploy-kodi-dashboard` clones `/usr/share/kodi/addons/skin.estuary` on CoreELEC and overlays our files onto `/storage/.kodi/addons/skin.estuary.kidsflix`.
- **Exact `Window(10000)` property namespace:** All Kidsflix/HA window properties use `Kidsflix.*` and `Kidsflix.HA.*` with up to 8 inline slots (`Kidsflix.Slot.1.*`..`Kidsflix.Slot.8.*`) plus `Kidsflix.OverflowCount` / `Kidsflix.HasOverflow`.
- **Estuary asset constraints:** Use only verified Estuary fonts (`font10`, `font12`, `font13`, `font14`, `font27`, `font32`, `font20_title`, `font25_title`, `font30_title`, `font36_title`, `WeatherTemp`) and verified Estuary textures (`colors/black.png`, `colors/grey.png`, `dialogs/dialog-bg-nobo.png`, `dialogs/dialog-bg.png`, `buttons/dialogbutton-fo.png`, `buttons/dialogbutton-nofo.png`, `dialogs/extendedprogress/loading-back.png`, `dialogs/extendedprogress/loading.png`, `resource://resource.images.weathericons.default/...`).

---

## File Structure

| Path | Responsibility |
| --- | --- |
| `middleware/scan-to-play.js` | Add `deriveKodiThumbPath`, `buildKodiStatusView`, `GET /api/kodi-status`, and `require.main === module` guard for unit testing |
| `test/test_kodi_status.test.js` | Unit + HTTP integration tests for `deriveKodiThumbPath`, `buildKodiStatusView`, and `GET /api/kodi-status` |
| `kodi/service.kidsflix.status/addon.xml` | Kodi service addon manifest (`xbmc.python` 3.0.1, `start="login"`) |
| `kodi/service.kidsflix.status/resources/lib/__init__.py` | Package marker |
| `kodi/service.kidsflix.status/resources/lib/ha_config.py` | Parse `ha_server` and `ha_key` from `weather.ha/settings.xml` |
| `kodi/service.kidsflix.status/resources/lib/pollers.py` | HTTP fetchers for `127.0.0.1:8099/api/kodi-status` and HA `/api/states` |
| `kodi/service.kidsflix.status/resources/lib/formatter.py` | Pure formatting of Kidsflix slots (`1..8` + overflow) and 11 EMHASS entities into `Window(10000)` property dicts |
| `kodi/service.kidsflix.status/service.py` | Kodi `xbmc.Monitor` + `xbmc.Player` runtime loop publishing formatted properties to `xbmcgui.Window(10000)` |
| `test/test_kodi_service_pollers.py` | Unit tests for `ha_config.py` and `pollers.py` |
| `test/test_kodi_service_formatter.py` | Unit tests for `formatter.py` |
| `test/test_kodi_service_runtime.py` | Unit tests for `service.py` using stubbed `xbmc`/`xbmcgui` modules |
| `kodi/skin.estuary.kidsflix/addon.xml` | Cloned skin metadata (`id="skin.estuary.kidsflix"`, `name="Estuary Kidsflix"`) |
| `kodi/skin.estuary.kidsflix/xml/Home.xml` | Default Home window (`defaultcontrol` `9100`, preserves background media + `BottomBar`, renders `KidsflixHomeDashboard`) |
| `kodi/skin.estuary.kidsflix/xml/Includes_Kidsflix.xml` | Layout A XML: top nav bar, Weather + 3-day Forecast (`weather.ha`), EMHASS 2×2 grid, Kidsflix Daily Limits slots `1..8` |
| `test/test_skin_xml.py` | XML syntax, Estuary font/texture, and `Window(Home)` binding verification |
| `tools/deploy-kodi-dashboard` | Deploy script for `service.kidsflix.status` and `skin.estuary.kidsflix` with `--dry-run` and `--no-restart` |
| `test/test_deploy_kodi_dashboard.sh` | Shell tests for `tools/deploy-kodi-dashboard` |
| `docs/coreelec-deployment.md` | Operator documentation for deploying and verifying the Kodi Home dashboard |

---

### Task 1: Middleware `GET /api/kodi-status` Endpoint & Thumbnail Helper

**Files:**
- Modify: `middleware/scan-to-play.js:433-442,990-996,2268-2279,2365-2369`
- Test: `test/test_kodi_status.test.js`

**Interfaces:**
- Consumes: `loadManifest`, `loadConfig`, `loadState`, `pruneState`, `todayKey`, `effectiveLimitFor`, `effectiveWindowsFor`, `isWithinPlayWindow`, `findItem`, `sendJson` in `middleware/scan-to-play.js`.
- Produces:
  - `deriveKodiThumbPath(play, manifestItem)` -> `string` (`nfs://.../*.grid.jpg` or `""`)
  - `buildKodiStatusView(args, now = new Date())` -> `{ date, enabled, limit, used, bonusPlays, regularRemaining, totalRemaining, totalSlots, windowsEnforced, windowsToday, inWindow, plays }`
  - HTTP `GET /api/kodi-status` -> `200 application/json`

- [ ] **Step 1: Write the failing test in `test/test_kodi_status.test.js`**

```javascript
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');

const {
  deriveKodiThumbPath,
  buildKodiStatusView,
} = require('../middleware/scan-to-play.js');

test('deriveKodiThumbPath combines kodiPath directory with imagePath basename', () => {
  const thumb = deriveKodiThumbPath(
    {
      id: 'ep-1',
      title: 'Bluey - Hammerbarn',
      kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/bluey/Bluey - Hammerbarn.mp4',
    },
    {
      id: 'ep-1',
      imagePath: '/Volumes/alpha/Diziler/bluey/Bluey - Hammerbarn.grid.jpg',
      kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/bluey/Bluey - Hammerbarn.mp4',
    }
  );
  assert.equal(
    thumb,
    'nfs://192.168.0.238/export/alpha/Diziler/bluey/Bluey - Hammerbarn.grid.jpg'
  );
});

test('deriveKodiThumbPath returns empty string when imagePath or kodiPath is missing', () => {
  assert.equal(deriveKodiThumbPath({ id: 'ep-1' }, null), '');
  assert.equal(
    deriveKodiThumbPath(
      { id: 'ep-1', kodiPath: 'nfs://192.168.0.238/export/alpha/ep.mp4' },
      { id: 'ep-1' }
    ),
    ''
  );
});

test('buildKodiStatusView computes remaining, bonusPlays, totalSlots, and thumbPath', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kidsflix-status-'));
  const manifestPath = path.join(tmpDir, 'manifest.json');
  const configPath = path.join(tmpDir, 'config.json');
  const statePath = path.join(tmpDir, 'state.json');

  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  const today = `${y}-${m}-${d}`;

  fs.writeFileSync(
    manifestPath,
    JSON.stringify({
      version: 1,
      items: [
        {
          id: 'ep-1',
          title: 'Episode 1',
          imagePath: '/Volumes/alpha/Diziler/show/Episode 1.grid.jpg',
          kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 1.mp4',
        },
        {
          id: 'ep-2',
          title: 'Episode 2',
          imagePath: '/Volumes/alpha/Diziler/show/Episode 2.grid.jpg',
          kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 2.mp4',
        },
      ],
    })
  );

  fs.writeFileSync(
    configPath,
    JSON.stringify({
      enabled: true,
      dailyLimit: 3,
      bonusPlays: 1,
      playWindows: {
        enabled: true,
        weekday: [{ start: '00:00', end: '23:59' }],
        weekend: [{ start: '00:00', end: '23:59' }],
        overrides: {},
      },
    })
  );

  fs.writeFileSync(
    statePath,
    JSON.stringify({
      days: {
        [today]: {
          plays: [
            {
              id: 'ep-1',
              title: 'Episode 1',
              kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 1.mp4',
              playedAt: '2026-12-06T09:15:00.000Z',
            },
            {
              id: 'ep-2',
              title: 'Episode 2',
              kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 2.mp4',
              playedAt: '2026-12-06T09:45:00.000Z',
            },
          ],
        },
      },
    })
  );

  const view = buildKodiStatusView(
    { manifest: manifestPath, config: configPath, state: statePath },
    now
  );

  assert.equal(view.date, today);
  assert.equal(view.enabled, true);
  assert.equal(view.limit, 3);
  assert.equal(view.used, 2);
  assert.equal(view.bonusPlays, 1);
  assert.equal(view.regularRemaining, 1);
  assert.equal(view.totalRemaining, 2);
  assert.equal(view.totalSlots, 4);
  assert.equal(view.windowsEnforced, true);
  assert.equal(view.inWindow, true);
  assert.equal(view.plays.length, 2);
  assert.equal(
    view.plays[0].thumbPath,
    'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 1.grid.jpg'
  );
});

test('buildKodiStatusView preserves totalSlots when bonus play has been consumed', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kidsflix-bonus-'));
  const manifestPath = path.join(tmpDir, 'manifest.json');
  const configPath = path.join(tmpDir, 'config.json');
  const statePath = path.join(tmpDir, 'state.json');

  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;

  fs.writeFileSync(manifestPath, JSON.stringify({ version: 1, items: [] }));
  fs.writeFileSync(configPath, JSON.stringify({ enabled: true, dailyLimit: 2, bonusPlays: 0 }));
  fs.writeFileSync(
    statePath,
    JSON.stringify({
      days: {
        [today]: {
          plays: [
            { id: 'a', title: 'A', playedAt: '2026-12-06T08:00:00.000Z' },
            { id: 'b', title: 'B', playedAt: '2026-12-06T09:00:00.000Z' },
            { id: 'c', title: 'C', playedAt: '2026-12-06T10:00:00.000Z' },
          ],
        },
      },
    })
  );

  const view = buildKodiStatusView(
    { manifest: manifestPath, config: configPath, state: statePath },
    now
  );
  assert.equal(view.limit, 2);
  assert.equal(view.used, 3);
  assert.equal(view.bonusPlays, 0);
  assert.equal(view.regularRemaining, 0);
  assert.equal(view.totalRemaining, 0);
  assert.equal(view.totalSlots, 3);
});

test('GET /api/kodi-status serves JSON payload over HTTP', async (t) => {
  const port = 8201;
  const script = path.join(__dirname, '..', 'middleware', 'scan-to-play.js');
  const manifest = path.join(__dirname, '..', 'out', 'local-admin-test', 'manifest.json');
  const config = path.join(__dirname, '..', 'out', 'local-admin-test', 'config.json');
  const state = path.join(__dirname, '..', 'out', 'local-admin-test', 'state.json');

  const proc = spawn(
    'node',
    [
      script,
      '--manifest', manifest,
      '--config', config,
      '--state', state,
      '--http-host', '127.0.0.1',
      '--http-port', String(port),
      'server',
    ],
    { stdio: ['ignore', 'pipe', 'pipe'] }
  );
  t.after(() => proc.kill('SIGTERM'));

  await new Promise((resolve, reject) => {
    let ready = false;
    proc.stdout.on('data', (d) => {
      if (d.toString().includes('Listening on') && !ready) {
        ready = true;
        resolve();
      }
    });
    proc.on('error', reject);
    setTimeout(() => !ready && reject(new Error('Server start timed out')), 4000);
  });

  const res = await fetch(`http://127.0.0.1:${port}/api/kodi-status`);
  assert.equal(res.status, 200);
  assert.match(res.headers.get('content-type'), /application\/json/);
  const data = await res.json();
  assert.equal(typeof data.limit, 'number');
  assert.equal(typeof data.totalSlots, 'number');
  assert.equal(Array.isArray(data.plays), true);
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test test/test_kodi_status.test.js`
Expected: FAIL (`deriveKodiThumbPath is not a function` / `404` on `/api/kodi-status`).

- [ ] **Step 3: Implement `deriveKodiThumbPath`, `buildKodiStatusView`, `/api/kodi-status` route, and `module.exports` in `middleware/scan-to-play.js`**

Add `deriveKodiThumbPath` and `buildKodiStatusView` right after `buildStateView` (around line 996):

```javascript
function deriveKodiThumbPath(play, manifestItem) {
  const kodiPath = (manifestItem && manifestItem.kodiPath) || (play && play.kodiPath) || '';
  const imagePath = (manifestItem && manifestItem.imagePath) || '';
  if (!kodiPath || !imagePath) return '';
  const lastSlash = kodiPath.lastIndexOf('/');
  if (lastSlash < 0) return '';
  const kodiDir = kodiPath.slice(0, lastSlash + 1);
  const thumbName = path.posix.basename(String(imagePath).replace(/\\/g, '/'));
  return thumbName ? `${kodiDir}${thumbName}` : '';
}

function buildKodiStatusView(args, now = new Date()) {
  const manifest = loadManifest(args.manifest);
  const config = loadConfig(args.config, manifest);
  const rawState = loadState(args.state);
  pruneState(rawState);

  const date = formatLocalDateKey(now);
  const todayPlays = rawState.days && rawState.days[date] ? rawState.days[date].plays : [];
  const limit = effectiveLimitFor(config, now);
  const used = todayPlays.length;
  const bonusPlays = config.bonusPlays || 0;
  const regularRemaining = Math.max(0, limit - used);
  const totalRemaining = regularRemaining + bonusPlays;
  const totalSlots = Math.max(limit, used) + bonusPlays;

  const windowsEnforced = !!(config.playWindows && config.playWindows.enabled);
  const windowsToday = windowsEnforced ? effectiveWindowsFor(config, now) || [] : [];
  const inWindow = windowsEnforced ? isWithinPlayWindow(config, now) : true;

  const plays = todayPlays.map((play) => {
    const manifestItem = findItem(manifest, play.id);
    return {
      id: play.id,
      title: play.title || (manifestItem && manifestItem.title) || play.id,
      playedAt: play.playedAt || '',
      thumbPath: deriveKodiThumbPath(play, manifestItem),
    };
  });

  return {
    date,
    enabled: config.enabled,
    limit,
    used,
    bonusPlays,
    regularRemaining,
    totalRemaining,
    totalSlots,
    windowsEnforced,
    windowsToday,
    inWindow,
    plays,
  };
}
```

In `listenOnHttp(args)` right after the `/health` check (line 2271):

```javascript
    if (request.method === 'GET' && url.pathname === '/api/kodi-status') {
      try {
        sendJson(response, 200, buildKodiStatusView(args));
      } catch (error) {
        sendJson(response, 500, { error: error.message });
      }
      return;
    }
```

At the bottom of `middleware/scan-to-play.js` (lines 2366-2369), guard `main()` so importing the module in tests does not trigger CLI execution:

```javascript
if (require.main === module) {
  main().catch((error) => {
    console.error(error.stack || error.message);
    process.exit(1);
  });
}

module.exports = {
  deriveKodiThumbPath,
  buildKodiStatusView,
};
```

- [ ] **Step 4: Run Node syntax check and tests**

Run: `node -c middleware/scan-to-play.js && node --test test/test_kodi_status.test.js test/test_pwa_routes.test.js`
Expected: PASS (all tests in both files pass).

- [ ] **Step 5: Commit**

```bash
git add middleware/scan-to-play.js test/test_kodi_status.test.js
git commit -m "feat(middleware): add GET /api/kodi-status endpoint with NFS thumbnail paths"
```

---

### Task 2: Kodi Service Addon — HA Settings Reader & HTTP Pollers

**Files:**
- Create: `kodi/service.kidsflix.status/resources/lib/__init__.py`
- Create: `kodi/service.kidsflix.status/resources/lib/ha_config.py`
- Create: `kodi/service.kidsflix.status/resources/lib/pollers.py`
- Test: `test/test_kodi_service_pollers.py`

**Interfaces:**
- Produces:
  - `load_ha_credentials(settings_path="/storage/.kodi/userdata/addon_data/weather.ha/settings.xml") -> tuple[str, str]` (`(ha_server, ha_key)`, `ha_server` stripped of trailing `/`)
  - `HA_ENTITY_IDS`: tuple of the 11 EMHASS/HA entity IDs
  - `fetch_kidsflix_status(base_url="http://127.0.0.1:8099", timeout=3.0) -> dict`
  - `fetch_ha_states(ha_server, ha_key, entity_ids=HA_ENTITY_IDS, timeout=5.0) -> dict[str, dict]`

- [ ] **Step 1: Write the failing test in `test/test_kodi_service_pollers.py`**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest test/test_kodi_service_pollers.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'ha_config'`).

- [ ] **Step 3: Implement `ha_config.py`, `pollers.py`, and `__init__.py`**

Create `kodi/service.kidsflix.status/resources/lib/__init__.py` (empty package file) and:

`kodi/service.kidsflix.status/resources/lib/ha_config.py`:
```python
import xml.etree.ElementTree as ET
from typing import Tuple

DEFAULT_WEATHER_HA_SETTINGS = "/storage/.kodi/userdata/addon_data/weather.ha/settings.xml"


def load_ha_credentials(settings_path: str = DEFAULT_WEATHER_HA_SETTINGS) -> Tuple[str, str]:
    """Read ha_server and ha_key from weather.ha settings.xml."""
    tree = ET.parse(settings_path)
    root = tree.getroot()
    values = {}
    for elem in root.findall("setting"):
        setting_id = elem.attrib.get("id")
        if setting_id in ("ha_server", "ha_key"):
            values[setting_id] = (elem.text or "").strip()

    ha_server = values.get("ha_server", "").rstrip("/")
    ha_key = values.get("ha_key", "")
    if not ha_server or not ha_key:
        raise ValueError(f"Missing ha_server or ha_key in {settings_path}")
    return ha_server, ha_key
```

`kodi/service.kidsflix.status/resources/lib/pollers.py`:
```python
import json
import urllib.request
from typing import Dict, Iterable

HA_ENTITY_IDS = (
    "sensor.unit_load_cost",
    "sensor.zonneplan_current_tariff_group",
    "sensor.emhass_price_rank_now",
    "sensor.sigen_0_plant_battery_soc",
    "sensor.sigen_0_plant_battery_power",
    "sensor.emhass_plan_active_step",
    "sensor.emhass_net_electricity_profit_today",
    "sensor.emhass_planned_profit_today",
    "sensor.electricity_meter_power_net",
    "sensor.emhass_pv_power_w",
    "sensor.emhass_house_load_sample_w",
)


def _get_json(url: str, headers: Dict[str, str], timeout: float):
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_kidsflix_status(
    base_url: str = "http://127.0.0.1:8099",
    timeout: float = 3.0,
) -> dict:
    """Fetch today's Kidsflix quota and played episodes from local middleware."""
    url = f"{base_url.rstrip('/')}/api/kodi-status"
    return _get_json(url, {"Accept": "application/json"}, timeout)


def fetch_ha_states(
    ha_server: str,
    ha_key: str,
    entity_ids: Iterable[str] = HA_ENTITY_IDS,
    timeout: float = 5.0,
) -> Dict[str, dict]:
    """Fetch HA /api/states once and return a dict filtered to entity_ids."""
    wanted = set(entity_ids)
    url = f"{ha_server.rstrip('/')}/api/states"
    payload = _get_json(
        url,
        {
            "Authorization": f"Bearer {ha_key}",
            "Accept": "application/json",
        },
        timeout,
    )
    return {
        item["entity_id"]: item
        for item in payload
        if isinstance(item, dict) and item.get("entity_id") in wanted
    }
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest test/test_kodi_service_pollers.py -v`
Expected: PASS (3 tests pass).

- [ ] **Step 5: Commit**

```bash
git add kodi/service.kidsflix.status/resources/lib/__init__.py kodi/service.kidsflix.status/resources/lib/ha_config.py kodi/service.kidsflix.status/resources/lib/pollers.py test/test_kodi_service_pollers.py
git commit -m "feat(kodi-service): add weather.ha settings reader and HTTP pollers"
```

---

### Task 3: Kodi Service Addon — Formatter & Window Property Contract

**Files:**
- Create: `kodi/service.kidsflix.status/resources/lib/formatter.py`
- Test: `test/test_kodi_service_formatter.py`

**Interfaces:**
- Consumes: Raw JSON dicts from `fetch_kidsflix_status` and `fetch_ha_states`.
- Produces:
  - `MAX_SLOTS = 8`
  - `format_kidsflix_properties(status: dict | None, offline: bool = False) -> dict[str, str]`
  - `format_ha_properties(states: dict[str, dict] | None, offline: bool = False) -> dict[str, str]`

- [ ] **Step 1: Write the failing test in `test/test_kodi_service_formatter.py`**

```python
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
            "sensor.unit_load_cost": {"state": "0.184"},
            "sensor.zonneplan_current_tariff_group": {"state": "normal"},
            "sensor.emhass_price_rank_now": {"state": "6"},
            "sensor.sigen_0_plant_battery_soc": {"state": "78.2"},
            "sensor.sigen_0_plant_battery_power": {"state": "1240"},
            "sensor.emhass_plan_active_step": {"state": "charge_pv"},
            "sensor.emhass_net_electricity_profit_today": {"state": "2.45"},
            "sensor.emhass_planned_profit_today": {"state": "3.1"},
            "sensor.electricity_meter_power_net": {"state": "-320"},
            "sensor.emhass_pv_power_w": {"state": "2400"},
            "sensor.emhass_house_load_sample_w": {"state": "unavailable"},
        }
        props = format_ha_properties(states)
        self.assertEqual(props["Kidsflix.HA.Offline"], "false")
        self.assertEqual(props["Kidsflix.HA.Price"], "€0.18/kWh")
        self.assertEqual(props["Kidsflix.HA.Tariff"], "Normal")
        self.assertEqual(props["Kidsflix.HA.PriceRank"], "#6")
        self.assertEqual(props["Kidsflix.HA.BatterySoc"], "78%")
        self.assertEqual(props["Kidsflix.HA.BatterySocNum"], "78")
        self.assertEqual(props["Kidsflix.HA.BatteryPower"], "+1.2 kW Charging")
        self.assertEqual(props["Kidsflix.HA.PlanStep"], "charge_pv")
        self.assertEqual(props["Kidsflix.HA.NetProfit"], "+€2.45")
        self.assertEqual(props["Kidsflix.HA.PlannedProfit"], "+€3.10")
        self.assertEqual(props["Kidsflix.HA.GridPower"], "-320 W Export")
        self.assertEqual(props["Kidsflix.HA.PvPower"], "2.4 kW")
        self.assertEqual(props["Kidsflix.HA.HouseLoad"], "--")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest test/test_kodi_service_formatter.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'formatter'`).

- [ ] **Step 3: Implement `kodi/service.kidsflix.status/resources/lib/formatter.py`**

```python
from datetime import datetime
from typing import Dict, Optional

MAX_SLOTS = 8


def _parse_float(value) -> Optional[float]:
    if value in (None, "", "unavailable", "unknown", "None"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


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
    limit = int(status.get("limit", 0))
    used = int(status.get("used", 0))
    bonus = int(status.get("bonusPlays", 0))
    regular_remaining = int(status.get("regularRemaining", max(0, limit - used)))
    total_remaining = int(status.get("totalRemaining", regular_remaining + bonus))
    total_slots = int(status.get("totalSlots", max(limit, used) + bonus))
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
    rank_val = _parse_float(raw("sensor.emhass_price_rank_now"))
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

    return {
        "Kidsflix.HA.Offline": "true" if offline else "false",
        "Kidsflix.HA.Price": f"€{price:.2f}/kWh" if price is not None else "--",
        "Kidsflix.HA.Tariff": tariff.capitalize() if tariff else "--",
        "Kidsflix.HA.PriceRank": f"#{int(round(rank_val))}" if rank_val is not None else "--",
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest test/test_kodi_service_formatter.py -v`
Expected: PASS (3 tests pass).

- [ ] **Step 5: Commit**

```bash
git add kodi/service.kidsflix.status/resources/lib/formatter.py test/test_kodi_service_formatter.py
git commit -m "feat(kodi-service): format Kidsflix slots and EMHASS states into window properties"
```

---

### Task 4: Kodi Service Addon — `addon.xml` & `service.py` Runtime Loop

**Files:**
- Create: `kodi/service.kidsflix.status/addon.xml`
- Create: `kodi/service.kidsflix.status/service.py`
- Test: `test/test_kodi_service_runtime.py`

**Interfaces:**
- Consumes: `ha_config.load_ha_credentials`, `pollers.fetch_kidsflix_status`, `pollers.fetch_ha_states`, `formatter.format_kidsflix_properties`, `formatter.format_ha_properties`.
- Produces: Kodi `xbmc.service` entrypoint publishing `Window(10000)` properties every 15s (Kidsflix) / 30s (HA) and immediately on `xbmc.Player` `onAVStarted`, `onPlayBackStopped`, and `onPlayBackEnded`.

- [ ] **Step 1: Write the failing test in `test/test_kodi_service_runtime.py`**

```python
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


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest test/test_kodi_service_runtime.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'service'`).

- [ ] **Step 3: Create `kodi/service.kidsflix.status/addon.xml` and `kodi/service.kidsflix.status/service.py`**

`kodi/service.kidsflix.status/addon.xml`:
```xml
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="service.kidsflix.status" name="Kidsflix Status Service" version="1.0.0" provider-name="Kidsflix">
    <requires>
        <import addon="xbmc.python" version="3.0.1"/>
    </requires>
    <extension point="xbmc.service" library="service.py" start="login"/>
    <extension point="xbmc.addon.metadata">
        <summary lang="en_GB">Publishes Kidsflix daily limits and Home Assistant EMHASS energy status to Home window properties.</summary>
        <platform>all</platform>
        <license>MIT</license>
    </extension>
</addon>
```

`kodi/service.kidsflix.status/service.py`:
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest test/test_kodi_service_runtime.py -v`
Expected: PASS (2 tests pass).

- [ ] **Step 5: Commit**

```bash
git add kodi/service.kidsflix.status/addon.xml kodi/service.kidsflix.status/service.py test/test_kodi_service_runtime.py
git commit -m "feat(kodi-service): add service.kidsflix.status addon and player-aware loop"
```

---

### Task 5: Cloned Overlay Skin (`kodi/skin.estuary.kidsflix`)

**Files:**
- Create: `kodi/skin.estuary.kidsflix/addon.xml`
- Create: `kodi/skin.estuary.kidsflix/xml/Home.xml`
- Create: `kodi/skin.estuary.kidsflix/xml/Includes_Kidsflix.xml`
- Test: `test/test_skin_xml.py`

**Interfaces:**
- Consumes:
  - Kodi Weather InfoLabels: `Weather.Temperature`, `Weather.Conditions`, `Window(weather).Property(Current.OutlookIcon)`, `Current.FeelsLike`, `Daily.IsFetched`, `Daily.1..3.ShortDay`, `Daily.1..3.OutlookIcon`, `Daily.1..3.HighTemperature`, `Daily.1..3.LowTemperature`
  - `Window(Home).Property(Kidsflix.*)` and `Window(Home).Property(Kidsflix.HA.*)` published by Task 4.
- Produces: Cloned Estuary skin overlay ready for `tools/deploy-kodi-dashboard`.

- [ ] **Step 1: Write the failing test in `test/test_skin_xml.py`**

```python
import os
import unittest
import xml.etree.ElementTree as ET

SKIN_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "kodi", "skin.estuary.kidsflix")
)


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

        home_text = open(home_path, encoding="utf-8").read()
        inc_text = open(inc_path, encoding="utf-8").read()

        self.assertIn("<include>KidsflixHomeDashboard</include>", home_text)
        for required in (
            "Weather.Temperature",
            "Weather.Conditions",
            "Daily.1.ShortDay",
            "Daily.2.ShortDay",
            "Daily.3.ShortDay",
            "Kidsflix.HA.Price",
            "Kidsflix.HA.BatterySocNum",
            "Kidsflix.HA.NetProfit",
            "Kidsflix.HA.PvPower",
            "Kidsflix.StatusText",
            "Kidsflix.WindowText",
            "Kidsflix.Slot.1.Thumb",
            "Kidsflix.Slot.8.State",
            "ActivateWindow(Videos,root)",
            "ActivateWindow(AddonBrowser)",
            "ActivateWindow(Settings)",
            "ActivateWindow(ShutdownMenu)",
        ):
            self.assertIn(required, inc_text)

        self.assertIsNotNone(inc_tree.getroot())


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest test/test_skin_xml.py -v`
Expected: FAIL (`FileNotFoundError`).

- [ ] **Step 3: Create `kodi/skin.estuary.kidsflix/addon.xml`, `xml/Home.xml`, and `xml/Includes_Kidsflix.xml`**

`kodi/skin.estuary.kidsflix/addon.xml`:
```xml
<?xml version="1.0" encoding="UTF-8"?>
<addon id="skin.estuary.kidsflix" version="4.0.0" name="Estuary Kidsflix" provider-name="phil65, Ichabod Fletchman, Kidsflix">
	<requires>
		<import addon="xbmc.gui" version="5.17.0"/>
	</requires>
	<extension point="xbmc.gui.skin" debugging="false">
		<res width="1920" height="1440" aspect="4:3" default="false" folder="xml" />
		<res width="1920" height="1280" aspect="3:2" default="false" folder="xml" />
		<res width="1920" height="1200" aspect="16:10" default="false" folder="xml" />
		<res width="2040" height="1080" aspect="17:9" default="false" folder="xml" />
		<res width="1920" height="1080" aspect="16:9" default="true" folder="xml" />
		<res width="2560" height="1080" aspect="21:9" default="false" folder="xml" />
		<res width="2338" height="1080" aspect="19.5:9" default="false" folder="xml" />
		<res width="2160" height="1080" aspect="18:9" default="false" folder="xml" />
	</extension>
	<extension point="xbmc.addon.metadata">
		<platform>all</platform>
		<license>CC BY-SA 4.0, GNU GENERAL PUBLIC LICENSE Version 2.0</license>
		<assets>
			<icon>resources/icon.png</icon>
			<fanart>resources/fanart.jpg</fanart>
		</assets>
		<summary lang="en_GB">Estuary skin customized with the Kidsflix, Weather, and Home Assistant EMHASS Home dashboard.</summary>
	</extension>
</addon>
```

`kodi/skin.estuary.kidsflix/xml/Home.xml`:
```xml
<?xml version="1.0" encoding="UTF-8"?>
<window>
	<defaultcontrol always="true">9100</defaultcontrol>
	<backgroundcolor>background</backgroundcolor>
	<controls>
		<include>DefaultBackground</include>
		<control type="multiimage">
			<depth>DepthBackground</depth>
			<include>FullScreenDimensions</include>
			<aspectratio>scale</aspectratio>
			<fadetime>600</fadetime>
			<imagepath background="true" colordiffuse="bg_overlay">$VAR[HomeFanartVar]</imagepath>
			<visible>!Player.HasMedia</visible>
		</control>
		<control type="group">
			<animation effect="fade" start="100" end="0" time="200" tween="sine" condition="$EXP[infodialog_active]">Conditional</animation>
			<include>KidsflixHomeDashboard</include>
		</control>
		<include>BottomBar</include>
	</controls>
</window>
```

`kodi/skin.estuary.kidsflix/xml/Includes_Kidsflix.xml`:
```xml
<?xml version="1.0" encoding="UTF-8"?>
<includes>
	<include name="KidsflixNavButton">
		<control type="button" id="$PARAM[button_id]">
			<width>$PARAM[width]</width>
			<height>46</height>
			<font>font13</font>
			<align>center</align>
			<aligny>center</aligny>
			<textcolor>white</textcolor>
			<focusedcolor>white</focusedcolor>
			<texturefocus border="10" colordiffuse="button_focus">buttons/dialogbutton-fo.png</texturefocus>
			<texturenofocus border="10" colordiffuse="881A2433">buttons/dialogbutton-nofo.png</texturenofocus>
			<label>$PARAM[label]</label>
			<onclick>$PARAM[onclick]</onclick>
		</control>
	</include>

	<include name="KidsflixForecastRow">
		<control type="group">
			<height>56</height>
			<width>630</width>
			<control type="image">
				<left>0</left>
				<top>2</top>
				<width>630</width>
				<height>52</height>
				<texture colordiffuse="550B111A">colors/grey.png</texture>
			</control>
			<control type="image">
				<left>14</left>
				<top>6</top>
				<width>44</width>
				<height>44</height>
				<aspectratio>keep</aspectratio>
				<texture>resource://resource.images.weathericons.default/$INFO[Window(weather).Property(Daily.$PARAM[day_idx].OutlookIcon)]</texture>
			</control>
			<control type="label">
				<left>72</left>
				<top>0</top>
				<width>140</width>
				<height>56</height>
				<aligny>center</aligny>
				<font>font13</font>
				<textcolor>white</textcolor>
				<label>$INFO[Window(weather).Property(Daily.$PARAM[day_idx].ShortDay)]</label>
			</control>
			<control type="label">
				<left>215</left>
				<top>0</top>
				<width>240</width>
				<height>56</height>
				<aligny>center</aligny>
				<font>font12</font>
				<textcolor>grey</textcolor>
				<label>$INFO[Window(weather).Property(Daily.$PARAM[day_idx].Outlook)]</label>
			</control>
			<control type="label">
				<right>18</right>
				<top>0</top>
				<width>160</width>
				<height>56</height>
				<align>right</align>
				<aligny>center</aligny>
				<font>font13</font>
				<textcolor>white</textcolor>
				<label>$INFO[Window(weather).Property(Daily.$PARAM[day_idx].HighTemperature)] / $INFO[Window(weather).Property(Daily.$PARAM[day_idx].LowTemperature)]</label>
			</control>
		</control>
	</include>

	<include name="KidsflixSlotCard">
		<control type="group">
			<width>212</width>
			<height>335</height>
			<visible>!String.IsEmpty(Window(Home).Property(Kidsflix.Slot.$PARAM[slot_idx].State))</visible>
			<!-- Played Episode Card -->
			<control type="group">
				<visible>String.IsEqual(Window(Home).Property(Kidsflix.Slot.$PARAM[slot_idx].State),played)</visible>
				<control type="image">
					<left>0</left>
					<top>0</top>
					<width>212</width>
					<height>335</height>
					<texture border="15" colordiffuse="EE141E2B">dialogs/dialog-bg-nobo.png</texture>
				</control>
				<control type="image">
					<left>6</left>
					<top>6</top>
					<width>200</width>
					<height>220</height>
					<aspectratio>scale</aspectratio>
					<texture background="true">$INFO[Window(Home).Property(Kidsflix.Slot.$PARAM[slot_idx].Thumb)]</texture>
				</control>
				<control type="image">
					<left>12</left>
					<top>14</top>
					<width>82</width>
					<height>28</height>
					<texture colordiffuse="DD12B2E7">colors/grey.png</texture>
				</control>
				<control type="label">
					<left>12</left>
					<top>14</top>
					<width>82</width>
					<height>28</height>
					<align>center</align>
					<aligny>center</aligny>
					<font>font10</font>
					<textcolor>white</textcolor>
					<label>PLAYED</label>
				</control>
				<control type="label">
					<left>12</left>
					<top>234</top>
					<width>188</width>
					<height>62</height>
					<font>font12</font>
					<textcolor>white</textcolor>
					<wrapmultiline>true</wrapmultiline>
					<label>$INFO[Window(Home).Property(Kidsflix.Slot.$PARAM[slot_idx].Title)]</label>
				</control>
				<control type="label">
					<left>12</left>
					<top>298</top>
					<width>188</width>
					<height>26</height>
					<font>font10</font>
					<textcolor>blue</textcolor>
					<label>$INFO[Window(Home).Property(Kidsflix.Slot.$PARAM[slot_idx].Time)]</label>
				</control>
			</control>
			<!-- Open Regular Slot -->
			<control type="group">
				<visible>String.IsEqual(Window(Home).Property(Kidsflix.Slot.$PARAM[slot_idx].State),open)</visible>
				<control type="image">
					<left>0</left>
					<top>0</top>
					<width>212</width>
					<height>335</height>
					<texture border="15" colordiffuse="88122436">dialogs/dialog-bg-nobo.png</texture>
				</control>
				<control type="label">
					<left>16</left>
					<top>115</top>
					<width>180</width>
					<height>48</height>
					<align>center</align>
					<font>font30_title</font>
					<textcolor>blue</textcolor>
					<label>▶</label>
				</control>
				<control type="label">
					<left>16</left>
					<top>170</top>
					<width>180</width>
					<height>60</height>
					<align>center</align>
					<font>font13</font>
					<textcolor>white</textcolor>
					<wrapmultiline>true</wrapmultiline>
					<label>$INFO[Window(Home).Property(Kidsflix.Slot.$PARAM[slot_idx].Title)]</label>
				</control>
			</control>
			<!-- Bonus Slot -->
			<control type="group">
				<visible>String.IsEqual(Window(Home).Property(Kidsflix.Slot.$PARAM[slot_idx].State),bonus)</visible>
				<control type="image">
					<left>0</left>
					<top>0</top>
					<width>212</width>
					<height>335</height>
					<texture border="15" colordiffuse="AA3B280A">dialogs/dialog-bg-nobo.png</texture>
				</control>
				<control type="label">
					<left>16</left>
					<top>115</top>
					<width>180</width>
					<height>48</height>
					<align>center</align>
					<font>font30_title</font>
					<textcolor>selected</textcolor>
					<label>★</label>
				</control>
				<control type="label">
					<left>16</left>
					<top>170</top>
					<width>180</width>
					<height>60</height>
					<align>center</align>
					<font>font13</font>
					<textcolor>selected</textcolor>
					<wrapmultiline>true</wrapmultiline>
					<label>$INFO[Window(Home).Property(Kidsflix.Slot.$PARAM[slot_idx].Title)]</label>
				</control>
			</control>
		</control>
	</include>

	<include name="KidsflixHomeDashboard">
		<control type="group">
			<left>0</left>
			<top>0</top>
			<width>1920</width>
			<height>1080</height>

			<!-- Dark dashboard backdrop -->
			<control type="image">
				<left>0</left>
				<top>0</top>
				<width>1920</width>
				<height>1080</height>
				<texture colordiffuse="CC0B111A">colors/black.png</texture>
			</control>

			<!-- Top Bar -->
			<control type="group">
				<left>50</left>
				<top>22</top>
				<width>1820</width>
				<height>64</height>
				<control type="label">
					<left>0</left>
					<top>6</top>
					<width>480</width>
					<height>48</height>
					<font>font30_title</font>
					<textcolor>white</textcolor>
					<label>Kodi / [COLOR FF12B2E7]Kidsflix[/COLOR]</label>
				</control>
				<control type="label">
					<right>630</right>
					<top>6</top>
					<width>200</width>
					<height>48</height>
					<align>right</align>
					<aligny>center</aligny>
					<font>font_clock</font>
					<textcolor>white</textcolor>
					<label>$INFO[System.Time]</label>
				</control>
				<control type="grouplist" id="9100">
					<right>0</right>
					<top>8</top>
					<width>600</width>
					<height>50</height>
					<orientation>horizontal</orientation>
					<align>right</align>
					<itemgap>10</itemgap>
					<include content="KidsflixNavButton">
						<param name="button_id" value="9101"/>
						<param name="width" value="130"/>
						<param name="label" value="Videos"/>
						<param name="onclick" value="ActivateWindow(Videos,root)"/>
					</include>
					<include content="KidsflixNavButton">
						<param name="button_id" value="9102"/>
						<param name="width" value="140"/>
						<param name="label" value="Add-ons"/>
						<param name="onclick" value="ActivateWindow(AddonBrowser)"/>
					</include>
					<include content="KidsflixNavButton">
						<param name="button_id" value="9103"/>
						<param name="width" value="140"/>
						<param name="label" value="Settings"/>
						<param name="onclick" value="ActivateWindow(Settings)"/>
					</include>
					<include content="KidsflixNavButton">
						<param name="button_id" value="9104"/>
						<param name="width" value="130"/>
						<param name="label" value="Power"/>
						<param name="onclick" value="ActivateWindow(ShutdownMenu)"/>
					</include>
				</control>
			</control>

			<!-- Upper-Left Card: Weather (weather.ha) -->
			<control type="group">
				<left>50</left>
				<top>104</top>
				<width>680</width>
				<height>440</height>
				<control type="image">
					<left>0</left>
					<top>0</top>
					<width>680</width>
					<height>440</height>
					<texture border="20" colordiffuse="E6141E2B">dialogs/dialog-bg-nobo.png</texture>
				</control>
				<control type="label">
					<left>26</left>
					<top>18</top>
					<width>400</width>
					<height>34</height>
					<font>font20_title</font>
					<textcolor>grey</textcolor>
					<label>WEATHER</label>
				</control>
				<control type="label">
					<right>26</right>
					<top>18</top>
					<width>240</width>
					<height>34</height>
					<align>right</align>
					<font>font12</font>
					<textcolor>blue</textcolor>
					<label>$INFO[Window(weather).Property(Location)]</label>
				</control>
				<control type="image">
					<left>26</left>
					<top>64</top>
					<width>112</width>
					<height>112</height>
					<aspectratio>keep</aspectratio>
					<texture>resource://resource.images.weathericons.default/$INFO[Window(weather).Property(Current.OutlookIcon)]</texture>
				</control>
				<control type="label">
					<left>156</left>
					<top>66</top>
					<width>300</width>
					<height>68</height>
					<font>WeatherTemp</font>
					<textcolor>white</textcolor>
					<label>$INFO[Weather.Temperature]</label>
				</control>
				<control type="label">
					<left>156</left>
					<top>136</top>
					<width>480</width>
					<height>36</height>
					<font>font14</font>
					<textcolor>white</textcolor>
					<label>$INFO[Weather.Conditions] · Feels $INFO[Window(weather).Property(Current.FeelsLike)]$INFO[System.TemperatureUnits]</label>
				</control>
				<control type="grouplist">
					<left>25</left>
					<top>200</top>
					<width>630</width>
					<height>220</height>
					<orientation>vertical</orientation>
					<itemgap>10</itemgap>
					<visible>!String.IsEmpty(Window(weather).Property(Daily.IsFetched))</visible>
					<include content="KidsflixForecastRow">
						<param name="day_idx" value="1"/>
					</include>
					<include content="KidsflixForecastRow">
						<param name="day_idx" value="2"/>
					</include>
					<include content="KidsflixForecastRow">
						<param name="day_idx" value="3"/>
					</include>
				</control>
			</control>

			<!-- Upper-Right Card: EMHASS Energy -->
			<control type="group">
				<left>755</left>
				<top>104</top>
				<width>1115</width>
				<height>440</height>
				<control type="image">
					<left>0</left>
					<top>0</top>
					<width>1115</width>
					<height>440</height>
					<texture border="20" colordiffuse="E6141E2B">dialogs/dialog-bg-nobo.png</texture>
				</control>
				<control type="label">
					<left>28</left>
					<top>18</top>
					<width>500</width>
					<height>34</height>
					<font>font20_title</font>
					<textcolor>grey</textcolor>
					<label>EMHASS ENERGY</label>
				</control>
				<control type="label">
					<right>28</right>
					<top>18</top>
					<width>260</width>
					<height>34</height>
					<align>right</align>
					<font>font12</font>
					<textcolor>red</textcolor>
					<visible>String.IsEqual(Window(Home).Property(Kidsflix.HA.Offline),true)</visible>
					<label>HA OFFLINE (CACHED)</label>
				</control>

				<!-- Tile 1: Live Power Flow -->
				<control type="group">
					<left>28</left>
					<top>68</top>
					<width>518</width>
					<height>166</height>
					<control type="image">
						<width>518</width>
						<height>166</height>
						<texture colordiffuse="660B111A">colors/grey.png</texture>
					</control>
					<control type="label">
						<left>18</left>
						<top>12</top>
						<width>480</width>
						<height>28</height>
						<font>font12</font>
						<textcolor>grey</textcolor>
						<label>LIVE POWER FLOW</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>46</top>
						<width>480</width>
						<height>34</height>
						<font>font14</font>
						<textcolor>white</textcolor>
						<label>PV: [B]$INFO[Window(Home).Property(Kidsflix.HA.PvPower)][/B]</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>84</top>
						<width>480</width>
						<height>34</height>
						<font>font14</font>
						<textcolor>white</textcolor>
						<label>House Load: [B]$INFO[Window(Home).Property(Kidsflix.HA.HouseLoad)][/B]</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>122</top>
						<width>480</width>
						<height>34</height>
						<font>font14</font>
						<textcolor>blue</textcolor>
						<label>Grid: [B]$INFO[Window(Home).Property(Kidsflix.HA.GridPower)][/B]</label>
					</control>
				</control>

				<!-- Tile 2: Battery & Plan -->
				<control type="group">
					<left>569</left>
					<top>68</top>
					<width>518</width>
					<height>166</height>
					<control type="image">
						<width>518</width>
						<height>166</height>
						<texture colordiffuse="660B111A">colors/grey.png</texture>
					</control>
					<control type="label">
						<left>18</left>
						<top>12</top>
						<width>240</width>
						<height>28</height>
						<font>font12</font>
						<textcolor>grey</textcolor>
						<label>BATTERY</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>44</top>
						<width>130</width>
						<height>40</height>
						<font>font25_title</font>
						<textcolor>white</textcolor>
						<label>$INFO[Window(Home).Property(Kidsflix.HA.BatterySoc)]</label>
					</control>
					<control type="progress">
						<left>154</left>
						<top>58</top>
						<width>340</width>
						<height>14</height>
						<texturebg>dialogs/extendedprogress/loading-back.png</texturebg>
						<midtexture>dialogs/extendedprogress/loading.png</midtexture>
						<info>Window(Home).Property(Kidsflix.HA.BatterySocNum)</info>
					</control>
					<control type="label">
						<left>18</left>
						<top>92</top>
						<width>480</width>
						<height>32</height>
						<font>font13</font>
						<textcolor>white</textcolor>
						<label>Power: $INFO[Window(Home).Property(Kidsflix.HA.BatteryPower)]</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>126</top>
						<width>480</width>
						<height>32</height>
						<font>font13</font>
						<textcolor>blue</textcolor>
						<label>Plan: $INFO[Window(Home).Property(Kidsflix.HA.PlanStep)]</label>
					</control>
				</control>

				<!-- Tile 3: Price & Tariff -->
				<control type="group">
					<left>28</left>
					<top>252</top>
					<width>518</width>
					<height>166</height>
					<control type="image">
						<width>518</width>
						<height>166</height>
						<texture colordiffuse="660B111A">colors/grey.png</texture>
					</control>
					<control type="label">
						<left>18</left>
						<top>12</top>
						<width>480</width>
						<height>28</height>
						<font>font12</font>
						<textcolor>grey</textcolor>
						<label>ELECTRICITY PRICE</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>46</top>
						<width>480</width>
						<height>34</height>
						<font>font14</font>
						<textcolor>white</textcolor>
						<label>Load Cost: [B]$INFO[Window(Home).Property(Kidsflix.HA.Price)][/B]</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>84</top>
						<width>480</width>
						<height>34</height>
						<font>font14</font>
						<textcolor>white</textcolor>
						<label>Tariff: [B]$INFO[Window(Home).Property(Kidsflix.HA.Tariff)][/B]</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>122</top>
						<width>480</width>
						<height>34</height>
						<font>font14</font>
						<textcolor>blue</textcolor>
						<label>Price Rank Now: [B]$INFO[Window(Home).Property(Kidsflix.HA.PriceRank)][/B]</label>
					</control>
				</control>

				<!-- Tile 4: Today's Profit -->
				<control type="group">
					<left>569</left>
					<top>252</top>
					<width>518</width>
					<height>166</height>
					<control type="image">
						<width>518</width>
						<height>166</height>
						<texture colordiffuse="660B111A">colors/grey.png</texture>
					</control>
					<control type="label">
						<left>18</left>
						<top>12</top>
						<width>480</width>
						<height>28</height>
						<font>font12</font>
						<textcolor>grey</textcolor>
						<label>TODAY'S PROFIT</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>54</top>
						<width>480</width>
						<height>42</height>
						<font>font25_title</font>
						<textcolor>white</textcolor>
						<label>Net: $INFO[Window(Home).Property(Kidsflix.HA.NetProfit)]</label>
					</control>
					<control type="label">
						<left>18</left>
						<top>108</top>
						<width>480</width>
						<height>36</height>
						<font>font14</font>
						<textcolor>blue</textcolor>
						<label>Planned: $INFO[Window(Home).Property(Kidsflix.HA.PlannedProfit)]</label>
					</control>
				</control>
			</control>

			<!-- Lower Strip: Kidsflix Daily Limits -->
			<control type="group">
				<left>50</left>
				<top>564</top>
				<width>1820</width>
				<height>446</height>
				<control type="image">
					<left>0</left>
					<top>0</top>
					<width>1820</width>
					<height>446</height>
					<texture border="20" colordiffuse="E6141E2B">dialogs/dialog-bg-nobo.png</texture>
				</control>
				<control type="label">
					<left>28</left>
					<top>18</top>
					<width>420</width>
					<height>36</height>
					<font>font20_title</font>
					<textcolor>grey</textcolor>
					<label>KIDSFLIX DAILY LIMITS</label>
				</control>
				<control type="label">
					<left>460</left>
					<top>18</top>
					<width>620</width>
					<height>36</height>
					<font>font14</font>
					<textcolor>blue</textcolor>
					<label>$INFO[Window(Home).Property(Kidsflix.StatusText)]</label>
				</control>
				<control type="label">
					<right>28</right>
					<top>18</top>
					<width>680</width>
					<height>36</height>
					<align>right</align>
					<font>font14</font>
					<textcolor>white</textcolor>
					<label>$INFO[Window(Home).Property(Kidsflix.WindowText)]</label>
				</control>

				<control type="grouplist">
					<left>28</left>
					<top>72</top>
					<width>1764</width>
					<height>345</height>
					<orientation>horizontal</orientation>
					<itemgap>10</itemgap>
					<include content="KidsflixSlotCard">
						<param name="slot_idx" value="1"/>
					</include>
					<include content="KidsflixSlotCard">
						<param name="slot_idx" value="2"/>
					</include>
					<include content="KidsflixSlotCard">
						<param name="slot_idx" value="3"/>
					</include>
					<include content="KidsflixSlotCard">
						<param name="slot_idx" value="4"/>
					</include>
					<include content="KidsflixSlotCard">
						<param name="slot_idx" value="5"/>
					</include>
					<include content="KidsflixSlotCard">
						<param name="slot_idx" value="6"/>
					</include>
					<include content="KidsflixSlotCard">
						<param name="slot_idx" value="7"/>
					</include>
					<include content="KidsflixSlotCard">
						<param name="slot_idx" value="8"/>
					</include>
				</control>

				<control type="label">
					<right>28</right>
					<bottom>12</bottom>
					<width>240</width>
					<height>28</height>
					<align>right</align>
					<font>font12</font>
					<textcolor>selected</textcolor>
					<visible>String.IsEqual(Window(Home).Property(Kidsflix.HasOverflow),true)</visible>
					<label>+$INFO[Window(Home).Property(Kidsflix.OverflowCount)] more slots</label>
				</control>
			</control>
		</control>
	</include>
</includes>
```

*(Note on line 57 of `Includes_Kidsflix.xml`: use `<right>18</right>` cleanly — double check closing tag when writing the file!)*

- [ ] **Step 4: Run XML validation test**

Run: `python3 -m unittest test/test_skin_xml.py -v`
Expected: PASS (2 tests pass; both XML files parse cleanly with zero syntax errors).

- [ ] **Step 5: Commit**

```bash
git add kodi/skin.estuary.kidsflix/addon.xml kodi/skin.estuary.kidsflix/xml/Home.xml kodi/skin.estuary.kidsflix/xml/Includes_Kidsflix.xml test/test_skin_xml.py
git commit -m "feat(skin): add skin.estuary.kidsflix Layout A overlay files"
```

---

### Task 6: Deployment Script (`tools/deploy-kodi-dashboard`) & Documentation

**Files:**
- Create: `tools/deploy-kodi-dashboard`
- Test: `test/test_deploy_kodi_dashboard.sh`
- Modify: `docs/coreelec-deployment.md`

**Interfaces:**
- Consumes: `.env` (`CORE_ELEC_HOST`, `COREELEC_IP`, `KODI_USERNAME`, `KODI_PASSWORD`), `tools/agent-ssh`, `kodi/service.kidsflix.status/`, `kodi/skin.estuary.kidsflix/`.
- Produces: Executable deploy script `tools/deploy-kodi-dashboard [--dry-run] [--no-restart]`.

- [ ] **Step 1: Write the failing test in `test/test_deploy_kodi_dashboard.sh`**

```sh
#!/bin/sh
set -eu

script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
repo_root="$(CDPATH= cd -- "$script_dir/.." && pwd)"

sh -n "$repo_root/tools/deploy-kodi-dashboard"

output="$("$repo_root/tools/deploy-kodi-dashboard" --dry-run)"
echo "$output" | grep -q "Would sync: kodi/service.kidsflix.status"
echo "$output" | grep -q "Would clone: /usr/share/kodi/addons/skin.estuary"
echo "$output" | grep -q "Would overlay: kodi/skin.estuary.kidsflix"
echo "$output" | grep -q "Would activate skin.estuary.kidsflix and restart Kodi"

output_no_restart="$("$repo_root/tools/deploy-kodi-dashboard" --dry-run --no-restart)"
if echo "$output_no_restart" | grep -q "Would activate skin.estuary.kidsflix and restart Kodi"; then
  echo "Expected no Kodi restart with --no-restart" >&2
  exit 1
fi

"$repo_root/tools/deploy-kodi-dashboard" --help | grep -q "Usage: tools/deploy-kodi-dashboard"
echo "deploy-kodi-dashboard test passed!"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `sh test/test_deploy_kodi_dashboard.sh`
Expected: FAIL (`tools/deploy-kodi-dashboard: No such file or directory`).

- [ ] **Step 3: Create `tools/deploy-kodi-dashboard` (`chmod +x`) and update `docs/coreelec-deployment.md`**

`tools/deploy-kodi-dashboard`:
```sh
#!/bin/sh
set -eu

script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
repo_root="$(CDPATH= cd -- "$script_dir/.." && pwd)"

if [ -f "$repo_root/.env" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$repo_root/.env"
  set +a
fi

host="${CORE_ELEC_HOST:-root@${COREELEC_IP:-coreelec.local}}"
kodi_user="${KODI_USERNAME:-kodi}"
kodi_pass="${KODI_PASSWORD:-kodi}"
addons_dir="/storage/.kodi/addons"
service_target="$addons_dir/service.kidsflix.status"
skin_target="$addons_dir/skin.estuary.kidsflix"
skin_src="/usr/share/kodi/addons/skin.estuary"

dry_run=0
restart_kodi=1

for arg in "$@"; do
  case "$arg" in
    --dry-run) dry_run=1 ;;
    --no-restart) restart_kodi=0 ;;
    -h|--help)
      echo "Usage: tools/deploy-kodi-dashboard [--dry-run] [--no-restart]"
      echo "Deploy service.kidsflix.status and skin.estuary.kidsflix to CoreELEC."
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

if [ "$dry_run" -eq 1 ]; then
  echo "[DRY RUN] Deploying Kodi dashboard to $host:$addons_dir"
  echo "Would sync: kodi/service.kidsflix.status -> $service_target"
  echo "Would clone: $skin_src -> $skin_target"
  echo "Would overlay: kodi/skin.estuary.kidsflix -> $skin_target"
  if [ "$restart_kodi" -eq 1 ]; then
    echo "Would activate skin.estuary.kidsflix and restart Kodi on $host"
  fi
  exit 0
fi

echo "Deploying service.kidsflix.status to $host:$service_target..."
"$repo_root/tools/agent-ssh" "rm -rf '$service_target' && mkdir -p '$service_target/resources/lib'"
scp "$repo_root/kodi/service.kidsflix.status/addon.xml" "$host:$service_target/addon.xml"
scp "$repo_root/kodi/service.kidsflix.status/service.py" "$host:$service_target/service.py"
scp "$repo_root/kodi/service.kidsflix.status/resources/lib/"*.py "$host:$service_target/resources/lib/"

echo "Cloning Estuary and overlaying skin.estuary.kidsflix..."
"$repo_root/tools/agent-ssh" "rm -rf '$skin_target' && cp -a '$skin_src' '$skin_target'"
scp "$repo_root/kodi/skin.estuary.kidsflix/addon.xml" "$host:$skin_target/addon.xml"
scp "$repo_root/kodi/skin.estuary.kidsflix/xml/Home.xml" "$host:$skin_target/xml/Home.xml"
scp "$repo_root/kodi/skin.estuary.kidsflix/xml/Includes_Kidsflix.xml" "$host:$skin_target/xml/Includes_Kidsflix.xml"
"$repo_root/tools/agent-ssh" "grep -q 'Includes_Kidsflix.xml' '$skin_target/xml/Includes.xml' || sed -i 's|<include file=\"Includes_Home.xml\" />|<include file=\"Includes_Home.xml\" />\n\t<include file=\"Includes_Kidsflix.xml\" />|' '$skin_target/xml/Includes.xml'"

if [ "$restart_kodi" -eq 1 ]; then
  echo "Enabling addons, setting active skin, and restarting Kodi..."
  "$repo_root/tools/agent-ssh" "systemctl restart kodi && sleep 6"
  "$repo_root/tools/agent-ssh" "curl -fsS -u '$kodi_user:$kodi_pass' -H 'Content-Type: application/json' -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"Addons.SetAddonEnabled\",\"params\":{\"addonid\":\"service.kidsflix.status\",\"enabled\":true}}' http://127.0.0.1:8080/jsonrpc"
  "$repo_root/tools/agent-ssh" "curl -fsS -u '$kodi_user:$kodi_pass' -H 'Content-Type: application/json' -d '{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"Addons.SetAddonEnabled\",\"params\":{\"addonid\":\"skin.estuary.kidsflix\",\"enabled\":true}}' http://127.0.0.1:8080/jsonrpc"
  "$repo_root/tools/agent-ssh" "curl -fsS -u '$kodi_user:$kodi_pass' -H 'Content-Type: application/json' -d '{\"jsonrpc\":\"2.0\",\"id\":3,\"method\":\"Settings.SetSettingValue\",\"params\":{\"setting\":\"lookandfeel.skin\",\"value\":\"skin.estuary.kidsflix\"}}' http://127.0.0.1:8080/jsonrpc"
fi

echo "Kodi dashboard deployment complete."
```

Append this section to `docs/coreelec-deployment.md` before `## Related`:

```markdown
## Kodi Home Dashboard Deployment

Deploy `service.kidsflix.status` and the cloned `skin.estuary.kidsflix` overlay onto CoreELEC:

```sh
tools/deploy-kodi-dashboard --dry-run
tools/deploy-kodi-dashboard
```

This installs:

- `/storage/.kodi/addons/service.kidsflix.status/` — polls `http://127.0.0.1:8099/api/kodi-status` and Home Assistant `/api/states` (reading `ha_server` and `ha_key` from `/storage/.kodi/userdata/addon_data/weather.ha/settings.xml`).
- `/storage/.kodi/addons/skin.estuary.kidsflix/` — cloned from `/usr/share/kodi/addons/skin.estuary` with `Home.xml` and `Includes_Kidsflix.xml` overlaid on top.
```

- [ ] **Step 4: Run tests**

Run: `chmod +x tools/deploy-kodi-dashboard test/test_deploy_kodi_dashboard.sh && sh test/test_deploy_kodi_dashboard.sh && sh test/test_deploy_middleware.sh`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/deploy-kodi-dashboard test/test_deploy_kodi_dashboard.sh docs/coreelec-deployment.md
git commit -m "feat(deploy): add tools/deploy-kodi-dashboard and deployment docs"
```

---

### Task 7: Full Local Verification & Live CoreELEC Deployment

**Files:**
- Verify all modified/created files and live CoreELEC box (`192.168.0.70`)

- [ ] **Step 1: Run complete local test suite**

Run:
```bash
node -c middleware/scan-to-play.js
node --test test/test_kodi_status.test.js test/test_pwa_routes.test.js
python3 -m unittest discover -s test -p 'test_*.py' -v
sh test/test_deploy_middleware.sh
sh test/test_deploy_kodi_dashboard.sh
```
Expected: All local checks pass with 0 failures.

- [ ] **Step 2: Deploy middleware and Kodi dashboard to CoreELEC**

Run:
```bash
tools/deploy-middleware
tools/deploy-kodi-dashboard
```
Expected: Middleware health check returns `ok`, Kodi restarts cleanly, and JSON-RPC enables `service.kidsflix.status` and switches `lookandfeel.skin` to `skin.estuary.kidsflix`.

- [ ] **Step 3: Verify live endpoints, `Window(Home)` properties, and Kodi logs on `192.168.0.70`**

Run:
```bash
tools/agent-ssh "curl -fsS http://127.0.0.1:8099/api/kodi-status"
tools/agent-ssh "curl -fsS -u kodi:kodi -H 'Content-Type: application/json' -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"XBMC.GetInfoLabels\",\"params\":{\"labels\":[\"Window(Home).Property(Kidsflix.Ready)\",\"Window(Home).Property(Kidsflix.StatusText)\",\"Window(Home).Property(Kidsflix.HA.Price)\",\"Window(Home).Property(Kidsflix.HA.BatterySoc)\",\"Weather.Temperature\",\"Window(weather).Property(Daily.1.HighTemperature)\"]}}' http://127.0.0.1:8080/jsonrpc"
tools/agent-ssh "grep -iE 'service\.kidsflix\.status|skin\.estuary\.kidsflix|error' /storage/.kodi/temp/kodi.log | tail -n 30"
```
Expected: `Kidsflix.Ready` is `"true"`, `Kidsflix.HA.*` and `Weather.*` properties are populated, and no Python tracebacks or missing font/texture errors appear in `kodi.log`.

- [ ] **Step 4: Verify playback refresh (`Player.OnAVStarted` / `Player.OnStop`)**

Trigger a test play or inspect `Kidsflix.Slot.1.*` after playback stops, confirming `.grid.jpg` NFS thumbnail path populates and `Kidsflix.Used` / `Kidsflix.Remaining` update immediately.
