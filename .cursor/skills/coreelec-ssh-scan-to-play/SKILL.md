---
name: coreelec-ssh-scan-to-play
description: >-
  SSH to CoreELEC (root@${COREELEC_IP}), deploy middleware/scan-to-play.js, and
  restart or inspect scan-to-play.service. Use when updating the scan-to-play
  service, deploying middleware to the TV box, CoreELEC SSH, ${COREELEC_IP},
  agent-ssh, systemd scan-to-play, or LAN HTTP play on port 8099.
---

# CoreELEC SSH and scan-to-play service updates

## Purpose

This repo’s **scan-to-play** middleware runs on **CoreELEC** at **`root@${COREELEC_IP}`**. The agent should use the repo wrapper so **Entware** `node` (`/opt/bin`) is on `PATH` for remote commands.

## Defaults

| Item                            | Value                                              |
| ------------------------------- | -------------------------------------------------- |
| SSH target                      | `root@${COREELEC_IP}`                                |
| Override                        | `CORE_ELEC_HOST=root@<ip> ./tools/agent-ssh '...'` |
| App dir on box                  | `/storage/.config/scan-to-play/`                   |
| Unit file                       | `/storage/.config/system.d/scan-to-play.service`   |
| Service name                    | `scan-to-play.service`                             |
| Wrapper (always from repo root) | `./tools/agent-ssh`                                |
| Admin URL                       | `http://${COREELEC_IP}:8099/admin`                   |

## On-disk files in the app dir

| File              | Owner                           | Notes                                                                                                                                                                                                                                                                                                                                |
| ----------------- | ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `scan-to-play.js` | repo (`scp` from `middleware/`) | Daemon code.                                                                                                                                                                                                                                                                                                                         |
| `nijntje-static.mp4` | repo (`scp` from `resources/`) | Recommended: short “limit reached” clip (`config.dailyLimitImagePath` default). |
| `nijntje-tv.png`  | repo (`scp` from `resources/`)  | Optional still image if you set `dailyLimitImagePath` to this file. |
| `manifest.json`   | repo (`scp` from `out/`)        | Catalog only. Re-deploy when item IDs/paths change.                                                                                                                                                                                                                                                                                  |
| `config.json`     | runtime (admin UI / API)        | Tunable limits, kill-switch, weekday overrides, **play time windows** (`playWindows`: weekdays/weekends presets, optional per-day overrides), bonus plays, per-item enable/disable. **Do not `scp` this from the repo** — it is auto-seeded on first run and edited live; overwriting it stomps on whatever the admin UI has set. If you must edit it on the box, re-read it on every scan handles propagation; no restart needed. |
| `state.json`      | runtime                         | Daily plays, pruned to last 7 days on each write.                                                                                                                                                                                                                                                                                    |

`tools/agent-ssh` runs: `ssh "$host"` with `PATH=/opt/bin:/opt/sbin:/usr/bin:/usr/sbin:/bin:/sbin` for the remote command.

## SSH workflow

1. **Repo root**: `cd` to the workspace root (where `tools/agent-ssh` lives).
2. **Smoke-test SSH** (optional):

   ```sh
   ./tools/agent-ssh 'hostname && node -v'
   ```

3. **Inspect the live unit and process** (actual `ExecStart` may be a script such as `run-scan-to-play.sh`, not only inline `node`):

   ```sh
   ./tools/agent-ssh 'systemctl cat scan-to-play.service'
   ./tools/agent-ssh 'systemctl status scan-to-play.service --no-pager'
   ```

4. **Deploy updated middleware** (after editing `middleware/scan-to-play.js` locally):

   ```sh
   scp middleware/scan-to-play.js root@${COREELEC_IP}:/storage/.config/scan-to-play/scan-to-play.js
   ```

   Deploy the daily-limit clip when you use the default path (`/storage/.config/scan-to-play/nijntje-static.mp4`):

   ```sh
   scp resources/nijntje-static.mp4 root@${COREELEC_IP}:/storage/.config/scan-to-play/nijntje-static.mp4
   ```

