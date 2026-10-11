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
});

