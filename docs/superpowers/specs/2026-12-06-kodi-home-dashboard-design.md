# Design Specification: Kidsflix Kodi Home Dashboard

**Date:** 2026-12-06  
**Status:** Approved  
**Topic:** Custom Kodi Default Home Dashboard (`skin.estuary.kidsflix` + `service.kidsflix.status` + Middleware Status API)

---

## 1. Overview & Goals

Offline Kidsflix runs on a CoreELEC (`Amlogic-ng.arm-21.3-Omega`, Kodi `21.3`) TV box (`192.168.0.70`) connected to a 16:9 TV (`3840x2160 @ 50 Hz`). Currently, Kodi boots into the default `skin.estuary` Home screen, which shows standard media library shelves unrelated to Kidsflix or household status.

This specification defines a custom default Kodi Home dashboard (**Layout A: Top Telemetry Split + Bottom Kidsflix Strip**) built from three cleanly separated components:

1. **Middleware Status Endpoint (`middleware/scan-to-play.js`)**: Exposes `GET /api/kodi-status` with today's Kidsflix quota, play-window status, and played episodes enriched with NAS `nfs://.../*.grid.jpg` thumbnail paths.
2. **Kodi Service Addon (`kodi/service.kidsflix.status`)**: Runs inside Kodi (`xbmc.python 3.0.1`), polls `127.0.0.1:8099/api/kodi-status` and Home Assistant `/api/states` (reusing credentials from `weather.ha/settings.xml`), and publishes formatted values to `Window(10000)` (`Home`) properties.
3. **Cloned Overlay Skin (`kodi/skin.estuary.kidsflix`)**: Clones read-only `skin.estuary` onto `/storage/.kodi/addons/skin.estuary.kidsflix` via `tools/deploy-kodi-dashboard` and overlays `Home.xml` + `Includes_Kidsflix.xml` to render Weather + Forecast (`weather.ha`), EMHASS Energy telemetry, and dynamic Kidsflix Daily Limit boxes.

---

## 2. Validated Decisions & Constraints

- **Home Screen Integration:** Replace Estuary's standard Home category sidebar and center shelves with the 3-part dashboard, keeping a compact top navigation bar (`Videos`, `Add-ons`, `Settings`, `Power`) reachable via TV remote.
- **Layout:** Option A — compact top bar; upper row split ~38% left (Weather + 3-day Forecast) and ~62% right (EMHASS Energy 2×2 grid); lower band (~45% height) showing full-width Kidsflix Daily Limits slots.
- **Dynamic Kidsflix Slots:** Driven by today's effective `dailyLimit` and `bonusPlays` from the Kidsflix middleware, rendering up to 8 slots inline (with an overflow indicator if `totalSlots > 8`).
- **Weather & Forecast:** Uses Kodi's already-configured `weather.ha` addon (`Weather.*` and `Window(weather).Property(...)` InfoLabels for current conditions + 3-day forecast).
- **Home Assistant / EMHASS Sensors:** Displays all 11 specified entities from `emhass-trading/emhass-trading` (`unit_load_cost`, `zonneplan_current_tariff_group`, `emhass_price_rank_now`, `sigen_0_plant_battery_soc`, `sigen_0_plant_battery_power`, `emhass_plan_active_step`, `emhass_net_electricity_profit_today`, `emhass_planned_profit_today`, `electricity_meter_power_net`, `emhass_pv_power_w`, `emhass_house_load_sample_w`).
- **No Secrets in Git:** Home Assistant URL and long-lived token are read at runtime on CoreELEC from `/storage/.kodi/userdata/addon_data/weather.ha/settings.xml`.
- **Overlay Skin Strategy:** The repo stores only modified/added skin files (`addon.xml`, `xml/Home.xml`, `xml/Includes_Kidsflix.xml`); `tools/deploy-kodi-dashboard` clones upstream `/usr/share/kodi/addons/skin.estuary` on CoreELEC and overlays our files.

---

## 3. Component Design

### 3.1 Middleware (`middleware/scan-to-play.js`)

#### New Endpoint: `GET /api/kodi-status`
Added to the top-level HTTP router in `listenOnHttp()` alongside `/health` and `/admin`. Unauthenticated LAN read, matching existing endpoints.

#### Thumbnail Derivation Helper (`deriveKodiThumbPath(play, manifestItem)`)
Each item in `manifest.json` has `imagePath` (e.g. `/Volumes/alpha/Diziler/juf-roos/01 - Juf Roos • Poppenkraam • Aflevering.grid.jpg`) and `kodiPath` (e.g. `nfs://192.168.0.238/export/alpha/Diziler/juf-roos/01 - Juf Roos • Poppenkraam • Aflevering.mp4`).
- Look up `manifestItem` by `play.id` (fall back to `play.kodiPath` if the item was removed from the manifest).
- Extract the directory prefix of `kodiPath` up to and including the final `/`.
- If `manifestItem.imagePath` is present, append `path.posix.basename(manifestItem.imagePath)` to the `kodiPath` directory prefix.
- If `manifestItem.imagePath` is absent, return `""`.

