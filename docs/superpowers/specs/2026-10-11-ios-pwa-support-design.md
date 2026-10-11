# Design Specification: iOS PWA & Phone Installation for Kidsflix

**Date:** 2026-10-11  
**Status:** Approved  
**Topic:** iOS Progressive Web App (PWA) Support & Appliance Deployment  

## 1. Overview & Goals

Offline Kidsflix provides a web admin panel (`/admin`) running on a CoreELEC / Kodi media box on a local LAN. Currently, navigating to the server root (`/`) returns a 404 message, and the site lacks the web app manifest, icons, and Apple mobile web clip meta tags required to install it to an iPhone Home Screen.

This specification defines the additions needed to make Kidsflix installable on an iPhone as a full-screen Progressive Web App:
1. **Root Redirect (`GET /`)**: Seamlessly redirect base visits to `/admin`.
2. **Web App Manifest (`/manifest.webmanifest`)**: Standard PWA manifest declaring standalone display, theme color, and icons.
3. **Apple Mobile Web Tags**: iOS Safari-specific tags ensuring standalone launch without Safari address bars, with the app titled "Kidsflix".
4. **App Icon Assets**: High-resolution, opaque icons (180×180 `apple-touch-icon.png`, 192×192, and 512×512) based on the user-selected Modern Gradient "K" Ribbon design.
5. **Appliance Deployment Tool (`tools/deploy-middleware`)**: An automated deployment script that syncs the middleware script, CSS, and icons to CoreELEC while preserving box configuration (`config.json`) and playback state (`state.json`).
6. **Documentation**: Clear steps in `docs/coreelec-deployment.md` and `README.md` for both deploying the middleware and installing the PWA from iPhone Safari.

---

## 2. User Requirements & Architectural Decisions

* **Entry Point**: Visiting `http://<box-ip>:8099/` automatically redirects with HTTP 302 to `/admin`.
* **Caching & Service Worker**: Pure standalone web app without a service worker. The app communicates directly with the TV box over the local network on every load, preventing stale controls or cached daily limits.
* **App Icon**: Modern Gradient "K" Ribbon with an integrated play badge on a dark background (`#111827`).
* **Home Screen Label**: "Kidsflix" (concise, fits neatly beneath the icon without iOS truncation).

---

## 3. Detailed Component Design

### 3.1 HTTP Endpoints in `middleware/scan-to-play.js`

#### Root Route
* `GET /`:
  * Returns HTTP `302 Found` with `Location: /admin`.

#### Web App Manifest
* `GET /manifest.webmanifest` (also aliased at `GET /admin/manifest.webmanifest`):
  * Content-Type: `application/manifest+json; charset=utf-8`
  * Response body:
    ```json
    {
      "name": "Kidsflix",
      "short_name": "Kidsflix",
      "start_url": "/admin",
      "scope": "/",
      "display": "standalone",
      "orientation": "portrait",
      "background_color": "#111827",
      "theme_color": "#111827",
      "icons": [
        {
          "src": "/admin/icons/icon-192.png",
          "sizes": "192x192",
          "type": "image/png",
          "purpose": "any maskable"
        },
        {
          "src": "/admin/icons/icon-512.png",
          "sizes": "512x512",
          "type": "image/png",
          "purpose": "any maskable"
        }
      ]
    }
    ```

#### Icon Static Handler
* `GET /admin/icons/:name`:
  * Validates requested icon is one of `apple-touch-icon.png`, `icon-192.png`, `icon-512.png`.
  * Reads from `middleware/icons/<name>`.
  * Returns `Content-Type: image/png` with `Cache-Control: public, max-age=86400`.
  * Returns HTTP 404 if file does not exist.

### 3.2 HTML & Meta Tags in `ADMIN_HTML`

In `middleware/scan-to-play.js` within `ADMIN_HTML`:
```html
<link rel="manifest" href="/manifest.webmanifest" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
<meta name="apple-mobile-web-app-title" content="Kidsflix" />
<meta name="theme-color" content="#111827" />
<link rel="apple-touch-icon" href="/admin/icons/apple-touch-icon.png" />
```

### 3.3 Icon Assets & Generator

* Target directory: `middleware/icons/`
  * `apple-touch-icon.png` (180×180, square, opaque background)
  * `icon-192.png` (192×192)
  * `icon-512.png` (512×512)
* Generator script: `tools/generate_pwa_icons.py`
  * Uses Pillow in `tools/.venv`.
  * Resizes and exports the selected icon asset cleanly to the target sizes with Lanczos resampling.

### 3.4 Deployment Script (`tools/deploy-middleware`)

* Location: `tools/deploy-middleware` (executable shell script).
* Environment variables: Reads `.env` for `COREELEC_IP` / `CORE_ELEC_HOST`.
* Deployment actions:
  1. Creates remote directories: `/storage/.config/scan-to-play/icons`.
  2. Copies files via `scp`:
     - `middleware/scan-to-play.js` -> `/storage/.config/scan-to-play/scan-to-play.js`
     - `middleware/admin-bootstrap.min.css` -> `/storage/.config/scan-to-play/admin-bootstrap.min.css`
     - `middleware/icons/*` -> `/storage/.config/scan-to-play/icons/`
  3. Ensures executable permissions on `scan-to-play.js`.
  4. Restarts `scan-to-play` service if running via `systemctl restart scan-to-play`.
  5. Performs a health check: `curl -fsS http://127.0.0.1:8099/health`.
* Safety: Never overwrites `config.json` or `state.json`.

### 3.5 Documentation Updates

* **`docs/coreelec-deployment.md`**:
  * Document `tools/deploy-middleware` command and remote directory layout.
  * Add the iOS Safari installation guide.
* **`README.md`**:
  * Highlight iOS Home Screen PWA installation in the feature list and quick start.

---

## 4. Verification Plan

### Automated / Local Verification
1. `node -c middleware/scan-to-play.js`: Verify Node syntax.
2. Start test server locally on test port:
   * Verify `curl -I http://127.0.0.1:8099/` returns `302 Found` with `Location: /admin`.
   * Verify `curl http://127.0.0.1:8099/manifest.webmanifest` returns valid JSON with status 200.
   * Verify `curl -I http://127.0.0.1:8099/admin/icons/apple-touch-icon.png` returns `200 OK` and `image/png`.
   * Verify `curl http://127.0.0.1:8099/admin` includes the iOS `<meta>` tags and `<link rel="apple-touch-icon">`.
3. Check `tools/deploy-middleware --help` or dry-run execution.

### Manual Verification
1. Deploy to CoreELEC device using `tools/deploy-middleware`.
2. Open Safari on iPhone at `http://<box-ip>:8099`.
3. Tap Share button -> "Add to Home Screen".
4. Confirm "Kidsflix" title and modern "K" ribbon icon appear.
5. Tap "Add" and launch from Home Screen: confirm full-screen standalone view without browser chrome.
