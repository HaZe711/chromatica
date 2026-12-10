// Лёгкий веб-пульт Chromatica для телефона/планшета (без WebGL):
// управляет сценами, палитрами и параметрами на ТВ и всех подключённых экранах.

const $ = (id) => document.getElementById(id);
const INTERVALS = [30, 60, 120, 300, 600];

const state = {
  connected: false,
  scenes: [],
  current: "",
  mode: "off",
  interval: 120,
  palettes: [],
  activePalette: "",
  adaptive: false,
  paramsByScene: new Map(),
};

let socket = null;
let syncTimer = 0;

function send(msg) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(msg));
}

const rgbCss = (rgb) => `rgb(${rgb.map((v) => Math.round(Math.min(Math.max(v, 0), 1) * 255)).join(",")})`;
function gradientCss(colors) {
  if (!colors?.length) return "linear-gradient(90deg, #ff3366, #ffcc33, #33ddaa, #3388ff)";
  return `linear-gradient(90deg, ${colors.map((c, i) => `${rgbCss(c)} ${(i / Math.max(1, colors.length - 1) * 100).toFixed(0)}%`).join(", ")})`;
}
function pickAccent(colors) {
  if (!colors?.length) return "#8b7bff";
  let best = colors[0], score = -1;
  for (const c of colors) {
    const mx = Math.max(...c), mn = Math.min(...c);
    const s = (mx > 0 ? (mx - mn) / mx : 0) * 0.7 + mx * 0.5;
    if (s > score) { score = s; best = c; }
  }
  return rgbCss(best.map((v) => Math.min(1, v * 0.95 + 0.08)));
}

function screensLabel(n) {
  const m10 = n % 10, m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return `${n} экран`;
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return `${n} экрана`;
  return `${n} экранов`;
}

// ---------- вкладки ----------

const tabs = [...document.querySelectorAll(".tab")];
const panes = {
  scenes: $("tab-scenes"),
  params: $("tab-params"),
  palette: $("tab-palette"),
};
for (const btn of tabs) {
  btn.onclick = () => {
    const key = btn.dataset.tab;
    tabs.forEach((b) => b.classList.toggle("active", b === btn));
    for (const [k, el] of Object.entries(panes)) el.hidden = k !== key;
  };
}

// ---------- отрисовка ----------

function currentSceneObj() {
  return state.scenes.find((s) => s.name === state.current) || null;
}

function renderScenes() {
  const cur = currentSceneObj();
  $("scene-title").textContent = cur ? cur.title : (state.current || "Chromatica");
  const list = $("scene-list");
  list.replaceChildren(...state.scenes.map((scene) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "scene-btn" + (scene.name === state.current ? " active" : "");
    btn.innerHTML = `<span class="s-title"></span><span class="s-pal"></span>`;
    btn.querySelector(".s-title").textContent = scene.title;
    btn.querySelector(".s-pal").textContent = scene.palette || "";
    btn.onclick = () => send({ type: "screen_scene", name: scene.name });
    return btn;
  }));

  $("auto-mode").querySelectorAll("button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === state.mode);
  });
  const nearest = INTERVALS.reduce((b, v) => Math.abs(v - state.interval) < Math.abs(b - state.interval) ? v : b, INTERVALS[0]);
  $("auto-interval").value = String(nearest);
  $("auto-interval").hidden = state.mode !== "timer";
}

