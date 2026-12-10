'use strict';
const api = window.hairSwap;
const OK_EXT = ['jpg', 'jpeg', 'png', 'webp', 'bmp'];

const state = { 1: null, 2: null, running: false, rerun: false, engine: 'starting', hasResults: false };
const footer = document.querySelector('.status');
const statusText = footer.querySelector('.status-text');
const notesEl = footer.querySelector('.notes');
const hintEl = footer.querySelector('.hint');
const col = (n) => document.querySelector(`.col[data-slot="${n}"]`);

function setStatus(kind, text) {
  footer.dataset.kind = kind;
  statusText.textContent = text;
}

function setNotes(list) {
  notesEl.replaceChildren(...(list || []).map((t) => Object.assign(document.createElement('li'), { textContent: t })));
}

function idleMessage() {
  if (state.engine === 'starting') return ['starting', 'Starting engine… you can drop photos now.'];
  if (!state[1] && !state[2]) return ['ready', 'Ready. Drop a photo of each person.'];
  if (!state[1] || !state[2]) return ['ready', `Now drop a photo for Person ${state[1] ? 2 : 1}.`];
  return null;
}

function refreshIdle() {
  if (state.running || state.hasResults) return;
  const m = idleMessage();
  if (m) setStatus(...m);
}

// ---------------------------------------------------------------- photos
function extOf(name) {
  return (name.split('.').pop() || '').toLowerCase();
}

async function setFile(n, file) {
  const ext = extOf(file.name);
  if (!OK_EXT.includes(ext)) {
    setStatus('error', ext === 'heic' || ext === 'heif'
      ? 'HEIC photos aren’t supported yet. Export the photo as JPG first.'
      : `“${file.name}” isn’t a supported image. Use JPG, PNG, WebP or BMP.`);
    return;
  }
  const p = api.pathFor(file);
  if (!p) {
    setStatus('error', 'Couldn’t read that file. Save it to disk first, then drop it here.');
    return;
  }
  await setPath(n, p);
}

async function setPath(n, p, autorun = true) {
  const url = await api.registerInput(p);
  if (!url) {
    setStatus('error', 'That file can’t be used. Use a JPG, PNG, WebP or BMP photo.');
    return;
  }
  state[n] = { path: p, url };
  const drop = col(n).querySelector('.drop');
  const thumb = drop.querySelector('.thumb');
  thumb.src = url;
  thumb.hidden = false;
  drop.classList.add('has-img');
  clearResults();
  if (autorun) await run();
}

function clearResults() {
  state.hasResults = false;
  hintEl.hidden = true;
  setNotes([]);
  for (const n of [1, 2]) {
    const c = col(n);
    const img = c.querySelector('.result-img');
    img.hidden = true;
    img.removeAttribute('src');
    c.querySelector('.frame').classList.remove('has-img');
    c.querySelectorAll('.actions button').forEach((b) => { b.disabled = true; });
  }
}

function setBusy(on, text) {
  for (const n of [1, 2]) {
    const f = col(n).querySelector('.frame');
    f.classList.toggle('working', on);
    if (text) f.querySelector('.busy-text').textContent = text;
  }
}

function showResult(n, url) {
  const c = col(n);
  const img = c.querySelector('.result-img');
  img.dataset.result = url;
  img.src = url;
  img.hidden = false;
  c.querySelector('.frame').classList.add('has-img');
  c.querySelectorAll('.actions button').forEach((b) => { b.disabled = false; });
}

// ---------------------------------------------------------------- run
async function run() {
  if (!state[1] || !state[2]) return refreshIdle();
  if (state.running) {
    state.rerun = true;
    return;
  }
  state.running = true;
  setNotes([]);
  const first = state.engine !== 'ready';
  setStatus('working', first ? 'Starting engine, then swapping… (first run takes a bit longer)' : 'Working…');
  setBusy(true, 'Working…');
  const res = await api.swap(state[1].path, state[2].path);
  state.running = false;
  if (state.rerun) {
    state.rerun = false;
    return run();
  }
  setBusy(false);
  if (!res.ok) {
    setStatus('error', res.msg);
    return;
  }
  showResult(1, res.out1);
  showResult(2, res.out2);
  state.hasResults = true;
  hintEl.hidden = false;
  setStatus('done', `Done in ${res.seconds} s.`);
  setNotes(res.notes);
}

api.onProgress((msg) => {
  if (!state.running) return;
  setStatus('working', `${msg}…`);
  setBusy(true, `${msg}…`);
});

api.onEngine(({ status, detail }) => {
  state.engine = status;
  if (status === 'error' || (status === 'stopped' && detail)) {
    if (!state.running) setStatus('error', detail);
    return;
  }
  refreshIdle();
});

api.engineStatus().then(({ status, detail }) => {
  state.engine = status;
  if (status === 'error') setStatus('error', detail);
  else refreshIdle();
});

// ---------------------------------------------------------------- drag & drop / pickers
document.addEventListener('dragover', (e) => e.preventDefault());
document.addEventListener('drop', (e) => {
  e.preventDefault(); // drops outside a zone: fill empty slots in order
  const files = [...(e.dataTransfer?.files || [])];
  if (!files.length) return;
  if (files.length >= 2) {
    setFile(1, files[0]).then(() => setFile(2, files[1]));
  } else {
    setFile(!state[1] ? 1 : !state[2] ? 2 : 1, files[0]);
  }
});

for (const n of [1, 2]) {
  const c = col(n);
  const drop = c.querySelector('.drop');
  const input = drop.querySelector('input');

  drop.addEventListener('dragenter', (e) => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', (e) => {
    if (!drop.contains(e.relatedTarget)) drop.classList.remove('over');
  });
  drop.addEventListener('drop', (e) => {
    e.preventDefault();
    e.stopPropagation();
    drop.classList.remove('over');
    const files = [...(e.dataTransfer?.files || [])];
    if (files.length >= 2) setFile(1, files[0]).then(() => setFile(2, files[1]));
    else if (files.length === 1) setFile(n, files[0]);
  });
  drop.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); }
  });
  input.addEventListener('change', () => {
    if (input.files[0]) setFile(n, input.files[0]);
    input.value = '';
  });

  // hold to compare with the original photo
  const img = c.querySelector('.result-img');
  const tag = c.querySelector('.tag');
  const showOriginal = (on) => {
    if (!img.dataset.result || !state[n]) return;
    img.src = on ? state[n].url : img.dataset.result;
    tag.hidden = !on;
  };
  img.addEventListener('pointerdown', (e) => { img.setPointerCapture(e.pointerId); showOriginal(true); });
  img.addEventListener('pointerup', () => showOriginal(false));
  img.addEventListener('pointercancel', () => showOriginal(false));

  c.querySelector('[data-act="save"]').addEventListener('click', async () => {
    const r = await api.save(n);
    if (r.ok) setStatus('done', `Saved to ${r.path}`);
    else if (!r.canceled) setStatus('error', r.msg);
  });
  c.querySelector('[data-act="reveal"]').addEventListener('click', () => api.reveal(n));
}

// used by the main process self-test (HAIRSWAP_SELFTEST) to drive the real UI without drag & drop
window.__selftest = async (a, b) => {
  await setPath(1, a, false);
  await setPath(2, b, true);
  await new Promise((resolve) => {
    const check = () => (state.running ? setTimeout(check, 200) : resolve());
    check();
  });
};
