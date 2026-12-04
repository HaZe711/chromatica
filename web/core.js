// Общее для всех страниц пульта: связь с ядром, шина сообщений, помощники DOM и canvas.

const handlers = new Map();
let socket = null;
let queue = [];

export const state = {
  hello: null,       // сведения о звуке и список эффектов
  devices: null,     // последнее сообщение devices
  frame: null,       // последние признаки
  strips: [],        // пиксели лент последнего кадра (Uint8Array RGB)
  fps: 0,
  connected: false,
};

// on("frame", fn) — подписка на сообщения ядра; "*" — на все; "open"/"close" — на связь.
export function on(type, fn) {
  if (!handlers.has(type)) handlers.set(type, new Set());
  handlers.get(type).add(fn);
  return () => handlers.get(type).delete(fn);
}

function emit(type, message) {
  for (const fn of handlers.get(type) || []) fn(message);
  for (const fn of handlers.get("*") || []) fn(message);
}

export function send(command) {
  const text = JSON.stringify(command);
  if (socket?.readyState === WebSocket.OPEN) socket.send(text);
  else queue.push(text);
}

export function connect() {
  socket = new WebSocket(`ws://${location.host}/ws`);
  socket.onopen = () => {
    state.connected = true;
    for (const text of queue) socket.send(text);
    queue = [];
    emit("open", {});
  };
  socket.onclose = () => {
    state.connected = false;
    emit("close", {});
    setTimeout(connect, 1000);
  };
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.type === "hello") state.hello = message;
    else if (message.type === "devices") state.devices = message;
    else if (message.type === "frame") {
      state.frame = message.features;
      state.strips = message.strips.map((b64) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)));
      state.fps = message.fps;
    } else if (message.type === "notice") toast(message.message, message.error);
    emit(message.type, message);
  };
}

// ---------- DOM ----------

export function element(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "dataset") Object.assign(el.dataset, value);
    else if (key === "style" && typeof value === "object") Object.assign(el.style, value);
    else if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
    else if (key in el) el[key] = value;
    else el.setAttribute(key, value);
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export const $ = (selector, root = document) => root.querySelector(selector);

