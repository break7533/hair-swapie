// Builds "Hair Swap.app".
//   node tools/package.mjs           linked build -> dist/: runs engine/.venv/models from this checkout (root.json)
//   node tools/package.mjs --bundle  self-contained build -> dist/release/: Python runtime, engine and models inside
//                                    the app (needs build/runtime/python from release.sh)
import { packager } from '@electron/packager';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const BUNDLE = process.argv.includes('--bundle');
const APP = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ROOT = path.resolve(APP, '..');
const OUT = path.join(ROOT, 'dist', ...(BUNDLE ? ['release'] : []));
const arch = process.arch;
const version = JSON.parse(fs.readFileSync(path.join(APP, 'node_modules/electron/package.json'), 'utf8')).version;
const MODELS = ['face_landmarker.task', 'selfie_multiclass_256x256.tflite', 'lama_fp32.onnx'];

const need = ['engine/server.py', ...MODELS.map((m) => `models/${m}`)];
need.push(BUNDLE ? 'build/runtime/python/bin/python3.12' : '.venv/bin/python');
for (const n of need) {
  if (!fs.existsSync(path.join(ROOT, n))) throw new Error(`Missing ${n} in ${ROOT}. Run ${BUNDLE ? 'release.sh' : 'setup.sh'}.`);
}

// Reuse the Electron that npm already installed instead of downloading it again.
const zipDir = path.join(APP, 'build', 'electron-zip');
const zip = path.join(zipDir, `electron-v${version}-darwin-${arch}.zip`);
if (!fs.existsSync(zip)) {
  fs.mkdirSync(zipDir, { recursive: true });
  execFileSync('ditto', ['-c', '-k', '--sequesterRsrc', path.join(APP, 'node_modules/electron/dist'), zip]);
}

const rootJson = path.join(APP, 'root.json');
let extraResource = [];
if (BUNDLE) {
  fs.rmSync(rootJson, { force: true }); // must not ship a local path
  // stage engine sources + models (no caches) so they land in Contents/Resources/{engine,models}
  const stage = path.join(ROOT, 'build', 'stage');
  fs.rmSync(stage, { recursive: true, force: true });
  fs.mkdirSync(path.join(stage, 'engine'), { recursive: true });
  fs.mkdirSync(path.join(stage, 'models'), { recursive: true });
  for (const f of fs.readdirSync(path.join(ROOT, 'engine')).filter((f) => f.endsWith('.py'))) {
    fs.copyFileSync(path.join(ROOT, 'engine', f), path.join(stage, 'engine', f));
  }
  for (const m of MODELS) fs.copyFileSync(path.join(ROOT, 'models', m), path.join(stage, 'models', m));
  extraResource = [path.join(ROOT, 'build', 'runtime', 'python'), path.join(stage, 'engine'), path.join(stage, 'models')];
} else {
  fs.writeFileSync(rootJson, JSON.stringify({ root: ROOT }, null, 2) + '\n');
}

const [outDir] = await packager({
  dir: APP,
  out: OUT,
  overwrite: true,
  platform: 'darwin',
  arch,
  name: 'Hair Swap',
  appBundleId: 'local.hairswap',
  appCategoryType: 'public.app-category.photography',
  appVersion: JSON.parse(fs.readFileSync(path.join(APP, 'package.json'), 'utf8')).version,
  icon: path.join(APP, 'build', 'icon.icns'),
  electronVersion: version,
  electronZipDir: zipDir,
  extraResource,
  asar: true,
  prune: true,
  junk: true,
  ignore: [/^\/tools(\/|$)/, /^\/build(\/|$)/, /^\/\.claude(\/|$)/, ...(BUNDLE ? [/^\/root\.json$/] : [])],
  quiet: true,
});

const appPath = path.join(outDir, 'Hair Swap.app');

if (BUNDLE) {
  // Every Mach-O inside Resources/python needs a valid signature on Apple Silicon; re-sign them ad-hoc.
  const machO = [];
  const walk = (dir) => {
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) walk(p);
      else if (e.isFile() && fs.statSync(p).size > 4096) {
        const fd = fs.openSync(p, 'r');
        const b = Buffer.alloc(4);
        fs.readSync(fd, b, 0, 4, 0);
        fs.closeSync(fd);
        const magic = b.readUInt32BE(0);
        if ([0xcffaedfe, 0xcefaedfe, 0xcafebabe, 0xfeedfacf].includes(magic)) machO.push(p);
      }
    }
  };
  walk(path.join(appPath, 'Contents', 'Resources', 'python'));
  for (let i = 0; i < machO.length; i += 200) {
    execFileSync('codesign', ['--force', '--sign', '-', ...machO.slice(i, i + 200)]);
  }
  console.log(`signed ${machO.length} bundled binaries`);
}

// Ad-hoc signature so Apple Silicon runs the renamed/modified bundle. Not notarized.
execFileSync('codesign', ['--force', '--deep', '--sign', '-', appPath]);
console.log(appPath);
