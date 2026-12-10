'use strict';
// Hair Swap — Electron main process. Starts the Python engine in the background and talks to it over
// stdin/stdout (JSON lines). No network ports are opened; everything stays on this machine.
const { app, BrowserWindow, ipcMain, dialog, shell, protocol, net, nativeImage, nativeTheme } = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { spawn } = require('node:child_process');
const readline = require('node:readline');
const { pathToFileURL } = require('node:url');

// Two layouts:
//  - bundled (release build): Python runtime, engine and models live inside the .app (Contents/Resources).
//  - linked (setup.sh / dev): engine, models and .venv live in the source checkout; root.json points there.
function resolveLayout() {
  const res = process.resourcesPath;
  if (app.isPackaged && fs.existsSync(path.join(res, 'engine', 'server.py'))) {
    return {
      bundled: true,
      root: res,
      python: path.join(res, 'python', 'bin', 'python3.12'),
      results: path.join(app.getPath('pictures'), 'Hair Swap'),
      log: path.join(app.getPath('logs'), 'engine.log'),
    };
  }
  let root = process.env.HAIRSWAP_ROOT || null;
  if (!root) {
    try {
      const r = JSON.parse(fs.readFileSync(path.join(__dirname, 'root.json'), 'utf8')).root; // baked in at package time
      if (r && fs.existsSync(r)) root = r;
    } catch { /* dev mode */ }
  }
  root = root || path.resolve(__dirname, '..');
  return {
    bundled: false,
    root,
    python: path.join(root, '.venv', 'bin', 'python'),
    results: path.join(root, 'results'),
    log: path.join(root, 'results', 'engine.log'),
  };
}

const LAYOUT = resolveLayout();
// Test override: HAIRSWAP_DATA=/some/dir keeps results, log and Electron profile under one folder.
if (process.env.HAIRSWAP_DATA) {
  const d = path.resolve(process.env.HAIRSWAP_DATA);
  app.setPath('userData', path.join(d, 'userData'));
  LAYOUT.results = path.join(d, 'results');
  LAYOUT.log = path.join(d, 'engine.log');
}
const ROOT = LAYOUT.root;
const RESULTS = LAYOUT.results;
const IMAGE_EXT = new Set(['.jpg', '.jpeg', '.png', '.webp', '.bmp']);

protocol.registerSchemesAsPrivileged([
  { scheme: 'hsimg', privileges: { standard: true, secure: true, supportFetchAPI: true } },
]);

// ---------------------------------------------------------------- engine
class Engine {
  constructor(onStatus) {
    this.onStatus = onStatus;
    this.proc = null;
    this.status = 'stopped';
    this.pending = new Map();
    this.nextId = 1;
    this.quitting = false;
  }

  setStatus(status, detail) {
    this.status = status;
    this.detail = detail || '';
    this.onStatus(status, this.detail);
  }

  start() {
    const py = LAYOUT.python;
    const server = path.join(ROOT, 'engine', 'server.py');
    if (!fs.existsSync(py) || !fs.existsSync(server)) {
      this.setStatus('error', LAYOUT.bundled
        ? 'The app is incomplete (engine missing). Download it again.'
        : `Engine not found in ${ROOT}. Was the hair_swap folder moved? Run setup.sh again.`);
      return;
    }
    fs.mkdirSync(RESULTS, { recursive: true });
    fs.mkdirSync(path.dirname(LAYOUT.log), { recursive: true });
    const log = fs.createWriteStream(LAYOUT.log, { flags: 'w' });
    this.setStatus('starting');
    // -I: ignore the user's PYTHON* env vars and user site-packages; -B: never write .pyc (keeps the bundle sealed)
    this.proc = spawn(py, ['-I', '-B', '-u', server], {
      cwd: ROOT,
      env: {
        ...process.env,
        HAIRSWAP_RESULTS: RESULTS,
        MPLCONFIGDIR: path.join(os.tmpdir(), 'hairswap-mpl'),
        MPLBACKEND: 'Agg',
        NUMBA_CACHE_DIR: path.join(app.getPath('userData'), 'numba-cache'),
      },
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    this.proc.stderr.pipe(log);
    readline.createInterface({ input: this.proc.stdout }).on('line', (line) => this.onLine(line));
    this.proc.on('error', (err) => this.setStatus('error', `Couldn't start engine: ${err.message}`));
    this.proc.on('exit', (code) => {
      this.proc = null;
      for (const p of this.pending.values()) p.reject(new Error('The engine stopped unexpectedly. Try again.'));
      this.pending.clear();
      if (!this.quitting) this.setStatus('stopped', `Engine exited (code ${code}). It restarts on the next swap.`);
    });
  }

  onLine(line) {
    let msg;
    try { msg = JSON.parse(line); } catch { return; } // ignore stray library output
    if (msg.type === 'ready') return this.setStatus('ready');
    const p = this.pending.get(msg.id);
    if (!p) return;
    if (msg.type === 'progress') p.progress(msg.msg);
    else if (msg.type === 'done') { this.pending.delete(msg.id); p.resolve(msg); }
    else if (msg.type === 'error') { this.pending.delete(msg.id); p.reject(new Error(msg.msg)); }
  }

  request(a, b, progress) {
    if (!this.proc) this.start();
    if (!this.proc) return Promise.reject(new Error(this.detail || 'Engine unavailable.'));
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject, progress });
      this.proc.stdin.write(JSON.stringify({ id, cmd: 'swap', a, b }) + '\n');
    });
  }

  stop() {
    this.quitting = true;
    if (this.proc) {
      this.proc.stdin.end();
      this.proc.kill('SIGTERM');
    }
  }
}

