# CoreELEC scanner vs Kodi: grab races and durable fixes

**Date:** 2026-05-04  
**Author:** Composer (Cursor Agent)

## Purpose

**Install and file paths in the repo:** **[usb-grabber/README.md](../usb-grabber/README.md)** — this document is deeper background (grab races, quirk trade-offs, systemd notes).

The scan-to-play stack on CoreELEC reads a USB wedge scanner that presents as a HID keyboard (`/dev/input/event*`). Kodi often runs as **root** and may keep an **open file descriptor** on the same evdev node. **`EVIOCGRAB` is per-fd**: while your helper holds the grab, other open fds do not receive events; the moment your process **closes** its fd (crash, `systemctl restart`, upgrade), the grab vanishes and Kodi’s **already-open** fd can read the next events immediately. There is no atomic “open with grab,” so **reordering systemd** alone cannot remove the **restart window**.

This document records **three** layers, in order of robustness:

1. **Kernel: hide the evdev node** (no race with Kodi because Kodi never sees a keyboard device).
2. **Supervisor: split processes** so a tiny holder keeps the grab across Node restarts.
3. **systemd: boot and hotplug hygiene** (`BindsTo`, `Before=kodi`, `Type=notify`) — helpful, **not** sufficient for the restart race alone.

## 1. Preferred: `usbhid.quirks` (HID_QUIRK_IGNORE)

For a **fixed VID/PID** (one appliance, one scanner model), add a kernel command-line quirk so the HID input stack **does not** create the usual `/dev/input/by-id/...-event-kbd` node for that device:

```text
usbhid.quirks=0xVID:0xPID:0x4
```

`0x4` is **`HID_QUIRK_IGNORE`**: that **one** USB HID device is ignored by `usbhid`, so no evdev keyboard node is created for it. **Other USB keyboards, remotes, and HID devices keep working** because the quirk is **scoped to that VID:PID only**.

**Tradeoffs**

- **Pros:** Eliminates the race at boot, replug, and service restart; Kodi never sees that scanner as input.
- **Cons:** You **lose evdev and typically `/dev/hidraw*`** for that device; the current **`scan-grab` + evdev** path **stops working** after reboot until you add a **userspace USB** reader (`libusb` / `hidapi`) or another capture path. CoreELEC updates that refresh **`/flash/boot.ini`** can reset defaults — **`config.ini` is the supported place for user changes** on this hardware; still **back up** before edits.

### Guardrails (do not brick the box)

1. **Scope** — Only ever add **`usbhid.quirks=0xVVVV:0xPPPP:0x4`** for the scanner’s **verified** VID/PID. Never use a wildcard quirk.
2. **Backup** — The repo script **`usb-grabber/scripts/usbhid-scanner-quirk-coreelec.sh`** copies **`/flash/config.ini`** to a timestamped **`*.bak.*`** before changing anything.
3. **Revert** — Run **`remove`** on the script (or restore the backup file by hand), **`sync`**, reboot. If the GUI will not boot (extremely unlikely from this one-line append), recover with **serial console**, **second boot medium**, or **mount the VFAT boot partition from a PC** and restore **`config.ini`**.
4. **Syntax** — A broken **`coreelec='...'`** line could confuse U-Boot `env import`; the script appends a **marked block** only; use **`dry-run`** first to review.
5. **When it takes effect** — Only after a **reboot**. Until then the running kernel still has the old cmdline; **`scan-grab-holder`** can keep running.
6. **After first reboot with the quirk** — Expect **no** `*-event-kbd` node for the scanner; **disable or remove `scan-grab-holder.service`** (and any **`ExecStart`** that opens that path) so systemd does not spam logs until a new capture stack exists.

### CoreELEC on Odroid N2 (this appliance)

U-Boot loads **`/flash/config.ini`** into the environment; **`coreelec=...`** becomes the tail of **`bootargs`**. Appending there is safer than editing **`boot.ini`** (which CoreELEC can overwrite on update).

Discover VID/PID (scanner plugged in, evdev node still present):

```sh
udevadm info -q property -n /dev/input/by-id/YOUR_SCANNER-event-kbd | rg 'ID_VENDOR_ID|ID_MODEL_ID'
```

Install / remove (**run on the box as root**; copy with **`scp usb-grabber/scripts/usbhid-scanner-quirk-coreelec.sh`** to e.g. **`/storage/.config/scan-to-play/`**):