#### Slot & Quota Calculation
Matches `playId()` semantics in `scan-to-play.js`, where `config.bonusPlays` stores *unconsumed* bonus plays:
- `limit = effectiveLimitFor(config, now)`
- `used = todayPlays.length`
- `bonusPlays = config.bonusPlays || 0`
- `regularRemaining = Math.max(0, limit - used)`
- `totalRemaining = regularRemaining + bonusPlays`
- `totalSlots = Math.max(limit, used) + bonusPlays` (so consuming a bonus play converts the Bonus box into a Played box rather than shrinking the row)

#### JSON Payload Schema
```json
{
  "date": "2026-12-06",
  "enabled": true,
  "limit": 3,
  "used": 2,
  "bonusPlays": 1,
  "regularRemaining": 1,
  "totalRemaining": 2,
  "totalSlots": 4,
  "windowsEnforced": true,
  "windowsToday": [{ "start": "16:00", "end": "19:00" }],
  "inWindow": false,
  "plays": [
    {
      "id": "01-juf-roos-poppenkraam-aflevering",
      "title": "01 - Juf Roos • Poppenkraam • Aflevering",
      "playedAt": "2026-12-06T09:15:00.000Z",
      "thumbPath": "nfs://192.168.0.238/export/alpha/Diziler/juf-roos/01 - Juf Roos • Poppenkraam • Aflevering.grid.jpg"
    }
  ]
}
```

---

### 3.2 Kodi Service Addon (`kodi/service.kidsflix.status`)

#### Directory Layout
```text
kodi/service.kidsflix.status/
├── addon.xml
├── service.py
└── resources/
    └── lib/
        ├── __init__.py
        ├── ha_config.py
        ├── pollers.py
        └── formatter.py
```

- `addon.xml`: Defines `id="service.kidsflix.status"`, `<requires><import addon="xbmc.python" version="3.0.1"/></requires>`, and `<extension point="xbmc.service" library="service.py" start="login" />`.
- `resources/lib/ha_config.py`: Parses `/storage/.kodi/userdata/addon_data/weather.ha/settings.xml` using `xml.etree.ElementTree`, extracting `ha_server` (normalized without trailing slash) and `ha_key`.
- `resources/lib/pollers.py`:
  - `fetch_kidsflix_status(base_url="http://127.0.0.1:8099", timeout=3.0)` -> `GET /api/kodi-status` via `urllib.request`.
  - `fetch_ha_states(ha_server, ha_key, entity_ids, timeout=5.0)` -> `GET <ha_server>/api/states` with `Authorization: Bearer <ha_key>`, returning a dict keyed by `entity_id` for the 11 target entities.
- `resources/lib/formatter.py`: Pure functions transforming raw JSON dicts into `dict[str, str]` properties for `Window(10000)`.
- `service.py`:
  - Subclasses `xbmc.Player` (`onAVStarted`, `onPlayBackStopped`, `onPlayBackEnded`) to set a threading `Event` that triggers an immediate Kidsflix poll.
  - Main loop uses `xbmc.Monitor.waitForAbort(1.0)` with timers: Kidsflix polled every 15s (or immediately on player event), HA polled every 30s.

#### `Window(10000)` Property Contract

**Kidsflix Properties:**
- `Kidsflix.Ready`: `"true"` after first successful status fetch
- `Kidsflix.Offline`: `"true"` | `"false"`
- `Kidsflix.Enabled`: `"true"` | `"false"`
- `Kidsflix.Used`, `Kidsflix.Limit`, `Kidsflix.Bonus`, `Kidsflix.Remaining`, `Kidsflix.TotalSlots`: integer strings
- `Kidsflix.OverflowCount`: `str(max(0, totalSlots - 8))`
- `Kidsflix.HasOverflow`: `"true"` if `totalSlots > 8` else `"false"`
- `Kidsflix.StatusText`: e.g. `"2 of 4 plays left · +1 Bonus"` (or `"Limit Reached"` / `"Playback Paused"`)
- `Kidsflix.WindowText`: e.g. `"Allowed 16:00–19:00"` (or `"Allowed Anytime"` when `windowsEnforced` is false, or `"Outside Hours (16:00–19:00)"` when outside active window)
- `Kidsflix.InWindow`: `"true"` | `"false"`
- Per slot `N` (`1..8`):
  - `Kidsflix.Slot.N.State`: `"played"` (for indices `1..used`), `"open"` (for `used+1 .. used+regularRemaining`), `"bonus"` (for remaining slots up to `totalSlots`), or `""` (when `N > totalSlots`)
  - `Kidsflix.Slot.N.Title`: episode title for `"played"`, `"Play N Available"` for `"open"`, `"Bonus Slot"` for `"bonus"`, `""` otherwise
  - `Kidsflix.Slot.N.Thumb`: `thumbPath` (`nfs://.../*.grid.jpg`) for `"played"`, `""` otherwise
  - `Kidsflix.Slot.N.Time`: local `HH:MM` parsed from `playedAt` for `"played"`, `""` otherwise

