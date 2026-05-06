#!/bin/sh
# Manage usbhid.quirks=VID:PID:0x4 (HID_QUIRK_IGNORE) in CoreELEC /flash/config.ini
# so the scanner never gets an evdev node. Only the listed VID:PID is affected.
#
# Usage (on CoreELEC as root):
#   ./usbhid-scanner-quirk-coreelec.sh status
#   ./usbhid-scanner-quirk-coreelec.sh dry-run 0x0218 0x0210
#   ./usbhid-scanner-quirk-coreelec.sh install 0x0218 0x0210
#   ./usbhid-scanner-quirk-coreelec.sh remove
#
# Guardrails: backup before install, marker block for remove, validate hex,
# refuse install if block already present, remount /flash ro after rw.

set -eu

FLASH=/flash
CONFIG="${CONFIG_PATH:-$FLASH/config.ini}"
MARK_BEGIN='# --- offline-library-for-kids: usbhid scanner quirk BEGIN ---'
MARK_END='# --- offline-library-for-kids: usbhid scanner quirk END ---'

die() {
  echo "error: $*" >&2
  exit 1
}

norm_hex() {
  raw="$1"
  echo "$raw" | tr 'A-F' 'a-f' | sed -e 's/^0x//'
}

validate_vidpid() {
  vid="$1"
  pid="$2"
  v="$(norm_hex "$vid")"
  p="$(norm_hex "$pid")"
  echo "$v" | grep -qE '^[0-9a-f]{1,4}$' || die "invalid VID: $vid"
  echo "$p" | grep -qE '^[0-9a-f]{1,4}$' || die "invalid PID: $pid"
  printf '0x%s 0x%s' "$v" "$p"
}

ensure_flash() {
  test -d "$FLASH" || die "/flash not found (not CoreELEC boot media?)"
  test -f "$CONFIG" || die "missing $CONFIG"
}

remount_flash_rw() {
  mount -o remount,rw "$FLASH" || die "could not remount $FLASH read-write"
}

remount_flash_ro() {
  mount -o remount,ro "$FLASH" || echo "warning: could not remount $FLASH read-only" >&2
}

cmd_status() {
  ensure_flash
  echo "== /flash mount =="
  mount | grep " on $FLASH " || true
  echo "== /proc/cmdline (usbhid) =="
  tr ' ' '\n' < /proc/cmdline | grep -E '^usbhid\.quirks=' || echo "(none in cmdline yet — reboot after install)"
  echo "== marker in $CONFIG =="
  if grep -qF "$MARK_BEGIN" "$CONFIG"; then
    echo "installed: yes"
    sed -n "/$MARK_BEGIN/,/$MARK_END/p" "$CONFIG"
  else
    echo "installed: no"
  fi
}

cmd_dry_run() {
  test "$#" -eq 2 || die "dry-run needs VID PID (e.g. 0x0218 0x0210)"
  pair="$(validate_vidpid "$1" "$2")"
  set -- $pair
  vid="$1"
  pid="$2"
  echo "Would append to $CONFIG:"
  echo ""
  echo "$MARK_BEGIN"
  echo "coreelec='quiet systemd.show_status=auto usbhid.quirks=${vid}:${pid}:0x4'"
  echo "$MARK_END"
  echo ""
  echo "Reboot required. Only ${vid}:${pid} is ignored by usbhid; other USB HID devices are unchanged."
}

cmd_install() {
  test "$#" -eq 2 || die "install needs VID PID (e.g. 0x0218 0x0210)"
  pair="$(validate_vidpid "$1" "$2")"
  set -- $pair
  vid="$1"
  pid="$2"
  ensure_flash
  grep -qF "$MARK_BEGIN" "$CONFIG" && die "quirk block already present; run remove first"
  remount_flash_rw
  trap remount_flash_ro EXIT INT TERM
  bak="$CONFIG.bak.$(date +%Y%m%d%H%M%S)"
  cp -a "$CONFIG" "$bak" || die "backup failed"
  echo "backup: $bak"
  {
    echo ""
    echo "$MARK_BEGIN"
    echo "coreelec='quiet systemd.show_status=auto usbhid.quirks=${vid}:${pid}:0x4'"
    echo "$MARK_END"
  } >>"$CONFIG"
  sync
  remount_flash_ro
  trap - EXIT INT TERM
  echo "installed. Reboot to apply. After reboot: no /dev/input/by-id/... for this scanner; evdev scan-grab will not work until a hidraw/libusb reader exists."
}

cmd_remove() {
  ensure_flash
  grep -qF "$MARK_BEGIN" "$CONFIG" || die "quirk block not found — nothing to remove"
  remount_flash_rw
  trap remount_flash_ro EXIT INT TERM
  bak="$CONFIG.bak.remove.$(date +%Y%m%d%H%M%S)"
  cp -a "$CONFIG" "$bak" || die "backup failed"
  echo "backup: $bak"
  sed -i "/$MARK_BEGIN/,/$MARK_END/d" "$CONFIG" || die "sed remove failed"
  sync
  remount_flash_ro
  trap - EXIT INT TERM
  echo "removed marker block. Reboot to drop the quirk from the running kernel."
}

main() {
  cmd="${1:-}"
  shift || true
  case "$cmd" in
    status) cmd_status ;;
    dry-run) cmd_dry_run "$@" ;;
    install) cmd_install "$@" ;;
    remove) cmd_remove ;;
    *) die "usage: $0 status | dry-run VID PID | install VID PID | remove" ;;
  esac
}

main "$@"
