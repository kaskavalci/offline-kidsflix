# Environment setup and skill usage

**Date:** 2026-05-06  
**Author:** Codex 5.3

## Purpose

Set your local environment once (Kodi/CoreELEC host, media roots, QR base URL), then run project scripts and the Cursor CoreELEC skill without hardcoded IP edits.

## 1) Create your env file

From repo root:

```sh
cp .env.example .env
```

`.env` is gitignored and safe for machine-local operational values.

## 2) Enter your Kodi/CoreELEC host

Edit `.env` and set at least:

```env
COREELEC_IP=your-coreelec-ip-or-dns
CORE_ELEC_HOST=root@${COREELEC_IP}
KODI_URL=http://${COREELEC_IP}:8080/jsonrpc
```

Optional but recommended:

```env
SCAN_TO_PLAY_QR_BASE_URL=http://${COREELEC_IP}:8099/play/
MEDIA_HOST_ROOT=/path/on/your/mac-or-linux/
KODI_MEDIA_ROOT=nfs://your-nas/export/media/
```

## 3) Use scripts with env defaults

The following scripts read values from env/defaults:

- `tools/agent-ssh` (auto-loads `.env`)
- `middleware/scan-to-play.js`
- `tools/run_printable_pdf.py`
- `tools/generate_printable.py`
- `tools/publish_combined_manifest.py`

Example:

```sh
tools/agent-ssh 'node -v'
python3 tools/run_printable_pdf.py --input-dir "$MEDIA_INPUT_DIR" --out-dir out/prints/your-show --limit 0
```

## 4) Using the Cursor skill

Skill file: `.cursor/skills/coreelec-ssh-scan-to-play/SKILL.md`

The skill commands assume the same environment variables, especially `COREELEC_IP` / `CORE_ELEC_HOST`.

Before asking the agent to deploy:

1. Confirm `.env` is present and correct.
2. Verify SSH connectivity:
   ```sh
   tools/agent-ssh 'hostname && node -v'
   ```
3. Then ask for deploy/restart actions.

## Notes

- Keep secrets out of `.env.example`; only put real values in `.env`.
- If your shell session needs variables exported for direct command use, run:
  ```sh
  set -a; . ./.env; set +a
  ```


## 5) Quick smoke check

After updating `.env`, run:

```sh
set -a; . ./.env; set +a
tools/agent-ssh 'hostname && node -v'
python3 tools/run_printable_pdf.py --help
tools/.venv/bin/python3 tools/generate_printable.py --help
python3 tools/publish_combined_manifest.py --dry-run
node middleware/scan-to-play.js --dry-run play unknown-id
```
