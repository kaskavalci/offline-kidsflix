#!/bin/sh
set -eu

script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
repo_root="$(CDPATH= cd -- "$script_dir/.." && pwd)"

sh -n "$repo_root/tools/deploy-kodi-dashboard"

output="$("$repo_root/tools/deploy-kodi-dashboard" --dry-run)"
echo "$output" | grep -q "Would sync: kodi/service.kidsflix.status"
echo "$output" | grep -q "Would clone: /usr/share/kodi/addons/skin.estuary"
echo "$output" | grep -q "Would overlay: kodi/skin.estuary.kidsflix"
echo "$output" | grep -q "Would activate skin.estuary.kidsflix and restart Kodi"

output_no_restart="$("$repo_root/tools/deploy-kodi-dashboard" --dry-run --no-restart)"
if echo "$output_no_restart" | grep -q "Would activate skin.estuary.kidsflix and restart Kodi"; then
  echo "Expected no Kodi restart with --no-restart" >&2
  exit 1
fi

"$repo_root/tools/deploy-kodi-dashboard" --help | grep -q "Usage: tools/deploy-kodi-dashboard"
"$repo_root/tools/deploy-kodi-dashboard" -h | grep -q "Usage: tools/deploy-kodi-dashboard"

if "$repo_root/tools/deploy-kodi-dashboard" --bogus >/dev/null 2>&1; then
  echo "Expected non-zero exit on unknown option --bogus" >&2
  exit 1
fi

grep -q 'guisettings.xml' "$repo_root/tools/deploy-kodi-dashboard"
grep -q 'Settings.GetSettingValue' "$repo_root/tools/deploy-kodi-dashboard"
grep -q 'nijntje-tv.png' "$repo_root/tools/deploy-kodi-dashboard"
if grep -q 'Settings.SetSettingValue' "$repo_root/tools/deploy-kodi-dashboard"; then
  echo "Unexpected Settings.SetSettingValue in deploy-kodi-dashboard (triggers DialogConfirm)" >&2
  exit 1
fi

echo "deploy-kodi-dashboard test passed!"