function renderParams() {
  const scene = currentSceneObj();
  const params = scene?.params || [];
  $("params-scene-name").textContent = scene ? `Настройки · ${scene.title}` : "Параметры сцены";
  $("btn-reset-params").hidden = params.length === 0;
  $("params-empty").hidden = params.length > 0;
  const saved = state.paramsByScene.get(state.current) || { values: {}, auto: {} };

  const container = $("params-list");
  container.replaceChildren(...params.map((p) => {
    const val = Number.isFinite(saved.values?.[p.name]) ? saved.values[p.name] : p.value;
    const isAuto = !!(p.auto && saved.auto?.[p.name]);

    const card = document.createElement("div");
    card.className = "param-card";
    const head = document.createElement("div");
    head.className = "param-head";
    const label = document.createElement("span");
    label.className = "param-label";
    label.textContent = p.label || p.name;

    const right = document.createElement("div");
    right.className = "param-right";
    const valEl = document.createElement("span");
    valEl.className = "param-val";
    valEl.textContent = val.toFixed(2);

    const autoBtn = document.createElement("button");
    autoBtn.type = "button";
    autoBtn.className = "auto-btn" + (isAuto ? " on" : "");
    autoBtn.textContent = "авто";
    autoBtn.hidden = !p.auto;

    const input = document.createElement("input");
    input.type = "range";
    input.min = p.min;
    input.max = p.max;
    input.step = (p.max - p.min) / 100;
    input.value = val;
    input.disabled = isAuto;

    const pushParam = (immediate = false) => {
      const entry = state.paramsByScene.get(scene.name) || { values: {}, auto: {} };
      entry.values[p.name] = Number(input.value);
      state.paramsByScene.set(scene.name, entry);
      const emit = () => send({ type: "scene_params", scene: scene.name, values: { [p.name]: Number(input.value) } });
      clearTimeout(syncTimer);
      if (immediate) emit();
      else syncTimer = setTimeout(emit, 35);
    };

    input.oninput = () => {
      valEl.textContent = Number(input.value).toFixed(2);
      pushParam(false);
    };
    input.onchange = () => pushParam(true);

    autoBtn.onclick = () => {
      const entry = state.paramsByScene.get(scene.name) || { values: {}, auto: {} };
      const next = !entry.auto[p.name];
      entry.auto[p.name] = next;
      state.paramsByScene.set(scene.name, entry);
      autoBtn.classList.toggle("on", next);
      input.disabled = next;
      send({ type: "scene_params", scene: scene.name, auto: { [p.name]: next } });
    };

    right.append(valEl, autoBtn);
    head.append(label, right);
    card.append(head, input);
    return card;
  }));
}

function renderPalettes() {
  $("pal-adaptive").checked = state.adaptive;
  const list = $("palette-list");
  const modeCards = [
    { id: "__scene__", label: "Палитра сцены", sub: state.scenePalette || "" },
    { id: "__auto__", label: "Автоподбор", sub: state.autoCurrent || "" },
    { id: "__free__", label: "Свободный", sub: "Из музыки" },
  ].map((m) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pal-card" + (state.paletteMode === m.id ? " active" : "");
    btn.innerHTML = `<span class="pal-name"></span><span class="muted"></span>`;
    btn.querySelector(".pal-name").textContent = m.label;
    btn.querySelector(".muted").textContent = m.sub || "По музыке";
    btn.onclick = () => send({ type: "palette_select", name: m.id });
    return btn;
  });
  const presetCards = state.palettes.map((p) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pal-card" + (state.paletteMode === "preset" && p.name === state.activePalette ? " active" : "");
    btn.innerHTML = `<span class="pal-name"></span><span class="pal-bar"></span>`;
    btn.querySelector(".pal-name").textContent = p.name;
    btn.querySelector(".pal-bar").style.background = gradientCss(p.colors);
    btn.onclick = () => send({ type: "palette_select", name: p.name });
    return btn;
  });
  list.replaceChildren(...modeCards, ...presetCards);
}

// ---------- кнопки ----------

let remoteToastTimer = 0;
let remotePopTimer = 0;
let remoteUndoId = 0;

