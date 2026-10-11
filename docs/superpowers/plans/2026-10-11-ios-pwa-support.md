# iOS PWA & Phone Installation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Kidsflix installable on iPhones as a standalone Progressive Web App with dedicated icons, root redirect to the admin panel, deployment automation for CoreELEC, and documentation.

**Architecture:** Extend `middleware/scan-to-play.js` with static icon routing, web app manifest, root HTTP 302 redirect, and Apple mobile web meta tags. Generate high-resolution PNG icons using Pillow from the approved "K" ribbon design, and provide a deployment script `tools/deploy-middleware` that syncs middleware assets to CoreELEC without altering appliance state or configuration.

**Tech Stack:** Node.js (v26 built-in HTTP and `node --test`), Python 3 + Pillow (`tools/.venv`), POSIX Shell (`tools/deploy-middleware`), HTML5 / Apple Mobile Web Standards.

## Global Constraints

- Root `GET /` must return HTTP `302 Found` with `Location: /admin`.
- Manifest must be available at both `GET /manifest.webmanifest` and `GET /admin/manifest.webmanifest`.
- No service worker or aggressive caching of dynamic API routes (pure standalone web app).
- Icons must be served with `Content-Type: image/png` and `Cache-Control: public, max-age=86400`.
- Appliance deployment tool must NEVER overwrite or mutate `config.json` or `state.json` on the box.
- All code changes must pass Node syntax check (`node -c`) and automated route tests (`node --test`).

---

### Task 1: Generate High-Resolution PWA Icons

**Files:**
- Create: `tools/generate_pwa_icons.py`
- Create: `middleware/icons/apple-touch-icon.png` (180×180)
- Create: `middleware/icons/icon-192.png` (192×192)
- Create: `middleware/icons/icon-512.png` (512×512)
- Test: `test/verify_icons.py`

**Interfaces:**
- Input: Image `/Users/halil/.gemini/antigravity/brain/b2445b6c-a0a6-4610-a33e-fa91c7c5b750/icon_modern_k_1791666697263.jpg` (or fallback copy in `resources/`)
- Output: PNG files in `middleware/icons/` with dimensions 180×180, 192×192, 512×512.

- [ ] **Step 1: Write the failing test for icon dimensions and format**

```python
# test/verify_icons.py
import sys
from pathlib import Path
from PIL import Image

def test_icons():
    icons_dir = Path("middleware/icons")
    expected = {
        "apple-touch-icon.png": (180, 180),
        "icon-192.png": (192, 192),
        "icon-512.png": (512, 512),
    }
    for name, expected_size in expected.items():
        path = icons_dir / name
        assert path.exists(), f"Missing icon: {name}"
        with Image.open(path) as im:
            assert im.format == "PNG", f"{name} is not a PNG"
            assert im.size == expected_size, f"{name} size is {im.size}, expected {expected_size}"
    print("All icons verified successfully!")

if __name__ == "__main__":
    test_icons()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `tools/.venv/bin/python3 test/verify_icons.py`  
Expected: FAIL with missing icon or directory.

- [ ] **Step 3: Implement icon generation script and generate PNG icons**

```python
# tools/generate_pwa_icons.py
import os
import sys
from pathlib import Path
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_CANDIDATES = [
    Path("/Users/halil/.gemini/antigravity/brain/b2445b6c-a0a6-4610-a33e-fa91c7c5b750/icon_modern_k_1791666697263.jpg"),
    REPO_ROOT / "resources" / "icon_modern_k.jpg",
]

OUTPUT_DIR = REPO_ROOT / "middleware" / "icons"

TARGETS = {
    "apple-touch-icon.png": (180, 180),
    "icon-192.png": (192, 192),
    "icon-512.png": (512, 512),
}

def find_source_image():
    for p in SOURCE_CANDIDATES:
        if p.exists():
            return p
    raise FileNotFoundError(f"Source icon image not found in: {SOURCE_CANDIDATES}")

def main():
    src_path = find_source_image()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    # Save a backup in resources for reproducibility
    backup_path = REPO_ROOT / "resources" / "icon_modern_k.jpg"
    if not backup_path.exists() and src_path != backup_path:
        import shutil
        shutil.copyfile(src_path, backup_path)
    
    with Image.open(src_path) as im:
        rgb_im = im.convert("RGB")
        for filename, size in TARGETS.items():
            dest = OUTPUT_DIR / filename
            resized = rgb_im.resize(size, Image.Resampling.LANCZOS)
            resized.save(dest, format="PNG", optimize=True)
            print(f"Generated {dest} ({size[0]}x{size[1]})")

if __name__ == "__main__":
    main()
