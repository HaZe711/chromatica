// Decode once, normalize orientation/size and extract a small representative palette.
export async function prepareImage(file) {
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) throw new Error('Поддерживаются JPEG, PNG и WebP.');
  if (file.size > 30 * 1024 * 1024) throw new Error('Файл больше 30 МБ. Уменьшите его перед загрузкой.');
  const bitmap = await createImageBitmap(file);
  try {
    const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#080a10'; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const jpeg = canvas.toDataURL('image/jpeg', 0.88).split(',')[1];
    const small = document.createElement('canvas'); small.width = small.height = 96;
    const sample = small.getContext('2d', {willReadFrequently: true});
    sample.drawImage(canvas, 0, 0, 96, 96);
    return {name: file.name, jpeg, colors: extractColors(sample.getImageData(0, 0, 96, 96).data)};
  } finally { bitmap.close(); }
}

export function extractColors(pixels) {
  const bins = new Map();
  for (let i = 0; i < pixels.length; i += 4) {
    const rgb = [pixels[i], pixels[i+1], pixels[i+2]];
    // Prefer color over large black/white borders, but keep a neutral fallback.
    const key = rgb.map(v => v >> 4).join(',');
    if (!bins.has(key)) bins.set(key, {sum:[0,0,0], count:0});
    const bin = bins.get(key); bin.count++;
    rgb.forEach((v,k) => bin.sum[k] += v);
  }
  let pool = [...bins.values()].map(b => ({rgb:b.sum.map(v => v / b.count / 255), count:b.count}));
  const colorful = pool.filter(b => Math.max(...b.rgb) - Math.min(...b.rgb) > 0.08);
  if (colorful.reduce((n,b) => n+b.count,0) > pixels.length / 4 * 0.08) pool = colorful;
  pool.sort((a,b) => b.count-a.count);
  const chosen = [pool[0]?.rgb || [0.5,0.5,0.5]];
  while (chosen.length < 6 && pool.length) {
    let best = -1, score = -1;
    pool.forEach((b,i) => {
      const distance = Math.min(...chosen.map(c => c.reduce((sum,v,k) => sum+(v-b.rgb[k])**2,0)));
      const value = distance * Math.sqrt(b.count);
      if (value > score) { score = value; best = i; }
    });
    if (score < 0.002) break;
    chosen.push(pool.splice(best,1)[0].rgb);
  }
  // Order by hue so the cyclic LED gradient has fewer abrupt complementary jumps.
  const hue = c => Math.atan2(Math.sqrt(3)*(c[1]-c[2]), 2*c[0]-c[1]-c[2]);
  chosen.sort((a,b) => hue(a)-hue(b));
  return Array.from({length:6}, (_,i) => chosen[Math.floor(i*chosen.length/6)].map(v => +v.toFixed(4)));
}

export async function imageAPI(method = 'GET', data, id = '') {
  const response = await fetch('/api/images' + (id ? '/' + encodeURIComponent(id) : ''), {
    method, cache:'no-store', headers: data ? {'Content-Type':'application/json'} : {},
    body: data ? JSON.stringify(data) : undefined,
  });
  if (!response.ok) throw new Error((await response.text()).slice(0,240) || 'Не удалось связаться с коллекцией.');
  return response.json();
}
