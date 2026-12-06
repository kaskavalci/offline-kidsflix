# Offline Kidsflix

![Proudly Vibe Coded - Neon Flame](https://vibecoded.fyi/badges/flat/main/proudly-vibe-coded-neon-flame.svg)
![Coded with Cursor](https://vibecoded.fyi/badges/flat/agents/cursor.svg)

**Offline Kidsflix** turns a **CoreELEC / Kodi** TV box into a simple home “kids library”: children scan a code on a printed sheet (or you open a LAN play link), and the matching episode plays. Parents keep control with **daily limits**, optional **allowed hours**, per-title toggles, and a small **web admin** on the local network.

This repository is **not** a hosted streaming service. Media stays on your drives or shares; the stack is meant for a **trusted LAN**.

## Screenshots

Admin panel (limits, history, bonus episodes, and allowed-hours controls):

<img src="docs/admin-panel.png" alt="Offline Kidsflix admin panel" width="900" />

Printable cards output (QR-ready sheets for kids):

<img src="docs/prints.png" alt="Offline Kidsflix printable cards" width="640" />


## Hardware and platform requirements

Minimum setup:

- **TV box / SBC running Kodi**: Raspberry Pi-class device or other compatible hardware able to run Kodi reliably.
- **OS**: **CoreELEC** (recommended in this repo), or another Kodi-capable Linux distribution if you adapt service paths.
- **Kodi with JSON-RPC over HTTP** enabled (used by `scan-to-play.js`).
- **Networked media storage** (NAS/NFS/SMB) or local USB storage mounted where Kodi can read files.
- **Printed code input**:
  - phone/tablet camera scanning QR codes to `http://<box>:8099/play/<id>`, or
  - **USB HID barcode/QR scanner** (wedge scanner) for direct scans on the box.

Optional but recommended:

- **Dedicated USB scanner** for kids (faster than phone camera, fewer UX steps).
- **Host machine** (macOS/Linux/Windows) for running Python print/manifest tools.
- **Small remote/keyboard** for local recovery and CoreELEC troubleshooting.

## Features

- **Manifest-driven catalog** — stable ids map to Kodi paths, titles, and cover art.
- **Printable sheets** — Python tools generate HTML (QR and/or Code 128) and merge manifests; optional PDF via Chrome headless.
- **USB wedge scanners** — HID keyboard mode, with optional C helpers to keep keystrokes away from Kodi ([`usb-grabber/`](usb-grabber/README.md)).
- **HTTP play** — `GET /play/<id>` on the box (default port `8099`) for QR links from phones or other devices.
- **Daily watch limits** — configurable per-day limits with weekday/weekend behavior and per-weekday overrides.
- **Hours/day restrictions** — optional allowed play windows (for example after-school hours only) ([`docs/play-windows.md`](docs/play-windows.md)).
- **Bonus episodes** — grant one-off bonus plays without permanently raising the daily limit.
- **Watch tracking and history** — tracks today’s usage and keeps recent day history for parent visibility.
- **Admin panel** — browser-based controls for limits, item enable/disable, reset today, bonus grants, and recent activity ([`docs/admin-api.md`](docs/admin-api.md)).
- **PWA & Home Screen app** — install the admin UI to an iOS or Android Home Screen with dedicated icons, standalone windowing, and theme color for quick mobile management.

## Architecture

On a PC you generate **`manifest.json`** and print assets. On the TV box, **`middleware/scan-to-play.js`** (Node) reads scans or HTTP requests, enforces limits, and calls **Kodi JSON-RPC**. Scanner input can go through **`scan-grab`** or **`usb-hid-scan-grab`** so Kodi does not see the same key stream.

```mermaid
flowchart LR
  subgraph dev [Dev_machine]
    py[Python_tools]
    manifest[manifest_json]
  end
  subgraph box [CoreELEC]
    grab[scan_grab_optional]
    stp[scan_to_play_js]
    kodi[Kodi]
  end
  py --> manifest
  manifest -->|deploy| stp
  grab -->|stdin_or_socket| stp
  stp -->|JSON_RPC| kodi
```

## Quick start

1. Create local env config: `cp .env.example .env` and set your Kodi/CoreELEC values.
2. Verify connectivity: `tools/agent-ssh 'hostname && node -v'`.
3. Configure Kodi: **[`docs/kodi-setup.md`](docs/kodi-setup.md)**.
4. Build your catalog and printables: **[`docs/catalog-and-printables.md`](docs/catalog-and-printables.md)**.
5. Deploy on CoreELEC: **[`docs/coreelec-deployment.md`](docs/coreelec-deployment.md)** (or run `tools/deploy-middleware` for fast updates).
6. Tune limits in the admin UI: **[`docs/admin-api.md`](docs/admin-api.md)**. On mobile, navigate to `http://<box>:8099` (auto-redirects to `/admin`) and tap **Add to Home Screen** to install as a standalone PWA ([`docs/coreelec-deployment.md`](docs/coreelec-deployment.md#iphone-pwa--home-screen-installation)).

For full environment setup, smoke checks, and skill usage details, see **[`docs/env-and-skill-setup.md`](docs/env-and-skill-setup.md)**.

Documentation lives under [`docs/`](docs/).

## Repository layout

| Path                           | Description                                                                      |
| ------------------------------ | -------------------------------------------------------------------------------- |
| [`kodi/`](kodi/)               | `service.kidsflix.status` & `skin.estuary.kidsflix` — Kodi dashboard, Bing daily background, radio play screen |
| [`middleware/`](middleware/)   | `scan-to-play.js` — daemon, embedded admin UI, PWA manifest and icons, Kodi integration |
| [`usb-grabber/`](usb-grabber/) | `scan-grab` / `usb-hid-scan-grab` sources, quirk script, reference systemd units |
| [`tools/`](tools/)             | Catalog generators, manifest merge, `agent-ssh`, `deploy-middleware`, `deploy-kodi-dashboard` |
| [`resources/`](resources/)     | Optional bundled media for limit-reached UI                                      |
| [`docs/`](docs/)               | User and operator documentation                                                  |
| `out/`                         | Local build output (gitignored): manifests, print bundles                        |

## Environment variables

Runtime defaults can be overridden with environment variables:

- `COREELEC_IP` — used by tooling and default Kodi URL construction
- `CORE_ELEC_HOST` — SSH target for `tools/agent-ssh` (e.g. `root@box.local`)
- `KODI_URL`, `KODI_USERNAME`, `KODI_PASSWORD` — middleware Kodi connection defaults
- `SCAN_TO_PLAY_HTTP_HOST`, `SCAN_TO_PLAY_HTTP_PORT` — middleware HTTP bind defaults
- `SCAN_TO_PLAY_MANIFEST`, `SCAN_TO_PLAY_STATE`, `SCAN_TO_PLAY_CONFIG` — middleware file defaults
- `SCAN_TO_PLAY_QR_BASE_URL` — default QR URL prefix in `tools/run_printable_pdf.py`
- `MEDIA_INPUT_DIR`, `MEDIA_HOST_ROOT`, `KODI_MEDIA_ROOT` — printable tool path mapping defaults
- `SCAN_TO_PLAY_MANIFEST_SCP` — default `--scp` destination in `tools/publish_combined_manifest.py`

## Security

The **admin** UI and **`/play/<id>`** endpoint ship **without authentication**. Anyone who can reach the service on your network can change limits or start playback. That matches a **home** deployment behind your router. Do not expose the service to the internet without adding your own access controls and TLS.

## License

This project is licensed under the MIT License — see [`LICENSE`](LICENSE).

## Contributing

Issues and pull requests are welcome. For scope and conventions, open a discussion or follow patterns in [`docs/`](docs/).
