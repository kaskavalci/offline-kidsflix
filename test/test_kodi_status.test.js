const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');

const {
  deriveKodiThumbPath,
  buildKodiStatusView,
} = require('../middleware/scan-to-play.js');

test('deriveKodiThumbPath combines kodiPath directory with imagePath basename', () => {
  const thumb = deriveKodiThumbPath(
    {
      id: 'ep-1',
      title: 'Bluey - Hammerbarn',
      kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/bluey/Bluey - Hammerbarn.mp4',
    },
    {
      id: 'ep-1',
      imagePath: '/Volumes/alpha/Diziler/bluey/Bluey - Hammerbarn.grid.jpg',
      kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/bluey/Bluey - Hammerbarn.mp4',
    }
  );
  assert.equal(
    thumb,
    'nfs://192.168.0.238/export/alpha/Diziler/bluey/Bluey - Hammerbarn.grid.jpg'
  );
});

test('deriveKodiThumbPath returns empty string when imagePath or kodiPath is missing', () => {
  assert.equal(deriveKodiThumbPath({ id: 'ep-1' }, null), '');
  assert.equal(
    deriveKodiThumbPath(
      { id: 'ep-1', kodiPath: 'nfs://192.168.0.238/export/alpha/ep.mp4' },
      { id: 'ep-1' }
    ),
    ''
  );
});

test('buildKodiStatusView computes remaining, bonusPlays, totalSlots, and thumbPath', (t) => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kidsflix-status-'));
  t.after(() => fs.rmSync(tmpDir, { recursive: true, force: true }));
  const manifestPath = path.join(tmpDir, 'manifest.json');
  const configPath = path.join(tmpDir, 'config.json');
  const statePath = path.join(tmpDir, 'state.json');

  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  const today = `${y}-${m}-${d}`;

  fs.writeFileSync(
    manifestPath,
    JSON.stringify({
      version: 1,
      items: [
        {
          id: 'ep-1',
          title: 'Episode 1',
          imagePath: '/Volumes/alpha/Diziler/show/Episode 1.grid.jpg',
          kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 1.mp4',
        },
        {
          id: 'ep-2',
          title: 'Episode 2',
          imagePath: '/Volumes/alpha/Diziler/show/Episode 2.grid.jpg',
          kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 2.mp4',
        },
      ],
    })
  );

  fs.writeFileSync(
    configPath,
    JSON.stringify({
      enabled: true,
      dailyLimit: 3,
      bonusPlays: 1,
      playWindows: {
        enabled: true,
        weekday: [{ start: '00:00', end: '23:59' }],
        weekend: [{ start: '00:00', end: '23:59' }],
        overrides: {},
      },
    })
  );

  fs.writeFileSync(
    statePath,
    JSON.stringify({
      days: {
        [today]: {
          plays: [
            {
              id: 'ep-1',
              title: 'Episode 1',
              kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 1.mp4',
              playedAt: '2026-12-06T09:15:00.000Z',
            },
            {
              id: 'ep-2',
              title: 'Episode 2',
              kodiPath: 'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 2.mp4',
              playedAt: '2026-12-06T09:45:00.000Z',
            },
          ],
        },
      },
    })
  );

  const view = buildKodiStatusView(
    { manifest: manifestPath, config: configPath, state: statePath },
    now
  );

  assert.equal(view.date, today);
  assert.equal(view.enabled, true);
  assert.equal(view.limit, 3);
  assert.equal(view.used, 2);
  assert.equal(view.bonusPlays, 1);
  assert.equal(view.regularRemaining, 1);
  assert.equal(view.totalRemaining, 2);
  assert.equal(view.totalSlots, 4);
  assert.equal(view.windowsEnforced, true);
  assert.equal(view.inWindow, true);
  assert.equal(view.plays.length, 2);
  assert.equal(
    view.plays[0].thumbPath,
    'nfs://192.168.0.238/export/alpha/Diziler/show/Episode 1.grid.jpg'
  );
});

