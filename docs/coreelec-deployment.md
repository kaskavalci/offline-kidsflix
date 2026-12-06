# CoreELEC deployment

**Date:** 2026-05-06  
**Author:** Composer (Cursor Agent)

## Purpose

Run **`middleware/scan-to-play.js`** on **CoreELEC** with Entware **Node**, a **`manifest.json`** catalog, and Kodi **HTTP JSON-RPC**. Optionally attach a **USB wedge scanner** or use **LAN HTTP** play links only.

Prerequisites: Kodi and network setup per [kodi-setup.md](kodi-setup.md). Catalog generation: [catalog-and-printables.md](catalog-and-printables.md).

## Security

Admin UI and **`/play/<id>`** are **unauthenticated** (trusted LAN). See [admin-api.md](admin-api.md).

## Local smoke test (developer machine)

From the repo root, exercise the daemon and limits without systemd:

```sh
node middleware/scan-to-play.js play sesamstraat-s40e21-geluid
```

Dry run (no Kodi):

```sh
node middleware/scan-to-play.js --dry-run play sesamstraat-s40e21-geluid
```

Unknown id:

```sh
node middleware/scan-to-play.js --dry-run play unknown-id
```

Default local state file (unless overridden):

```text
out/scan-to-play-state.json
```

Delete it to reset the daily counter during **local** testing.

## Files on disk (appliance)

The deployment directory on the box (default `/storage/.config/scan-to-play`) contains the application code, web assets, and data files:

| File / Directory | Owner | Purpose |
| ---------------- | ----- | ------- |
| `scan-to-play.js` | git repo (`middleware/`) | Main daemon, HTTP server, and Kodi integration |
| `admin-bootstrap.min.css` | git repo (`middleware/`) | Local Bootstrap styling for the admin panel (offline LAN) |
| `icons/` | git repo (`middleware/icons/`) | PWA icons (`apple-touch-icon.png`, `icon-192.png`, `icon-512.png`) served at `/admin/icons/*` |
| `manifest.json` | your generator ([catalog-and-printables.md](catalog-and-printables.md)) | Catalog: `id`, `title`, `kodiPath`, `imagePath` |
| `config.json` | admin web UI / API | `enabled`, `dailyLimit`, `weekdayLimits`, `bonusPlays`, `items[id].disabled`, `playWindows`, … Auto-seeded on first run |
| `state.json` | daemon | `{ days: { "YYYY-MM-DD": { plays: [...] } } }`; pruned to last 7 days on write |

`config.json` and `state.json` are **re-read on every scan**; UI edits apply on the next scan without restart. Writes are atomic (`*.tmp` + rename).

**Do not `scp` over `config.json` from the repo** after you have tuned the box — you will wipe parent settings. Use `tools/deploy-middleware` to update code and assets safely without overwriting configuration.

## Files on the appliance that may not live in git

- **`/storage/.config/scan-to-play/run-scan-to-play.sh`** — some installs wrap `ExecStart`; it may **restart Kodi** or apply custom grab logic. Inspect with `systemctl cat scan-to-play.service`.
- **`scan-grab`**, **`usb-hid-scan-grab`** — built on the device from [usb-grabber/README.md](../usb-grabber/README.md).
- Optional **`node_modules`** if you use **`exclusive-keyboard-arm`** with **`--scanner-device`** inside Node.

## SSH helper (`tools/agent-ssh`)

For non-interactive commands with Entware on `PATH`:

```sh
tools/agent-ssh 'node -v && opkg --version && timeout --help >/dev/null && echo "Entware PATH OK"'
```

Default host: `root@${COREELEC_IP}`. Override:

```sh
CORE_ELEC_HOST=root@<ip> tools/agent-ssh 'node -v'
```

Remote `PATH` includes `/opt/bin:/opt/sbin:...`

## Install Node on CoreELEC

```sh
tools/agent-ssh 'opkg install node node-npm'
```

### OpenSSL / Node mismatch

If Node fails with:

