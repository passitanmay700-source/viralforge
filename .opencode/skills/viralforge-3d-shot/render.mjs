// viralforge-3d-shot renderer: opens a shot.js in headless Chrome, draws it
// picture by picture, and joins the pictures with ffmpeg.
//   node render.mjs --stills=0,2,4 <shotdir>    frames at those seconds + a sheet
//   node render.mjs --video <shotdir>           out/film.mp4 (1920x1080)
//   node render.mjs --video --n=4 --size=640x360 <shotdir>   quick test clip
// <shotdir> is a folder containing shot.js (default: examples/golden-mirror).
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import os from 'node:os';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const need = createRequire(import.meta.url);
const args = {}, words = [];
for (const a of process.argv.slice(2)) {
  const m = a.match(/^--([a-z]+)(?:=(.*))?$/);
  if (m) args[m[1]] = m[2] ?? true; else words.push(a);
}
const stop = (t) => { console.error('\n' + t + '\n'); process.exit(1); };
if (!args.stills && !args.video) stop('node render.mjs --stills[=0,2,4] [shotdir]  |  node render.mjs --video [shotdir]');

let puppeteer;
try {
  puppeteer = (await import('puppeteer-core')).default;
} catch { stop(`Missing packages. Run once: cd "${HERE}" && npm install`); }
const threeFile = path.join(HERE, 'node_modules', 'three', 'build', 'three.module.js');
if (!fs.existsSync(threeFile)) stop(`Missing packages. Run once: cd "${HERE}" && npm install`);

const chromeCandidates = [
  process.env.CHROME_PATH,
  path.join(process.env.ProgramFiles || 'C:\\Program Files', 'Google\\Chrome\\Application\\chrome.exe'),
  path.join(process.env['ProgramFiles(x86)'] || 'C:\\Program Files (x86)', 'Google\\Chrome\\Application\\chrome.exe'),
  path.join(process.env.LOCALAPPDATA || '', 'Google\\Chrome\\Application\\chrome.exe'),
  '/usr/bin/google-chrome', '/usr/bin/chromium',
].filter(Boolean);
const chrome = chromeCandidates.find((f) => fs.existsSync(f));
if (!chrome) stop('No Chrome found. Install Google Chrome or set CHROME_PATH.');

let shot = path.resolve(words[0] || path.join(HERE, 'examples/golden-mirror'));
if (fs.existsSync(shot) && fs.statSync(shot).isDirectory()) shot = path.join(shot, 'shot.js');
if (!fs.existsSync(shot)) stop(`No shot at ${shot}`);
const folder = path.dirname(shot), out = path.join(folder, 'out');
fs.mkdirSync(out, { recursive: true });
const [W, H] = String(args.size || '1920x1080').split('x').map(Number);
const N = Number(args.n || (args.video && !args.size ? 8 : 4));

const PAGE = `<!doctype html><meta charset="utf-8"><style>body{margin:0;background:#000}</style>
<canvas id="picture" width="${W}" height="${H}"></canvas>
<script type="importmap">{"imports":{"three":"/three/build/three.module.js","vf-engine":"/engine.js"}}</script>
<script type="module">
  import { openStage } from 'vf-engine';
  console.log('vf: engine imported');
  const { default: build } = await import('/shot/shot.js');
  console.log('vf: shot imported');
  const canvas = document.getElementById('picture');
  const stage = openStage(canvas, ${W}, ${H});
  console.log('vf: stage open');
  const shot = await build(stage);
  console.log('vf: shot built');
  window.seconds = shot.seconds || 8;
  window.draw = async (t, n) => {
    stage.draw(shot, t, n);
    const blob = await new Promise((r) => stage.capture.toBlob(r, 'image/png'));
    const buf = new Uint8Array(await blob.arrayBuffer());
    await fetch('/save?frame.png', { method: 'POST', body: buf });
    return true;
  };
  window.ready = true;
</script>`;

