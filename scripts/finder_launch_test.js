// Launches the linked app (dist/) the way Finder roughly does (bare env, cwd "/") and runs the UI self-test.
// Usage: node scripts/finder_launch_test.js PHOTO_A PHOTO_B
const { spawnSync } = require('node:child_process');
const path = require('node:path');

const R = path.resolve(__dirname, '..');
const [a, b] = process.argv.slice(2).map((p) => path.resolve(p));
if (!a || !b) { console.log('usage: node scripts/finder_launch_test.js PHOTO_A PHOTO_B'); process.exit(1); }
const bin = path.join(R, 'dist/Hair Swap-darwin-arm64/Hair Swap.app/Contents/MacOS/Hair Swap');
const env = {
  HOME: process.env.HOME,
  USER: process.env.USER,
  TMPDIR: process.env.TMPDIR,
  PATH: '/usr/bin:/bin:/usr/sbin:/sbin',
  HAIRSWAP_SELFTEST: `${a}|${b}|${R}/work/ui_selftest_finder.png`,
};
const r = spawnSync(bin, [], { cwd: '/', env, encoding: 'utf8', timeout: 170000 });
const out = (r.stdout + r.stderr).split('\n').filter((l) => /SELFTEST/.test(l));
console.log(out.join('\n') || `no selftest output, status ${r.status} signal ${r.signal}`);