```text
/opt/bin/node: /opt/lib/libcrypto.so.3: version `OPENSSL_3.4.0' not found
```

then:

```sh
tools/agent-ssh 'opkg update'
tools/agent-ssh 'opkg list-upgradable | grep -E "openssl|libopenssl|node" || true'
tools/agent-ssh 'opkg upgrade libopenssl openssl-util node node-npm'
tools/agent-ssh 'node -p "process.versions.openssl"'
```

Inspect package names if your feed differs:

```sh
tools/agent-ssh 'opkg list-installed | grep -E "openssl|libopenssl|node"'
```

## Fast deployment (`tools/deploy-middleware`)

To deploy or update middleware code, Bootstrap CSS, and PWA icons in one step without disturbing `config.json` or `state.json`:

```sh
tools/deploy-middleware
```

This helper:
1. Sources `.env` (reads `CORE_ELEC_HOST` or `COREELEC_IP`).
2. Creates `/storage/.config/scan-to-play/icons` on the appliance if missing.
3. Copies `middleware/scan-to-play.js`, `middleware/admin-bootstrap.min.css`, and `middleware/icons/*`.
4. Makes `scan-to-play.js` executable (`chmod +x`).
5. Restarts `scan-to-play.service` on the appliance and verifies health via `http://127.0.0.1:8099/health`.

Flags:
- `--dry-run` — display planned scp commands and service restart without executing them.
- `--no-restart` — copy files without restarting the service.

## Copy app files to the box (manual)

```sh
tools/agent-ssh 'mkdir -p /storage/.config/scan-to-play/icons'
```

```sh
scp middleware/scan-to-play.js root@${COREELEC_IP}:/storage/.config/scan-to-play/scan-to-play.js
scp middleware/admin-bootstrap.min.css root@${COREELEC_IP}:/storage/.config/scan-to-play/admin-bootstrap.min.css
scp middleware/icons/* root@${COREELEC_IP}:/storage/.config/scan-to-play/icons/
scp out/manifest.json root@${COREELEC_IP}:/storage/.config/scan-to-play/manifest.json
```

Optional limit-reached media (if your config references these paths):

```sh
scp resources/nijntje-static.mp4 root@${COREELEC_IP}:/storage/.config/scan-to-play/nijntje-static.mp4
scp resources/nijntje-tv.png root@${COREELEC_IP}:/storage/.config/scan-to-play/nijntje-tv.png
```

`config.json` is created on first run — configure via **admin** after start.

```sh
tools/agent-ssh 'chmod +x /storage/.config/scan-to-play/scan-to-play.js'
```

## Manual playback on the box

```sh
tools/agent-ssh 'node /storage/.config/scan-to-play/scan-to-play.js \
  --manifest /storage/.config/scan-to-play/manifest.json \
  --state /storage/.config/scan-to-play/state.json \
  --config /storage/.config/scan-to-play/config.json \
  --kodi-url http://127.0.0.1:8080/jsonrpc \
  play sesamstraat-s40e21-geluid'
```

## Run modes

**Scanner via Node (`--scanner-device`)** — works, but piping **`scan-grab`** is usually safer for Kodi isolation:

```sh
tools/agent-ssh 'node /storage/.config/scan-to-play/scan-to-play.js \
  --manifest /storage/.config/scan-to-play/manifest.json \
  --state /storage/.config/scan-to-play/state.json \
  --config /storage/.config/scan-to-play/config.json \
  --kodi-url http://127.0.0.1:8080/jsonrpc \
  --scanner-device by-id/YOUR_SCANNER_EVENT_KBD \
  daemon'
```

**LAN HTTP only:**

```sh
tools/agent-ssh 'node /storage/.config/scan-to-play/scan-to-play.js \
  --manifest /storage/.config/scan-to-play/manifest.json \
  --state /storage/.config/scan-to-play/state.json \
  --config /storage/.config/scan-to-play/config.json \
  --kodi-url http://127.0.0.1:8080/jsonrpc \
  --http-host 0.0.0.0 \
  --http-port 8099 \
  server'
```

**Combined HTTP + USB scanner:**

```sh
tools/agent-ssh 'node /storage/.config/scan-to-play/scan-to-play.js \
  --manifest /storage/.config/scan-to-play/manifest.json \
  --state /storage/.config/scan-to-play/state.json \
  --config /storage/.config/scan-to-play/config.json \
  --kodi-url http://127.0.0.1:8080/jsonrpc \
  --http-host 0.0.0.0 \
  --http-port 8099 \
  --scanner-device by-id/YOUR_SCANNER_EVENT_KBD \
  both'
```

Example LAN URL:

```text
http://${COREELEC_IP}:8099/play/sesamstraat-s40e21-geluid
```

## iPhone PWA / Home Screen Installation

The admin panel is configured as a Progressive Web App (PWA) with high-resolution app icons, theme colors, and standalone window configuration. You can install it directly onto your phone's Home Screen for quick access without browser chrome or URL bars.

Navigating to the root URL `http://${COREELEC_IP}:8099` automatically redirects to `/admin`.

### iPhone (iOS Safari)

1. Connect your iPhone to your home Wi-Fi network.
2. Open Safari and navigate to `http://<coreelec-ip>:8099` (or `http://<coreelec-ip>:8099/admin`).
3. Tap the **Share** button (the square with an arrow pointing upward) in the Safari toolbar.
4. Scroll down in the share sheet and tap **Add to Home Screen**.
5. You will see the **Kidsflix** icon and title pre-filled. Tap **Add** in the top right.
6. Launch **Kidsflix** from your Home Screen. It opens in full-screen standalone mode with a native app feel and persistent dark theme.

### Android (Google Chrome)

1. Connect your Android device to your home Wi-Fi network.
2. Open Chrome and navigate to `http://<coreelec-ip>:8099`.
3. Tap the three-dot menu icon (⋮) in the top right.
4. Tap **Add to Home screen** (or **Install app**).
5. Confirm by tapping **Add** or **Install**.
6. Launch Kidsflix directly from your app drawer or Home Screen as a standalone web app.

### Optional: `exclusive-keyboard-arm` (Node scanner path only)

If you use **`--scanner-device`** inside Node (not `scan-grab` pipe/socket):

```sh
tools/agent-ssh 'cd /storage/.config/scan-to-play && npm init -y && npm i exclusive-keyboard-arm -s'
```

Find the keyboard node:

```sh
tools/agent-ssh 'ls /dev/input/by-id/'
```

Use `by-id/YOUR_SCANNER_EVENT_KBD` in flags or units. Verify stability:

```sh
tools/agent-ssh 'readlink -f /dev/input/by-id/YOUR_SCANNER_EVENT_KBD'
tools/agent-ssh 'udevadm info -q property -n /dev/input/by-id/YOUR_SCANNER_EVENT_KBD | rg "ID_VENDOR_ID|ID_MODEL_ID|ID_SERIAL_SHORT|LIBINPUT"'
tools/agent-ssh 'rg -n "YOUR_SCANNER|Handlers|Name" /proc/bus/input/devices'
```

If you intentionally use **`--scanner-device`**, keep that package installed; otherwise Node may fall back to non-exclusive evdev reads and **Kodi can see keystrokes**.

## Example systemd unit (pipe `scan-grab` into Node)

Scanner isolated with **`scan-grab`**, HTTP on 8099:

```sh
ssh root@${COREELEC_IP} 'cat > /storage/.config/system.d/scan-to-play.service <<'"'"'EOF'"'"'
[Unit]
Description=QR scan to play with parental controls
After=network-online.target
StartLimitIntervalSec=0

[Service]
Environment=PATH=/opt/bin:/opt/sbin:/usr/bin:/usr/sbin:/bin:/sbin
WorkingDirectory=/storage/.config/scan-to-play
ExecStart=/bin/sh -c "/storage/.config/scan-to-play/scan-grab /dev/input/by-id/YOUR_SCANNER_EVENT_KBD | /opt/bin/node /storage/.config/scan-to-play/scan-to-play.js --manifest /storage/.config/scan-to-play/manifest.json --state /storage/.config/scan-to-play/state.json --config /storage/.config/scan-to-play/config.json --kodi-url http://127.0.0.1:8080/jsonrpc --http-host 0.0.0.0 --http-port 8099 --exit-on-stdin-close both"
Restart=always
RestartSec=2

[Install]
WantedBy=kodi.target
EOF'
```

Replace `YOUR_SCANNER_EVENT_KBD`, then:

```sh
tools/agent-ssh 'systemctl enable scan-to-play.service && systemctl start scan-to-play.service'
tools/agent-ssh 'systemctl status scan-to-play.service'
```

HTTP-only: drop the `scan-grab ... |` prefix and use **`server`** instead of **`both`**.

## Optional: libinput ignore (not a full substitute for grab)

```sh
tools/agent-ssh 'cat > /storage/.config/udev.rules.d/99-scan-to-play-ignore.rules <<'"'"'"'"'"'"'"'"'EOF'"'"'"'"'"'"'"'"'
ACTION=="add|change", KERNEL=="event*", ENV{ID_VENDOR_ID}=="0218", ENV{ID_MODEL_ID}=="0210", ENV{LIBINPUT_IGNORE_DEVICE}="1"
EOF'
tools/agent-ssh 'udevadm control --reload-rules && udevadm trigger /sys/class/input/event4'
tools/agent-ssh 'udevadm info -q property -n /dev/input/event4 | rg LIBINPUT_IGNORE_DEVICE'
```

Use your scanner’s vendor/product and event node. On CoreELEC, Kodi often runs as **root**, so permission-based isolation alone is unreliable.

## Grab across Node restarts and kernel isolation

`EVIOCGRAB` is released when the grabbing process exits, so **`scan-grab | node`** can still race Kodi while Node restarts. See **[coreelec-scanner-grab.md](coreelec-scanner-grab.md)** for **`usbhid.quirks`**, **`scan-grab --listen`**, and **`usb-hid-scan-grab`**.

### Two-unit pattern (holder + Node)

1. Resolve the **systemd `.device` unit** for your scanner:

```sh
tools/agent-ssh 'systemd-escape -p --suffix=device "/dev/input/by-id/YOUR_SCANNER_EVENT_KBD"'
```

Use that string in **`BindsTo=`** and **`After=`** below (replace placeholders in both places). Replace `YOUR_SCANNER_EVENT_KBD` in `ExecStart` with your real symlink name.

**Grab holder:**

```sh
ssh root@${COREELEC_IP} 'cat > /storage/.config/system.d/scan-grab-holder.service <<'"'"'EOF'"'"'
[Unit]
Description=Exclusive evdev grab for USB scanner (persistent)
BindsTo=REPLACE_WITH_OUTPUT_OF_systemd-escape
After=REPLACE_WITH_OUTPUT_OF_systemd-escape
Before=kodi.service
DefaultDependencies=yes

[Service]
Type=notify
NotifyAccess=main
Environment=PATH=/opt/bin:/opt/sbin:/usr/bin:/usr/sbin:/bin:/sbin
RuntimeDirectory=scan-to-play
ExecStart=/storage/.config/scan-to-play/scan-grab --listen /run/scan-to-play/scanner.sock /dev/input/by-id/YOUR_SCANNER_EVENT_KBD
Restart=on-failure
RestartSec=0.2

[Install]
WantedBy=multi-user.target
EOF'
```

**Node** (stdin replaced by **`--scanner-socket`**):

```sh
ssh root@${COREELEC_IP} 'cat > /storage/.config/system.d/scan-to-play.service <<'"'"'EOF'"'"'
[Unit]
Description=QR scan to play with parental controls
After=network-online.target scan-grab-holder.service
Requires=scan-grab-holder.service
StartLimitIntervalSec=0

[Service]
Environment=PATH=/opt/bin:/opt/sbin:/usr/bin:/usr/sbin:/bin:/sbin
WorkingDirectory=/storage/.config/scan-to-play
ExecStart=/opt/bin/node /storage/.config/scan-to-play/scan-to-play.js --manifest /storage/.config/scan-to-play/manifest.json --state /storage/.config/scan-to-play/state.json --config /storage/.config/scan-to-play/config.json --kodi-url http://127.0.0.1:8080/jsonrpc --http-host 0.0.0.0 --http-port 8099 --scanner-socket /run/scan-to-play/scanner.sock both
Restart=always
RestartSec=2

[Install]
WantedBy=kodi.target
EOF'
```

Build **`scan-grab`** on the box, then:

```sh
tools/agent-ssh 'systemctl daemon-reload && systemctl enable --now scan-grab-holder.service && systemctl restart scan-to-play.service'
```

If **`usbhid.quirks`** hides the evdev node, use **`usb-hid-scan-grab`** from **`usb-grabber/src/`** with Entware **libusb** — see **[usb-grabber/README.md](../usb-grabber/README.md)** — and point **`scan-grab-holder.service`** at that binary with **`LD_LIBRARY_PATH=/opt/lib`**.

**Field note:** on some boxes, `BindsTo=` on the `.device` unit may behave poorly; **`Type=notify`** may time out — see **CoreELEC field notes** in [coreelec-scanner-grab.md](coreelec-scanner-grab.md).

## Reference units in repo

See [usb-grabber/systemd/](../usb-grabber/systemd/) for checked-in examples.

## Kodi Home Dashboard Deployment

Deploy `service.kidsflix.status` and the cloned `skin.estuary.kidsflix` overlay onto CoreELEC:

```sh
tools/deploy-kodi-dashboard --dry-run
tools/deploy-kodi-dashboard
```

This installs:

- `/storage/.kodi/addons/service.kidsflix.status/` — polls `http://127.0.0.1:8099/api/kodi-status` and Home Assistant `/api/states` (reading `ha_server` and `ha_key` from `/storage/.kodi/userdata/addon_data/weather.ha/settings.xml`).
- `/storage/.kodi/addons/skin.estuary.kidsflix/` — cloned from `/usr/share/kodi/addons/skin.estuary` with `addon.xml`, `xml/Home.xml`, and `xml/Includes_Kidsflix.xml` overlaid on top, and `xml/Includes.xml` patched to include `Includes_Kidsflix.xml`.

## Related

- [admin-api.md](admin-api.md) — admin URL and JSON API  
- [catalog-and-printables.md](catalog-and-printables.md) — publishing `manifest.json`  
