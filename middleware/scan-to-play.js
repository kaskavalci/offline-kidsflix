#!/usr/bin/env node
const fs = require('fs');
const http = require('http');
const https = require('https');
const net = require('net');
const path = require('path');
const readline = require('readline');

const COREELEC_IP = process.env.COREELEC_IP || 'coreelec.local';

const DEFAULTS = {
  manifest: process.env.SCAN_TO_PLAY_MANIFEST || 'out/manifest.json',
  state: process.env.SCAN_TO_PLAY_STATE || 'out/scan-to-play-state.json',
  config: process.env.SCAN_TO_PLAY_CONFIG || 'out/scan-to-play-config.json',
  kodiUrl: process.env.KODI_URL || `http://${COREELEC_IP}:8080/jsonrpc`,
  username: process.env.KODI_USERNAME || 'kodi',
  password: process.env.KODI_PASSWORD || 'kodi',
  httpHost: process.env.SCAN_TO_PLAY_HTTP_HOST || '0.0.0.0',
  httpPort: Number(process.env.SCAN_TO_PLAY_HTTP_PORT || 8099),
  scanIdleMs: 350,
  dailyLimit: 2,
  historyDays: 7,
  /** After a successful script.json-cec activate RPC, sleep this many ms before Player.Open (Node only; not cec-client). */
  cecWakeMs: 0,
};

const KEY_MAP = {
  KEY_A: 'a',
  KEY_B: 'b',
  KEY_C: 'c',
  KEY_D: 'd',
  KEY_E: 'e',
  KEY_F: 'f',
  KEY_G: 'g',
  KEY_H: 'h',
  KEY_I: 'i',
  KEY_J: 'j',
  KEY_K: 'k',
  KEY_L: 'l',
  KEY_M: 'm',
  KEY_N: 'n',
  KEY_O: 'o',
  KEY_P: 'p',
  KEY_Q: 'q',
  KEY_R: 'r',
  KEY_S: 's',
  KEY_T: 't',
  KEY_U: 'u',
  KEY_V: 'v',
  KEY_W: 'w',
  KEY_X: 'x',
  KEY_Y: 'y',
  KEY_Z: 'z',
  KEY_0: '0',
  KEY_1: '1',
  KEY_2: '2',
  KEY_3: '3',
  KEY_4: '4',
  KEY_5: '5',
  KEY_6: '6',
  KEY_7: '7',
  KEY_8: '8',
  KEY_9: '9',
  KEY_MINUS: '-',
  KEY_UNDERSCORE: '_',
  KEY_DOT: '.',
  KEY_SLASH: '/',
  KEY_SEMICOLON: ':',
  KEY_COLON: ':',
  KEY_SPACE: ' ',
  KEY_ENTER: 'ENTER',
};

function parseArgs(argv) {
  const args = {
    command: 'daemon',
    id: null,
    manifest: DEFAULTS.manifest,
    state: DEFAULTS.state,
    config: DEFAULTS.config,
    kodiUrl: DEFAULTS.kodiUrl,
    username: DEFAULTS.username,
    password: DEFAULTS.password,
    httpHost: DEFAULTS.httpHost,
    httpPort: DEFAULTS.httpPort,
    scanIdleMs: DEFAULTS.scanIdleMs,
    scannerDevice: null,
    /** Unix stream path from `scan-grab --listen` (persistent grab holder). */
    scannerSocket: null,
    dryRun: false,
    debugInput: false,
    exitOnStdinClose: false,
    cecWakeMs: DEFAULTS.cecWakeMs,
  };

  const positional = [];
  for (let index = 2; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === '--manifest') args.manifest = argv[++index];
    else if (arg === '--state') args.state = argv[++index];
    else if (arg === '--config') args.config = argv[++index];
    else if (arg === '--kodi-url') args.kodiUrl = argv[++index];
    else if (arg === '--username') args.username = argv[++index];
    else if (arg === '--password') args.password = argv[++index];
    else if (arg === '--http-host') args.httpHost = argv[++index];
    else if (arg === '--http-port') args.httpPort = Number(argv[++index]);
    else if (arg === '--scan-idle-ms') args.scanIdleMs = Number(argv[++index]);
    else if (arg === '--scanner-device') args.scannerDevice = argv[++index];
    else if (arg === '--scanner-socket') args.scannerSocket = argv[++index];
    else if (arg === '--dry-run') args.dryRun = true;
    else if (arg === '--debug-input') args.debugInput = true;
    else if (arg === '--exit-on-stdin-close') args.exitOnStdinClose = true;
    else if (arg === '--cec-wake-ms') args.cecWakeMs = Number(argv[++index]);
    else positional.push(arg);
  }

  if (positional[0]) args.command = positional[0];
  if (positional[1]) args.id = positional[1];
  return args;
}

const DAY_KEY_RE = /^\d{4}-\d{2}-\d{2}$/;

/** Local calendar YYYY-MM-DD (no locale/ICU); matches embedded Node on CoreELEC. */
function formatLocalDateKey(date) {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function todayKey() {
  return formatLocalDateKey(new Date());
}

/** Merge legacy day keys (e.g. Mon May 04 2026) into ISO keys so counts and prune stay correct. */
function migrateStateDayKeys(state) {
  if (!state || typeof state !== 'object' || !state.days || typeof state.days !== 'object') return state;
  const next = {};
  for (const [key, entry] of Object.entries(state.days)) {
    if (!entry || typeof entry !== 'object' || !Array.isArray(entry.plays)) continue;
    let target = key;
    if (!DAY_KEY_RE.test(key)) {
      const parsed = Date.parse(key);
      if (!Number.isNaN(parsed)) {
        target = formatLocalDateKey(new Date(parsed));
      }
    }
    if (!next[target]) next[target] = { plays: [] };
    next[target].plays.push(...entry.plays);
  }
  state.days = next;
  return state;
}

function readJson(filePath, fallback) {
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf8'));
  } catch (error) {
    if (error.code === 'ENOENT') return fallback;
    throw error;
  }
}

function writeJson(filePath, value) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  const tmp = `${filePath}.tmp`;
  fs.writeFileSync(tmp, `${JSON.stringify(value, null, 2)}\n`);
  fs.renameSync(tmp, filePath);
}

let writeChain = Promise.resolve();
function withWriteLock(fn) {
  const next = writeChain.then(() => fn());
  writeChain = next.catch(() => undefined);
  return next;
}

const WEEKDAY_NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

const MAX_PLAY_WINDOWS = 4;

function defaultPlayWindows() {
  return {
    enabled: false,
    weekday: [],
    weekend: [],
    overrides: { 0: null, 1: null, 2: null, 3: null, 4: null, 5: null, 6: null },
  };
}

function defaultConfig() {
  return {
    version: 1,
    enabled: true,
    dailyLimit: DEFAULTS.dailyLimit,
    weekdayLimits: { 0: null, 1: null, 2: null, 3: null, 4: null, 5: null, 6: null },
    bonusPlays: 0,
    /** Kodi-visible image or video path; empty string disables. Video plays once then Kodi returns to the UI. */
    dailyLimitImagePath: '/storage/.config/scan-to-play/nijntje-static.mp4',
    playWindows: defaultPlayWindows(),
    items: {},
  };
}

function clampNonNegativeInt(value, fallback) {
  const n = Number(value);
  if (!Number.isFinite(n) || n < 0) return fallback;
  return Math.floor(n);
}

function normalizeConfig(raw) {
  const base = defaultConfig();
  if (!raw || typeof raw !== 'object') return base;
  const out = { ...base, ...raw };
  out.version = base.version;
  out.enabled = raw.enabled !== false;
  out.dailyLimit = clampNonNegativeInt(raw.dailyLimit, base.dailyLimit);
  out.bonusPlays = clampNonNegativeInt(raw.bonusPlays, 0);
  out.weekdayLimits = { ...base.weekdayLimits };
  if (raw.weekdayLimits && typeof raw.weekdayLimits === 'object') {
    for (let d = 0; d < 7; d += 1) {
      const v = raw.weekdayLimits[d] ?? raw.weekdayLimits[String(d)];
      if (v === null || v === undefined || v === '') {
        out.weekdayLimits[d] = null;
      } else {
        const n = Number(v);
        out.weekdayLimits[d] = Number.isFinite(n) && n >= 0 ? Math.floor(n) : null;
      }
    }
  }
  out.items = {};
  if (raw.items && typeof raw.items === 'object') {
    for (const [id, entry] of Object.entries(raw.items)) {
      if (!entry || typeof entry !== 'object') continue;
      out.items[id] = { disabled: entry.disabled === true };
    }
  }
  if (raw.dailyLimitImagePath === undefined || raw.dailyLimitImagePath === null) {
    out.dailyLimitImagePath = base.dailyLimitImagePath;
  } else {
    out.dailyLimitImagePath = String(raw.dailyLimitImagePath).trim();
  }
  if (out.dailyLimitImagePath === '/storage/.config/scan-to-play/nijntje-tv.png') {
    out.dailyLimitImagePath = base.dailyLimitImagePath;
  }
  out.playWindows = normalizePlayWindows(raw.playWindows, base.playWindows);
  return out;
}

/** Parse "HH:MM" or "HH:MM:SS" (from `input type="time"`) to minutes since midnight; null if invalid. Supports 24:00 as end only. */
function parseHHMM(s) {
  const t = String(s ?? '')
    .trim()
    .replace(/\u200e|\u200f/g, '')
    .replace(/\s*:\s*/g, ':');
  const m = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(t);
  if (!m) return null;
  const h = Number(m[1]);
  const mi = Number(m[2]);
  const sec = m[3] !== undefined ? Number(m[3]) : 0;
  if (!Number.isFinite(h) || !Number.isFinite(mi) || !Number.isFinite(sec)) return null;
  if (sec < 0 || sec > 59) return null;
  if (h < 0 || h > 24 || mi < 0 || mi > 59) return null;
  if (h === 24 && (mi !== 0 || sec !== 0)) return null;
  return h * 60 + mi;
}

function formatHHMM(totalMinutes) {
  const h = Math.floor(totalMinutes / 60);
  const mi = totalMinutes % 60;
  return `${String(h).padStart(2, '0')}:${String(mi).padStart(2, '0')}`;
}

function normalizeSingleWindow(entry) {
  if (!entry || typeof entry !== 'object') return null;
  const start = parseHHMM(entry.start);
  const end = parseHHMM(entry.end);
  if (start == null || end == null) return null;
  if (end <= start) return null;
  if (end > 24 * 60) return null;
  return { start: formatHHMM(start), end: formatHHMM(end) };
}