5. **Deploy manifest** when IDs or Kodi paths change:

   ```sh
   scp out/manifest.json root@${COREELEC_IP}:/storage/.config/scan-to-play/manifest.json
   ```

   Adjust the local manifest path to match the file you generated.

6. **If you changed the unit file** on the box (rare): edit `/storage/.config/system.d/scan-to-play.service`, then:

   ```sh
   ./tools/agent-ssh 'systemctl daemon-reload'
   ```

7. **Restart and verify** (`scan-to-play.service` only):

   ```sh
   ./tools/agent-ssh 'systemctl restart scan-to-play.service && systemctl status scan-to-play.service --no-pager'
   ```

   **Important:** If `ExecStart` uses **`run-scan-to-play.sh`**, that script typically **`systemctl kill`s Kodi**, grabs the USB scanner, then **`sleep 8`** and **`systemctl start kodi.service`**. So **`systemctl restart scan-to-play.service` forces a Kodi restart** (journal: `Sent signal SIGKILL ... on client request`) and Kodi may **rescan the library** on boot. Updating **`scan-to-play.js` on disk** alone does not reload the running Node process; avoiding a service restart requires either a wrapper change (e.g. do not stop Kodi on every start) or a targeted reload strategy. Inspect **`/storage/.config/scan-to-play/run-scan-to-play.sh`** on the device.

8. **Logs** (recent errors / play lines):

   ```sh
   ./tools/agent-ssh 'journalctl -u scan-to-play.service -n 80 --no-pager'
   ```

## When to edit what

- **Runtime limits / kill-switch / play hours / bonus / per-item toggles**: open `http://${COREELEC_IP}:8099/admin` in a browser, or `curl` the JSON API (see [docs/admin-api.md](../../../docs/admin-api.md)). No SSH, no restart. Schema for time windows: [docs/play-windows.md](../../../docs/play-windows.md).
- **Daemon code changes** (`scan-to-play.js`): `scp` it + `systemctl restart`. No `daemon-reload`.
- **Catalog change** (`manifest.json`): regenerate locally, `scp` to the box. The daemon re-reads on every scan, so no restart is needed unless the unit's `ExecStart` flags also changed.
- **Scanner device or `ExecStart` flags**: edit `/storage/.config/system.d/scan-to-play.service` on the box, then `daemon-reload` + `restart`. The unit must include `--config /storage/.config/scan-to-play/config.json`.
- **`scan-grab` (C)**: lives in `usb-grabber/src/scan-grab.c`; evdev + `EVIOCGRAB`. With **`usbhid.quirks`** there is no evdev node — use **`usb-hid-scan-grab`** instead (`usb-grabber/src/usb-hid-scan-grab.c`, binary on the box **`/storage/.config/scan-to-play/usb-hid-scan-grab`**, Entware **`libusb-1.0`**, compile **`-L/opt/lib -Wl,-rpath,/opt/lib`**). Same **`--listen`** socket protocol; **`scan-grab-holder.service`** runs this binary when the quirk is on. See **`usb-grabber/README.md`**, **[docs/coreelec-scanner-grab.md](../../../docs/coreelec-scanner-grab.md)**, **[docs/coreelec-deployment.md](../../../docs/coreelec-deployment.md)**.
- **New template for a fresh install**: see **[docs/coreelec-deployment.md](../../../docs/coreelec-deployment.md)** (systemd snippets, `chmod +x`, Entware Node, optional `npm i` for scanner-only deps).

## Interactive SSH

```sh
./tools/agent-ssh
```

runs `ssh root@${COREELEC_IP}` with no remote command (no automatic `PATH` export for the shell session — prefer prefixed commands or `export PATH=...` once connected).

## Related project docs

- [docs/coreelec-deployment.md](../../../docs/coreelec-deployment.md) — CoreELEC paths, `scp` lines, systemd examples, `play` / `server` / `both`.
- [docs/kodi-setup.md](../../../docs/kodi-setup.md) — Kodi JSON-RPC and path smoke tests.
- [docs/](../../../docs/) — project documentation directory.
