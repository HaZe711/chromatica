import {imageAPI} from '/static/image-tools.js';

// Цветовые акценты картинки — до пяти заметных цветов (красный фон, жёлтый
// пояс, синие глаза). Цвета сравниваются в простом пространстве «оттенок ×
// насыщенность × яркость» (spotFeature, то же в image.glsl), а не по одному
// оттенку: так жёлтое солнце на красном фоне — разные акценты, хотя оттенки
// близки. Насыщенные пиксели раскладываются по ячейкам (24 оттенка × 4
// яркости), вес — насыщенность × яркость. Акцентом может стать и маленькое
// пятно: ячейке достаточно 0.4% всего цвета картинки. Берутся самые весомые
// ячейки, далёкие от уже выбранных. Каждому акценту — своя полоса спектра:
// тёмный слушает бас, светлый — верха.
export const SPOTS = 5;
const SPOT_APART = 0.3;  // минимальное расстояние между акцентами

export function spotFeature(r, g, b) {
  const max = Math.max(r, g, b), min = Math.min(r, g, b), s = max > 0 ? (max - min) / max : 0;
  let h = 0;
  if (max > min) h = max === r ? (g - b) / (max - min) : max === g ? 2 + (b - r) / (max - min) : 4 + (r - g) / (max - min);
  h = h / 6 * 2 * Math.PI;
  return [Math.cos(h) * s, Math.sin(h) * s, max * 0.8, s, max];
}

export function findSpots(pixels) {
  const HUES = 24, LEVELS = 4, cells = HUES * LEVELS;
  const weight = new Float32Array(cells), sum = new Float32Array(cells * 3);
  let colorful = 0, count = 0;
  for (let i = 0; i < pixels.length; i += 16) {  // каждый четвёртый пиксель
    const r = pixels[i] / 255, g = pixels[i + 1] / 255, b = pixels[i + 2] / 255;
    const [x, y, , s, v] = spotFeature(r, g, b);
    count++;
    if (s < 0.3 || v < 0.2) continue;
    const hue = ((Math.atan2(y, x) / (2 * Math.PI)) % 1 + 1) % 1;
    const cell = (Math.floor(hue * HUES) % HUES) * LEVELS + Math.min(LEVELS - 1, Math.floor((v - 0.2) / 0.8 * LEVELS));
    const w = s * v;
    weight[cell] += w;
    sum[cell * 3] += r * w; sum[cell * 3 + 1] += g * w; sum[cell * 3 + 2] += b * w;
    colorful += w;
  }
  const order = [...weight.keys()].sort((a, b) => weight[b] - weight[a]);
  const found = [];
  for (const k of order) {
    if (found.length === SPOTS || weight[k] < colorful * 0.004) break;
    const color = [0, 1, 2].map(c => sum[k * 3 + c] / weight[k]);
    const f = spotFeature(...color);
    if (found.some(o => Math.hypot(o.f[0] - f[0], o.f[1] - f[1], o.f[2] - f[2]) < SPOT_APART)) continue;
    found.push({color, f});
  }
  const amount = Math.min(1, colorful / Math.max(1, count) / 0.03);  // меньше ~3% цвета — акцентов нет
  const colors = new Float32Array(SPOTS * 3), hues = new Float32Array(SPOTS), strengths = new Float32Array(SPOTS), bands = new Float32Array(SPOTS);
  // Полосы по яркости акцента: тёмный — бас, светлый — верха.
  const luma = c => 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  const byLuma = found.map((s, i) => i).sort((a, b) => luma(found[a].color) - luma(found[b].color));
  found.forEach((spot, i) => {
    colors.set(spot.color, i * 3);
    hues[i] = ((Math.atan2(spot.f[1], spot.f[0]) / (2 * Math.PI)) % 1 + 1) % 1;
    strengths[i] = amount;  // маленький акцент вспыхивает так же сильно, как большой
    bands[i] = found.length > 1 ? 0.08 + 0.7 * byLuma.indexOf(i) / (found.length - 1) : 0.15;
  });
  return {colors, hues, strengths, bands};
}

function spotUniforms(prefix, spot) {
  const empty = new Float32Array(SPOTS);
  return {[prefix + 'Colors']: spot?.colors || new Float32Array(SPOTS * 3), [prefix + 'Hues']: {floats: spot?.hues || empty},
    [prefix + 'Strengths']: {floats: spot?.strengths || empty}, [prefix + 'Bands']: {floats: spot?.bands || empty}};
}