const MIME = { '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg', '.html': 'text/html' };
const ROOTS = { engine: HERE, shot: folder };
const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://x');
  if (req.method === 'POST') {
    const parts = [];
    req.on('data', (c) => parts.push(c));
    req.on('end', () => {
      if (url.pathname === '/save' && url.search.includes('frame.png'))
        fs.writeFileSync(path.join(out, '_current.png'), Buffer.concat(parts));
      res.end();
    });
    return;
  }
  if (url.pathname === '/') { res.writeHead(200, { 'Content-Type': 'text/html' }); return res.end(PAGE); }
  if (url.pathname.startsWith('/three/')) {
    const threeRoot = path.join(HERE, 'node_modules', 'three');
    const f = path.join(threeRoot, url.pathname.slice('/three/'.length));
    if (f.startsWith(threeRoot) && fs.existsSync(f) && fs.statSync(f).isFile()) {
      res.writeHead(200, { 'Content-Type': 'text/javascript' });
      return fs.createReadStream(f).pipe(res);
    }
  }
  if (url.pathname === '/engine.js') {
    res.writeHead(200, { 'Content-Type': 'text/javascript' });
    return fs.createReadStream(path.join(HERE, 'engine.js')).pipe(res);
  }
  if (url.pathname.startsWith('/shot/')) {
    const f = path.join(folder, path.basename(url.pathname));
    if (fs.existsSync(f) && fs.statSync(f).isFile()) {
      res.writeHead(200, { 'Content-Type': MIME[path.extname(f)] || 'application/octet-stream' });
      return fs.createReadStream(f).pipe(res);
    }
  }
  res.writeHead(404); res.end();
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const port = server.address().port;

const browser = await puppeteer.launch({
  executablePath: chrome, headless: true, protocolTimeout: 900000,
  args: ['--hide-scrollbars', '--force-color-profile=srgb', '--ignore-gpu-blocklist',
    '--disable-domain-blocking-for-3d-apis', '--use-angle=d3d11', '--enable-unsafe-swiftshader'],
});
const page = await browser.newPage();
let broken = '';
page.on('pageerror', (e) => { broken ||= e.stack || e.message; });
page.on('console', (m) => { if (!/favicon/.test(m.text())) console.log('[page]', m.type(), m.text().slice(0, 300)); });
page.on('response', (r) => { if (r.status() >= 400) console.log('[404]', r.url()); });
page.on('requestfailed', (r) => console.log('[reqfail]', r.url(), r.failure()?.errorText));
await page.goto(`http://127.0.0.1:${port}/`);
const t0 = Date.now();
while (!(await page.evaluate(() => window.ready === true).catch(() => false))) {
  if (broken) stop('Shot failed to build:\n' + broken);
  if (Date.now() - t0 > 120000) stop('Shot did not become ready in 120 s');
  await new Promise((r) => setTimeout(r, 500));
}
const seconds = await page.evaluate(() => window.seconds);
const ffmpeg = path.join(HERE, '..', '..', 'output', 'bin', 'ffmpeg.exe');
const ff = fs.existsSync(ffmpeg) ? ffmpeg : 'ffmpeg';

async function grab(t, n, dest) {
  const ok = await page.evaluate(async (tt, nn) => window.draw(tt, nn), t, n);
  if (!ok) throw new Error('draw failed at t=' + t);
  fs.copyFileSync(path.join(out, '_current.png'), dest);
}

if (args.stills) {
  const times = (args.stills === true ? [0, seconds * 0.25, seconds * 0.5, seconds * 0.75, seconds - 0.1] : String(args.stills).split(',').map(Number));
  const names = [];
  for (const t of times) {
    const dest = path.join(out, `still_${t.toFixed(2)}.png`);
    await grab(t, N, dest);
    names.push(dest);
    console.log('still', t, path.basename(dest));
  }
  // contact sheet with ffmpeg xstack
  const parts = names.slice(0, 6);
  const lays = ['0_0', 'w0_0', 'w0+w1_0', '0_h0', 'w0_h0', 'w0+w1_h0'].slice(0, parts.length);
  const fc = parts.map((_, i) => `[${i}:v]`).join('') + `xstack=inputs=${parts.length}:layout=${lays.join('|')},scale=1280:-1[sheet]`;
  spawnSync(ff, ['-y', ...parts.flatMap((n) => ['-i', n]), '-filter_complex', fc, '-map', '[sheet]', '-frames:v', '1', path.join(out, 'sheet.jpg')], { stdio: 'inherit' });
  console.log('sheet:', path.join(out, 'sheet.jpg'));
} else if (args.video) {
  const fps = 30, total = Math.round(seconds * fps), dir = path.join(out, `frames_${W}x${H}`);
  fs.mkdirSync(dir, { recursive: true });
  for (let f = 0; f < total; f++) {
    const dest = path.join(dir, `f${String(f).padStart(5, '0')}.png`);
    if (!fs.existsSync(dest)) await grab(f / fps, N, dest);
    if (f % 20 === 0) console.log(`picture ${f} of ${total}`);
  }
  const testOnly = !!args.size;
  const destMp4 = path.join(out, testOnly ? 'test.mp4' : 'film.mp4');
  const r = spawnSync(ff, ['-y', '-framerate', String(fps), '-i', path.join(dir, 'f%05d.png'),
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', destMp4], { stdio: 'inherit' });
  console.log(r.status === 0 ? `film: ${destMp4}` : 'ffmpeg join failed');
}
await browser.close();
server.closeAllConnections?.();
server.close();
process.exit(0);
