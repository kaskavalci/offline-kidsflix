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
echo "deploy-kodi-dashboard test passed!"
