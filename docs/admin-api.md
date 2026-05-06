# Admin UI and HTTP API

**Date:** 2026-05-06  
**Author:** Composer (Cursor Agent)

## Purpose

While **`scan-to-play.js`** runs in **`server`** or **`both`** mode, a small **web admin** on the same HTTP port lets parents adjust limits and view recent plays. The same JSON is available for automation (`curl`, scripts).

## Security

**There is no authentication.** Anyone on the LAN who can reach the box can open the admin page, change `dailyLimit`, disable the service, or grant bonus plays. The **`GET/POST /play/<id>`** endpoint is likewise open.

This matches a **trusted home network** deployment. If the service is reachable from untrusted clients, add your own reverse proxy, TLS, and auth — that is out of scope for this repository.

Replace hostnames and IPs below with your CoreELEC address.

## Admin URL

With default `--http-port 8099`:

```text
http://<coreelec-ip>:8099/admin
```

## UI capabilities

- Master kill-switch (`enabled`)
- `dailyLimit` and per-weekday overrides
- Bonus plays and **Grant +1**
- Today’s usage, play list, **Reset today**
- Last seven days history
- Per-catalog-item enable/disable
- **Allowed hours** when play windows are enabled (see [play-windows.md](play-windows.md))

## HTTP API

Base path: `/admin/api`

| Method | Path | Description |
| ------ | ---- | ----------- |
| `GET` | `/admin/api/config` | Full runtime config (includes `playWindows` when present) |
| `PUT` | `/admin/api/config` | Replace entire config |
| `PATCH` | `/admin/api/config` | Deep-merge; `weekdayLimits`, `items`, and nested `playWindows.overrides` merge by key |
| `GET` | `/admin/api/manifest` | Current catalog |
| `GET` | `/admin/api/state` | Play history / today counters (includes window fields when configured) |
| `POST` | `/admin/api/state/reset-today` | Clear today’s plays |
| `POST` | `/admin/api/state/grant-bonus` | Body: `{"count": 1}` |

## Play endpoint (not under `/admin`)

| Method | Path | Description |
| ------ | ---- | ----------- |
| `GET` | `/play/<id>` | Start playback for id if limits allow |

Outside allowed play hours (when enforcement is on and no bonus): **`429`** with body `Outside allowed play hours.` See [play-windows.md](play-windows.md).

## Related

- Deployment and on-disk `config.json` / `state.json`: [coreelec-deployment.md](coreelec-deployment.md)
