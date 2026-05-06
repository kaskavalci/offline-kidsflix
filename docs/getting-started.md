# Getting started

**Date:** 2026-05-06  
**Author:** Composer (Cursor Agent)

## Purpose

**Offline Kidsflix** is a home LAN system for kids: scan a code on a printed sheet (or open an HTTP play link) and **Kodi on CoreELEC** starts the matching video, with **parental limits** (daily caps, optional time windows, per-item toggles) enforced by a small **Node** service.

**Main workflows:**

1. On a PC: generate printable catalogs and a merged **`manifest.json`** (see [catalog-and-printables.md](catalog-and-printables.md)).
2. On CoreELEC: run **`middleware/scan-to-play.js`** with that manifest, Kodi JSON-RPC, and optional USB wedge input (see [coreelec-deployment.md](coreelec-deployment.md)).
3. Parents tune limits in the **admin UI** (see [admin-api.md](admin-api.md)).

## What you need

- **CoreELEC** (or similar) with **Kodi**, SSH, and [Entware](https://wiki.coreelec.org/coreelec:entware) **Node.js** on the box.
- **Kodi** configured for **HTTP JSON-RPC** and video library paths that match the paths stored in your manifest (see [kodi-setup.md](kodi-setup.md)).
- **USB barcode scanner** in HID keyboard mode (suffix **Enter** after each scan), or QR codes that resolve to `http://<box>:8099/play/<id>` on your LAN.
- A machine with **Python 3** for catalog tooling (ReportLab + optional Chrome for PDF).

## Security model

The admin UI and `/play/<id>` are **unauthenticated**. They are intended for a **trusted home network**. Do not expose the service to the public internet without adding your own auth and TLS. See [admin-api.md](admin-api.md).

## Documentation map

- [kodi-setup.md](kodi-setup.md) — Kodi JSON-RPC and path smoke tests  
- [catalog-and-printables.md](catalog-and-printables.md) — generators and `manifest.json`  
- [coreelec-deployment.md](coreelec-deployment.md) — install and systemd on the TV box  
- [admin-api.md](admin-api.md) — admin URL and REST-style API  
- [play-windows.md](play-windows.md) — allowed hours  
- [coreelec-scanner-grab.md](coreelec-scanner-grab.md) — keeping scanner input away from Kodi  

## Repository layout (high level)

| Path | Role |
| ---- | ---- |
| `middleware/scan-to-play.js` | Node daemon: scanner/HTTP input, limits, Kodi JSON-RPC, embedded admin UI |
| `usb-grabber/` | C helpers (`scan-grab`, `usb-hid-scan-grab`) and reference systemd units |
| `tools/` | Python catalog/print pipeline, `agent-ssh` wrapper |
| `resources/` | Optional bundled media for limit-reached UI (e.g. short clip) |
| `out/` (local, gitignored) | Generated manifests and print bundles |