```sh
chmod +x /storage/.config/scan-to-play/usbhid-scanner-quirk-coreelec.sh
/storage/.config/scan-to-play/usbhid-scanner-quirk-coreelec.sh status
/storage/.config/scan-to-play/usbhid-scanner-quirk-coreelec.sh dry-run 0x0218 0x0210
/storage/.config/scan-to-play/usbhid-scanner-quirk-coreelec.sh install 0x0218 0x0210
# reboot when ready
/storage/.config/scan-to-play/usbhid-scanner-quirk-coreelec.sh remove
```

Replace **`0x0218` `0x0210`** with your device’s values. After **`install`**, confirm with **`status`**, then **`grep usbhid /proc/cmdline`** after reboot.

## 2. Bridge Node restarts: persistent grab holder + Unix socket

If you must keep evdev (arbitrary scanners, or you cannot change the kernel cmdline), run **`scan-grab` in `--listen` mode** in a **separate** systemd unit that **almost never restarts**. It opens the device, calls `EVIOCGRAB`, and forwards **one line per scan** (same format as stdout mode) to clients connected to a **Unix stream socket**.

Restart **`scan-to-play.service`** (Node) only: the holder keeps its fd and grab; Node reconnects to the socket with backoff.

See **[coreelec-deployment.md](coreelec-deployment.md)** for copy-paste unit snippets (`scan-grab-holder.service` + `scan-to-play.service`).

**Tradeoffs**

- **Pros:** Collapses the restart race from “Node + grab startup” to “holder crash only,” which should be rare if the holder stays minimal.
- **Cons:** USB replug or `EVIOCGRAB` failure paths still briefly release the grab while the holder reopens the device (same as today). For flaky USB, (1) is still stronger.

## 3. systemd hygiene (defense in depth)

Useful regardless of (1) or (2):

- Pin the scanner by **`/dev/input/by-id/...-event-kbd`**, not `eventN` (numbers move on replug).
- **`BindsTo=`** the `.device` unit for that path so the holder’s lifetime tracks presence of the device.
- **`Before=kodi.service`** improves **boot** ordering only (does not fix Kodi’s long-lived fd on **your** restart).
- **`Type=notify`** on the holder: emit **`READY=1`** only after **`EVIOCGRAB`** succeeds and the listen socket is bound (the `scan-grab` binary sends this when `NOTIFY_SOCKET` is set).

**`LIBINPUT_IGNORE_DEVICE`** and similar are stack-dependent; CoreELEC Kodi often reads evdev directly — treat as optional, not primary.

## After `usbhid.quirks` (no evdev): `usb-hid-scan-grab`

`usb-grabber/src/usb-hid-scan-grab.c` opens the scanner with **libusb** (interrupt **IN**, default endpoint **0x83** for the USBScn module), decodes **boot keyboard** HID reports, and speaks the **same Unix-socket line protocol** as `scan-grab --listen`. On CoreELEC, install Entware **`libusb-1.0`** (`opkg install libusb-1.0`), compile with **`-I…/inc -L/opt/lib -Wl,-rpath,/opt/lib -lusb-1.0`**, and point **`scan-grab-holder.service`** at the resulting binary (see **`usb-grabber/systemd/scan-grab-holder.service`**).

## Related repo files

- `usb-grabber/src/scan-grab.c` — evdev grab, optional `--listen SOCKET_PATH`.
- `usb-grabber/src/usb-hid-scan-grab.c` — libusb HID reader when the kernel hides the device from `usbhid`.
- `middleware/scan-to-play.js` — `--scanner-socket PATH` for Node client mode.
- `usb-grabber/systemd/*.service` — reference units used on the appliance (adjust `by-id` paths).
- [coreelec-deployment.md](coreelec-deployment.md), [kodi-setup.md](kodi-setup.md) — operator commands and unit templates.

## CoreELEC field notes (this project)

- **`BindsTo=`** on `dev-input-by…device` timed out on the box’s systemd even while the `by-id` symlink existed; the live holder unit uses **`After=local-fs.target`** and **`Before=kodi.service`** instead.
- **`Type=notify`** timed out; the holder uses **`Type=simple`** plus **`UnsetEnvironment=NOTIFY_SOCKET`** so stray `READY=1` datagrams do not confuse the manager.
- Do **not** set **`TimeoutStartSec=infinity`** with this stack: the holder stayed **`activating`** and **`Requires=`** blocked **`scan-to-play`**.
- If **`EVIOCGRAB`** returns **`EBUSY`**, something (usually Kodi) still holds the device; stop Kodi once, let the holder grab, then start Kodi again — or rely on boot order (**`Before=kodi.service`**) after a reboot.
