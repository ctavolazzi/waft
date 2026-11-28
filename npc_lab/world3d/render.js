// Render TheOne's 3D world as a video, one frame per screenshot of the WebGL canvas, cycle by cycle from the run.
//   node npc_lab/world3d/render.js <seconds> <out.mp4>
// Each cycle of runs/the_one_live/log.json gets the same time on screen as in the Short's bottom strip
// (seconds / cycles); explore walks, sleep dims, exhaustion shakes. 1080x860, 30 fps.
const http = require('http'), fs = require('fs'), path = require('path'), {spawn} = require('child_process');
const {chromium} = require('playwright');
const ROOT = path.resolve(__dirname, '..');                       // npc_lab
const seconds = parseFloat(process.argv[2] || '20'), out = process.argv[3] || path.join(ROOT, 'runs/the_one_live/world.mp4');
const FPS = 30, N = Math.round(seconds * FPS);
const log = JSON.parse(fs.readFileSync(path.join(ROOT, 'runs/the_one_live/log.json')));
const SPRITE = 'pixellab/4413ede40ee4/';
const meta = JSON.parse(fs.readFileSync(path.join(ROOT, SPRITE, 'metadata.json'))).states[0].frames;
const types = {'.html': 'text/html', '.js': 'text/javascript', '.png': 'image/png', '.json': 'application/json'};
const server = http.createServer((q, r) => {
  const f = path.join(ROOT, decodeURIComponent(q.url.split('?')[0]));
  if (!f.startsWith(ROOT) || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
  r.writeHead(200, {'Content-Type': types[path.extname(f)] || 'application/octet-stream'}); fs.createReadStream(f).pipe(r);
}).listen(0, async () => {
  const port = server.address().port;
  const b = await chromium.launch({args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader']});
  const p = await b.newPage({viewport: {width: 1080, height: 860}});
  p.on('pageerror', e => console.error('page:', e.message));
  await p.addInitScript(`window.SPRITE_ROOT = '/${SPRITE}';`);
  await p.goto(`http://localhost:${port}/world3d/index.html`);
  await p.waitForFunction('window.READY === true');
  console.log('sprites loaded:', await p.evaluate(m => window.ready(m), meta));
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-i', '-',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '19', out], {stdio: ['pipe', 'inherit', 'inherit']});
  const canvas = await p.$('canvas');
  const per = N / log.length;
  for (let i = 0; i < N; i++) {
    const row = log[Math.min(log.length - 1, Math.floor(i / per))];
    const state = {moving: row.choice === 'explore' || row.choice === 'learn_skill', asleep: row.after.asleep,
                   exhausted: !!row.exhausted || row.after.stamina <= 0.01};
    await p.evaluate(([t, dt, s]) => window.frame(t, dt, s), [i / FPS, 1 / FPS, state]);
    const png = await canvas.screenshot({type: 'png'});
    if (!ff.stdin.write(png)) await new Promise(r => ff.stdin.once('drain', r));
    if (i % 150 === 0) console.log(`frame ${i} / ${N}`);
  }
  ff.stdin.end(); await new Promise(r => ff.on('close', r));
  await b.close(); server.close(); console.log('done', out);
});