let toastTimer = 0;
export function toast(text, isError = false) {
  const el = $("#toast");
  el.textContent = text;
  el.className = `toast show${isError ? " error" : ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = "toast"; }, 4000);
}

// Кнопка-переключатель группы: buttons(["a", "А"], ...) → сегментированный контрол.
export function segmented(options, current, onPick) {
  const root = element("div", { className: "segmented" });
  const set = (value) => {
    for (const b of root.children) b.classList.toggle("active", b.dataset.value === String(value));
  };
  root.append(...options.map(([value, label, title]) =>
    element("button", { textContent: label, title: title || "", dataset: { value }, onclick: () => { set(value); onPick(value); } })));
  set(current);
  root.set = set;
  return root;
}

export const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
export const sectionName = (index) => index < 0 ? "—" : LETTERS[index % 26] + (index >= 26 ? Math.floor(index / 26) : "");
// Цвета меток частей: одинаковые части — одинаковый цвет на всех страницах.
export const sectionColor = (index, alpha = 1) =>
  index < 0 ? `rgba(120,125,140,${alpha})` : `hsla(${(index * 137.5 + 200) % 360} 70% 60% / ${alpha})`;

export function formatTime(seconds) {
  if (!Number.isFinite(seconds)) return "0:00";
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

// ---------- canvas ----------

export function fit(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const width = Math.max(1, Math.round(canvas.clientWidth * dpr));
  const height = Math.max(1, Math.round(canvas.clientHeight * dpr));
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  return { ctx, width, height, dpr };
}

// Лента на canvas: точки светодиодов со свечением вокруг.
export function drawStrip(canvas, px, dim = false) {
  const { ctx, width, height } = fit(canvas);
  ctx.globalCompositeOperation = "source-over";
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, width, height);
  const n = px ? px.length / 3 : 0;
  if (!n) return;
  const step = width / n;
  const y = height / 2;
  const glow = Math.min(height * 0.6, step * 3);
  const dot = Math.max(1.5, Math.min(step * 0.32, height * 0.18));
  ctx.globalAlpha = dim ? 0.35 : 1;
  ctx.globalCompositeOperation = "lighter";
  for (let i = 0; i < n; i++) {
    const r = px[i * 3], g = px[i * 3 + 1], b = px[i * 3 + 2];
    if (r + g + b === 0) continue;
    const x = (i + 0.5) * step;
    const gradient = ctx.createRadialGradient(x, y, 0, x, y, glow);
    gradient.addColorStop(0, `rgba(${r},${g},${b},0.55)`);
    gradient.addColorStop(1, `rgba(${r},${g},${b},0)`);
    ctx.fillStyle = gradient;
    ctx.fillRect(x - glow, y - glow, glow * 2, glow * 2);
  }
  ctx.globalCompositeOperation = "source-over";
  for (let i = 0; i < n; i++) {
    const r = px[i * 3], g = px[i * 3 + 1], b = px[i * 3 + 2];
    ctx.fillStyle = r + g + b === 0 ? "#1a1c22" : `rgb(${r},${g},${b})`;
    ctx.beginPath();
    ctx.arc((i + 0.5) * step, y, dot, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.globalAlpha = 1;
}

// Индекс ленты в последнем кадре по её ключу (кадр идёт в порядке state.devices).
export function stripPixels(key) {
  const i = state.devices?.devices.findIndex((d) => d.key === key) ?? -1;
  return i >= 0 ? state.strips[i] : null;
}

export const icons = {
  console: '<path d="M4 6h16M4 12h10M4 18h7"/><circle cx="18" cy="12" r="2"/><circle cx="15" cy="18" r="2"/>',
  strips: '<rect x="3" y="9" width="18" height="6" rx="3"/><circle cx="7" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="17" cy="12" r="1"/>',
  screen: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  tracks: '<circle cx="7" cy="17" r="3"/><circle cx="17" cy="15" r="3"/><path d="M10 17V5l10-2v12"/>',
  lab: '<path d="M3 12h3l3-7 4 14 3-7h5"/>',
  analysis: '<path d="M4 20V10M9 20V4M14 20v-7M19 20v-11"/>',
  director: '<path d="M4 20 14 10"/><path d="M15 3v3M15 12v3M11 7.5h2M17 7.5h3M18 4l-1.5 1.5M12 4l1.5 1.5"/>',
  workshop: '<path d="M14.5 5.5l4 4"/><path d="M3 21l3-1 11.5-11.5a2.1 2.1 0 0 0-3-3L3 17z"/><path d="M14 4l2-2 6 6-2 2"/>',
  power: '<path d="M12 3v9"/><path d="M6.3 7.5a8 8 0 1 0 11.4 0"/>',
};

export const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;

// Мел-спектр столбиками: басы слева, цвет от красного к синему.
// Полоски уровней признаков кадра: [[ключ, подпись, цвет, текст?], …]. Ключ может быть
// путём («pitch.height»); текст(frame) — что писать справа вместо числа. `update(frame)` — каждый кадр.
export function featureMeters(items) {
  const texts = new Map(items.filter((item) => item[3]).map(([key, , , text]) => [key, text]));
  const root = element("div", { className: "meters" }, ...items.map(([key, label, color]) => {
    const row = element("div", { className: "meter", dataset: { key } },
      element("span", { textContent: label }), element("div", { className: "bar" }, element("div", { className: "fill" })), element("span", { className: "value", textContent: "0" }));
    row.style.setProperty("--c", color);
    return row;
  }));
  root.update = (frame) => {
    if (!frame) return;
    for (const row of root.children) {
      const key = row.dataset.key;
      const value = key.split(".").reduce((obj, part) => obj?.[part], frame) ?? 0;
      row.querySelector(".fill").style.width = `${(value * 100).toFixed(1)}%`;
      row.querySelector(".value").textContent = texts.has(key) ? texts.get(key)(frame) : value.toFixed(2);
    }
  };
  return root;
}

export const BAND_METERS = [["bass", "бас", "var(--bass)"], ["mid", "середина", "var(--mid)"], ["high", "верха", "var(--high)"]];
// Высота основной мелодии (обычно вокала): полоска — где нота на шкале E2..C6, справа — нота.
export const PITCH_METERS = [
  ["pitch.height", "мелодия", "var(--pitch)", (f) => (f.pitch && f.pitch.note) || "—"],
  ["pitch.confidence", "уверенность", "var(--pitch)"],
];

export function drawSpectrum(canvas, values) {
  const { ctx, width, height } = fit(canvas);
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, width, height);
  if (!values) return;
  const n = values.length;
  const step = width / n;
  for (let i = 0; i < n; i++) {
    const v = values[i];
    const h = v * (height - 4);
    ctx.fillStyle = `hsl(${350 - (i / n) * 260} 90% ${35 + v * 30}%)`;
    ctx.fillRect(i * step + 1, height - h, Math.max(1, step - 2), h);
  }
}
