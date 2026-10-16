import { createPaletteUI } from "/static/palette-ui.js";

const HISTORY_SECONDS = 6;
const css = getComputedStyle(document.documentElement);
const color = (name) => css.getPropertyValue(name).trim();
const COLORS = {
  bass: color("--bass"), mid: color("--mid"), high: color("--high"),
  kick: color("--kick"), onset: color("--onset"), level: color("--accent"),
};

const METERS = [
  ["bass", "бас"], ["mid", "середина"], ["high", "верха"],
  ["level", "громкость"], ["kick", "бочка"], ["onset", "онсет"],
  ["energy", "энергия"], ["punch", "панч"], ["density", "плотность"], ["brightness", "яркость тембра"],
];
COLORS.energy = COLORS.punch = COLORS.density = COLORS.brightness = color("--muted");

const state = { hello: null, frame: null, strips: [], history: [], last: null };

const $ = (id) => document.getElementById(id);
const canvases = { strips: [], spectrum: $("spectrum"), history: $("history") };

// ---------- связь с ядром ----------

let socket;

function connect() {
  socket = new WebSocket(`ws://${location.host}/ws`);
  socket.onopen = () => setChip("connection", "на связи", "on");
  socket.onclose = () => {
    setChip("connection", "нет связи", "off");
    setTimeout(connect, 1000);
  };
  socket.onmessage = (event) => handle(JSON.parse(event.data));
}

function handle(message) {
  if (message.type === "hello") {
    state.hello = message;
    setChip("device", `${message.device} · ${message.sample_rate} Гц`);
    buildEffects(message.effects, message.effect);
    buildStrips(message.devices, message.effects);
  } else if (message.type === "devices") {
    markEffect(message.effect);
    updateStrips(message.devices);
  } else if (message.type === "frame") {
    onFrame(message);
  } else {
    palette.handle(message);
  }
}

function onFrame(message) {
  const f = message.features;
  state.frame = f;
  state.strips = message.strips.map((b64) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)));
  const prev = state.last;
  state.history.push({
    bass: f.bass, mid: f.mid, high: f.high, level: f.level,
    kick: prev !== null && f.kick_count !== prev.kick_count,
    onset: prev !== null && f.onset_count !== prev.onset_count,
  });
  const limit = Math.max(60, Math.round(HISTORY_SECONDS * (message.fps || 60)));
  if (state.history.length > limit) state.history.splice(0, state.history.length - limit);
  state.last = f;
  setChip("fps", `${message.fps.toFixed(0)} fps`);
}

function setChip(id, text, cls) {
  const el = $(id);
  el.textContent = text;
  if (cls) el.className = `chip ${cls}`;
}

const send = (command) => socket.send(JSON.stringify(command));

function element(tag, props = {}, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children);
  return el;
}

function buildStrips(devices, effects) {
  canvases.strips = [];
  $("strips").replaceChildren(...devices.map((device, index) => {
    const canvas = element("canvas", { className: "strip" });
    canvases.strips.push(canvas);
    const where = device.host ? `${device.host} · ${device.arch}` : "только превью";

    const effect = element("select", { className: "effect" },
      ...effects.map(({ name, title }) => element("option", { value: name, textContent: title })));
    effect.onchange = () => send({ type: "set_device", index, effect: effect.value });

    const brightness = element("input", { className: "brightness", type: "range", min: 0, max: 100, step: 1 });
    const percent = element("span", { className: "percent" });
    brightness.oninput = () => {
      percent.textContent = `${brightness.value}%`;
      send({ type: "set_device", index, brightness: brightness.value / 100 });
    };

    const enabled = element("input", { className: "enabled", type: "checkbox" });
    enabled.onchange = () => send({ type: "set_device", index, enabled: enabled.checked });
    const toggle = element("label", { className: "toggle", title: "Выключено: лента показывает собственные эффекты WLED" },
      enabled, element("span", { textContent: "Chromatica" }));
    if (!device.host) toggle.hidden = true;

    const box = element("div", { className: "strip-box" },
      element("div", { className: "strip-label" },
        element("span", { textContent: `${device.name} · ${where}` }),
        element("span", { textContent: `${device.n_leds} LED · ${device.fps} кадров/с` })),
      canvas,
      element("div", { className: "strip-controls" }, effect, brightness, percent, toggle));
    return box;
  }));
  updateStrips(devices);
}