// На видеокарте держатся только две картинки, даже при большой коллекции.
export function createImageScene(gl, emptyTexture) {
  let state = {items:[],options:{}}, current = null, previous = null;
  let transition = 1, transitionStart = 0, polling = false, loading = '', nextPoll = 0, retryAt = 0;
  let message = 'Загрузка коллекции…', active = false, generation = 0;
  const dispose = item => { if (item) gl.deleteTexture(item.texture); };
  async function load(item) {
    const ticket = ++generation;
    loading = item.id;
    try {
      const response = await fetch(`/api/images/${item.id}.jpg`);
      if (!response.ok) throw new Error('Изображение недоступно. Выберите другое на вкладке «Экран».');
      const bitmap = await createImageBitmap(await response.blob());
      let data, width, height;
      try {
        const canvas = document.createElement('canvas');
        // Keep arbitrary external API uploads bounded too.
        const scale = Math.min(1,1600 / Math.max(bitmap.width,bitmap.height));
        width = canvas.width = Math.max(1,Math.round(bitmap.width*scale));
        height = canvas.height = Math.max(1,Math.round(bitmap.height*scale));
        const ctx = canvas.getContext('2d',{willReadFrequently:true});
        ctx.drawImage(bitmap,0,0,width,height);
        data = ctx.getImageData(0,0,width,height);
      } finally { bitmap.close(); }
      if (ticket !== generation || !active) return;
      // Store contour strength in alpha. Original RGB stays untouched.
      const spot = findSpots(data.data);
      const gray = new Float32Array(width*height);
      for (let i=0;i<gray.length;i++) gray[i] = (data.data[i*4]*0.2126+data.data[i*4+1]*0.7152+data.data[i*4+2]*0.0722)/255;
      for (let y=0;y<height;y++) for(let x=0;x<width;x++) {
        const l=Math.max(0,x-1),r=Math.min(width-1,x+1),b=Math.max(0,y-1),t=Math.min(height-1,y+1);
        const gx=gray[b*width+r]+2*gray[y*width+r]+gray[t*width+r]-gray[b*width+l]-2*gray[y*width+l]-gray[t*width+l];
        const gy=gray[t*width+l]+2*gray[t*width+x]+gray[t*width+r]-gray[b*width+l]-2*gray[b*width+x]-gray[b*width+r];
        data.data[(y*width+x)*4+3]=Math.min(255,Math.hypot(gx,gy)*180);
      }
      const texture=gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D,texture);
      // Typed-array upload has explicit row order: reverse rows for GL UV coordinates.
      const flipped=new Uint8Array(data.data.length);
      for(let y=0;y<height;y++) flipped.set(data.data.subarray(y*width*4,(y+1)*width*4),(height-1-y)*width*4);
      gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,width,height,0,gl.RGBA,gl.UNSIGNED_BYTE,flipped);
      // Мипмапы: сцена берёт размытую копию для засветки вокруг акцентов.
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
      dispose(previous); previous=current; current={id:item.id,texture,aspect:width/height,spot};
      transition=previous ? 0 : 1; transitionStart=performance.now(); message='';
    } catch(error) {
      if(ticket===generation) { message=error.message || 'Не удалось открыть изображение.'; retryAt=performance.now()+10000; }
    } finally { if(ticket===generation) loading=''; }
  }
  async function poll() {
    polling=true;
    try {
      state=await imageAPI();
      if(!state.items.length) message='Добавьте изображение на вкладке «Экран» в пульте.';
      else if(message.startsWith('Нет связи')) message='';
    }
    catch { message='Нет связи с коллекцией изображений. Проверьте, запущено ли приложение.'; }
    finally { polling=false; }
  }
  return {
    get message() { return message; },
    tick(dt, enabled) {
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
    },
    bindings() {
      const o=state.options;
      return {uniforms:{uImageAspect:current?.aspect||1,uOldImageAspect:previous?.aspect||current?.aspect||1,
        uImageMix:transition*transition*(3-2*transition),uImageReady:current?1:0,
        ...spotUniforms('uSpot',current?.spot),...spotUniforms('uOldSpot',(previous||current)?.spot),
        imageFit:o.fit??0,imageFocus:[o.focus_x??0.5,1-(o.focus_y??0.5)]},
        textures:{uImage:current?.texture||emptyTexture,uOldImage:previous?.texture||current?.texture||emptyTexture}};
    },
  };
}
