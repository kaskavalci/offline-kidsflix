# Kodi on CoreELEC (JSON-RPC and paths)

**Date:** 2026-05-06  
**Author:** Composer (Cursor Agent)

## Purpose

Prepare **Kodi** so **`scan-to-play.js`** can open files via **HTTP JSON-RPC**. Paths you put in **`manifest.json`** must be paths **Kodi can open** (local storage, NFS, SMB as configured in Kodi).

For deploying the daemon itself, see [coreelec-deployment.md](coreelec-deployment.md).

## Hardware checklist

- TV box running **CoreELEC** with Kodi — [CoreELEC wiki](https://wiki.coreelec.org/)
- **USB barcode scanner** in HID keyboard mode (optional if you only use phone QR scans to the HTTP play URL)
  - Configure the scanner to send **Enter/CR** after each scan
  - Numeric **EAN-13**, **UPC**, or numeric **Code 128** labels are easy to work with; the project also supports alphanumeric ids in QR payloads
- Storage or shares with kids’ videos — path style must match what Kodi uses (examples below)

## Quick PC test for the scanner

1. Plug the scanner into a laptop or desktop.
2. Open a plain text editor and focus it.
3. Scan a label.

You should see the payload, then a new line if Enter suffix is enabled. If numbers appear without a newline, use the manufacturer’s setup barcode to enable Enter/CR.

## Enable Kodi HTTP JSON-RPC

1. **Settings** → **Services** → **Control** / **Webserver** (depends on skin).
2. Enable **Allow remote control via HTTP**.
3. Set port (often **8080**) and **username/password**.

Endpoint shape:

```text
http://<coreelec-ip>:8080/jsonrpc
```

**TCP** JSON-RPC (port **9090**) is optional for other tools; `scan-to-play.js` uses **HTTP** by default.

Also enable **Allow remote control from applications on this system** under **Services** → **Control** if your Kodi version separates that from HTTP.

## Add the video source in Kodi

1. **Videos** → **Files** → add the folder or share that contains the library.
2. Confirm you can play at least one file manually.

Use the **same path style** in your generated **`kodiPath`** entries in `manifest.json` (not your Mac’s `/Volumes/...` unless Kodi uses that exact path).

Examples of valid Kodi paths:

```text
/storage/videos/kids/Yakka Dee/
/storage/external_drive/Pip and Posy/
smb://${MEDIA_SERVER_IP}/kids/Bluey/
nfs://${KODI_MEDIA_SERVER_IP}/export/alpha/Diziler/
```

## Enable SSH on CoreELEC

[CoreELEC SSH](https://wiki.coreelec.org/coreelec:ssh)

```sh
ssh root@<coreelec-ip>
```

## Entware and Node on the box

Install [Entware](https://wiki.coreelec.org/coreelec:entware), then Node — full commands in [coreelec-deployment.md](coreelec-deployment.md).

## Smoke-test Kodi with curl

Prove JSON-RPC works **before** relying on the scanner. Examples use:

```text
http://${COREELEC_IP}:8080/
```

User **kodi** / password **kodi** — change to match your Kodi settings.

### List video sources

```sh
KODI="http://${COREELEC_IP:-${COREELEC_IP}}:8080"
curl -s -u kodi:kodi -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"Files.GetSources","params":{"media":"video"}}' \
  "$KODI/jsonrpc"
```

Use returned `file` roots as directory prefixes — they must be paths Kodi actually knows.

### List a directory

Print a GET URL (handy in a browser):

```sh
KODI="http://${COREELEC_IP:-${COREELEC_IP}}:8080"
DIR='/storage/videos/'

DIR="$DIR" KODI="$KODI" node -e 'const dir=process.env.DIR; const req={jsonrpc:"2.0",id:1,method:"Files.GetDirectory",params:{directory:dir,media:"video",properties:["title","file"]}}; console.log(process.env.KODI+"/jsonrpc?request="+encodeURIComponent(JSON.stringify(req)))'
```

Or call `curl` directly:

```sh
KODI="http://${COREELEC_IP:-${COREELEC_IP}}:8080"
DIR='/storage/videos/'

curl -s -u kodi:kodi -H 'Content-Type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"Files.GetDirectory\",\"params\":{\"directory\":\"$DIR\",\"media\":\"video\",\"properties\":[\"title\",\"file\"]}}" \
  "$KODI/jsonrpc"
```

### Open one file

Build a browser URL:

```sh
KODI="http://${COREELEC_IP:-${COREELEC_IP}}:8080"
FILE='/storage/videos/example.mp4'

FILE="$FILE" KODI="$KODI" node -e 'const file=process.env.FILE; const req={jsonrpc:"2.0",id:1,method:"Player.Open",params:{item:{file}}}; console.log(process.env.KODI+"/jsonrpc?request="+encodeURIComponent(JSON.stringify(req)))'
```

Or:

```sh
KODI="http://${COREELEC_IP:-${COREELEC_IP}}:8080"
FILE='/storage/videos/example.mp4'

curl -s -u kodi:kodi -H 'Content-Type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"Player.Open\",\"params\":{\"item\":{\"file\":\"$FILE\"}}}" \
  "$KODI/jsonrpc"
```

A successful open typically includes `"result":"OK"`.

## References

- [Kodi JSON-RPC API](https://kodi.wiki/index.php?title=JSON-RPC_API)
- [JSON-RPC examples](https://kodi.wiki/view/JSON-RPC_API/Examples)
- [Webserver](https://kodi.wiki/view/Webserver)
