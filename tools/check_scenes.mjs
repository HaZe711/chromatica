// Real WebGL smoke check using Edge/Chrome, without npm dependencies.
// node tools/check_scenes.mjs [output-directory]
// Uses synthetic audio and a private HTTP server; never connects to WLED.
import { createServer } from 'node:http';
import { readFile, writeFile, mkdir, mkdtemp } from 'node:fs/promises';
import { spawn, execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const output = path.resolve(process.argv[2] || path.join(root, 'cache', 'scene-check'));
await mkdir(output, { recursive: true });
const catalog = JSON.parse(execFileSync(path.join(root, '.venv', 'Scripts', 'python.exe'), ['-c',
  'import json; from chromatica.server import list_scenes; from chromatica.palette import PRESETS, Palette; print(json.dumps([dict(s, **Palette.from_colors(PRESETS[s["palette"]]).to_dict()) for s in list_scenes()]))'
], { cwd: root, encoding: 'utf8' }));
const imageTestFolder = await mkdtemp(path.join(tmpdir(), 'chromatica-images-'));
const imageServer = spawn(path.join(root,'.venv','Scripts','python.exe'), ['-u',path.join(root,'tools','image_fixture_server.py'),imageTestFolder], {windowsHide:true,stdio:['ignore','pipe','inherit']});
const imagePort = await new Promise((resolve,reject) => {
  imageServer.stdout.once('data',data=>resolve(Number(data.toString().trim())));
  imageServer.once('error',reject);
  imageServer.once('exit',code=>reject(new Error(`Image API exited: ${code}`)));
});
const hook = `
globalThis.sceneCheck = {
  step() { frame(performance.now()); },
  async load(name, lut, colors, level) {
    await loadScene(scenes.list.findIndex(s => s.name === name));
    setPalette(lut, colors);
    for (const k of [...KEYS, ...MOOD]) audio.target[k] = level;
    for (let i = 0; i < SPECTRUM_BINS; i++) audio.spectrumTarget[i] = level * (0.55 + 0.45 * Math.sin(i * 0.37));
    music.pitchTarget = 0.63; music.confTarget = 0.8; music.melodyTarget = 0.8;
    music.drops = [{seed: 1, time: performance.now()/1000, strength: 1}];
    hudDisabled = true; ui.hud.classList.add('hidden');
    return {error: ui.error.textContent, scene: scenes.current.name};
  },
  part(value) { music.partCount = value; },
  imageStatus() { return {scene:scenes.current?.name,contextLost:gl.isContextLost(),message:imageScene.message, ...imageScene.bindings().uniforms}; },
  particleSpread() {
    const target = scenes.current.particles.state[0];
    const data = new Float32Array(target.width * target.height * 4);
    gl.bindFramebuffer(gl.FRAMEBUFFER, target.fbo);
    gl.readPixels(0, 0, target.width, target.height, gl.RGBA, gl.FLOAT, data);
    let negative = 0, positive = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (!Number.isFinite(data[i]) || !Number.isFinite(data[i+1])) throw new Error('Non-finite particle');
      if (data[i] < -0.01) negative++;
      if (data[i] > 0.01) positive++;
    }
    return {negative, positive};
  },
  limits(high) { for (const p of scenes.current.params) scenes.current.values[p.name] = high ? p.max : p.min; },
  status() { return {error: ui.error.textContent, gl: gl.getError(), stats: ui.stats.textContent}; }
};`;
const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://localhost');
    if (url.pathname.startsWith('/api/images')) {
      const chunks=[]; for await (const chunk of req) chunks.push(chunk);
      const response=await fetch('http://127.0.0.1:'+imagePort+url.pathname,{method:req.method,
        headers:{'Content-Type':'application/json'},body:['GET','HEAD'].includes(req.method)?undefined:Buffer.concat(chunks)});
      res.writeHead(response.status,{'Content-Type':response.headers.get('content-type')||'text/plain'});
      res.end(Buffer.from(await response.arrayBuffer())); return;
    }
    if (url.pathname === '/api/scenes') {
      res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify(catalog)); return;
    }
    const relative = url.pathname === '/' ? 'visual.html' : url.pathname.replace(/^\/static\//, '');
    const file = path.resolve(root, 'web', relative);
    if (!file.startsWith(path.join(root, 'web') + path.sep)) { res.writeHead(403).end(); return; }
    let data = await readFile(file);
    if (relative === 'visual.js') data = data.toString().replace(/\nconnect\(\);/, '\n// Offline smoke test.')
      .replaceAll('requestAnimationFrame(frame);', '// Frames are driven explicitly by the smoke test.') + hook;
    res.setHeader('Content-Type', ({'.js':'text/javascript', '.html':'text/html', '.css':'text/css', '.png':'image/png'})[path.extname(file)] || 'text/plain');
    res.end(data);
  } catch { res.writeHead(404).end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const profile = await mkdtemp(path.join(tmpdir(), 'chromatica-scene-check-'));
const browser = spawn(process.env.CHROME_PATH || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
  '--headless=new', '--no-first-run', '--no-default-browser-check', '--remote-debugging-port=0',
  '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows',
  `--user-data-dir=${profile}`, '--window-size=1280,800', 'about:blank'
], { windowsHide: true, stdio: ['ignore', 'ignore', 'pipe'] });
browser.stderr.on('data', data => { if (process.env.DEBUG_SCENES) process.stderr.write(data); });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let ws;
try {
  let port;
  for (let i = 0; i < 100; i++) {
    try { port = (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]; break; } catch { await sleep(100); }
  }
  if (!port) throw new Error('Browser debugging port did not start');
  console.log(`Browser ready on port ${port}`);
  const tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
  ws = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let id = 0;
  const pending = new Map(), errors = [];
  ws.onmessage = ({data}) => {
    const m = JSON.parse(data);
    if (m.id) { const p = pending.get(m.id); pending.delete(m.id); if (m.error) p.reject(m.error); else p.resolve(m.result); }
    if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails);
  };
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`Timed out: ${method}`)), 20000);
    const key = ++id;
    pending.set(key, {resolve: result => { clearTimeout(timer); resolve(result); }, reject: error => { clearTimeout(timer); reject(error); }});
    ws.send(JSON.stringify({id:key, method, params}));
  });
  const evaluate = async expression => {
    const r = await call('Runtime.evaluate', {expression, awaitPromise:true, returnByValue:true});
    if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails));
    return r.result.value;
  };
  const advance = async ms => {
    const until=Date.now()+ms;
    do { await evaluate('sceneCheck.step()'); await sleep(30); } while(Date.now()<until);
  };
  await call('Runtime.enable');
  await call('Page.navigate', {url:`http://127.0.0.1:${server.address().port}/`});
  await call('Page.bringToFront');
  for (let i = 0; i < 100; i++) {
    if (await evaluate('Boolean(globalThis.sceneCheck && document.getElementById("scene-title").textContent)')) break;
    await sleep(100);
  }
  const results = [];
  // Exercise the actual file picker, normalization, image API and gallery before GPU tests.
  await evaluate(`(async()=>{
    const {imagePanel}=await import('/static/pages/image-panel.js');
    const panel=imagePanel(); panel.id='test-image-panel'; document.body.append(panel);
    const transfer=new DataTransfer();
    for(let n=0;n<2;n++) {
      const c=document.createElement('canvas'); c.width=n?480:960; c.height=n?800:540;
      const x=c.getContext('2d');
      const gradient=x.createLinearGradient(0,0,c.width,c.height);
      gradient.addColorStop(0,n?'#e9bb74':'#184b64'); gradient.addColorStop(1,n?'#642943':'#dca17b');
      x.fillStyle=gradient; x.fillRect(0,0,c.width,c.height);
      x.fillStyle='#f8e5ba'; x.beginPath(); x.arc(c.width*0.7,c.height*0.25,c.width*0.12,0,Math.PI*2); x.fill();
      for(let k=0;k<10;k++){x.fillStyle=k%2?'#18333b':'#295267';x.fillRect(k*c.width/10,c.height*(0.5+0.2*Math.sin(k)),c.width/12,c.height);}
      const blob=await new Promise(resolve=>c.toBlob(resolve,'image/png'));
      transfer.items.add(new File([blob],n?'portrait.png':'landscape.png',{type:'image/png'}));
    }
    const picker=panel.querySelector('input[type=file]'); picker.files=transfer.files; picker.dispatchEvent(new Event('change'));
  })()`);
  for(let i=0;i<100;i++) {
    if(await evaluate(`document.querySelectorAll('#test-image-panel .image-card').length===2`)) break;
    await sleep(100);
  }
  if(!await evaluate(`document.querySelectorAll('#test-image-panel .image-card').length===2`)) throw new Error('Image picker upload failed');
  await evaluate(`document.getElementById('test-image-panel').hidden=true`);
  for (const scene of process.env.IMAGE_ONLY ? catalog.filter(s=>s.name==='image') : catalog) {
    for (const level of [0, 0.65]) {
      const loaded = await evaluate(`sceneCheck.load(${JSON.stringify(scene.name)}, ${JSON.stringify(scene.lut)}, ${JSON.stringify(scene.colors)}, ${level})`);
      if (loaded.error) throw new Error(`${scene.name}: ${loaded.error}`);
      if (scene.name === 'swarm' && !level) {
        const spread = await evaluate('sceneCheck.particleSpread()');
        if (spread.negative < 1000 || spread.positive < 1000) throw new Error(`Particles collapsed: ${JSON.stringify(spread)}`);
      }
      await advance(scene.name === 'swarm' ? 1800 : 500);
      const status = await evaluate('sceneCheck.status()');
      if (status.error || status.gl) throw new Error(`${scene.name}: ${JSON.stringify(status)}`);
      if (level) {
        const shot = await call('Page.captureScreenshot', {format:'png'});
        await writeFile(path.join(output, `${scene.name}.png`), Buffer.from(shot.data, 'base64'));
      }
      results.push({scene:scene.name, level, ...status});
    }
    if (['silk','orbits','swarm','tunnel','ink'].includes(scene.name)) {
      for (const high of [false, true]) {
        await evaluate(`sceneCheck.limits(${high}); sceneCheck.part(${high ? 2 : 1})`);
        await advance(150);
        const status = await evaluate('sceneCheck.status()');
        if (status.error || status.gl) throw new Error(`${scene.name} limits: ${JSON.stringify(status)}`);
      }
    }
    console.log(`${scene.name}: OK`);
  }
  const pictureScene=catalog.find(s=>s.name==='image');
  await evaluate(`sceneCheck.load('image',${JSON.stringify(pictureScene.lut)},${JSON.stringify(pictureScene.colors)},0.65)`);
  const waitImage=async predicate=>{
    for(let i=0;i<200;i++) { await evaluate('sceneCheck.step()'); if(await evaluate(`(${predicate})(sceneCheck.imageStatus())`)) return; await sleep(100); }
    throw new Error('Image state timeout: '+JSON.stringify(await evaluate('sceneCheck.imageStatus()'))+' API: '+JSON.stringify(await evaluate('(async()=>({now:Date.now()/1000,state:await(await fetch("/api/images")).json(),stats:sceneCheck.status(),trace:globalThis.imageTrace}))()'))+' exceptions: '+JSON.stringify(errors));
  };
  for(let mode=0;mode<4;mode++) {
    await evaluate(`(async()=>{const {imageAPI}=await import('/static/image-tools.js'); await imageAPI('PATCH',{effect:${mode},strength:1,preserve:0.15});})()`);
    await waitImage(`s=>s.uImageReady===1 && s.imageEffect===${mode} && s.imageStrength===1 && !s.message`);
    await advance(500);
    const status=await evaluate('sceneCheck.status()');
    if(status.error || status.gl) throw new Error('Image mode '+mode+': '+JSON.stringify(status));
    const shot=await call('Page.captureScreenshot',{format:'png'});
    await writeFile(path.join(output,`image-mode-${mode}.png`),Buffer.from(shot.data,'base64'));
  }
  await evaluate(`(async()=>{const {imageAPI}=await import('/static/image-tools.js'); const s=await imageAPI(); await imageAPI('PATCH',{selected:s.items[1].id,fit:1,preserve:1});})()`);
  await waitImage('s=>s.uImageReady===1 && s.uImageAspect<1 && s.uImageMix===1 && s.imageFit===1');
  await writeFile(path.join(output,'image-portrait.png'),Buffer.from((await call('Page.captureScreenshot',{format:'png'})).data,'base64'));
  // Timer advances without a second screen issuing commands.
  await evaluate(`globalThis.imageTrace=[]; setInterval(()=>{const s=sceneCheck.imageStatus();imageTrace.push([Date.now()/1000,s.uImageAspect,s.uImageMix,s.message]);if(imageTrace.length>50)imageTrace.shift()},500)`);
  await evaluate(`(async()=>{const {imageAPI}=await import('/static/image-tools.js'); await imageAPI('PATCH',{interval:10});})()`);
  await waitImage('s=>s.uImageAspect>1 && s.uImageMix===1');
  await evaluate(`(async()=>{
    const css=document.createElement('link');css.rel='stylesheet';css.href='/static/style.css';
    await new Promise(resolve=>{css.onload=resolve;document.head.append(css)});
    const p=document.getElementById('test-image-panel');p.hidden=false;
    p.style.cssText='position:fixed;inset:16px;z-index:50;overflow:auto;background:var(--panel);padding:24px';
  })()`);
  await writeFile(path.join(output,'image-gallery.png'),Buffer.from((await call('Page.captureScreenshot',{format:'png'})).data,'base64'));
  await evaluate(`document.getElementById('test-image-panel').hidden=true`);
  await evaluate(`(async()=>{const {imageAPI}=await import('/static/image-tools.js'); const s=await imageAPI(); for(const i of s.items) await imageAPI('DELETE',undefined,i.id);})()`);
  await waitImage('s=>s.uImageReady===0 && s.message.includes("Добавьте")');
  console.log('Image picker, 4 effects, portrait fit, slideshow and empty collection: OK');
  if (errors.length) throw new Error(JSON.stringify(errors));
  await writeFile(path.join(output, 'results.json'), JSON.stringify(results, null, 2));
  console.log(`Checked ${process.env.IMAGE_ONLY ? 1 : catalog.length} scenes; screenshots: ${output}`);
  await call('Browser.close');
} finally {
  ws?.close(); browser.kill(); imageServer.kill(); server.close();
}