test('buildKodiStatusView preserves totalSlots when bonus play has been consumed', (t) => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kidsflix-bonus-'));
  t.after(() => fs.rmSync(tmpDir, { recursive: true, force: true }));
  const manifestPath = path.join(tmpDir, 'manifest.json');
  const configPath = path.join(tmpDir, 'config.json');
  const statePath = path.join(tmpDir, 'state.json');

  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;

  fs.writeFileSync(manifestPath, JSON.stringify({ version: 1, items: [] }));
  fs.writeFileSync(configPath, JSON.stringify({ enabled: true, dailyLimit: 2, bonusPlays: 0 }));
  fs.writeFileSync(
    statePath,
    JSON.stringify({
      days: {
        [today]: {
          plays: [
            { id: 'a', title: 'A', playedAt: '2026-12-06T08:00:00.000Z' },
            { id: 'b', title: 'B', playedAt: '2026-12-06T09:00:00.000Z' },
            { id: 'c', title: 'C', playedAt: '2026-12-06T10:00:00.000Z' },
          ],
        },
      },
    })
  );

  const view = buildKodiStatusView(
    { manifest: manifestPath, config: configPath, state: statePath },
    now
  );
  assert.equal(view.limit, 2);
  assert.equal(view.used, 3);
  assert.equal(view.bonusPlays, 0);
  assert.equal(view.regularRemaining, 0);
  assert.equal(view.totalRemaining, 0);
  assert.equal(view.totalSlots, 3);
});

function getFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      server.close((err) => (err ? reject(err) : resolve(port)));
    });
  });
}

test('GET /api/kodi-status serves JSON payload over HTTP', async (t) => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kidsflix-http-'));
  t.after(() => fs.rmSync(tmpDir, { recursive: true, force: true }));

  const port = await getFreePort();
  const script = path.join(__dirname, '..', 'middleware', 'scan-to-play.js');
  const manifest = path.join(tmpDir, 'manifest.json');
  const config = path.join(tmpDir, 'config.json');
  const state = path.join(tmpDir, 'state.json');

  fs.writeFileSync(manifest, JSON.stringify({ version: 1, items: [] }));
  fs.writeFileSync(config, JSON.stringify({ enabled: true, dailyLimit: 3, bonusPlays: 0 }));
  fs.writeFileSync(state, JSON.stringify({ days: {} }));

  const proc = spawn(
    'node',
    [
      script,
      '--manifest', manifest,
      '--config', config,
      '--state', state,
      '--http-host', '127.0.0.1',
      '--http-port', String(port),
      'server',
    ],
    { stdio: ['ignore', 'pipe', 'pipe'] }
  );
  t.after(() => {
    if (proc.exitCode === null) {
      proc.kill('SIGTERM');
    }
  });

  await new Promise((resolve, reject) => {
    let settled = false;
    let stderr = '';
    const timer = setTimeout(() => {
      if (!settled) {
        settled = true;
        reject(new Error(`Server start timed out. stderr: ${stderr}`));
      }
    }, 4000);

    proc.stderr.on('data', (d) => {
      stderr += d.toString();
    });
    proc.stdout.on('data', (d) => {
      if (d.toString().includes('Listening on') && !settled) {
        settled = true;
        clearTimeout(timer);
        resolve();
      }
    });
    proc.on('error', (err) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(err);
      }
    });
    proc.on('exit', (code, signal) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(new Error(`Server exited early (code=${code}, signal=${signal}): ${stderr}`));
      }
    });
  });

  const res = await fetch(`http://127.0.0.1:${port}/api/kodi-status`);
  assert.equal(res.status, 200);
  assert.match(res.headers.get('content-type'), /application\/json/);
  const data = await res.json();
  assert.equal(typeof data.limit, 'number');
  assert.equal(typeof data.totalSlots, 'number');
  assert.equal(Array.isArray(data.plays), true);
});