**Home Assistant / EMHASS Properties (`Kidsflix.HA.*`):**
- `Kidsflix.HA.Offline`: `"true"` | `"false"`
- `Kidsflix.HA.Price`: formatted `sensor.unit_load_cost` (e.g. `"€0.18/kWh"`)
- `Kidsflix.HA.Tariff`: `sensor.zonneplan_current_tariff_group` (e.g. `"Normal"`)
- `Kidsflix.HA.PriceRank`: `sensor.emhass_price_rank_now` (e.g. `"#6"`)
- `Kidsflix.HA.BatterySoc`: `sensor.sigen_0_plant_battery_soc` (e.g. `"78%"`)
- `Kidsflix.HA.BatterySocNum`: numeric `"0"`–`"100"` for Kodi `<control type="progress">`
- `Kidsflix.HA.BatteryPower`: `sensor.sigen_0_plant_battery_power` formatted in W/kW with sign & state (e.g. `"+1.2 kW Charging"` / `"-850 W Discharging"` / `"0 W Idle"`)
- `Kidsflix.HA.PlanStep`: `sensor.emhass_plan_active_step`
- `Kidsflix.HA.NetProfit`: `sensor.emhass_net_electricity_profit_today` (e.g. `"+€2.45"`)
- `Kidsflix.HA.PlannedProfit`: `sensor.emhass_planned_profit_today` (e.g. `"+€3.10"`)
- `Kidsflix.HA.PvPower`: `sensor.emhass_pv_power_w` (e.g. `"2.4 kW"`)
- `Kidsflix.HA.HouseLoad`: `sensor.emhass_house_load_sample_w` (e.g. `"0.9 kW"`)
- `Kidsflix.HA.GridPower`: `sensor.electricity_meter_power_net` (e.g. `"-0.3 kW Export"` / `"+0.4 kW Import"`)

**Error Handling:**
- Missing, `"unavailable"`, or `"unknown"` entity states format as `"--"`.
- Transient HTTP/timeout errors set `Kidsflix.Offline="true"` or `Kidsflix.HA.Offline="true"` without clearing previously valid values, preventing screen flicker during brief restarts or network blips.

---

### 3.3 Skin Overlay (`kodi/skin.estuary.kidsflix`)

Estuary operates in a `1920x1080` (`16:9`) coordinate grid. Only modified/added files are stored in git:
```text
kodi/skin.estuary.kidsflix/
├── addon.xml
└── xml/
    ├── Home.xml
    └── Includes_Kidsflix.xml
```

- `addon.xml`: `id="skin.estuary.kidsflix"`, `name="Estuary Kidsflix"`, keeping all Estuary `<res>` declarations and metadata.
- `xml/Home.xml`:
  - Preserves Estuary's background video/visualisation and `ColoredBackgroundImages` layers plus `BottomBar`/`MediaFlags` when media is active.
  - Sets `<defaultcontrol always="true">9100</defaultcontrol>` pointing to the compact top navigation bar (`Videos`, `Add-ons`, `Settings`, `Power`) so TV remote D-pad navigation works immediately without obstructing the dashboard.
  - Replaces Estuary's left category menu (`9000`) and media shelves (`2000`) with `<include>KidsflixHomeDashboard</include>`.
