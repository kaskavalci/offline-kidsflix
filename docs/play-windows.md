# Play time windows (scan-to-play)

**Date:** 2026-05-05  
**Author:** Composer (Cursor Agent)

## Purpose

**scan-to-play** on CoreELEC already limits how many videos can start per day (`dailyLimit`, per-weekday overrides, `bonusPlays`). **Play windows** add a second rule: scans only start playback during configured local-time ranges (unless a bonus play bypasses the block).

Intended users: parents configuring the box via `http://<box>:8099/admin` on a phone.

## Config shape (`playWindows`)

Stored in runtime `config.json` next to `manifest.json` (see repo skill for paths). Default after upgrade: enforcement **off** (same behavior as before this feature).

| Field | Meaning |
|--------|--------|
| `enabled` | `true` = enforce windows; `false` = ignore (default for existing installs). |
| `weekday` | Array of `{ start, end }` in `HH:MM` (or `HH:MM:SS`) 24h, **Mon–Fri** (local). Stored normalized to `HH:MM`. |
| `weekend` | Same for **Sat–Sun** (local). |
| `overrides` | Keys `0`..`6` (Sun..Sat). `null` = use weekday or weekend preset for that day. An **array** (including `[]`) replaces the preset for that day only. `[]` = no allowed windows that day (blocked when enforcement is on), unless a bonus play is used. |

Rules enforced by the daemon when normalizing config:

- At most **4** windows per preset or override.
- **No overnight** ranges: `end` must be strictly after `start` on the same calendar day; `24:00` is allowed as end only (`24:00` minute part must be `00`).
- Invalid rows are dropped.

## Behavior

- **Gate order:** If the daily count is exceeded, the block reason is `daily-limit`. If the count is OK but the current time is outside allowed windows, the reason is `out-of-hours`.
- **Media:** The same Kodi path as `dailyLimitImagePath` is shown for both “limit reached” and “outside hours” when the path is non-empty.
- **Bonus plays:** One bonus play can bypass **either** the count limit **or** the time window (same mechanism as today for over-limit).
- **In-progress playback:** Only `Player.Open` is gated; a video already playing is not stopped when a window ends.

## Overnight workaround (v1)

Overnight ranges (e.g. 22:00–02:00) are not supported in one window. Use two windows on adjacent calendar days via **Customize per day**: e.g. Mon `22:00`–`24:00` and Tue `00:00`–`02:00` as separate day overrides.

## Admin UI

Under **Allowed hours**: toggle **Enforce time windows**, optional **Customize per day**, two collapsible rows (**Weekdays** / **Weekends**) or seven day rows, **Save hours**. Uses native `time` inputs (mobile-friendly).

## API

- `GET /admin/api/config` — includes `playWindows`.
- `PATCH /admin/api/config` — merge-safe `playWindows` (nested `overrides` merge like `weekdayLimits`).
- `GET /admin/api/state` — `today.windowsEnforced`, `today.windowsToday`, `today.inWindow` for the dashboard.

## HTTP play endpoint

Outside allowed hours (no bonus): `429` with body `Outside allowed play hours.`

## Related files

- [middleware/scan-to-play.js](../middleware/scan-to-play.js) — config normalization, `playId` gate, admin UI.
- [admin-api.md](admin-api.md) — admin URL and JSON API.
- [.cursor/skills/coreelec-ssh-scan-to-play/SKILL.md](../.cursor/skills/coreelec-ssh-scan-to-play/SKILL.md) — deploy and paths on the appliance.
