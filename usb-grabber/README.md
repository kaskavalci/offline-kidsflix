# usb-grabber — keep the barcode scanner out of Kodi (CoreELEC)

**Date:** 2026-05-04  
**Author:** Composer (Cursor Agent)

## What this is

Small **C** programs and **systemd** snippets so a **USB wedge scanner** feeds **`scan-to-play.js`** (newline-delimited IDs or URLs) **without Kodi** reading the same keys.

| Piece | Role |
|--------|------|
| **`src/scan-grab.c`** | Opens **`/dev/input/...-event-kbd`**, **`EVIOCGRAB`**, optional **`--listen`** Unix socket. Use when the scanner is a normal evdev keyboard. |
| **`src/usb-hid-scan-grab.c`** | Opens the scanner with **libusb** (interrupt IN). Use after **`usbhid.quirks`** — there is **no** evdev node anymore. |
| **`scripts/usbhid-scanner-quirk-coreelec.sh`** | Safely add/remove **`usbhid.quirks=VID:PID:0x4`** in **`/flash/config.ini`** (backup + marked block). |
| **`systemd/*.service`** | Reference units: holder (grabber) + Node app. |

The **Node** app lives in **`middleware/scan-to-play.js`** (`--scanner-socket` or stdin pipe); it is not moved here.

---

## Challenges (why this exists)

1. **Kodi runs as root** and may keep **`/dev/input/event*`** open. **`EVIOCGRAB`** only blocks other fds **while your process holds the grab**. Restarting Node closes the grab → Kodi can read the next events immediately (**restart race**).

2. **`systemd` ordering** (`Before=kodi`) helps **boot**, not that race.

3. **Kernel `usbhid.quirks=…:0x4` (HID_QUIRK_IGNORE)** stops the scanner from becoming an evdev keyboard at all → Kodi never sees it. **Trade-off:** **`scan-grab`** cannot use evdev anymore.

4. **libusb path:** many wedges stay in **HID boot keyboard** mode but need **`SET_PROTOCOL(Boot)`**, correct **report-ID vs modifier** parsing, and **repeat**: the same 8-byte report is often sent again for repeated characters (**`http`**, **`8099`**) without an all-keys-up frame — a naive “diff vs previous report” **drops** those repeats.

---

## Rationale (what we chose)

- **Evdev + `scan-grab`** when you **do not** use the kernel quirk: exclusive grab + optional **holder + Unix socket** so Node can restart without dropping the grab (holder process stays up).

- **Kernel quirk + `usb-hid-scan-grab`** when you want **strong isolation**: nothing for Kodi to open as a keyboard; capture is **pure USB**.

- **`middleware/scan-to-play.js`** normalizes a few wedge typos (e.g. `htp://` → `http://`) as a safety net; the **repeat** fix belongs in **`usb-hid-scan-grab`**.

---

## Install (CoreELEC)

Paths match a typical install under **`/storage/.config/scan-to-play/`**. SSH as **root**. Entware **`node`** and **`gcc`** are assumed (`PATH` includes **`/opt/bin`**).

### 1) Copy sources and units

From your dev machine (repo root):

```sh
scp usb-grabber/src/scan-grab.c root@COREELEC:/storage/.config/scan-to-play/
scp usb-grabber/src/usb-hid-scan-grab.c root@COREELEC:/storage/.config/scan-to-play/
scp -r usb-grabber/third_party/libusb-1.0 root@COREELEC:/storage/.config/scan-to-play/inc/
scp usb-grabber/systemd/*.service root@COREELEC:/storage/.config/system.d/
scp middleware/scan-to-play.js root@COREELEC:/storage/.config/scan-to-play/
```

### 2) Optional: kernel quirk (fixed VID/PID only)

On the box, with the scanner plugged in:

```sh
udevadm info -q property -n /dev/input/by-id/YOUR_SCANNER-event-kbd | grep -E 'ID_VENDOR_ID|ID_MODEL_ID'
```

Copy **`scripts/usbhid-scanner-quirk-coreelec.sh`** to the box, **`chmod +x`**, then **`dry-run` → `install`**, **reboot**. After reboot there is **no** `*-event-kbd` for that VID/PID — use **`usb-hid-scan-grab`** only for that scanner.

### 3) Build on the box

**`scan-grab`** (evdev, no Entware libusb):

```sh
cd /storage/.config/scan-to-play && gcc -O2 -std=gnu99 -Wall -o scan-grab scan-grab.c
```

**`usb-hid-scan-grab`** (needs Entware **64-bit** libusb — not **`/usr/lib`** on aarch64 CoreELEC if the linker skips it as “incompatible”):

```sh
opkg install libusb-1.0
mkdir -p /storage/.config/scan-to-play/inc/libusb-1.0
# scp vendored libusb.h into .../inc/libusb-1.0/libusb.h (see step 1)
cd /storage/.config/scan-to-play && /opt/bin/gcc -O2 -std=gnu99 -Wall \
  -I/storage/.config/scan-to-play/inc -L/opt/lib -Wl,-rpath,/opt/lib \
  -o usb-hid-scan-grab usb-hid-scan-grab.c -lusb-1.0
```

### 4) Wire systemd

- Edit **`scan-grab-holder.service`**:  
  - **Evdev:** `ExecStart=.../scan-grab --listen /run/scan-to-play/scanner.sock /dev/input/by-id/YOUR_SCANNER-event-kbd`  
  - **After quirk:** `ExecStart=.../usb-hid-scan-grab --listen /run/scan-to-play/scanner.sock --vid 0xVVVV --pid 0xPPPP --ep 0x83` (see **`lsusb -v`** for your endpoint).  
  - Keep **`Environment=LD_LIBRARY_PATH=/opt/lib`** for the libusb binary.

- **`scan-to-play.service`**: `ExecStart` with **`--scanner-socket /run/scan-to-play/scanner.sock`** and command **`both`**, plus **`Requires=scan-grab-holder.service`**.

Then:

```sh
systemctl daemon-reload
systemctl enable --now scan-grab-holder.service
systemctl restart scan-to-play.service
```

### 5) Smoke test

```sh
journalctl -u scan-grab-holder.service -n 20 --no-pager
journalctl -u scan-to-play.service -n 20 --no-pager
```

Scan a known code; you should see **`Allowed …`** / **`Kodi result`** or a clear **`Rejected`** line with the parsed string.

---

## Repo layout

```
usb-grabber/
  README.md                 ← this file
  src/scan-grab.c
  src/usb-hid-scan-grab.c
  scripts/usbhid-scanner-quirk-coreelec.sh
  systemd/scan-grab-holder.service
  systemd/scan-to-play.service
  third_party/libusb-1.0/libusb.h
  third_party/libusb-1.0/README.md
```

Longer background: **[docs/coreelec-scanner-grab.md](../docs/coreelec-scanner-grab.md)**. Deployment and systemd examples: **[docs/coreelec-deployment.md](../docs/coreelec-deployment.md)**.