function normalizeWindowArray(arr) {
  if (!Array.isArray(arr)) return [];
  const out = [];
  for (const e of arr) {
    const w = normalizeSingleWindow(e);
    if (w) out.push(w);
    if (out.length >= MAX_PLAY_WINDOWS) break;
  }
  return out;
}

function normalizePlayWindows(raw, basePw) {
  const out = defaultPlayWindows();
  if (!raw || typeof raw !== 'object') return out;
  out.enabled = raw.enabled === true;
  out.weekday = normalizeWindowArray(raw.weekday);
  out.weekend = normalizeWindowArray(raw.weekend);
  out.overrides = { ...basePw.overrides };
  if (raw.overrides && typeof raw.overrides === 'object') {
    for (let d = 0; d < 7; d += 1) {
      const v = raw.overrides[d] ?? raw.overrides[String(d)];
      if (v === null || v === undefined) {
        out.overrides[d] = null;
      } else if (Array.isArray(v)) {
        out.overrides[d] = normalizeWindowArray(v);
      } else {
        out.overrides[d] = null;
      }
    }
  }
  return out;
}

function loadConfig(filePath, manifest) {
  const raw = readJson(filePath, null);
  if (raw) return normalizeConfig(raw);

  const seeded = defaultConfig();
  if (manifest && Number.isFinite(Number(manifest.dailyLimit))) {
    seeded.dailyLimit = clampNonNegativeInt(manifest.dailyLimit, seeded.dailyLimit);
    console.log(
      `Seeded ${filePath} from manifest.dailyLimit=${seeded.dailyLimit}; manifest.dailyLimit will now be ignored.`
    );
  } else {
    console.log(`Seeded ${filePath} with defaults (dailyLimit=${seeded.dailyLimit}).`);
  }
  writeJson(filePath, seeded);
  return seeded;
}

function effectiveLimitFor(config, date) {
  const dow = date.getDay();
  const override = config.weekdayLimits ? config.weekdayLimits[dow] : null;
  if (override !== null && override !== undefined) {
    const n = Number(override);
    if (Number.isFinite(n) && n >= 0) return n;
  }
  const base = Number(config.dailyLimit);
  return Number.isFinite(base) && base >= 0 ? base : DEFAULTS.dailyLimit;
}

/** Resolved window list for `date`, or null if time windows are not enforced. */
function effectiveWindowsFor(config, date) {
  const pw = config.playWindows;
  if (!pw || pw.enabled !== true) return null;
  const dow = date.getDay();
  const ovr = pw.overrides[dow] ?? pw.overrides[String(dow)];
  if (Array.isArray(ovr)) return ovr;
  if (dow === 0 || dow === 6) return pw.weekend || [];
  return pw.weekday || [];
}

function isWithinPlayWindow(config, date) {
  const windows = effectiveWindowsFor(config, date);
  if (windows === null) return true;
  if (!windows.length) return false;
  const now = date.getHours() * 60 + date.getMinutes();
  return windows.some((w) => {
    const s = parseHHMM(w.start);
    const e = parseHHMM(w.end);
    return s != null && e != null && e > s && now >= s && now < e;
  });
}

function pruneState(state, days = DEFAULTS.historyDays) {
  if (!state || typeof state !== 'object' || !state.days) return state;
  const cutoff = new Date();
  cutoff.setHours(0, 0, 0, 0);
  cutoff.setDate(cutoff.getDate() - (days - 1));
  const cutoffKey = formatLocalDateKey(cutoff);
  for (const day of Object.keys(state.days)) {
    if (day < cutoffKey) delete state.days[day];
  }
  return state;
}

function loadManifest(filePath) {
  const manifest = readJson(filePath, null);
  if (!manifest || !Array.isArray(manifest.items)) {
    throw new Error(`Invalid manifest: ${filePath}`);
  }
  return manifest;
}

function findItem(manifest, id) {
  return manifest.items.find((item) => item.id === id);
}

function mediaIdFromInput(input) {
  let value = String(input || '').trim();
  if (!value) return '';
  /* Common wedge HID drop: "http" mangled or slashes collapsed */
  value = value.replace(/^htp:\/*/i, 'http://');
  value = value.replace(/^htps:\/*/i, 'https://');
  /* Missing trailing digit in port (8099 → 809) from repeated-key quirk before usb-hid-scan-grab fix */
  value = value.replace(/^(https?:\/\/[^/]+):809(\/play\/)/i, '$1:8099$2');

  try {
    const url = new URL(value);
    if (url.pathname.startsWith('/play/')) {
      return decodeURIComponent(url.pathname.slice('/play/'.length)).replace(/\/+$/, '').trim();
    }
  } catch (_) {
    // Not a URL; treat it as a raw media ID.
  }

  if (value.startsWith('/play/')) {
    return decodeURIComponent(value.slice('/play/'.length)).replace(/\/+$/, '').trim();
  }

  return value;
}

function loadState(filePath) {
  const state = readJson(filePath, { days: {} });
  if (!state.days || typeof state.days !== 'object') state.days = {};
  migrateStateDayKeys(state);
  return state;
}

function getDayState(state) {
  const day = todayKey();
  if (!state.days[day]) {
    state.days[day] = { plays: [] };
  }
  return { day, dayState: state.days[day] };
}

function recordPlay(state, item) {
  const { dayState } = getDayState(state);
  dayState.plays.push({
    id: item.id,
    title: item.title,
    kodiPath: item.kodiPath,
    playedAt: new Date().toISOString(),
  });
}

function kodiRequest(args, method, params) {
  const url = new URL(args.kodiUrl);
  const body = JSON.stringify({ jsonrpc: '2.0', id: 1, method, params });
  const client = url.protocol === 'https:' ? https : http;
  const auth = Buffer.from(`${args.username}:${args.password}`).toString('base64');

  return new Promise((resolve, reject) => {
    const request = client.request(
      {
        method: 'POST',
        protocol: url.protocol,
        hostname: url.hostname,
        port: url.port,
        path: `${url.pathname}${url.search}`,
        headers: {
          Authorization: `Basic ${auth}`,
          'Content-Type': 'application/json',
          'Content-Length': Buffer.byteLength(body),
        },
        timeout: 10000,
      },
      (response) => {
        let data = '';
        response.setEncoding('utf8');
        response.on('data', (chunk) => {
          data += chunk;
        });
        response.on('end', () => {
          if (response.statusCode < 200 || response.statusCode >= 300) {
            reject(new Error(`Kodi HTTP ${response.statusCode}: ${data}`));
            return;
          }
          try {
            const parsed = JSON.parse(data);
            if (parsed.error) {
              reject(new Error(`Kodi RPC error: ${JSON.stringify(parsed.error)}`));
              return;
            }
            resolve(parsed);
          } catch (error) {
            reject(new Error(`Invalid Kodi response: ${data}`));
          }
        });
      }
    );
    request.on('timeout', () => request.destroy(new Error('Kodi request timed out')));
    request.on('error', reject);
    request.write(body);
    request.end();
  });
}

/**
 * Wake the TV over HDMI-CEC using Kodi's libCEC session (n15c fork: script.json-cec).
 * Non-fatal if the add-on is missing or disabled; playback is still attempted.
 */
async function wakeTvViaKodiCec(args) {
  const activate = () =>
    kodiRequest(args, 'Addons.ExecuteAddon', {
      addonid: 'script.json-cec',
      params: { command: 'activate' },
    });

  try {
    await activate();
  } catch (first) {
    const em = first.message || String(first);
    const maybeDisabled =
      em.includes('32602') || em.includes('Invalid params') || em.includes('not found');
    if (!maybeDisabled) {
      console.log(`CEC activate skipped: ${em}`);
      return;
    }
    try {
      await kodiRequest(args, 'Addons.SetAddonEnabled', {
        addonid: 'script.json-cec',
        enabled: true,
      });
      await activate();
    } catch (second) {
      console.log(`CEC activate skipped: ${second.message || second}`);
      return;
    }
  }
  console.log('CEC: TV wake (script.json-cec) OK');
  if (args.cecWakeMs > 0) await sleep(args.cecWakeMs);
}

/** Fullscreen picture or video via Kodi when daily limit is hit (non-fatal if RPC fails). Video runs to end then Kodi leaves the player. */
async function showDailyLimitMedia(args, mediaPath) {
  if (!mediaPath || typeof mediaPath !== 'string') return;
  try {
    await waitForKodi(args);
    await wakeTvViaKodiCec(args);
    const response = await kodiRequest(args, 'Player.Open', {
      item: { file: mediaPath },
    });
    console.log(`Daily limit media started (${mediaPath}): ${JSON.stringify(response.result)}`);
  } catch (error) {
    console.log(`Daily limit media failed: ${error.message || error}`);
  }
}

async function playId(args, id) {
  id = mediaIdFromInput(id);
  const manifest = loadManifest(args.manifest);
  const config = loadConfig(args.config, manifest);
  const item = findItem(manifest, id);

  if (!item) {
    console.log(`Rejected unknown ID: ${id}`);
    return { ok: false, reason: 'unknown-id' };
  }

  if (!config.enabled) {
    console.log(`Blocked: kill-switch is on (config.enabled=false).`);
    return { ok: false, reason: 'disabled' };
  }

  if (config.items && config.items[id] && config.items[id].disabled) {
    console.log(`Blocked: item ${id} is disabled in config.`);
    return { ok: false, reason: 'item-disabled' };
  }

  const state = loadState(args.state);
  const { day, dayState } = getDayState(state);
  const used = dayState.plays.length;
  const now = new Date();
  const limit = effectiveLimitFor(config, now);
  const overLimit = used >= limit;
  const inWindow = isWithinPlayWindow(config, now);
  let consumeBonus = false;

  if (overLimit || !inWindow) {
    const reason = overLimit ? 'daily-limit' : 'out-of-hours';
    if ((config.bonusPlays || 0) > 0) {
      consumeBonus = true;
      console.log(
        `Bypassing ${reason} for ${day} (${overLimit ? `used ${used}/${limit}` : 'outside allowed hours'}); consuming 1 bonus play (remaining ${(config.bonusPlays || 0) - 1}).`
      );
    } else {
      console.log(
        `Blocked by ${reason}: ${overLimit ? `${used}/${limit} plays used` : 'outside allowed hours'} for ${day}.`
      );
      if (!args.dryRun && config.dailyLimitImagePath) {
        await showDailyLimitMedia(args, config.dailyLimitImagePath);
      }
      return { ok: false, reason };
    }
  }

  console.log(`Allowed ${id}: ${item.title}`);
  console.log(`Kodi path: ${item.kodiPath}`);

  if (args.dryRun) {
    console.log('Dry run: not calling Kodi and not recording play.');
    if (consumeBonus) {
      await withWriteLock(async () => {
        const fresh = loadConfig(args.config, manifest);
        fresh.bonusPlays = Math.max(0, (fresh.bonusPlays || 0) - 1);
        writeJson(args.config, fresh);
      });
    }
    return { ok: true, dryRun: true };
  }

  await waitForKodi(args);

  await wakeTvViaKodiCec(args);

  const response = await kodiRequest(args, 'Player.Open', {
    item: { file: item.kodiPath },
  });

  await withWriteLock(async () => {
    if (consumeBonus) {
      const fresh = loadConfig(args.config, manifest);
      fresh.bonusPlays = Math.max(0, (fresh.bonusPlays || 0) - 1);
      writeJson(args.config, fresh);
    }
    const freshState = loadState(args.state);
    recordPlay(freshState, item);
    pruneState(freshState);
    writeJson(args.state, freshState);
  });

  console.log(`Kodi result: ${JSON.stringify(response.result)}`);
  return { ok: true };
}