function showRemoteToast(msg) {
  if (!msg?.message) return;
  if (msg.ok && msg.sign) {
    const like = $("btn-like"), dis = $("btn-dislike");
    like.classList.remove("pop");
    dis.classList.remove("pop");
    const target = msg.sign > 0 ? like : dis;
    target.classList.add("pop");
    clearTimeout(remotePopTimer);
    remotePopTimer = setTimeout(() => target.classList.remove("pop"), 800);
  }
  const toast = $("remote-toast");
  const undoBtn = $("remote-toast-undo");
  remoteUndoId = msg.can_undo ? (msg.undo_id || 0) : 0;
  $("remote-toast-text").textContent = msg.message;
  undoBtn.hidden = !msg.can_undo;
  toast.classList.toggle("error", !msg.ok);
  toast.hidden = false;
  clearTimeout(remoteToastTimer);
  remoteToastTimer = setTimeout(() => { toast.hidden = true; }, msg.can_undo ? 4800 : 2500);
}

$("btn-prev").onclick = () => send({ type: "screen_prev" });
$("btn-next").onclick = () => send({ type: "screen_next" });
$("btn-like").onclick = () => send({ type: "taste_react", sign: 1 });
$("btn-dislike").onclick = () => send({ type: "taste_react", sign: -1 });
$("remote-toast-undo").onclick = () => {
  if (!remoteUndoId) return;
  send({ type: "taste_undo", id: remoteUndoId });
  remoteUndoId = 0;
  $("remote-toast").hidden = true;
};
$("auto-mode").querySelectorAll("button").forEach((btn) => {
  btn.onclick = () => send({ type: "screen_auto", mode: btn.dataset.mode });
});
$("auto-interval").onchange = () => send({ type: "screen_auto", interval: Number($("auto-interval").value) });
$("btn-reset-params").onclick = () => {
  if (state.current) send({ type: "scene_params_reset", scene: state.current });
};
$("pal-adaptive").onchange = () => send({ type: "palette_adaptive", enabled: $("pal-adaptive").checked });

// ---------- WebSocket ----------

function connect() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  socket = new WebSocket(`${proto}//${location.host}/ws?role=remote`);
  socket.onopen = () => {
    state.connected = true;
    $("audio-dot").classList.add("online");
  };
  socket.onclose = () => {
    state.connected = false;
    $("audio-dot").classList.remove("online");
    setTimeout(connect, 1000);
  };
  socket.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "clients") {
      $("clients-badge").textContent = screensLabel(Math.max(0, Number(msg.count) || 0));
      return;
    }
    if (msg.type === "taste_feedback") {
      showRemoteToast(msg);
      return;
    }
    if (msg.type === "palette" && msg.colors) {
      const root = document.documentElement.style;
      root.setProperty("--pal-gradient", gradientCss(msg.colors));
      root.setProperty("--accent", pickAccent(msg.colors));
      return;
    }
    if (msg.type === "palette_state") {
      state.palettes = msg.presets || [];
      state.paletteMode = msg.mode || "preset";
      state.scenePalette = msg.scene_palette || "";
      state.autoCurrent = msg.auto_current || "";
      state.activePalette = msg.current || msg.preset || "";
      state.adaptive = !!msg.adaptive;
      renderPalettes();
      return;
    }
    if (msg.type === "screen") {
      const changed = state.current !== (msg.current || "");
      state.current = msg.current || state.scenes[0]?.name || "";
      state.mode = msg.mode || "off";
      state.interval = msg.interval || 120;
      if (msg.scenes?.length) state.scenes = msg.scenes;
      renderScenes();
      if (changed || !$("params-list").children.length) renderParams();
      return;
    }
    if (msg.type === "scene_params_all" && msg.scenes) {
      for (const [k, v] of Object.entries(msg.scenes)) {
        state.paramsByScene.set(k, { values: { ...(v?.values || {}) }, auto: { ...(v?.auto || {}) } });
      }
      renderParams();
      return;
    }
    if (msg.type === "scene_params" && msg.scene) {
      if (msg.reset) state.paramsByScene.delete(msg.scene);
      else state.paramsByScene.set(msg.scene, { values: { ...(msg.values || {}) }, auto: { ...(msg.auto || {}) } });
      if (msg.scene === state.current && document.activeElement?.type !== "range") {
        renderParams();
      }
    }
  };
}

connect();