// ---------------------------------------------------------------- window + IPC
let win = null;
let lastResults = {};
const inputs = new Map(); // id -> absolute path of photos the user dropped (only these are served)
const engine = new Engine((status, detail) => {
  if (win && !win.isDestroyed()) win.webContents.send('engine', { status, detail });
});

function resultUrl(abs) {
  const rel = path.relative(RESULTS, abs).split(path.sep).map(encodeURIComponent).join('/');
  return `hsimg://result/${rel}?t=${Date.now()}`;
}

function validImage(p) {
  if (typeof p !== 'string' || !path.isAbsolute(p)) return false;
  if (!IMAGE_EXT.has(path.extname(p).toLowerCase())) return false;
  try { return fs.statSync(p).isFile(); } catch { return false; }
}

function createWindow() {
  win = new BrowserWindow({
    width: 1080,
    height: 840,
    minWidth: 780,
    minHeight: 640,
    title: 'Hair Swap',
    titleBarStyle: 'hiddenInset',
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#17171a' : '#f6f5f2',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
    },
  });
  win.webContents.on('will-navigate', (e) => e.preventDefault()); // dropped files must not replace the page
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.once('ready-to-show', () => win.show());
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));

  if (process.env.HAIRSWAP_SELFTEST) selfTest();
}

ipcMain.handle('register-input', (_e, p) => {
  if (!validImage(p)) return null;
  const id = String(inputs.size + 1);
  inputs.set(id, p);
  return `hsimg://input/${id}`;
});

ipcMain.handle('engine-status', () => ({ status: engine.status, detail: engine.detail }));

ipcMain.handle('swap', async (event, a, b) => {
  if (!validImage(a) || !validImage(b)) {
    return { ok: false, msg: 'Use JPG, PNG, WebP or BMP photos.' };
  }
  try {
    const res = await engine.request(a, b, (msg) => event.sender.send('progress', msg));
    lastResults = { 1: res.out1, 2: res.out2 };
    return { ok: true, out1: resultUrl(res.out1), out2: resultUrl(res.out2), notes: res.notes || [], seconds: res.seconds };
  } catch (err) {
    return { ok: false, msg: err.message };
  }
});

ipcMain.handle('save', async (_e, which) => {
  const src = lastResults[which];
  if (!src || !fs.existsSync(src)) return { ok: false, msg: 'Nothing to save yet.' };
  const name = which === 1 ? 'person1-with-person2-hair' : 'person2-with-person1-hair';
  const { canceled, filePath } = await dialog.showSaveDialog(win, {
    defaultPath: path.join(app.getPath('downloads'), `${name}.png`),
    filters: [{ name: 'PNG image', extensions: ['png'] }, { name: 'JPEG image', extensions: ['jpg', 'jpeg'] }],
  });
  if (canceled || !filePath) return { ok: false, canceled: true };
  const ext = path.extname(filePath).toLowerCase();
  if (ext === '.jpg' || ext === '.jpeg') fs.writeFileSync(filePath, nativeImage.createFromPath(src).toJPEG(92));
  else fs.copyFileSync(src, ext === '.png' ? filePath : `${filePath}.png`);
  return { ok: true, path: filePath };
});

ipcMain.handle('reveal', (_e, which) => {
  const src = lastResults[which];
  if (src && fs.existsSync(src)) shell.showItemInFolder(src);
});

// Dev helper: HAIRSWAP_SELFTEST="a.jpg|b.jpg|out.png" runs one swap through the real UI and screenshots it.
function selfTest() {
  const [a, b, shot] = process.env.HAIRSWAP_SELFTEST.split('|');
  win.webContents.once('did-finish-load', async () => {
    const js = `window.__selftest(${JSON.stringify(a)}, ${JSON.stringify(b)})`;
    try {
      await win.webContents.executeJavaScript(js, true);
      await new Promise((r) => setTimeout(r, 600));
      fs.writeFileSync(shot, (await win.webContents.capturePage()).toPNG());
      console.log('SELFTEST OK', shot);
    } catch (err) {
      console.log('SELFTEST FAIL', err && err.message);
    }
    app.quit();
  });
}

app.whenReady().then(() => {
  protocol.handle('hsimg', (req) => {
    const u = new URL(req.url);
    const rel = decodeURIComponent(u.pathname.replace(/^\//, ''));
    let abs = null;
    if (u.host === 'input') abs = inputs.get(rel) || null;
    else if (u.host === 'result') {
      abs = path.resolve(RESULTS, rel);
      if (!abs.startsWith(RESULTS + path.sep)) abs = null;
    }
    if (!abs || !fs.existsSync(abs)) return new Response('not found', { status: 404 });
    return net.fetch(pathToFileURL(abs).toString());
  });
  engine.start(); // warm up while the user picks photos
  createWindow();
});

app.on('window-all-closed', () => app.quit());
app.on('before-quit', () => engine.stop());
