// Анализ картинки для сцены «Изображение»: цветовые акценты и сила контуров.
// Модуль не трогает DOM, поэтому работает и в воркере (image-worker.js), и в
// главном потоке как запасной путь.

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
export const MAX_SIDE = 1600;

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
  return {colors, hues, strengths, bands, count: found.length};
}

// Готовит пиксели к загрузке в текстуру: сила контуров (Собель) уходит в альфу,
// RGB не меняется; строки переворачиваются под координаты GL. Возвращает новый
// буфер, исходный не трогает.
export function prepareTexturePixels(pixels, width, height) {
  const gray = new Float32Array(width * height);
  for (let i = 0; i < gray.length; i++) {
    gray[i] = (pixels[i * 4] * 0.2126 + pixels[i * 4 + 1] * 0.7152 + pixels[i * 4 + 2] * 0.0722) / 255;
  }
  const out = new Uint8Array(pixels.length);
  for (let y = 0; y < height; y++) {
    const b = Math.max(0, y - 1), t = Math.min(height - 1, y + 1);
    const row = (height - 1 - y) * width * 4;
    for (let x = 0; x < width; x++) {
      const l = Math.max(0, x - 1), r = Math.min(width - 1, x + 1);
      const gx = gray[b * width + r] + 2 * gray[y * width + r] + gray[t * width + r]
               - gray[b * width + l] - 2 * gray[y * width + l] - gray[t * width + l];
      const gy = gray[t * width + l] + 2 * gray[t * width + x] + gray[t * width + r]
               - gray[b * width + l] - 2 * gray[b * width + x] - gray[b * width + r];
      const src = (y * width + x) * 4, dst = row + x * 4;
      out[dst] = pixels[src]; out[dst + 1] = pixels[src + 1]; out[dst + 2] = pixels[src + 2];
      out[dst + 3] = Math.min(255, Math.hypot(gx, gy) * 180);
    }
  }
  return out;
}

// Полный разбор декодированной картинки: размер не больше MAX_SIDE по большей стороне.
// makeCanvas(w, h) — фабрика холста (OffscreenCanvas в воркере, <canvas> в окне).
export function analyzeBitmap(bitmap, makeCanvas) {
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const width = Math.max(1, Math.round(bitmap.width * scale));
  const height = Math.max(1, Math.round(bitmap.height * scale));
  const canvas = makeCanvas(width, height);
  const ctx = canvas.getContext('2d', {willReadFrequently: true});
  ctx.drawImage(bitmap, 0, 0, width, height);
  const data = ctx.getImageData(0, 0, width, height).data;
  return {width, height, spot: findSpots(data), pixels: prepareTexturePixels(data, width, height)};
}

// Энергия акцента на этом кадре — то же, что раньше считал шейдер в каждом пикселе.
// spectrumAt(x, age) — спектр полосы x (0..1) age секунд назад; drops — последние
// удары [{seed, age, strength}].
function bandAt(spectrumAt, band, age) {
  return (spectrumAt(band - 0.04, age) + spectrumAt(band, age) + spectrumAt(band + 0.04, age)) / 3;
}

function hash12(x, y) {
  // Тот же хеш, что hash12 в прелюдии шейдеров (Dave Hoskins).
  const fr = v => v - Math.floor(v);
  let px = fr(x * 0.1031), py = fr(y * 0.1031), pz = fr(x * 0.1031);
  const d = px * (py + 33.33) + py * (pz + 33.33) + pz * (px + 33.33);
  px += d; py += d; pz += d;
  return fr((px + py) * pz);
}

const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

export function spotEnergies(spot, spectrumAt, drops, out = new Float32Array(SPOTS)) {
  out.fill(0);
  if (!spot) return out;
  let found = 0;
  for (let k = 0; k < SPOTS; k++) if (spot.strengths[k] >= 1e-4) found++;
  for (let k = 0; k < SPOTS; k++) {
    if (spot.strengths[k] <= 0) continue;
    const band = spot.bands[k];
    const now = bandAt(spectrumAt, band, 0);
    const usual = (bandAt(spectrumAt, band, 0.5) + bandAt(spectrumAt, band, 1.0) + bandAt(spectrumAt, band, 1.5)) / 3;
    const rise = Math.max(now - bandAt(spectrumAt, band, 0.22), 0);
    const spec = Math.min(1.3, Math.max(0, smooth(0.03, 0.24, now - usual) + 2.2 * rise));
    let hit = 0;
    if (found > 0) {
      for (const d of drops) {
        if (d.age > 2.2) continue;
        // Ритмический перебор: каждый удар зажигает следующий акцент, порядок меняется циклами.
        const cycle = Math.floor(d.seed / found);
        const shift = Math.floor(hash12(cycle, 5.3) * found);
        const pick = ((d.seed % found) + shift) % found;
        if (pick === k) hit = Math.max(hit, Math.exp(-d.age * 2) * (0.45 + 0.85 * d.strength));
      }
    }
    out[k] = Math.max(spec * 0.75, hit);
  }
  return out;
}