function updateStrips(devices) {
  devices.forEach((device, i) => {
    const box = $("strips").children[i];
    if (!box) return;
    box.querySelector(".effect").value = device.effect;
    const brightness = box.querySelector(".brightness");
    if (document.activeElement !== brightness) brightness.value = Math.round(device.brightness * 100);
    box.querySelector(".percent").textContent = `${brightness.value}%`;
    box.querySelector(".enabled").checked = device.enabled;
    box.classList.toggle("released", !device.enabled);
  });
}

function buildEffects(effects, current) {
  const button = ({ name, title }) => {
    const el = element("button", { textContent: title });
    el.dataset.name = name;
    el.onclick = () => send({ type: "set_effect", name });
    return el;
  };
  const background = effects.filter((e) => e.background);
  $("effects").replaceChildren(
    ...effects.filter((e) => !e.background).map(button),
    ...(background.length ? [element("span", { className: "group", textContent: "фон" }), ...background.map(button)] : []),
  );
  markEffect(current);
}

function markEffect(name) {
  for (const button of $("effects").querySelectorAll("button")) {
    button.classList.toggle("active", button.dataset.name === name);
  }
}

function buildMeters() {
  $("meters").replaceChildren(...METERS.map(([key, label]) => {
    const row = document.createElement("div");
    row.className = "meter";
    row.style.setProperty("--c", COLORS[key]);
    row.innerHTML = `<span>${label}</span><div class="bar"><div class="fill"></div></div><span class="value">0</span>`;
    row.dataset.key = key;
    return row;
  }));
}

function updateMeters(f) {
  for (const row of $("meters").children) {
    const value = f[row.dataset.key];
    row.querySelector(".fill").style.width = `${(value * 100).toFixed(1)}%`;
    row.querySelector(".value").textContent = value.toFixed(2);
  }
}

// ---------- отрисовка ----------

function fit(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const width = Math.round(canvas.clientWidth * dpr);
  const height = Math.round(canvas.clientHeight * dpr);
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  return { ctx, width, height, dpr };
}

function drawStrip(canvas, px) {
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
}

function drawSpectrum() {
  const { ctx, width, height } = fit(canvases.spectrum);
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, width, height);
  const spectrum = state.frame?.spectrum;
  if (!spectrum) return;
  const n = spectrum.length;
  const step = width / n;
  for (let i = 0; i < n; i++) {
    const v = spectrum[i];
    const h = v * (height - 4);
    const hue = 350 - (i / n) * 260;
    ctx.fillStyle = `hsl(${hue} 90% ${35 + v * 30}%)`;
    ctx.fillRect(i * step + 1, height - h, Math.max(1, step - 2), h);
  }
}

function drawHistory() {
  const { ctx, width, height, dpr } = fit(canvases.history);
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, width, height);
  const items = state.history;
  if (items.length < 2) return;
  const limit = Math.max(items.length, 60 * HISTORY_SECONDS);
  const step = width / (limit - 1);
  const x0 = width - (items.length - 1) * step;
  const pad = 6 * dpr;
  const y = (v) => height - pad - v * (height - pad * 2);

  ctx.lineWidth = Math.max(1, dpr);
  items.forEach((item, i) => {
    const x = x0 + i * step;
    if (item.kick) {
      ctx.strokeStyle = "rgba(255,255,255,0.75)";
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
    } else if (item.onset) {
      ctx.strokeStyle = COLORS.onset;
      ctx.beginPath(); ctx.moveTo(x, height); ctx.lineTo(x, height - 14 * dpr); ctx.stroke();
    }
  });

  ctx.lineWidth = 1.5 * dpr;
  for (const key of ["bass", "mid", "high"]) {
    ctx.strokeStyle = COLORS[key];
    ctx.beginPath();
    items.forEach((item, i) => {
      const x = x0 + i * step;
      i ? ctx.lineTo(x, y(item[key])) : ctx.moveTo(x, y(item[key]));
    });
    ctx.stroke();
  }
}

function tick() {
  canvases.strips.forEach((canvas, i) => drawStrip(canvas, state.strips[i]));
  drawSpectrum();
  drawHistory();
  if (state.frame) updateMeters(state.frame);
  requestAnimationFrame(tick);
}

buildMeters();
const palette = createPaletteUI($("palette"), (command) => send(command));
connect();
requestAnimationFrame(tick);