async function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitForKodi(args) {
  const attempts = 20;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      await kodiRequest(args, 'JSONRPC.Ping', {});
      return;
    } catch (error) {
      if (attempt === attempts) {
        throw error;
      }
      console.log(`Kodi RPC not ready yet (${attempt}/${attempts}): ${error.message}`);
      await sleep(1000);
    }
  }
}

function listenOnScannerSocket(args) {
  const socketPath = args.scannerSocket;
  if (!socketPath) {
    throw new Error('Missing --scanner-socket');
  }
  let reconnectTimer = null;

  function armReconnect() {
    if (reconnectTimer) return;
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      connect();
    }, 500);
  }

  function connect() {
    const sock = net.createConnection(socketPath);
    sock.setEncoding('utf8');
    let buf = '';
    sock.on('connect', () => {
      console.log(`Scanner Unix socket connected: ${socketPath}`);
    });
    sock.on('data', (chunk) => {
      buf += chunk;
      let nl;
      while ((nl = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (!line) continue;
        playId(args, line).catch((error) => {
          console.error(error.stack || error.message);
        });
      }
    });
    sock.on('error', (error) => {
      console.error(`Scanner socket error (${socketPath}): ${error.message}`);
    });
    sock.on('close', () => {
      console.error(`Scanner socket closed (${socketPath}); reconnecting soon`);
      armReconnect();
    });
  }

  console.log(`Listening for scans on Unix socket ${socketPath}`);
  connect();
}

function listenOnStdin(args) {
  const rl = readline.createInterface({ input: process.stdin, terminal: false });
  console.log('Listening for scanned IDs on stdin.');
  rl.on('line', (line) => {
    const id = line.trim();
    if (!id) return;
    playId(args, id).catch((error) => {
      console.error(error.stack || error.message);
    });
  });
  rl.on('close', () => {
    console.log('Scanner stdin closed.');
    if (args.exitOnStdinClose) {
      console.log('Exiting so systemd can restart and re-grab the scanner.');
      process.exit(1);
    }
  });
}

function listenOnKeyboard(args) {
  let ExclusiveKeyboard;
  try {
    ExclusiveKeyboard = require('exclusive-keyboard-arm');
  } catch (error) {
    console.error('exclusive-keyboard-arm is not installed; falling back to raw Linux input events.');
    console.error(
      'WARNING: raw evdev fallback does not grab the device exclusively; Kodi may receive scanner keystrokes. Prefer scan-grab | node stdin in production.'
    );
    listenOnEvdev(args);
    return;
  }

  let buffer = '';
  const keyboard = new ExclusiveKeyboard(args.scannerDevice, true);
  keyboard.on('error', console.error);
  keyboard.on('keypress', (keyobj) => {
    const key = KEY_MAP[keyobj.keyId];
    if (!key) return;
    if (key !== 'ENTER') {
      buffer += key;
      return;
    }
    const id = buffer.trim();
    buffer = '';
    if (!id) return;
    playId(args, id).catch((error) => {
      console.error(error.stack || error.message);
    });
  });
  console.log(`Listening for scanner input on ${args.scannerDevice}`);
}

const EV_KEY = 1;
const EVDEV_EVENT_SIZE = 24;
const EVDEV_TYPE_OFFSET = 16;
const EVDEV_CODE_OFFSET = 18;
const EVDEV_VALUE_OFFSET = 20;
const EVDEV_LEFT_SHIFT = 42;
const EVDEV_RIGHT_SHIFT = 54;
const EVDEV_ENTER = 28;
const EVDEV_KPENTER = 96;

const EVDEV_KEY_MAP = {
  2: ['1', '!'],
  3: ['2', '@'],
  4: ['3', '#'],
  5: ['4', '$'],
  6: ['5', '%'],
  7: ['6', '^'],
  8: ['7', '&'],
  9: ['8', '*'],
  10: ['9', '('],
  11: ['0', ')'],
  12: ['-', '_'],
  13: ['=', '+'],
  16: ['q', 'Q'],
  17: ['w', 'W'],
  18: ['e', 'E'],
  19: ['r', 'R'],
  20: ['t', 'T'],
  21: ['y', 'Y'],
  22: ['u', 'U'],
  23: ['i', 'I'],
  24: ['o', 'O'],
  25: ['p', 'P'],
  26: ['[', '{'],
  27: [']', '}'],
  30: ['a', 'A'],
  31: ['s', 'S'],
  32: ['d', 'D'],
  33: ['f', 'F'],
  34: ['g', 'G'],
  35: ['h', 'H'],
  36: ['j', 'J'],
  37: ['k', 'K'],
  38: ['l', 'L'],
  39: [';', ':'],
  40: ["'", '"'],
  41: ['`', '~'],
  43: ['\\', '|'],
  44: ['z', 'Z'],
  45: ['x', 'X'],
  46: ['c', 'C'],
  47: ['v', 'V'],
  48: ['b', 'B'],
  49: ['n', 'N'],
  50: ['m', 'M'],
  51: [',', '<'],
  52: ['.', '>'],
  53: ['/', '?'],
  57: [' ', ' '],
};

function scannerDevicePath(scannerDevice) {
  if (!scannerDevice) {
    throw new Error('Missing --scanner-device');
  }
  if (scannerDevice.startsWith('/')) return scannerDevice;
  return path.join('/dev/input', scannerDevice);
}

function listenOnEvdev(args) {
  const devicePath = scannerDevicePath(args.scannerDevice);
  let buffer = '';
  let pending = Buffer.alloc(0);
  let shiftDown = false;
  let idleTimer = null;

  function submitBuffer(reason) {
    const input = buffer.trim();
    buffer = '';
    if (!input) return;
    const id = mediaIdFromInput(input);
    console.log(`Scanned via ${reason}: ${input}`);
    console.log(`Resolved media ID: ${id}`);
    playId(args, id).catch((error) => {
      console.error(error.stack || error.message);
    });
  }

  function scheduleIdleSubmit() {
    if (idleTimer) clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {
      idleTimer = null;
      submitBuffer('idle-timeout');
    }, args.scanIdleMs);
  }

  const stream = fs.createReadStream(devicePath);
  stream.on('error', (error) => {
    console.error(`Scanner device error for ${devicePath}: ${error.message}`);
  });
  stream.on('data', (chunk) => {
    pending = Buffer.concat([pending, chunk]);

    while (pending.length >= EVDEV_EVENT_SIZE) {
      const event = pending.subarray(0, EVDEV_EVENT_SIZE);
      pending = pending.subarray(EVDEV_EVENT_SIZE);

      const type = event.readUInt16LE(EVDEV_TYPE_OFFSET);
      const code = event.readUInt16LE(EVDEV_CODE_OFFSET);
      const value = event.readInt32LE(EVDEV_VALUE_OFFSET);

      if (args.debugInput) {
        console.log(`input event type=${type} code=${code} value=${value}`);
      }

      if (type !== EV_KEY) continue;

      if (code === EVDEV_LEFT_SHIFT || code === EVDEV_RIGHT_SHIFT) {
        shiftDown = value !== 0;
        continue;
      }

      if (value !== 1) continue;

      if (code === EVDEV_ENTER || code === EVDEV_KPENTER) {
        if (idleTimer) {
          clearTimeout(idleTimer);
          idleTimer = null;
        }
        submitBuffer(code === EVDEV_KPENTER ? 'keypad-enter' : 'enter');
        continue;
      }

      const chars = EVDEV_KEY_MAP[code];
      if (chars) {
        buffer += shiftDown ? chars[1] : chars[0];
        scheduleIdleSubmit();
      }
    }
  });

  console.error(
    `Listening for raw scanner input on ${devicePath} (shared mode, no EVIOCGRAB).`
  );
}