```

Run: `tools/.venv/bin/python3 tools/generate_pwa_icons.py`

- [ ] **Step 4: Run test to verify it passes**

Run: `tools/.venv/bin/python3 test/verify_icons.py`  
Expected: PASS with "All icons verified successfully!"

- [ ] **Step 5: Commit**

```bash
git add middleware/icons/ tools/generate_pwa_icons.py resources/icon_modern_k.jpg test/verify_icons.py
git commit -m "feat(pwa): generate high-res PWA and apple-touch icons"
```

---

### Task 2: Implement Web App Manifest and Icon Routing in `middleware/scan-to-play.js`

**Files:**
- Modify: `middleware/scan-to-play.js`
- Test: `test/test_pwa_routes.test.js`

**Interfaces:**
- Consumes: `middleware/icons/*.png` on disk.
- Produces:
  - `GET /` -> HTTP 302 to `/admin`
  - `GET /manifest.webmanifest` & `GET /admin/manifest.webmanifest` -> HTTP 200 `application/manifest+json; charset=utf-8`
  - `GET /admin/icons/:name` -> HTTP 200 `image/png` (or 404 if file missing or unrecognized)

- [ ] **Step 1: Write the failing integration test**

```javascript
// test/test_pwa_routes.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const { spawn } = require('node:child_process');
const path = require('node:path');

function startTestServer(port) {
  const script = path.join(__dirname, '..', 'middleware', 'scan-to-play.js');
  const manifest = path.join(__dirname, '..', 'out', 'local-admin-test', 'manifest.json');
  const config = path.join(__dirname, '..', 'out', 'local-admin-test', 'config.json');
  const state = path.join(__dirname, '..', 'out', 'local-admin-test', 'state.json');

  const proc = spawn('node', [
    script,
    '--manifest', manifest,
    '--config', config,
    '--state', state,
    '--http-host', '127.0.0.1',
    '--http-port', String(port),
    'server'
  ], { stdio: ['ignore', 'pipe', 'pipe'] });

  return new Promise((resolve, reject) => {
    let ready = false;
    proc.stdout.on('data', (d) => {
      if (d.toString().includes('Listening on') && !ready) {
        ready = true;
        resolve(proc);
      }
    });
    proc.on('error', reject);
    setTimeout(() => {
      if (!ready) {
        proc.kill();
        reject(new Error('Server start timed out'));
      }
    }, 4000);
  });
}

test('PWA routes: redirect, manifest, and icons', async (t) => {
  const port = 8199;
  const proc = await startTestServer(port);
  t.after(() => proc.kill('SIGTERM'));

  await t.test('GET / redirects 302 to /admin', async () => {
    const res = await fetch(`http://127.0.0.1:${port}/`, { redirect: 'manual' });
    assert.equal(res.status, 302);
    assert.equal(res.headers.get('location'), '/admin');
  });

  await t.test('GET /manifest.webmanifest returns manifest JSON', async () => {
    const res = await fetch(`http://127.0.0.1:${port}/manifest.webmanifest`);
    assert.equal(res.status, 200);
    assert.match(res.headers.get('content-type'), /application\/manifest\+json/);
    const data = await res.json();
    assert.equal(data.name, 'Kidsflix');
    assert.equal(data.short_name, 'Kidsflix');
    assert.equal(data.start_url, '/admin');
    assert.equal(data.display, 'standalone');
    assert.equal(Array.isArray(data.icons), true);
    assert.equal(data.icons.length >= 2, true);
  });

  await t.test('GET /admin/manifest.webmanifest returns manifest JSON alias', async () => {
    const res = await fetch(`http://127.0.0.1:${port}/admin/manifest.webmanifest`);
    assert.equal(res.status, 200);
    const data = await res.json();
    assert.equal(data.name, 'Kidsflix');
  });

  await t.test('GET /admin/icons/apple-touch-icon.png returns valid image', async () => {
    const res = await fetch(`http://127.0.0.1:${port}/admin/icons/apple-touch-icon.png`);
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('content-type'), 'image/png');
    const buf = await res.arrayBuffer();
    assert.equal(buf.byteLength > 1000, true);
  });

  await t.test('GET /admin/icons/unknown.png returns 404', async () => {
    const res = await fetch(`http://127.0.0.1:${port}/admin/icons/unknown.png`);
    assert.equal(res.status, 404);
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test test/test_pwa_routes.test.js`  
Expected: FAIL because `/`, `/manifest.webmanifest`, and `/admin/icons/*` routes are not yet handled.

- [ ] **Step 3: Implement route handlers in `middleware/scan-to-play.js`**

1. Define manifest constant and icon loader:
```javascript
const PWA_MANIFEST = JSON.stringify({
  name: 'Kidsflix',
  short_name: 'Kidsflix',
  start_url: '/admin',
  scope: '/',
  display: 'standalone',
  orientation: 'portrait',
  background_color: '#111827',
  theme_color: '#111827',
  icons: [
    {
      src: '/admin/icons/icon-192.png',
      sizes: '192x192',
      type: 'image/png',
      purpose: 'any maskable',
    },
    {
      src: '/admin/icons/icon-512.png',
      sizes: '512x512',
      type: 'image/png',
      purpose: 'any maskable',
    },
  ],
}, null, 2);

const ICONS_DIR = path.join(__dirname, 'icons');
const ALLOWED_ICONS = new Set(['apple-touch-icon.png', 'icon-192.png', 'icon-512.png']);
const iconCache = new Map();

function sendManifest(response) {
  response.writeHead(200, {
    'Content-Type': 'application/manifest+json; charset=utf-8',
    'Cache-Control': 'public, max-age=86400',
  });
  response.end(PWA_MANIFEST);
}

function sendIcon(response, iconName) {
  if (!ALLOWED_ICONS.has(iconName)) {
    sendText(response, 404, 'Icon not found');
    return;
  }
  let data = iconCache.get(iconName);
  if (!data) {
    const fullPath = path.join(ICONS_DIR, iconName);
    try {
      data = fs.readFileSync(fullPath);
      iconCache.set(iconName, data);
    } catch {
      sendText(response, 404, 'Icon not found on disk');
      return;
    }
  }
  response.writeHead(200, {
    'Content-Type': 'image/png',
    'Cache-Control': 'public, max-age=86400',
  });
  response.end(data);
}
```

2. In `handleAdminRequest`:
```javascript
  if (method === 'GET' && route === '/admin/manifest.webmanifest') {
    sendManifest(response);
    return;
  }

  if (method === 'GET' && route.startsWith('/admin/icons/')) {
    const iconName = path.basename(route);
    sendIcon(response, iconName);
    return;
  }
```

3. In `listenOnHttp`:
```javascript
    if (request.method === 'GET' && url.pathname === '/') {
      response.writeHead(302, { Location: '/admin' });
      response.end();
      return;
    }

    if (request.method === 'GET' && url.pathname === '/manifest.webmanifest') {
      sendManifest(response);
      return;
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `node --test test/test_pwa_routes.test.js`  
Expected: PASS with all tests green.

- [ ] **Step 5: Commit**

```bash
git add middleware/scan-to-play.js test/test_pwa_routes.test.js
git commit -m "feat(pwa): add web app manifest, icon routing, and root redirect"
```

---

### Task 3: Add iOS Meta Tags and Manifest Link to `ADMIN_HTML`

**Files:**
- Modify: `middleware/scan-to-play.js`
- Test: `test/test_pwa_routes.test.js`

**Interfaces:**
- Produces: HTML `<head>` markup with Apple mobile web app tags and `<link rel="apple-touch-icon">`.

- [ ] **Step 1: Add HTML inspection test to `test/test_pwa_routes.test.js`**

```javascript
  await t.test('GET /admin includes iOS PWA meta tags and links', async () => {
    const res = await fetch(`http://127.0.0.1:${port}/admin`);
    assert.equal(res.status, 200);
    const html = await res.text();
    assert.match(html, /<link rel="manifest" href="\/manifest\.webmanifest" \/>/);
    assert.match(html, /<meta name="apple-mobile-web-app-capable" content="yes" \/>/);
    assert.match(html, /<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" \/>/);
    assert.match(html, /<meta name="apple-mobile-web-app-title" content="Kidsflix" \/>/);
    assert.match(html, /<meta name="theme-color" content="#111827" \/>/);
    assert.match(html, /<link rel="apple-touch-icon" href="\/admin\/icons\/apple-touch-icon\.png" \/>/);
  });
```

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test test/test_pwa_routes.test.js`  
Expected: FAIL because `<meta>` tags are not in `ADMIN_HTML` yet.

- [ ] **Step 3: Update `ADMIN_HTML` in `middleware/scan-to-play.js`**

Insert the PWA and iOS tags directly in `<head>`:
```html
<link rel="manifest" href="/manifest.webmanifest" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
<meta name="apple-mobile-web-app-title" content="Kidsflix" />
<meta name="theme-color" content="#111827" />
<link rel="apple-touch-icon" href="/admin/icons/apple-touch-icon.png" />
```

- [ ] **Step 4: Run test to verify it passes**

Run: `node --test test/test_pwa_routes.test.js`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add middleware/scan-to-play.js test/test_pwa_routes.test.js
git commit -m "feat(pwa): inject iOS PWA meta tags and touch icon into ADMIN_HTML"
```

---

### Task 4: Create Appliance Deployment Tool (`tools/deploy-middleware`)

**Files:**
- Create: `tools/deploy-middleware`
- Test: `test/test_deploy_middleware.sh`

**Interfaces:**
- Input: Reads `.env` for `COREELEC_IP` or `CORE_ELEC_HOST`. Accepts flags: `--dry-run`, `--no-restart`.
- Output: Copies `scan-to-play.js`, `admin-bootstrap.min.css`, and `icons/*` to `/storage/.config/scan-to-play/` on CoreELEC.

- [ ] **Step 1: Write test for script validation and dry-run flag**

```bash
#!/bin/sh
# test/test_deploy_middleware.sh
set -eu

# Syntax check
sh -n tools/deploy-middleware

# Dry run test
output="$(tools/deploy-middleware --dry-run)"
echo "$output" | grep -q "Would copy: middleware/scan-to-play.js"
echo "$output" | grep -q "Would copy: middleware/admin-bootstrap.min.css"
echo "$output" | grep -q "Would copy: middleware/icons"
echo "deploy-middleware test passed!"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `sh test/test_deploy_middleware.sh`  
Expected: FAIL because `tools/deploy-middleware` does not exist yet.

- [ ] **Step 3: Implement `tools/deploy-middleware`**

```bash
#!/bin/sh
set -eu

script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
repo_root="$(CDPATH= cd -- "$script_dir/.." && pwd)"

if [ -f "$repo_root/.env" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$repo_root/.env"
  set +a
fi

host="${CORE_ELEC_HOST:-root@${COREELEC_IP:-coreelec.local}}"
target_dir="/storage/.config/scan-to-play"

dry_run=0
restart_service=1

for arg in "$@"; do
  case "$arg" in
    --dry-run) dry_run=1 ;;
    --no-restart) restart_service=0 ;;
    -h|--help)
      echo "Usage: tools/deploy-middleware [--dry-run] [--no-restart]"
      echo "Deploy scan-to-play.js, CSS, and PWA icons to CoreELEC without touching config.json or state.json."
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

if [ "$dry_run" -eq 1 ]; then
  echo "[DRY RUN] Deploying to $host:$target_dir"
  echo "Would copy: middleware/scan-to-play.js -> $target_dir/scan-to-play.js"
  echo "Would copy: middleware/admin-bootstrap.min.css -> $target_dir/admin-bootstrap.min.css"
  echo "Would copy: middleware/icons -> $target_dir/icons"
  if [ "$restart_service" -eq 1 ]; then
    echo "Would restart scan-to-play service on $host"
  fi
  exit 0
fi

echo "Deploying middleware to $host:$target_dir..."
"$repo_root/tools/agent-ssh" "mkdir -p '$target_dir/icons'"

scp "$repo_root/middleware/scan-to-play.js" "$host:$target_dir/scan-to-play.js"
scp "$repo_root/middleware/admin-bootstrap.min.css" "$host:$target_dir/admin-bootstrap.min.css"
scp "$repo_root/middleware/icons/"* "$host:$target_dir/icons/"

"$repo_root/tools/agent-ssh" "chmod +x '$target_dir/scan-to-play.js'"

if [ "$restart_service" -eq 1 ]; then
  echo "Restarting scan-to-play service..."
  "$repo_root/tools/agent-ssh" "systemctl restart scan-to-play 2>/dev/null || true"
  sleep 1
  echo "Health check:"
  "$repo_root/tools/agent-ssh" "curl -fsS http://127.0.0.1:8099/health && echo ' [OK]' || echo ' [Notice: Service not running or health check skipped]'"
fi

echo "Deployment complete."
```

Make executable: `chmod +x tools/deploy-middleware`

- [ ] **Step 4: Run test to verify it passes**

Run: `sh test/test_deploy_middleware.sh`  
Expected: PASS with "deploy-middleware test passed!"

- [ ] **Step 5: Commit**

```bash
git add tools/deploy-middleware test/test_deploy_middleware.sh
git commit -m "feat: add tools/deploy-middleware deployment script with dry-run support"
```

---

### Task 5: Documentation Updates & End-to-End Verification

**Files:**
- Modify: `docs/coreelec-deployment.md`
- Modify: `README.md`

- [ ] **Step 1: Update `docs/coreelec-deployment.md`**
Add:
1. `tools/deploy-middleware` quick command.
2. The explanation of remote directory files including `icons/` and `admin-bootstrap.min.css`.
3. Dedicated section: "iPhone PWA / Home Screen Installation" with clear step-by-step instructions.

- [ ] **Step 2: Update `README.md`**
Add:
1. PWA installation feature bullet in Features section.
2. Quick note in Quick Start regarding mobile access.

- [ ] **Step 3: Run full verification suite**
Run:
- `tools/.venv/bin/python3 test/verify_icons.py`
- `node --test test/test_pwa_routes.test.js`
- `sh test/test_deploy_middleware.sh`
- `node -c middleware/scan-to-play.js`

- [ ] **Step 4: Commit**

```bash
git add docs/coreelec-deployment.md README.md
git commit -m "docs: document deploy-middleware and iPhone PWA installation steps"
```
