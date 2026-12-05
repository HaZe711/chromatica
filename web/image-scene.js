import {imageAPI} from '/static/image-tools.js';
import {SPOTS, analyzeBitmap, spotEnergies} from '/static/image-analysis.js';

export {SPOTS, spotFeature, findSpots} from '/static/image-analysis.js';

function spotUniforms(prefix, spot, energy) {
  const empty = new Float32Array(SPOTS);
  return {[prefix + 'Colors']: spot?.colors || new Float32Array(SPOTS * 3),
    [prefix + 'Strengths']: {floats: spot?.strengths || empty}, [prefix + 'Energy']: {floats: energy || empty}};
}

// Декодирование и разбор картинки — в воркере (без рывка кадра в слайдшоу);
// если воркер или OffscreenCanvas недоступны, то же самое в главном потоке.
function createDecoder() {
  let worker = null;
  const pending = new Map();
  if (typeof Worker !== 'undefined' && typeof OffscreenCanvas !== 'undefined') {
    try {
      worker = new Worker('/static/image-worker.js', {type: 'module'});
      worker.onmessage = ({data}) => {
        const job = pending.get(data.ticket);
        if (!job) return;
        pending.delete(data.ticket);
        if (data.error) job.reject(new Error(data.error)); else job.resolve(data);
      };
      worker.onerror = () => {  // воркер не поднялся: дальше без него
        worker = null;
        for (const job of pending.values()) job.fallback();
        pending.clear();
      };
    } catch { worker = null; }
  }
  async function inMainThread(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error('Изображение недоступно. Выберите другое в коллекции.');
    const bitmap = await createImageBitmap(await response.blob());
    try {
      return analyzeBitmap(bitmap, (w, h) => Object.assign(document.createElement('canvas'), {width: w, height: h}));
    } finally { bitmap.close(); }
  }
  return function decode(url, ticket) {
    if (!worker) { decode.kind = 'main'; return inMainThread(url); }
    decode.kind = 'worker';
    return new Promise((resolve, reject) => {
      pending.set(ticket, {resolve, reject, fallback: () => { decode.kind = 'main'; inMainThread(url).then(resolve, reject); }});
      worker.postMessage({ticket, url});
    });
  };
}

// Сглаживание энергии акцентов: вспышка почти мгновенная, затухание мягкое.
function follow(value, target, dt) {
  for (let k = 0; k < SPOTS; k++) {
    const tau = target[k] > value[k] ? 0.025 : 0.10;
    value[k] += (target[k] - value[k]) * (1 - Math.exp(-dt / tau));
  }
}

// На видеокарте держатся только две картинки, даже при большой коллекции.
export function createImageScene(gl, emptyTexture) {
  let state = {items:[],options:{}}, current = null, previous = null;
  let transition = 1, transitionStart = 0, polling = false, loading = '', nextPoll = 0, retryAt = 0;
  let message = 'Загрузка коллекции…', active = false, generation = 0;
  const decode = createDecoder();
  const target = new Float32Array(SPOTS);
  const dispose = item => { if (item) gl.deleteTexture(item.texture); };
  async function load(item) {
    const ticket = ++generation;
    loading = item.id;
    try {
      const {width, height, spot, pixels} = await decode(`/api/images/${item.id}.jpg`, ticket);
      if (ticket !== generation || !active) return;
      const texture=gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D,texture);
      // Строки уже перевёрнуты под координаты GL, в альфе — сила контуров.
      gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,width,height,0,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
      // Мипмапы: сцена берёт размытую копию для засветки вокруг акцентов.
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
      dispose(previous); previous=current;
      current={id:item.id,texture,aspect:width/height,spot,energy:new Float32Array(SPOTS)};
      transition=previous ? 0 : 1; transitionStart=performance.now(); message='';
    } catch(error) {
      if(ticket===generation) { message=error.message || 'Не удалось открыть изображение.'; retryAt=performance.now()+10000; }
    } finally { if(ticket===generation) loading=''; }
  }
  async function poll() {
    polling=true;
    try {
      state=await imageAPI();
      if(!state.items.length) message='Добавьте изображение в коллекцию.';
      else if(message.startsWith('Нет связи')) message='';
    }
    catch { message='Нет связи с коллекцией изображений. Проверьте, запущено ли приложение.'; }
    finally { polling=false; }
  }
  return {
    get message() { return message; },
    get decoder() { return decode.kind || ''; },  // 'worker' или 'main' — для проверок
    // sound: {spectrumAt(x, age), drops: [{seed, age, strength}]} — для энергии акцентов.
    tick(dt, enabled, sound) {
      if(active && !enabled) {
        generation++; loading=''; dispose(previous); dispose(current); previous=current=null; nextPoll=0;
      }
      active=enabled;
      if(!active) return;
      const now=performance.now();
      if(now>=nextPoll && !polling) { nextPoll=now+2000; poll(); }
      if(!state.items.length) {
        if(current || previous || loading) { generation++; loading=''; dispose(current); dispose(previous); current=previous=null; }
        return;
      }
      const o=state.options;
      const start=Math.max(0,state.items.findIndex(i=>i.id===o.selected));
      const step=o.interval ? Math.max(0,Math.floor((Date.now()/1000-o.started)/o.interval)) : 0;
      const item=state.items[(start+step)%state.items.length];
      if(item.id!==current?.id && item.id!==loading && now>=retryAt) load(item);
      transition=previous ? Math.min(1,(now-transitionStart)/1800) : 1;
      if(transition===1 && previous) { dispose(previous); previous=null; }
      if(sound) {
        for (const pic of [current, previous]) {
          if (pic) follow(pic.energy, spotEnergies(pic.spot, sound.spectrumAt, sound.drops, target), dt);
        }
      }
    },
    bindings() {
      const o=state.options;
      const old=previous||current;
      return {uniforms:{uImageAspect:current?.aspect||1,uOldImageAspect:old?.aspect||1,
        uImageMix:transition*transition*(3-2*transition),uImageReady:current?1:0,
        ...spotUniforms('uSpot',current?.spot,current?.energy),...spotUniforms('uOldSpot',old?.spot,old?.energy),
        imageFit:o.fit??0,imageFocus:[o.focus_x??0.5,1-(o.focus_y??0.5)]},
        textures:{uImage:current?.texture||emptyTexture,uOldImage:old?.texture||emptyTexture}};
    },
  };
}