- `xml/Includes_Kidsflix.xml` (Layout A):
  - **Top Bar (`y=20..90`):** Left brand title (`Kodi / Kidsflix`), right clock (`$INFO[System.Time]`) + focusable buttons (`Videos` -> `ActivateWindow(Videos,root)`, `Add-ons` -> `ActivateWindow(AddonBrowser)`, `Settings` -> `ActivateWindow(Settings)`, `Power` -> `ActivateWindow(ShutdownMenu)`).
  - **Upper-Left Card (`x=60, y=110, w=680, h=430`): Weather (`weather.ha`):**
    - Current icon (`resource://resource.images.weathericons.default/$INFO[Window(weather).Property(Current.OutlookIcon)]`), `$INFO[Weather.Temperature]`, `$INFO[Weather.Conditions]`, and feels-like temperature.
    - 3-day forecast rows bound to `Window(weather).Property(Daily.1..3.ShortDay)`, `resource://resource.images.weathericons.default/$INFO[Window(weather).Property(Daily.1..3.OutlookIcon)]`, `Daily.1..3.HighTemperature`, and `Daily.1..3.LowTemperature` (visible when `!String.IsEmpty(Window(weather).Property(Daily.IsFetched))`).
  - **Upper-Right Card (`x=765, y=110, w=1095, h=430`): EMHASS Energy:**
    - 2×2 tile grid (`Live Flow`, `Battery` with `<control type="progress">` bound to `Kidsflix.HA.BatterySocNum`, `Price`, `Today's Profit`) reading `Window(Home).Property(Kidsflix.HA.*)` with an offline badge when `Kidsflix.HA.Offline` is `"true"`.
  - **Lower Strip (`x=60, y=565, w=1800, h=455`): Kidsflix Daily Limits:**
    - Header with `Kidsflix.StatusText`, `Kidsflix.WindowText`, and overflow badge (`+$INFO[Window(Home).Property(Kidsflix.OverflowCount)] more`) when `Kidsflix.HasOverflow` is `"true"`.
    - Horizontal `<control type="grouplist">` containing slot groups `1..8`, each hidden when `String.IsEmpty(Window(Home).Property(Kidsflix.Slot.N.State))`, switching appearance by state:
      - `played`: `<control type="image">` with `<texture background="true">$INFO[Window(Home).Property(Kidsflix.Slot.N.Thumb)]</texture>` (`aspectratio="scale"`), bottom dark gradient scrim, `"PLAYED"` pill, and title/time labels.
      - `open`: dark outlined empty card with play glyph and `"Play N Available"`.
      - `bonus`: amber-bordered outlined card with star/plus glyph and `"Bonus Slot"`.

---

### 3.4 Deployment Tooling (`tools/deploy-kodi-dashboard`)

- Executable POSIX shell script mirroring `tools/deploy-middleware`:
  - Sources `.env` (`CORE_ELEC_HOST`, `COREELEC_IP`).
  - Supports `--dry-run`, `--no-restart`, and `-h|--help`.
- Deployment steps on CoreELEC:
  1. Sync `kodi/service.kidsflix.status/` -> `/storage/.kodi/addons/service.kidsflix.status/`.
  2. Clone `/usr/share/kodi/addons/skin.estuary` -> `/storage/.kodi/addons/skin.estuary.kidsflix` (copying upstream assets cleanly, then overlaying `kodi/skin.estuary.kidsflix/`).
  3. Enable `service.kidsflix.status` and `skin.estuary.kidsflix` via Kodi JSON-RPC (`Addons.SetAddonEnabled`), set `lookandfeel.skin` to `"skin.estuary.kidsflix"` (`Settings.SetSettingValue`), and trigger `systemctl restart kodi` (or `ReloadSkin()`) unless `--no-restart` is set.

---

## 4. Verification Plan

### Automated / Local Checks
1. **Node syntax & tests:** `node -c middleware/scan-to-play.js` and `node --test test/test_pwa_routes.test.js test/test_kodi_status.test.js` covering `/api/kodi-status`, thumbnail derivation, and slot/bonus math.
2. **Python addon unit tests:** `python3 -m unittest discover -s test -p 'test_kodi_service*.py'` covering `weather.ha/settings.xml` parsing, HA entity formatting (W/kW, import/export, missing states), and Kidsflix slot mapping (0..8+ slots, bonus consumption, overflow).
3. **XML & script validation:** `python3 -c` XML parse check across `kodi/**/*.xml` and `tools/deploy-kodi-dashboard --dry-run`.

### Live CoreELEC Verification (`192.168.0.70`)
1. Deploy middleware (`tools/deploy-middleware`) and verify `curl -fsS http://127.0.0.1:8099/api/kodi-status`.
2. Deploy service addon and skin (`tools/deploy-kodi-dashboard`).
3. Verify via Kodi JSON-RPC (`XBMC.GetInfoLabels`) that `Window(Home).Property(Kidsflix.Ready)` is `"true"`, `Kidsflix.HA.*` properties are populated, and `Weather.Temperature` / `Window(weather).Property(Daily.1.HighTemperature)` are populated.
4. Capture/check Kodi screenshot or log verification confirming `.grid.jpg` NFS thumbnails load without texture errors and `Player.OnStop` / `Player.OnAVStarted` triggers immediate slot updates.