function sendText(response, statusCode, text) {
  response.writeHead(statusCode, {
    'Content-Type': 'text/plain; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  response.end(`${text}\n`);
}

function sendJson(response, statusCode, value) {
  const body = JSON.stringify(value);
  response.writeHead(statusCode, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  response.end(`${body}\n`);
}

function sendHtml(response, statusCode, html) {
  response.writeHead(statusCode, {
    'Content-Type': 'text/html; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  response.end(html);
}

function readJsonBody(request, limitBytes = 64 * 1024) {
  return new Promise((resolve, reject) => {
    let total = 0;
    const chunks = [];
    request.on('data', (chunk) => {
      total += chunk.length;
      if (total > limitBytes) {
        reject(new Error('Request body too large'));
        request.destroy();
        return;
      }
      chunks.push(chunk);
    });
    request.on('end', () => {
      const raw = Buffer.concat(chunks).toString('utf8');
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch (error) {
        reject(new Error(`Invalid JSON body: ${error.message}`));
      }
    });
    request.on('error', reject);
  });
}

function buildStateView(args) {
  const manifest = loadManifest(args.manifest);
  const config = loadConfig(args.config, manifest);
  const rawState = loadState(args.state);
  pruneState(rawState);

  const now = new Date();
  const today = todayKey();
  const dayOfWeek = now.getDay();
  const todayPlays = rawState.days && rawState.days[today] ? rawState.days[today].plays : [];

  const history = [];
  for (let offset = 0; offset < DEFAULTS.historyDays; offset += 1) {
    const d = new Date(now);
    d.setDate(d.getDate() - offset);
    const key = formatLocalDateKey(d);
    const plays = rawState.days && rawState.days[key] ? rawState.days[key].plays : [];
    history.push({
      date: key,
      dayOfWeek: d.getDay(),
      dayName: WEEKDAY_NAMES[d.getDay()],
      count: plays.length,
      plays,
    });
  }

  const windowsEnforced = !!(config.playWindows && config.playWindows.enabled);
  const windowsToday = windowsEnforced ? effectiveWindowsFor(config, now) || [] : [];
  const inWindow = windowsEnforced ? isWithinPlayWindow(config, now) : true;

  return {
    today: {
      date: today,
      dayOfWeek,
      dayName: WEEKDAY_NAMES[dayOfWeek],
      enabled: config.enabled,
      limit: effectiveLimitFor(config, now),
      used: todayPlays.length,
      bonusPlays: config.bonusPlays || 0,
      plays: todayPlays,
      windowsEnforced,
      windowsToday,
      inWindow,
    },
    history,
  };
}

function deriveKodiThumbPath(play, manifestItem) {
  const kodiPath = (manifestItem && manifestItem.kodiPath) || (play && play.kodiPath) || '';
  const imagePath = (manifestItem && manifestItem.imagePath) || '';
  if (!kodiPath || !imagePath) return '';
  const lastSlash = kodiPath.lastIndexOf('/');
  if (lastSlash < 0) return '';
  const kodiDir = kodiPath.slice(0, lastSlash + 1);
  const thumbName = path.posix.basename(String(imagePath).replace(/\\/g, '/'));
  return thumbName ? `${kodiDir}${thumbName}` : '';
}

function buildKodiStatusView(args, now = new Date()) {
  const manifest = loadManifest(args.manifest);
  const config = loadConfig(args.config, manifest);
  const rawState = loadState(args.state);
  pruneState(rawState);

  const date = formatLocalDateKey(now);
  const todayPlays = rawState.days && rawState.days[date] ? rawState.days[date].plays : [];
  const limit = effectiveLimitFor(config, now);
  const used = todayPlays.length;
  const bonusPlays = config.bonusPlays || 0;
  const regularRemaining = Math.max(0, limit - used);
  const totalRemaining = regularRemaining + bonusPlays;
  const totalSlots = Math.max(limit, used) + bonusPlays;

  const windowsEnforced = !!(config.playWindows && config.playWindows.enabled);
  const windowsToday = windowsEnforced ? effectiveWindowsFor(config, now) || [] : [];
  const inWindow = windowsEnforced ? isWithinPlayWindow(config, now) : true;

  const plays = todayPlays.map((play) => {
    const manifestItem = findItem(manifest, play.id);
    return {
      id: play.id,
      title: play.title || (manifestItem && manifestItem.title) || play.id,
      playedAt: play.playedAt || '',
      thumbPath: deriveKodiThumbPath(play, manifestItem),
    };
  });

  return {
    date,
    enabled: config.enabled,
    limit,
    used,
    bonusPlays,
    regularRemaining,
    totalRemaining,
    totalSlots,
    windowsEnforced,
    windowsToday,
    inWindow,
    plays,
  };
}

const ADMIN_BOOTSTRAP_PATH = path.join(__dirname, 'admin-bootstrap.min.css');
let adminBootstrapCssMemo;

function readAdminBootstrapCss() {
  if (adminBootstrapCssMemo !== undefined) return adminBootstrapCssMemo;
  try {
    adminBootstrapCssMemo = fs.readFileSync(ADMIN_BOOTSTRAP_PATH, 'utf8');
  } catch (err) {
    adminBootstrapCssMemo = null;
  }
  return adminBootstrapCssMemo;
}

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

async function handleAdminRequest(args, request, response, url) {
  const route = url.pathname;
  const method = request.method;

  if (method === 'GET' && route === '/admin/manifest.webmanifest') {
    sendManifest(response);
    return;
  }

  if (method === 'GET' && route.startsWith('/admin/icons/')) {
    const iconName = route.slice('/admin/icons/'.length);
    if (iconName.includes('/')) {
      sendText(response, 404, 'Icon not found');
      return;
    }
    sendIcon(response, iconName);
    return;
  }

  if (method === 'GET' && route === '/admin/vendor/bootstrap.min.css') {
    const css = readAdminBootstrapCss();
    if (!css) {
      sendText(response, 404, 'Missing middleware/admin-bootstrap.min.css');
      return;
    }
    response.writeHead(200, {
      'Content-Type': 'text/css; charset=utf-8',
      'Cache-Control': 'public, max-age=86400',
    });
    response.end(css);
    return;
  }

  if (method === 'GET' && route === '/admin') {
    sendHtml(response, 200, ADMIN_HTML);
    return;
  }

  if (method === 'GET' && route === '/admin/api/manifest') {
    const manifest = loadManifest(args.manifest);
    sendJson(response, 200, manifest);
    return;
  }

  if (method === 'GET' && route === '/admin/api/config') {
    const manifest = loadManifest(args.manifest);
    const config = loadConfig(args.config, manifest);
    sendJson(response, 200, config);
    return;
  }

  if ((method === 'PUT' || method === 'PATCH') && route === '/admin/api/config') {
    let body;
    try {
      body = await readJsonBody(request);
    } catch (error) {
      sendJson(response, 400, { error: error.message });
      return;
    }
    const result = await withWriteLock(async () => {
      const manifest = loadManifest(args.manifest);
      const current = loadConfig(args.config, manifest);
      const merged = method === 'PUT' ? body : deepMergeConfig(current, body);
      const next = normalizeConfig(merged);
      writeJson(args.config, next);
      return next;
    });
    sendJson(response, 200, result);
    return;
  }

  if (method === 'GET' && route === '/admin/api/state') {
    sendJson(response, 200, buildStateView(args));
    return;
  }

  if (method === 'POST' && route === '/admin/api/state/reset-today') {
    const result = await withWriteLock(async () => {
      const state = loadState(args.state);
      const today = todayKey();
      if (state.days && state.days[today]) state.days[today] = { plays: [] };
      pruneState(state);
      writeJson(args.state, state);
      return buildStateView(args);
    });
    sendJson(response, 200, result);
    return;
  }

  if (method === 'POST' && route === '/admin/api/state/grant-bonus') {
    let body = {};
    try {
      body = await readJsonBody(request);
    } catch (error) {
      sendJson(response, 400, { error: error.message });
      return;
    }
    const count = clampNonNegativeInt(body.count, 1) || 1;
    const result = await withWriteLock(async () => {
      const manifest = loadManifest(args.manifest);
      const config = loadConfig(args.config, manifest);
      config.bonusPlays = (config.bonusPlays || 0) + count;
      const next = normalizeConfig(config);
      writeJson(args.config, next);
      return next;
    });
    sendJson(response, 200, result);
    return;
  }

  sendJson(response, 404, { error: `Unknown admin route: ${method} ${route}` });
}

function deepMergeConfig(current, patch) {
  const out = { ...current };
  if (!patch || typeof patch !== 'object') return out;
  for (const [key, value] of Object.entries(patch)) {
    if (key === 'weekdayLimits' && value && typeof value === 'object') {
      out.weekdayLimits = { ...(current.weekdayLimits || {}) };
      for (const [d, v] of Object.entries(value)) out.weekdayLimits[d] = v;
    } else if (key === 'playWindows' && value && typeof value === 'object') {
      const cur = current.playWindows || defaultPlayWindows();
      const merged = { ...cur, ...value };
      merged.overrides = { ...(cur.overrides || defaultPlayWindows().overrides) };
      if (value.overrides && typeof value.overrides === 'object') {
        for (const [d, ov] of Object.entries(value.overrides)) merged.overrides[d] = ov;
      }
      out.playWindows = merged;
    } else if (key === 'items' && value && typeof value === 'object') {
      out.items = { ...(current.items || {}) };
      for (const [id, entry] of Object.entries(value)) {
        if (entry === null) {
          delete out.items[id];
        } else if (entry && typeof entry === 'object') {
          out.items[id] = { ...(current.items?.[id] || {}), ...entry };
        }
      }
    } else {
      out[key] = value;
    }
  }
  return out;
}

const ADMIN_HTML = `<!doctype html>
<html lang="en" data-bs-theme="light">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Offline Kidsflix Admin</title>
<link rel="manifest" href="/manifest.webmanifest" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
<meta name="apple-mobile-web-app-title" content="Kidsflix" />
<meta name="theme-color" content="#111827" />
<link rel="apple-touch-icon" href="/admin/icons/apple-touch-icon.png" />
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Ctext y='0.9em' font-size='56'%3E%F0%9F%8E%AC%3C/text%3E%3C/svg%3E" />
<link rel="stylesheet" href="/admin/vendor/bootstrap.min.css" />
<script>
(function(){
  try {
    var m = window.matchMedia('(prefers-color-scheme: dark)');
    function sync(){ document.documentElement.setAttribute('data-bs-theme', m.matches ? 'dark' : 'light'); }
    if (m.addEventListener) m.addEventListener('change', sync); else m.addListener(sync);
    sync();
  } catch (e) {}
})();
</script>
<style>
  main.admin-main { max-width: 880px; }
  .section-title { font-size: 0.75rem; letter-spacing: 0.04em; text-transform: uppercase; }
  .weekday-list {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }
  details.weekday-tile {
    border: 1px solid var(--bs-border-color);
    border-radius: 0.5rem;
    background: var(--bs-body-bg);
    overflow: hidden;
  }
  details.weekday-tile > summary.weekday-summary {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.45rem 0.6rem;
    cursor: pointer;
    list-style: none;
    user-select: none;
    -webkit-tap-highlight-color: transparent;
  }
  details.weekday-tile > summary.weekday-summary::-webkit-details-marker { display: none; }
  details.weekday-tile > summary.weekday-summary::marker { content: ''; }
  .weekday-summary-name {
    font-size: 0.7rem;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    font-weight: 600;
    color: var(--bs-secondary-color);
    flex: 0 0 auto;
  }
  .weekday-summary-value {
    flex: 1 1 auto;
    min-width: 0;
    text-align: right;
    font-size: 0.875rem;
  }
  .weekday-chevron {
    flex: 0 0 auto;
    font-size: 0.65rem;
    transition: transform 0.15s ease;
    opacity: 0.75;
  }
  details.weekday-tile[open] > summary.weekday-summary .weekday-chevron {
    transform: rotate(90deg);
  }
  .weekday-expanded {
    padding: 0 0.6rem 0.55rem;
    border-top: 1px solid var(--bs-border-color-translucent);
  }
  .weekday-touch {
    min-width: 2.25rem;
    min-height: 2.25rem;
    padding: 0;
    line-height: 1;
    font-size: 1rem;
    font-weight: 600;
  }
  .weekday-value { min-width: 2rem; text-align: center; font-weight: 600; font-size: 0.95rem; }
  .pill { display: inline-block; padding: 0.125rem 0.5rem; border-radius: 999px; font-size: 0.75rem; }
  .pill.ok { background: var(--bs-success-bg-subtle); color: var(--bs-success-text-emphasis); }
  .pill.bad { background: var(--bs-danger-bg-subtle); color: var(--bs-danger-text-emphasis); }
  .pill.warn { background: var(--bs-warning-bg-subtle); color: var(--bs-warning-text-emphasis); }
  .admin-toast { position: fixed; bottom: 1rem; left: 1rem; right: 1rem; max-width: 24rem; margin-left: auto; margin-right: auto; z-index: 1080; }
  .history-toggle { white-space: nowrap; }
  .history-day { text-align: center; white-space: nowrap; }
  .history-count { text-align: center; }
  .history-plays-row td { background: var(--bs-tertiary-bg); }
  .history-plays-wrap { padding: 0.125rem 0; }
  .catalog-switch { min-width: 3rem; }
  .play-item { font-size: 0.8125rem; padding: 0.25rem 0; border-bottom: 1px dashed var(--bs-border-color); word-break: break-word; overflow-wrap: anywhere; }
  .play-item:last-child { border-bottom: 0; }
  details.play-details > summary { list-style: none; }
  details.play-details > summary::-webkit-details-marker { display: none; }
  @media (min-width: 768px) {
    .weekday-touch {
      min-width: 2.4rem;
      min-height: 2.4rem;
      font-size: 1.05rem;
    }
  }
</style>
</head>
<body class="bg-body-tertiary">
<main class="container-fluid container-sm py-3 admin-main">
<h1 class="h4 mb-3">Offline Kidsflix Admin</h1>

<div class="card shadow-sm mb-3">
  <div class="card-body">
    <h2 class="section-title text-body-secondary mb-3">Status</h2>
    <div class="d-flex flex-wrap align-items-center gap-3">
      <div class="form-check form-switch mb-0 flex-grow-1" style="min-width:0" title="Master kill-switch">
        <input class="form-check-input" type="checkbox" role="switch" id="enabled" />
        <label class="form-check-label fw-semibold text-break" for="enabled" id="enabledLabel">Enabled</label>
      </div>
      <small class="text-body-secondary text-nowrap ms-sm-auto" id="lastUpdated"></small>
    </div>
  </div>
</div>

<div class="card shadow-sm mb-3">
  <div class="card-body">
    <h2 class="section-title text-body-secondary mb-3">Today</h2>
    <div class="d-flex flex-column flex-sm-row flex-wrap gap-3 align-items-stretch align-items-sm-center">
      <div class="flex-grow-1" style="min-width:0">
        <div class="text-break"><strong id="todayDate">—</strong> <span class="text-body-secondary" id="todayDow"></span></div>
        <div id="todayCounts" class="mt-1">—</div>
      </div>
      <div class="d-flex flex-wrap gap-2">
        <button type="button" class="btn btn-outline-secondary btn-sm" id="grantBonus">Grant +1 bonus</button>
        <button type="button" class="btn btn-outline-danger btn-sm" id="resetToday">Reset today</button>
      </div>
    </div>
    <div id="todayPlays" class="mt-3"></div>
  </div>
</div>

<div class="card shadow-sm mb-3">
  <div class="card-body">
    <h2 class="section-title text-body-secondary mb-3">Limits</h2>
    <div class="d-flex flex-column flex-md-row flex-wrap gap-3 align-items-stretch align-items-md-end mb-3">
      <div>
        <label class="form-label small text-body-secondary mb-1" for="dailyLimit">Daily limit</label>
        <div class="input-group input-group-sm" style="max-width:10rem">
          <button type="button" class="btn btn-outline-secondary" id="dailyLimitMinus" aria-label="Decrease daily limit">-</button>
          <input type="text" inputmode="numeric" class="form-control text-center" id="dailyLimit" readonly />
          <button type="button" class="btn btn-outline-secondary" id="dailyLimitPlus" aria-label="Increase daily limit">+</button>
        </div>
      </div>
      <div>
        <label class="form-label small text-body-secondary mb-1" for="bonusPlays">Bonus plays available</label>
        <div class="input-group input-group-sm" style="max-width:10rem">
          <button type="button" class="btn btn-outline-secondary" id="bonusPlaysMinus" aria-label="Decrease bonus plays">-</button>
          <input type="text" inputmode="numeric" class="form-control text-center" id="bonusPlays" readonly />
          <button type="button" class="btn btn-outline-secondary" id="bonusPlaysPlus" aria-label="Increase bonus plays">+</button>
        </div>
      </div>
      <button type="button" class="btn btn-primary btn-sm mt-1 mt-md-0" id="saveLimits">Save limits</button>
    </div>
    <div class="mb-3">
      <label class="form-label small text-body-secondary mb-1" for="dailyLimitImagePath">Daily limit media (Kodi path)</label>
      <input type="text" class="form-control form-control-sm" id="dailyLimitImagePath" autocomplete="off" spellcheck="false" placeholder="/storage/.config/scan-to-play/nijntje-static.mp4" />
      <p class="small text-body-secondary mb-0 mt-1">Image or video; shown when the daily limit is reached or when playback is outside allowed hours. Videos play once and exit to the Kodi home. Leave empty to disable.</p>
    </div>
    <p class="small text-body-secondary mb-1" id="weekdayHelp">Per weekday: tap a row to change the limit. <span class="text-nowrap">“Default” = use daily limit above.</span></p>
    <div class="weekday-list mt-1" id="weekdayGrid"></div>
  </div>
</div>

<div class="card shadow-sm mb-3">
  <div class="card-body">
    <h2 class="section-title text-body-secondary mb-3">Allowed hours</h2>
    <div class="d-flex flex-column flex-sm-row flex-wrap gap-2 align-items-stretch align-items-sm-center justify-content-between mb-2">
      <div class="form-check form-switch mb-0">
        <input class="form-check-input" type="checkbox" role="switch" id="pwEnabled" />
        <label class="form-check-label fw-semibold" for="pwEnabled">Enforce time windows</label>
      </div>
      <div class="form-check form-switch mb-0">
        <input class="form-check-input" type="checkbox" role="switch" id="pwPerDay" />
        <label class="form-check-label small" for="pwPerDay">Customize per day</label>
      </div>
    </div>
    <p class="small text-body-secondary mb-2" id="pwHelp">Weekdays = Mon–Fri, weekends = Sat–Sun. No overnight ranges (end must be after start the same day). Bonus plays bypass both limits and hours.</p>
    <div class="weekday-list mt-1" id="pwGrid"></div>
    <div class="text-end mt-2">
      <button type="button" class="btn btn-primary btn-sm" id="savePlayWindows">Save hours</button>
    </div>
  </div>
</div>

<div class="card shadow-sm mb-3">
  <div class="card-body">
    <h2 class="section-title text-body-secondary mb-3">History (last 7 days)</h2>
    <div class="table-responsive">
      <table class="table table-sm table-striped mb-0 align-middle" style="table-layout:fixed;width:100%">
        <thead><tr><th style="width:6.1rem">Date</th><th class="history-day" style="width:3.1rem">Day</th><th class="history-count" style="width:3rem">Plays</th><th style="width:4.5rem"></th></tr></thead>
        <tbody id="historyBody"></tbody>
      </table>
    </div>
  </div>
</div>

<div class="card shadow-sm mb-3">
  <div class="card-body">
    <h2 class="section-title text-body-secondary mb-3">Catalog</h2>
    <div class="table-responsive">
      <table class="table table-sm table-striped mb-0 align-middle">
        <colgroup>
          <col style="width:28%" />
          <col />
          <col class="catalog-switch" style="width:6.25rem" />
        </colgroup>
        <thead><tr><th scope="col">ID</th><th scope="col">Title</th><th scope="col" class="text-end text-nowrap">On</th></tr></thead>
        <tbody id="catalogBody"></tbody>
      </table>
    </div>
  </div>
</div>

<div class="alert admin-toast py-2 px-3 mb-0 shadow" id="toast" role="status" hidden></div>

<script>
(function(){
  var WEEKDAYS = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];
  var state = { config: null, manifest: null, view: null, dirty: false };

  function $(id){ return document.getElementById(id); }
  var weekdayGrid = $('weekdayGrid');
  var pwGrid = $('pwGrid');
  var pwDraft = null;
  var pwPerDayMode = false;

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function getPwFromConfig(c) {
    var base = { enabled: false, weekday: [], weekend: [], overrides: {} };
    for (var d = 0; d < 7; d++) base.overrides[d] = null;
    var p = c && c.playWindows;
    if (!p || typeof p !== 'object') return base;
    base.enabled = p.enabled === true;
    base.weekday = Array.isArray(p.weekday)
      ? p.weekday.map(function (w) {
          return { start: String(w.start), end: String(w.end) };
        })
      : [];
    base.weekend = Array.isArray(p.weekend)
      ? p.weekend.map(function (w) {
          return { start: String(w.start), end: String(w.end) };
        })
      : [];
    for (var d = 0; d < 7; d++) {
      var ov = p.overrides && (p.overrides[d] !== undefined ? p.overrides[d] : p.overrides[String(d)]);
      if (Array.isArray(ov)) {
        base.overrides[d] = ov.map(function (w) {
          return { start: String(w.start), end: String(w.end) };
        });
      } else {
        base.overrides[d] = null;
      }
    }
    return base;
  }

  function formatPwSummary(slots) {
    if (!slots || !slots.length) return 'No windows (blocked when enforced)';
    return slots
      .map(function (w) {
        return w.start + '\u2013' + w.end;
      })
      .join(' \u00b7 ');
  }

  function parseTimeMinutes(hm) {
    var t = String(hm || '')
      .trim()
      .replace(/\u200e|\u200f/g, '')
      .replace(/\s*:\s*/g, ':');
    var m = /^([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?$/.exec(t);
    if (!m) return null;
    var h = Number(m[1]);
    var mi = Number(m[2]);
    var sec = m[3] !== undefined ? Number(m[3]) : 0;
    if (!Number.isFinite(h) || !Number.isFinite(mi) || !Number.isFinite(sec)) return null;
    if (sec < 0 || sec > 59) return null;
    if (h < 0 || h > 24 || mi < 0 || mi > 59) return null;
    if (h === 24 && (mi !== 0 || sec !== 0)) return null;
    return h * 60 + mi;
  }

  function validateSlots(slots) {
    if (slots.length > 4) return 'At most 4 time windows.';
    for (var i = 0; i < slots.length; i++) {
      var s = parseTimeMinutes(slots[i].start);
      var e = parseTimeMinutes(slots[i].end);
      if (s == null || e == null) return 'Invalid time in window ' + (i + 1) + '.';
      if (e <= s) return 'Each window must end after it starts (window ' + (i + 1) + ').';
      if (e > 24 * 60) return 'End time cannot be after 24:00.';
    }
    return '';
  }

  function validatePwDraft() {
    if (!pwPerDayMode) {
      var a = validateSlots(pwDraft.weekday);
      if (a) return a;
      return validateSlots(pwDraft.weekend);
    }
    for (var d = 0; d < 7; d++) {
      if (pwDraft.overrides[d] !== null && pwDraft.overrides[d] !== undefined) {
        var err = validateSlots(pwDraft.overrides[d]);
        if (err) return WEEKDAYS[d] + ': ' + err;
      }
    }
    return '';
  }

  /** Coerce input type=time values (e.g. 06:30:00, odd spacing) to HH:MM for validation. */
  function normalizeCollectedTime(raw) {
    var t = String(raw || '')
      .trim()
      .replace(/\u200e|\u200f/g, '')
      .replace(/\s*:\s*/g, ':');
    var m = /^([0-9]{1,2}):([0-9]{2})(?::[0-9]{2})?$/.exec(t);
    if (!m) return '';
    var h = Number(m[1]);
    var mi = Number(m[2]);
    if (!Number.isFinite(h) || !Number.isFinite(mi)) return '';
    if (h === 24) return mi === 0 ? '24:00' : '';
    if (h < 0 || h > 23 || mi < 0 || mi > 59) return '';
    return String(h).padStart(2, '0') + ':' + String(mi).padStart(2, '0');
  }

  function collectSlots(holder) {
    var rows = holder.querySelectorAll('.pw-slot-row');
    var out = [];
    for (var i = 0; i < rows.length; i++) {
      var s = rows[i].querySelector('.pw-start');
      var e = rows[i].querySelector('.pw-end');
      if (!s || !e) continue;
      var rawS = String(s.value || '').trim();
      var rawE = String(e.value || '').trim();
      if (!rawS && !rawE) continue;
      var ns = normalizeCollectedTime(rawS);
      var ne = normalizeCollectedTime(rawE);
      if (!ns || !ne) {
        return { slots: out, error: 'Use valid HH:MM times in all non-empty windows.' };
      }
      out.push({ start: ns, end: ne });
    }
    return { slots: out, error: '' };
  }

  function syncAllFromDom() {
    if (!pwGrid) return;
    pwDraft.enabled = $('pwEnabled').checked;
    var err = '';
    if (!pwPerDayMode) {
      var h1 = pwGrid.querySelector('.pw-slot-list[data-pw-group="weekday"]');
      var h2 = pwGrid.querySelector('.pw-slot-list[data-pw-group="weekend"]');
      if (h1) {
        var weekdayRes = collectSlots(h1);
        pwDraft.weekday = weekdayRes.slots;
        if (!err && weekdayRes.error) err = 'Weekdays: ' + weekdayRes.error;
      }
      if (h2) {
        var weekendRes = collectSlots(h2);
        pwDraft.weekend = weekendRes.slots;
        if (!err && weekendRes.error) err = 'Weekends: ' + weekendRes.error;
      }
    } else {
      for (var d = 0; d < 7; d++) {
        var h = pwGrid.querySelector('.pw-slot-list[data-pw-dow="' + d + '"]');
        if (h) {
          var dayRes = collectSlots(h);
          pwDraft.overrides[d] = dayRes.slots;
          if (!err && dayRes.error) err = WEEKDAYS[d] + ': ' + dayRes.error;
        }
      }
    }
    return err;
  }

  function buildSlotRow(start, end) {
    var row = document.createElement('div');
    row.className = 'pw-slot-row d-flex flex-wrap align-items-center gap-2 py-1';
    var inpS = document.createElement('input');
    inpS.type = 'time';
    inpS.className = 'form-control form-control-sm pw-start';
    inpS.style.maxWidth = '7.5rem';
    inpS.step = 60;
    inpS.value = start || '06:00';
    var dash = document.createElement('span');
    dash.className = 'text-body-secondary';
    dash.textContent = '\u2013';
    var inpE = document.createElement('input');
    inpE.type = 'time';
    inpE.className = 'form-control form-control-sm pw-end';
    inpE.style.maxWidth = '7.5rem';
    inpE.step = 60;
    inpE.value = end || '07:00';
    var rm = document.createElement('button');
    rm.type = 'button';
    rm.className = 'btn btn-outline-danger btn-sm px-2';
    rm.dataset.pwRemove = '1';
    rm.setAttribute('aria-label', 'Remove slot');
    rm.textContent = '\u2715';
    row.appendChild(inpS);
    row.appendChild(dash);
    row.appendChild(inpE);
    row.appendChild(rm);
    return row;
  }

  function cloneSlots(slots) {
    return (slots || []).map(function (w) {
      return { start: String(w.start), end: String(w.end) };
    });
  }

  function buildGroupTile(groupKey, title) {
    var slots = pwDraft[groupKey] || [];
    var wrap = document.createElement('details');
    wrap.className = 'weekday-tile';
    wrap.dataset.pwGroupTile = groupKey;
    var sum = document.createElement('summary');
    sum.className = 'weekday-summary';
    sum.innerHTML =
      '<span class="weekday-summary-name">' +
      escapeHtml(title) +
      '</span>' +
      '<span class="weekday-summary-value text-body-secondary">' +
      escapeHtml(formatPwSummary(slots)) +
      '</span>' +
      '<span class="weekday-chevron" aria-hidden="true">\u25b8</span>';
    var exp = document.createElement('div');
    exp.className = 'weekday-expanded';
    var holder = document.createElement('div');
    holder.className = 'pw-slot-list';
    holder.dataset.pwGroup = groupKey;
    slots.forEach(function (slot) {
      holder.appendChild(buildSlotRow(slot.start, slot.end));
    });
    exp.appendChild(holder);
    var addBtn = document.createElement('button');
    addBtn.type = 'button';
    addBtn.className = 'btn btn-outline-secondary btn-sm mt-1';
    addBtn.textContent = '+ Add slot';
    addBtn.dataset.pwAdd = groupKey;
    exp.appendChild(addBtn);
    wrap.appendChild(sum);
    wrap.appendChild(exp);
    return wrap;
  }

  function presetSlotsForDow(d) {
    return d === 0 || d === 6 ? pwDraft.weekend : pwDraft.weekday;
  }

  function buildDayTile(d) {
    var ovr = pwDraft.overrides[d];
    var isPreset = ovr === null || ovr === undefined;
    var preset = presetSlotsForDow(d);
    var summarySlots = isPreset ? preset : ovr;
    var wrap = document.createElement('details');
    wrap.className = 'weekday-tile';
    wrap.dataset.pwDowTile = String(d);
    var sum = document.createElement('summary');
    sum.className = 'weekday-summary';
    var presetLabel = d === 0 || d === 6 ? 'weekend' : 'weekday';
    sum.innerHTML =
      '<span class="weekday-summary-name">' +
      escapeHtml(WEEKDAYS[d]) +
      '</span>' +
      '<span class="weekday-summary-value text-body-secondary">' +
      escapeHtml(formatPwSummary(summarySlots) + (isPreset ? ' \u00b7 preset' : '')) +
      '</span>' +
      '<span class="weekday-chevron" aria-hidden="true">\u25b8</span>';
    var exp = document.createElement('div');
    exp.className = 'weekday-expanded';
    if (isPreset) {
      var p = document.createElement('p');
      p.className = 'small text-body-secondary mb-2';
      p.textContent = 'Uses shared ' + presetLabel + ' hours above.';
      exp.appendChild(p);
      var edit = document.createElement('button');
      edit.type = 'button';
      edit.className = 'btn btn-outline-primary btn-sm';
      edit.textContent = 'Edit this day';
      edit.dataset.pwEditDay = String(d);
      exp.appendChild(edit);
    } else {
      var holder = document.createElement('div');
      holder.className = 'pw-slot-list';
      holder.dataset.pwDow = String(d);
      ovr.forEach(function (slot) {
        holder.appendChild(buildSlotRow(slot.start, slot.end));
      });
      exp.appendChild(holder);
      var addBtn = document.createElement('button');
      addBtn.type = 'button';
      addBtn.className = 'btn btn-outline-secondary btn-sm mt-1';
      addBtn.textContent = '+ Add slot';
      addBtn.dataset.pwAddDay = String(d);
      exp.appendChild(addBtn);
      var usePreset = document.createElement('button');
      usePreset.type = 'button';
      usePreset.className = 'btn btn-link btn-sm py-0 px-1 small lh-1';
      usePreset.textContent = 'Use preset';
      usePreset.dataset.pwPresetDay = String(d);
      exp.appendChild(usePreset);
    }
    wrap.appendChild(sum);
    wrap.appendChild(exp);
    return wrap;
  }

  function renderPwGridInner() {
    if (!pwGrid) return;
    pwGrid.innerHTML = '';
    if (pwPerDayMode) {
      for (var d = 0; d < 7; d++) {
        pwGrid.appendChild(buildDayTile(d));
      }
    } else {
      pwGrid.appendChild(buildGroupTile('weekday', 'Weekdays'));
      pwGrid.appendChild(buildGroupTile('weekend', 'Weekends'));
    }
  }

  function openPwTile(selector) {
    var tile = pwGrid && pwGrid.querySelector(selector);
    if (tile) tile.open = true;
  }

  function renderPlayWindows() {
    if (!pwGrid || !$('pwEnabled')) return;
    pwDraft = getPwFromConfig(state.config);
    pwPerDayMode = false;
    for (var d = 0; d < 7; d++) {
      if (pwDraft.overrides[d] !== null && pwDraft.overrides[d] !== undefined) {
        pwPerDayMode = true;
        break;
      }
    }
    $('pwEnabled').checked = pwDraft.enabled;
    $('pwPerDay').checked = pwPerDayMode;
    renderPwGridInner();
  }

  function api(method, path, body){
    var opts = { method: method, headers: { 'Content-Type': 'application/json' } };
    if (body !== undefined) opts.body = JSON.stringify(body);
    return fetch(path, opts).then(function(r){
      return r.json().then(function(j){
        if (!r.ok) throw new Error(j && j.error ? j.error : 'HTTP ' + r.status);
        return j;
      });
    });
  }

  function toast(msg, isError){
    var el = $('toast');
    el.textContent = msg;
    el.className = 'alert admin-toast py-2 px-3 mb-0 shadow ' + (isError ? 'alert-danger' : 'alert-success');
    el.hidden = false;
    setTimeout(function(){ el.hidden = true; }, 2400);
  }

  function renderConfig(){
    var c = state.config;
    $('enabled').checked = !!c.enabled;
    $('enabledLabel').textContent = c.enabled ? 'Enabled' : 'DISABLED (kill-switch on)';
    $('dailyLimit').value = c.dailyLimit;
    $('bonusPlays').value = c.bonusPlays || 0;
    $('dailyLimitImagePath').value = c.dailyLimitImagePath != null ? String(c.dailyLimitImagePath) : '';

    weekdayGrid.innerHTML = '';
    for (var d = 0; d < 7; d++) {
      var v = c.weekdayLimits ? c.weekdayLimits[d] : null;
      var normalized = (v === null || v === undefined) ? '' : String(Math.max(0, Number(v) || 0));
      var wrap = document.createElement('details');
      wrap.className = 'weekday-tile';
      wrap.dataset.dow = String(d);
      wrap.dataset.value = normalized;
      wrap.innerHTML =
        '<summary class="weekday-summary">' +
          '<span class="weekday-summary-name">' + WEEKDAYS[d] + '</span>' +
          '<span class="weekday-summary-value text-body-secondary" data-role="summary-value"></span>' +
          '<span class="weekday-chevron" aria-hidden="true">\u25b8</span>' +
        '</summary>' +
        '<div class="weekday-expanded">' +
          '<div class="d-flex align-items-center justify-content-center gap-1 py-1">' +
            '<button type="button" class="btn btn-outline-secondary weekday-touch" data-action="minus" aria-label="Decrease ' + WEEKDAYS[d] + ' limit">\u2212</button>' +
            '<div class="weekday-value" data-role="value"></div>' +
            '<button type="button" class="btn btn-outline-secondary weekday-touch" data-action="plus" aria-label="Increase ' + WEEKDAYS[d] + ' limit">+</button>' +
          '</div>' +
          '<div class="text-center pb-1">' +
            '<button type="button" class="btn btn-link btn-sm py-0 px-1 small lh-1" data-action="clear">Use daily default</button>' +
          '</div>' +
        '</div>';
      weekdayGrid.appendChild(wrap);
      renderWeekdayStepperValue(wrap, c.dailyLimit);
    }
    renderPlayWindows();
  }

  function getNonNegativeInt(id){
    var n = Number($(id).value);
    if (!Number.isFinite(n) || n < 0) return 0;
    return Math.floor(n);
  }

  function setNonNegativeInt(id, next){
    var n = Number(next);
    if (!Number.isFinite(n) || n < 0) n = 0;
    $(id).value = String(Math.floor(n));
  }

  function bindStepper(minusId, inputId, plusId, afterChange){
    $(minusId).addEventListener('click', function(){
      setNonNegativeInt(inputId, getNonNegativeInt(inputId) - 1);
      if (afterChange) afterChange();
    });
    $(plusId).addEventListener('click', function(){
      setNonNegativeInt(inputId, getNonNegativeInt(inputId) + 1);
      if (afterChange) afterChange();
    });
  }

  function renderWeekdayStepperValue(node, dailyLimit){
    var raw = node.dataset.value;
    var text;
    var isDefault = raw === '' || raw === undefined;
    if (isDefault) text = 'Daily (' + dailyLimit + ')';
    else text = raw;
    var el = node.querySelector('[data-role="value"]');
    if (el) {
      el.textContent = text;
      if (isDefault) el.classList.add('text-body-secondary');
      else el.classList.remove('text-body-secondary');
    }
    var sum = node.querySelector('[data-role="summary-value"]');
    if (sum) {
      sum.textContent = text;
      sum.classList.toggle('text-body-secondary', isDefault);
      sum.classList.toggle('fw-semibold', !isDefault);
    }
  }

  function refreshWeekdayLabelsFromDailyInput(){
    var dl = getNonNegativeInt('dailyLimit');
    weekdayGrid.querySelectorAll('.weekday-tile').forEach(function(node){
      renderWeekdayStepperValue(node, dl);
    });
  }

  weekdayGrid.addEventListener('click', function(ev){
    var btn = ev.target && ev.target.closest && ev.target.closest('button[data-action]');
    if (!btn || !weekdayGrid.contains(btn)) return;
    var node = btn.closest('.weekday-tile');
    if (!node) return;
    ev.preventDefault();
    var dailyLimit = getNonNegativeInt('dailyLimit');
    var current = node.dataset.value === '' ? null : Number(node.dataset.value);
    var action = btn.dataset.action;
    if (action === 'clear') {
      node.dataset.value = '';
    } else if (action === 'minus') {
      var baseMinus = current === null ? dailyLimit : current;
      node.dataset.value = String(Math.max(0, Math.floor(baseMinus) - 1));
    } else if (action === 'plus') {
      var basePlus = current === null ? dailyLimit : current;
      node.dataset.value = String(Math.max(0, Math.floor(basePlus) + 1));
    }
    renderWeekdayStepperValue(node, dailyLimit);
  });

  function truncateId(id, maxChars){
    var s = String(id || '');
    var m = maxChars || 16;
    if (s.length <= m) return s;
    return s.slice(0, m) + '...';
  }

  function renderCatalog(){
    var body = $('catalogBody');
    body.innerHTML = '';
    var items = (state.manifest && state.manifest.items) || [];
    items.forEach(function(item, idx){
      var tr = document.createElement('tr');
      var disabled = !!(state.config.items && state.config.items[item.id] && state.config.items[item.id].disabled);
      var swId = 'cat-sw-' + idx;
      tr.innerHTML =
        '<td><code class="small text-nowrap" title="' + escapeHtml(item.id) + '">' + escapeHtml(truncateId(item.id, 16)) + '</code></td>' +
        '<td class="text-break">' + escapeHtml(item.title || '') + '</td>' +
        '<td class="text-end align-middle"></td>';
      var wrap = document.createElement('div');
      wrap.className = 'form-check form-switch d-inline-flex justify-content-end mb-0';
      var cb = document.createElement('input');
      cb.className = 'form-check-input';
      cb.type = 'checkbox';
      cb.role = 'switch';
      cb.id = swId;
      cb.checked = !disabled;
      cb.setAttribute('aria-label', 'Enable ' + (item.title || item.id));
      cb.addEventListener('change', function(){
        var patch = { items: {} };
        patch.items[item.id] = { disabled: !cb.checked };
        api('PATCH', '/admin/api/config', patch).then(function(c){
          state.config = c;
          toast('Saved');
        }).catch(function(err){
          cb.checked = !cb.checked;
          toast(err.message, true);
        });
      });
      wrap.appendChild(cb);
      tr.lastChild.appendChild(wrap);
      body.appendChild(tr);
    });
  }

  function renderTodayPanel(v){
    var t = v.today;
    $('todayDate').textContent = t.date;
    $('todayDow').textContent = '(' + t.dayName + ')';
    var pillCls = t.used >= t.limit ? (t.bonusPlays > 0 ? 'pill warn' : 'pill bad') : 'pill ok';
    var hoursPill =
      t.windowsEnforced && t.inWindow === false ? ' <span class="pill warn">Outside hours</span>' : '';
    $('todayCounts').innerHTML =
      '<span class="' + pillCls + '">' + t.used + ' / ' + t.limit + '</span>' +
      ' <span class="text-body-secondary">used today</span>' +
      ' <span class="text-body-secondary">&middot;</span> <strong>' + t.bonusPlays + '</strong> <span class="text-body-secondary">bonus available</span>' +
      hoursPill;

    var plays = $('todayPlays');
    plays.innerHTML = '';
    if (!t.plays.length) {
      plays.innerHTML = '<div class="text-body-secondary small">No plays yet today.</div>';
    } else {
      t.plays.forEach(function(p){
        var div = document.createElement('div');
        div.className = 'play-item';
        div.innerHTML = '<strong>' + escapeHtml(p.title || p.id) + '</strong> <span class="text-body-secondary">' + escapeHtml(p.playedAt || '') + '</span>';
        plays.appendChild(div);
      });
    }
  }

  function renderHistoryPanel(v){
    var body = $('historyBody');
    var openDates = new Set();
    body.querySelectorAll('tr[data-date] button[aria-expanded="true"]').forEach(function(btn){
      var tr = btn.closest('tr[data-date]');
      if (tr && tr.dataset.date) openDates.add(tr.dataset.date);
    });
    body.innerHTML = '';
    v.history.forEach(function(day){
      var tr = document.createElement('tr');
      tr.dataset.date = day.date;
      var rowId = 'history-row-' + escapeHtml(day.date).replace(/[^a-zA-Z0-9_-]/g, '-');
      var hasPlays = day.plays && day.plays.length;
      tr.innerHTML =
        '<td class="text-nowrap small">' +
        escapeHtml(day.date) +
        '</td>' +
        '<td class="small history-day">' +
        escapeHtml((day.dayName || '').slice(0, 3)) +
        '</td>' +
        '<td class="small history-count">' +
        day.count +
        '</td>' +
        '<td class="text-end">' +
        (hasPlays
          ? '<button type="button" class="btn btn-outline-secondary btn-sm history-toggle" data-row-id="' +
            rowId +
            '" aria-expanded="false">Show</button>'
          : '') +
        '</td>';
      body.appendChild(tr);

      if (hasPlays) {
        var detailRow = document.createElement('tr');
        detailRow.className = 'history-plays-row d-none';
        detailRow.id = rowId;
        detailRow.innerHTML =
          '<td colspan="4">' +
          '<div class="history-plays-wrap">' +
          day.plays
            .map(function(p){
              return (
                '<div class="play-item"><strong>' +
                escapeHtml(p.title || p.id) +
                '</strong> <span class="text-body-secondary">' +
                escapeHtml(p.playedAt || '') +
                '</span></div>'
              );
            })
            .join('') +
          '</div>' +
          '</td>';
        body.appendChild(detailRow);

        var toggle = tr.querySelector('button[data-row-id]');
        if (toggle) {
          toggle.addEventListener('click', function(){
            var expanded = toggle.getAttribute('aria-expanded') === 'true';
            var nextExpanded = !expanded;
            toggle.setAttribute('aria-expanded', String(nextExpanded));
            toggle.textContent = nextExpanded ? 'Hide' : 'Show';
            detailRow.classList.toggle('d-none', !nextExpanded);
          });
        }
      }
      if (openDates.has(day.date)) {
        var existingToggle = tr.querySelector('button[data-row-id]');
        var existingDetail = body.querySelector('#' + rowId);
        if (existingToggle && existingDetail) {
          existingToggle.setAttribute('aria-expanded', 'true');
          existingToggle.textContent = 'Hide';
          existingDetail.classList.remove('d-none');
        }
      }
    });
  }

  function renderView(){
    var v = state.view;
    if (!v) return;
    renderTodayPanel(v);
    renderHistoryPanel(v);
    $('lastUpdated').textContent = 'updated ' + new Date().toLocaleTimeString();
  }

  function refreshAll(){
    return Promise.all([
      api('GET', '/admin/api/manifest'),
      api('GET', '/admin/api/config'),
      api('GET', '/admin/api/state'),
    ]).then(function(parts){
      state.manifest = parts[0];
      state.config = parts[1];
      state.view = parts[2];
      renderConfig();
      renderCatalog();
      renderView();
    }).catch(function(err){ toast(err.message, true); });
  }

  function refreshView(){
    return api('GET', '/admin/api/state').then(function(v){
      state.view = v;
      renderView();
    }).catch(function(){ /* silent on poll */ });
  }

  $('enabled').addEventListener('change', function(){
    var on = $('enabled').checked;
    api('PATCH', '/admin/api/config', { enabled: on }).then(function(c){
      state.config = c;
      $('enabledLabel').textContent = c.enabled ? 'Enabled' : 'DISABLED (kill-switch on)';
      toast(on ? 'Enabled' : 'Disabled');
      refreshView();
    }).catch(function(err){
      $('enabled').checked = !on;
      toast(err.message, true);
    });
  });

  $('saveLimits').addEventListener('click', function(){
    var patch = {
      dailyLimit: getNonNegativeInt('dailyLimit'),
      bonusPlays: getNonNegativeInt('bonusPlays'),
      dailyLimitImagePath: $('dailyLimitImagePath').value.trim(),
      weekdayLimits: {},
    };
    document.querySelectorAll('#weekdayGrid .weekday-tile').forEach(function(item){
      var d = item.dataset.dow;
      var raw = item.dataset.value;
      patch.weekdayLimits[d] = raw === '' ? null : Number(raw);
    });
    api('PATCH', '/admin/api/config', patch).then(function(c){
      state.config = c;
      renderConfig();
      toast('Saved');
      refreshView();
    }).catch(function(err){ toast(err.message, true); });
  });

  $('grantBonus').addEventListener('click', function(){
    api('POST', '/admin/api/state/grant-bonus', { count: 1 }).then(function(c){
      state.config = c;
      renderConfig();
      toast('+1 bonus');
      refreshView();
    }).catch(function(err){ toast(err.message, true); });
  });

  $('resetToday').addEventListener('click', function(){
    if (!confirm("Reset today's play count to 0?")) return;
    api('POST', '/admin/api/state/reset-today').then(function(v){
      state.view = v;
      renderView();
      toast('Today reset');
    }).catch(function(err){ toast(err.message, true); });
  });

  if (pwGrid) {
    pwGrid.addEventListener('click', function (ev) {
      var addGroup = ev.target.closest && ev.target.closest('[data-pw-add]');
      if (addGroup && pwGrid.contains(addGroup)) {
        ev.preventDefault();
        syncAllFromDom();
        var gk = addGroup.dataset.pwAdd;
        if (gk !== 'weekday' && gk !== 'weekend') return;
        if (pwDraft[gk].length >= 4) return;
        pwDraft[gk].push({ start: '06:00', end: '07:00' });
        renderPwGridInner();
        openPwTile('.weekday-tile[data-pw-group-tile="' + gk + '"]');
        return;
      }
      var addDay = ev.target.closest && ev.target.closest('[data-pw-add-day]');
      if (addDay && pwGrid.contains(addDay)) {
        ev.preventDefault();
        syncAllFromDom();
        var dAdd = Number(addDay.dataset.pwAddDay);
        if (!Number.isFinite(dAdd) || dAdd < 0 || dAdd > 6) return;
        var arr = pwDraft.overrides[dAdd];
        if (!Array.isArray(arr) || arr.length >= 4) return;
        arr.push({ start: '06:00', end: '07:00' });
        renderPwGridInner();
        openPwTile('.weekday-tile[data-pw-dow-tile="' + dAdd + '"]');
        return;
      }
      var editDay = ev.target.closest && ev.target.closest('[data-pw-edit-day]');
      if (editDay && pwGrid.contains(editDay)) {
        ev.preventDefault();
        syncAllFromDom();
        var dEd = Number(editDay.dataset.pwEditDay);
        if (!Number.isFinite(dEd) || dEd < 0 || dEd > 6) return;
        pwDraft.overrides[dEd] = cloneSlots(presetSlotsForDow(dEd));
        renderPwGridInner();
        openPwTile('.weekday-tile[data-pw-dow-tile="' + dEd + '"]');
        return;
      }
      var presetDay = ev.target.closest && ev.target.closest('[data-pw-preset-day]');
      if (presetDay && pwGrid.contains(presetDay)) {
        ev.preventDefault();
        syncAllFromDom();
        var dPr = Number(presetDay.dataset.pwPresetDay);
        if (!Number.isFinite(dPr) || dPr < 0 || dPr > 6) return;
        pwDraft.overrides[dPr] = null;
        renderPwGridInner();
        openPwTile('.weekday-tile[data-pw-dow-tile="' + dPr + '"]');
        return;
      }
      var rm = ev.target.closest && ev.target.closest('[data-pw-remove]');
      if (rm && pwGrid.contains(rm)) {
        ev.preventDefault();
        var row = rm.closest('.pw-slot-row');
        if (row && row.parentNode) row.parentNode.removeChild(row);
        syncAllFromDom();
      }
    });
  }

  if ($('pwPerDay')) {
    $('pwPerDay').addEventListener('change', function () {
      if (!$('pwPerDay').checked) {
        syncAllFromDom();
        for (var d = 0; d < 7; d++) pwDraft.overrides[d] = null;
        pwPerDayMode = false;
      } else {
        pwPerDayMode = true;
      }
      renderPwGridInner();
    });
  }

  if ($('savePlayWindows')) {
    $('savePlayWindows').addEventListener('click', function () {
      pwDraft.enabled = $('pwEnabled').checked;
      pwPerDayMode = $('pwPerDay').checked;
      var syncErr = syncAllFromDom();
      if (syncErr) {
        toast(syncErr, true);
        return;
      }
      var err = validatePwDraft();
      if (err) {
        toast(err, true);
        return;
      }
      var overrides = {};
      for (var d = 0; d < 7; d++) {
        overrides[d] = pwPerDayMode ? pwDraft.overrides[d] : null;
      }
      api('PATCH', '/admin/api/config', {
        playWindows: {
          enabled: pwDraft.enabled,
          weekday: pwDraft.weekday,
          weekend: pwDraft.weekend,
          overrides: overrides,
        },
      })
        .then(function (c) {
          state.config = c;
          renderPlayWindows();
          toast('Hours saved');
          refreshView();
        })
        .catch(function (e) {
          toast(e.message, true);
        });
    });
  }

  bindStepper('dailyLimitMinus', 'dailyLimit', 'dailyLimitPlus', refreshWeekdayLabelsFromDailyInput);
  bindStepper('bonusPlaysMinus', 'bonusPlays', 'bonusPlaysPlus');
  refreshAll();
  setInterval(refreshView, 3000);
})();
</script>
</body>
</html>
`;

function listenOnHttp(args) {
  const server = http.createServer((request, response) => {
    const url = new URL(request.url, `http://${request.headers.host || 'localhost'}`);

    if (request.method === 'GET' && url.pathname === '/') {
      response.writeHead(302, { Location: '/admin' });
      response.end();
      return;
    }

    if (request.method === 'GET' && url.pathname === '/manifest.webmanifest') {
      sendManifest(response);
      return;
    }

    if (request.method === 'GET' && url.pathname === '/health') {
      sendText(response, 200, 'ok');
      return;
    }

    if (request.method === 'GET' && url.pathname === '/api/kodi-status') {
      try {
        sendJson(response, 200, buildKodiStatusView(args));
      } catch (error) {
        sendJson(response, 500, { error: error.message });
      }
      return;
    }

    if (url.pathname === '/admin' || url.pathname.startsWith('/admin/')) {
      handleAdminRequest(args, request, response, url).catch((error) => {
        console.error(error.stack || error.message);
        sendJson(response, 500, { error: error.message });
      });
      return;
    }

    if (request.method !== 'GET' || !url.pathname.startsWith('/play/')) {
      sendText(response, 404, 'Not found. Use /play/<media-id> or /admin.');
      return;
    }

    const id = decodeURIComponent(url.pathname.slice('/play/'.length)).trim();
    if (!id) {
      sendText(response, 400, 'Missing media ID.');
      return;
    }

    playId(args, id)
      .then((result) => {
        if (result.ok) {
          sendText(response, 200, `Playing ${id}`);
          return;
        }
        if (result.reason === 'unknown-id') {
          sendText(response, 404, `Unknown media ID: ${id}`);
          return;
        }
        if (result.reason === 'disabled') {
          sendText(response, 503, 'Playback disabled (kill-switch).');
          return;
        }
        if (result.reason === 'item-disabled') {
          sendText(response, 423, `Item ${id} is disabled.`);
          return;
        }
        if (result.reason === 'daily-limit') {
          sendText(response, 429, 'Daily play limit reached.');
          return;
        }
        if (result.reason === 'out-of-hours') {
          sendText(response, 429, 'Outside allowed play hours.');
          return;
        }
        sendText(response, 400, `Rejected ${id}`);
      })
      .catch((error) => {
        console.error(error.stack || error.message);
        sendText(response, 500, error.message);
      });
  });

  server.listen(args.httpPort, args.httpHost, () => {
    console.log(
      `Listening on http://${args.httpHost}:${args.httpPort}  (play=/play/<id>, admin=/admin)`
    );
  });
}

async function main() {
  const args = parseArgs(process.argv);
  if (args.command === 'play') {
    if (!args.id) throw new Error('Usage: scan-to-play.js play <media-id>');
    await playId(args, args.id);
    return;
  }
  if (args.command === 'daemon') {
    if (args.scannerSocket && args.scannerDevice) {
      console.error('Both --scanner-socket and --scanner-device set; using --scanner-socket only.');
    }
    if (args.scannerSocket) listenOnScannerSocket(args);
    else if (args.scannerDevice) listenOnKeyboard(args);
    else listenOnStdin(args);
    return;
  }
  if (args.command === 'server') {
    listenOnHttp(args);
    return;
  }
  if (args.command === 'both') {
    listenOnHttp(args);
    if (args.scannerSocket && args.scannerDevice) {
      console.error('Both --scanner-socket and --scanner-device set; using --scanner-socket only.');
    }
    if (args.scannerSocket) listenOnScannerSocket(args);
    else if (args.scannerDevice) listenOnKeyboard(args);
    else listenOnStdin(args);
    return;
  }
  throw new Error(`Unknown command: ${args.command}`);
}

if (require.main === module) {
  main().catch((error) => {
    console.error(error.stack || error.message);
    process.exit(1);
  });
}

module.exports = {
  deriveKodiThumbPath,
  buildKodiStatusView,
};
