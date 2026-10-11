#!/bin/sh
# test/test_deploy_middleware.sh
set -eu

script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
repo_root="$(CDPATH= cd -- "$script_dir/.." && pwd)"

# Syntax check
sh -n "$repo_root/tools/deploy-middleware"

# Dry run test
output="$("$repo_root/tools/deploy-middleware" --dry-run)"
echo "$output" | grep -q "Would copy: middleware/scan-to-play.js"
echo "$output" | grep -q "Would copy: middleware/admin-bootstrap.min.css"
echo "$output" | grep -q "Would copy: middleware/icons"
echo "$output" | grep -q "Would restart scan-to-play service"

# Dry run with --no-restart
output_no_restart="$("$repo_root/tools/deploy-middleware" --dry-run --no-restart)"
echo "$output_no_restart" | grep -q "Would copy: middleware/scan-to-play.js"
if echo "$output_no_restart" | grep -q "Would restart scan-to-play service"; then
  echo "Expected no restart in dry run with --no-restart" >&2
  exit 1
fi

# Help flag test
"$repo_root/tools/deploy-middleware" --help | grep -q "Usage: tools/deploy-middleware"
"$repo_root/tools/deploy-middleware" -h | grep -q "Usage: tools/deploy-middleware"

echo "deploy-middleware test passed!"
