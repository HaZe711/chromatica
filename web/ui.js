// Интерфейс самостоятельного визуализатора Chromatica:
// плавающий нижний док, витрина сцен с автосменой, шторка параметров,
// панель палитры и коллекция изображений.

import { prepareImage, imageAPI } from "/static/image-tools.js";

const ICONS = {
  prev: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>',
  next: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18l6-6-6-6"/></svg>',
  tune: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="2.2" fill="currentColor"/><circle cx="15" cy="17" r="2.2" fill="currentColor"/></svg>',
  images: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="M21 16l-5-5-7 7"/></svg>',
  tv: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="4.5" width="19" height="13" rx="2.5"/><path d="M8 20.5h8M12 17.5v3"/></svg>',
  fs: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>',
  fsExit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/></svg>',
  close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>',
  heart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20.4s-7.4-4.7-9.2-9.2C1.6 8.2 3.3 5 6.6 5c2 0 3.6 1.1 5.4 3.1C13.8 6.1 15.4 5 17.4 5c3.3 0 5 3.2 3.8 6.2-1.8 4.5-9.2 9.2-9.2 9.2z"/></svg>',
  dislike: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M17 3h3a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1h-3"/><path d="M17 13l-3.4 6.6a1.5 1.5 0 0 1-2.8-.7V14H5.3a2 2 0 0 1-2-2.4l1.2-6.6A2.2 2.2 0 0 1 6.7 3H17v10z"/></svg>',
};

const INTERVALS = [30, 60, 120, 300, 600];

const rgbCss = (rgb) => `rgb(${rgb.map((v) => Math.round(Math.min(Math.max(v, 0), 1) * 255)).join(",")})`;
const rgbaCss = (rgb, a) => `rgba(${rgb.map((v) => Math.round(Math.min(Math.max(v, 0), 1) * 255)).join(",")},${a})`;
const gradientCss = (colors) => {
  if (!colors?.length) return "linear-gradient(90deg, #ff3366, #ffcc33, #33ddaa, #3388ff)";
  const stops = colors.map((c, i) => `${rgbCss(c)} ${(i / Math.max(1, colors.length - 1) * 100).toFixed(0)}%`);
  return `linear-gradient(90deg, ${stops.join(", ")})`;
};

// Стилизованные векторные миниатюры сцен в цветах их родной палитры.
function sceneThumbSvg(name, rawColors) {
  const fallback = [[1, 0.2, 0.5], [1, 0.7, 0.2], [0.2, 0.9, 0.7], [0.2, 0.5, 1], [0.6, 0.25, 1], [1, 0.4, 0.7]];
  const cs = rawColors?.length === 6 ? rawColors : fallback;
  const c = (i, a = 1) => (a < 1 ? rgbaCss(cs[i % 6], a) : rgbCss(cs[i % 6]));
  const uid = `th-${name}`;
  const wrap = (defs, body) =>
    `<svg viewBox="0 0 160 100" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><defs>${defs}</defs><rect width="160" height="100" fill="#07090f"/>${body}</svg>`;

  if (name === "aurora") {
    return wrap(
      `<linearGradient id="${uid}a" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="${c(0)}"/><stop offset="55%" stop-color="${c(2)}"/><stop offset="100%" stop-color="${c(4)}" stop-opacity="0"/></linearGradient>
       <linearGradient id="${uid}b" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="${c(1)}"/><stop offset="70%" stop-color="${c(3)}" stop-opacity="0.2"/><stop offset="100%" stop-color="${c(3)}" stop-opacity="0"/></linearGradient>`,
      `<path d="M-10 62 Q35 28 78 44 T170 30 L170 68 L-10 68 Z" fill="url(#${uid}a)" opacity="0.78"/>
       <path d="M-10 54 Q52 14 102 36 T170 22 L170 66 L-10 66 Z" fill="url(#${uid}b)" opacity="0.58"/>
       <rect y="64" width="160" height="36" fill="${c(2, 0.16)}"/>
       <path d="M0 66 L12 56 L22 64 L34 52 L46 64 L62 57 L74 65 L92 55 L108 64 L124 53 L140 63 L152 55 L160 64 L160 68 L0 68 Z" fill="#05070c"/>
       <ellipse cx="80" cy="80" rx="58" ry="8" fill="${c(0, 0.22)}"/>`,
    );
  }
  if (name === "ripples") {
    return wrap(
      `<radialGradient id="${uid}bg"><stop offset="0%" stop-color="${c(2, 0.35)}"/><stop offset="100%" stop-color="${c(0, 0.14)}"/></radialGradient>`,
      `<rect width="160" height="100" fill="url(#${uid}bg)"/>
       <circle cx="58" cy="52" r="12" fill="none" stroke="${c(3)}" stroke-width="2" opacity="0.9"/>
       <circle cx="58" cy="52" r="24" fill="none" stroke="${c(2)}" stroke-width="1.5" opacity="0.65"/>
       <circle cx="58" cy="52" r="38" fill="none" stroke="${c(1)}" stroke-width="1" opacity="0.35"/>
       <circle cx="110" cy="38" r="10" fill="none" stroke="${c(4)}" stroke-width="1.8" opacity="0.85"/>
       <circle cx="110" cy="38" r="22" fill="none" stroke="${c(3)}" stroke-width="1.2" opacity="0.5"/>
       <circle cx="110" cy="38" r="34" fill="none" stroke="${c(2)}" stroke-width="0.9" opacity="0.28"/>`,
    );
  }
  if (name === "nebula") {
    return wrap(
      `<radialGradient id="${uid}n"><stop offset="0%" stop-color="${c(0, 0.55)}"/><stop offset="55%" stop-color="${c(4, 0.25)}"/><stop offset="100%" stop-color="#000" stop-opacity="0"/></radialGradient>
       <linearGradient id="${uid}r" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="${c(0)}"/><stop offset="50%" stop-color="${c(2)}"/><stop offset="100%" stop-color="${c(4)}"/></linearGradient>`,
      `<circle cx="80" cy="50" r="48" fill="url(#${uid}n)"/>
       <circle cx="80" cy="50" r="30" fill="none" stroke="${c(3, 0.35)}" stroke-width="9" stroke-dasharray="18 8" transform="rotate(20 80 50)"/>
       <circle cx="80" cy="50" r="22" fill="none" stroke="url(#${uid}r)" stroke-width="3.5"/>
       <circle cx="80" cy="50" r="8" fill="${c(1, 0.65)}"/>`,
    );
  }
  if (name === "paint") {
    return wrap(
      `<linearGradient id="${uid}p1" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="${c(0)}"/><stop offset="50%" stop-color="${c(2)}"/><stop offset="100%" stop-color="${c(4)}"/></linearGradient>`,
      `<rect width="160" height="100" fill="${c(0, 0.7)}"/>
       <path d="M-10 38 C32 8 68 72 114 34 C138 14 156 28 170 42 L170 110 L-10 110 Z" fill="${c(2, 0.85)}"/>
       <path d="M-10 62 C38 36 74 92 126 52 C146 36 160 48 170 58 L170 110 L-10 110 Z" fill="${c(3, 0.85)}"/>
       <path d="M-10 78 C46 58 84 96 144 68 L170 84 L170 110 L-10 110 Z" fill="${c(4, 0.85)}"/>
       <path d="M8 34 C44 14 72 62 114 32" fill="none" stroke="rgba(255,255,255,0.35)" stroke-width="2" stroke-linecap="round"/>`,
    );
  }
  if (name === "swarm") {
    const dots = Array.from({ length: 34 }, (_, i) => {
      const a = (i / 34) * Math.PI * 2;
      const r = 20 + ((i * 19) % 18);
      const x = (80 + Math.cos(a) * r * 1.35).toFixed(1);
      const y = (50 + Math.sin(a) * r * 0.92).toFixed(1);
      const rad = (1.1 + (i % 3) * 0.65).toFixed(1);
      return `<circle cx="${x}" cy="${y}" r="${rad}" fill="${c(i)}" opacity="${(0.45 + (i % 4) * 0.15).toFixed(2)}"/>`;
    }).join("");
    return wrap(
      `<radialGradient id="${uid}s"><stop offset="0%" stop-color="${c(3, 0.25)}"/><stop offset="100%" stop-color="#000" stop-opacity="0"/></radialGradient>`,
      `<ellipse cx="80" cy="50" rx="56" ry="38" fill="url(#${uid}s)"/>${dots}`,
    );
  }
  if (name === "ink") {
    return wrap(
      `<radialGradient id="${uid}i1"><stop offset="0%" stop-color="${c(3, 0.85)}"/><stop offset="100%" stop-color="${c(1, 0)}"/></radialGradient>
       <radialGradient id="${uid}i2"><stop offset="0%" stop-color="${c(4, 0.75)}"/><stop offset="100%" stop-color="${c(0, 0)}"/></radialGradient>`,
      `<ellipse cx="58" cy="48" rx="44" ry="30" fill="url(#${uid}i1)" transform="rotate(-18 58 48)"/>
       <ellipse cx="106" cy="54" rx="40" ry="26" fill="url(#${uid}i2)" transform="rotate(24 106 54)"/>
       <path d="M18 68 C48 24 84 74 142 32" fill="none" stroke="${c(2, 0.6)}" stroke-width="5" stroke-linecap="round"/>`,
    );
  }
  if (name === "spectrum") {
    const heights = [28, 44, 58, 72, 62, 50, 66, 78, 54, 42, 60, 48, 34, 24];
    const bars = heights.map((h, i) => {
      const x = 14 + i * 9.5;
      const y = 78 - h * 0.75;
      return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="6" height="${(h * 0.75).toFixed(1)}" rx="2" fill="${c(Math.floor(i / 2.5))}"/>
              <rect x="${x.toFixed(1)}" y="80" width="6" height="${(h * 0.2).toFixed(1)}" rx="1.5" fill="${c(Math.floor(i / 2.5), 0.25)}"/>`;
    }).join("");
    return wrap("", bars);
  }
  if (name === "harp") {
    const lines = [18, 30, 42, 54, 66, 78].map((y, i) => {
      const amp = (i % 2 ? 1 : -1) * (4 + (i % 3) * 2);
      return `<path d="M8 ${y} Q48 ${y + amp} 80 ${y} T152 ${y}" fill="none" stroke="${c(i, 0.65)}" stroke-width="${(1.7 - i * 0.14).toFixed(1)}"/>`;
    }).join("");
    return wrap(
      `<linearGradient id="${uid}hp" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="${c(4)}" stop-opacity="0.15"/><stop offset="60%" stop-color="${c(2)}"/><stop offset="100%" stop-color="#fff"/></linearGradient>`,
      `${lines}
       <path d="M10 62 C34 58 46 32 72 42 C92 50 104 28 122 38" fill="none" stroke="url(#${uid}hp)" stroke-width="5.5" opacity="0.35" stroke-linecap="round"/>
       <path d="M10 62 C34 58 46 32 72 42 C92 50 104 28 122 38" fill="none" stroke="url(#${uid}hp)" stroke-width="2.4" stroke-linecap="round"/>
       <circle cx="122" cy="38" r="4.2" fill="#fff"/><circle cx="122" cy="38" r="9" fill="${c(0, 0.45)}"/>`,
    );
  }
  if (name === "ether") {
    return wrap(
      `<radialGradient id="${uid}e1"><stop offset="0%" stop-color="${c(3, 0.85)}"/><stop offset="65%" stop-color="${c(1, 0.35)}"/><stop offset="100%" stop-color="${c(0, 0)}"/></radialGradient>
       <linearGradient id="${uid}e2" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="${c(2)}"/><stop offset="50%" stop-color="${c(3)}"/><stop offset="100%" stop-color="${c(4)}"/></linearGradient>`,
      `<ellipse cx="80" cy="50" rx="58" ry="38" fill="url(#${uid}e1)" opacity="0.65"/>
       <path d="M22 52 C42 20 68 82 96 42 C114 18 130 34 142 50" fill="none" stroke="${c(2, 0.55)}" stroke-width="6" stroke-linecap="round"/>
       <path d="M28 62 C54 34 74 74 110 38 C126 24 136 40 144 48" fill="none" stroke="${c(4, 0.45)}" stroke-width="3.5" stroke-linecap="round"/>
       <circle cx="80" cy="50" r="22" fill="none" stroke="url(#${uid}e2)" stroke-width="2.6" opacity="0.95"/>
       <circle cx="104" cy="38" r="4" fill="#fff" opacity="0.9"/><circle cx="54" cy="60" r="3" fill="${c(3)}" opacity="0.85"/>`,
    );
  }
  if (name === "image") {
    return wrap(
      `<linearGradient id="${uid}im" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="${c(0, 0.7)}"/><stop offset="55%" stop-color="${c(2, 0.65)}"/><stop offset="100%" stop-color="${c(4, 0.8)}"/></linearGradient>`,
      `<rect x="18" y="12" width="124" height="76" rx="8" fill="url(#${uid}im)" stroke="rgba(255,255,255,0.22)"/>
       <circle cx="54" cy="36" r="10" fill="${c(3, 0.9)}"/>
       <path d="M22 84 L58 50 L86 72 L110 46 L138 84 Z" fill="rgba(8,10,16,0.58)"/>`,
    );
  }
  // Запасная миниатюра для новых пользовательских .glsl-сцен
  return wrap(
    `<linearGradient id="${uid}f" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="${c(0, 0.75)}"/><stop offset="50%" stop-color="${c(2, 0.7)}"/><stop offset="100%" stop-color="${c(4, 0.75)}"/></linearGradient>`,
    `<rect width="160" height="100" fill="url(#${uid}f)" opacity="0.55"/><circle cx="80" cy="50" r="24" fill="${c(1, 0.45)}"/>`,
  );
}

// Выбираем яркий, но не кислотный цвет из палитры для системного акцента интерфейса.
function pickAccent(colors) {
  if (!colors?.length) return "#8b7bff";
  let best = colors[0], bestScore = -1;
  for (const c of colors) {
    const mx = Math.max(...c), mn = Math.min(...c);
    const sat = mx > 0 ? (mx - mn) / mx : 0;
    const score = sat * 0.7 + mx * 0.5;
    if (score > bestScore) { bestScore = score; best = c; }
  }
  const boost = Math.max(0.68, Math.max(...best));
  const k = Math.max(...best) > 0.01 ? boost / Math.max(...best) : 1;
  return rgbCss(best.map((v) => Math.min(1, v * k * 0.92 + 0.08)));
}

export function setRangeFill(input) {
  const min = Number(input.min || 0), max = Number(input.max || 1), val = Number(input.value || 0);
  const pct = max > min ? ((val - min) / (max - min)) * 100 : 0;
  input.style.setProperty("--pct", `${Math.min(100, Math.max(0, pct)).toFixed(1)}%`);
}

export function createScreenUI({
  send, onSelectScene, onStepScene, onToggleFullscreen, onResetParams, onQualityMode, onToggleCleanMode, paletteUI,
}) {
  const $ = (id) => document.getElementById(id);

  // Расставляем SVG-иконки
  $("btn-prev").innerHTML = ICONS.prev;
  $("btn-next").innerHTML = ICONS.next;
  $("btn-like").innerHTML = ICONS.heart;
  $("btn-dislike").innerHTML = ICONS.dislike;
  $("btn-tune").innerHTML = ICONS.tune;
  $("btn-images").innerHTML = ICONS.images;
  $("btn-tv").innerHTML = ICONS.tv;
  $("btn-fs").innerHTML = ICONS.fs;
  document.querySelectorAll("[data-close]").forEach((btn) => { btn.innerHTML = ICONS.close; });

  const dock = $("hud");
  const meter = $("audio-meter");
  const meterBars = [...meter.querySelectorAll("i")];
  const toast = $("scene-toast");
  const toastTitle = $("scene-toast-title");
  const tasteToast = $("taste-toast");
  const tasteToastText = $("taste-toast-text");
  const tasteToastUndo = $("taste-toast-undo");
  const likeBtn = $("btn-like");
  const dislikeBtn = $("btn-dislike");
  const panels = {
    scenes: { el: $("panel-scenes"), btn: $("btn-scenes") },
    palette: { el: $("panel-palette"), btn: $("btn-palette") },
    tune: { el: $("panel-tune"), btn: $("btn-tune") },
    images: { el: $("panel-images"), btn: $("btn-images") },
    tv: { el: $("panel-tv"), btn: $("btn-tv") },
  };

  let activePanel = null;
  let toastTimer = 0;
  let tasteToastTimer = 0;
  let tastePopTimer = 0;
  let lastUndoId = 0;
  let presetColors = new Map();
  let sceneList = [];
  let currentSceneName = "";
  let gridSignature = "";
  let screenState = { mode: "off", interval: 120 };

  function updateTasteTooltips() {
    const autoOn = screenState.mode !== "off";
    likeBtn.title = autoOn
      ? "Нравится — запомнить сцену и цвета для такой музыки (L)"
      : "Нравится — запомнить эти цвета для такой музыки (L)";
    dislikeBtn.title = autoOn
      ? "Не подходит — сменить сцену и запомнить на будущее (X)"
      : "Не подходит — сменить палитру и запомнить на будущее (X)";
  }

  function pulseTasteButton(sign) {
    likeBtn.classList.remove("pop");
    dislikeBtn.classList.remove("pop");
    const target = sign > 0 ? likeBtn : sign < 0 ? dislikeBtn : null;
    if (!target) return;
    void target.offsetWidth;
    target.classList.add("pop");
    clearTimeout(tastePopTimer);
    tastePopTimer = setTimeout(() => target.classList.remove("pop"), 850);
  }

  function hideTasteToast() {
    tasteToast.classList.remove("show");
    clearTimeout(tasteToastTimer);
    tasteToastTimer = setTimeout(() => {
      if (!tasteToast.classList.contains("show")) tasteToast.hidden = true;
    }, 300);
  }

  function scheduleTasteToastHide(ms = 4600) {
    clearTimeout(tasteToastTimer);
    tasteToastTimer = setTimeout(hideTasteToast, ms);
  }

  function showTasteFeedback(msg) {
    if (!msg?.message) return;
    if (msg.ok && msg.sign) pulseTasteButton(msg.sign);
    lastUndoId = msg.can_undo ? (msg.undo_id || 0) : 0;
    tasteToastText.textContent = msg.message;
    tasteToastUndo.hidden = !msg.can_undo;
    tasteToast.classList.toggle("like", !!msg.ok && msg.sign > 0);
    tasteToast.classList.toggle("dislike", !!msg.ok && msg.sign < 0);
    tasteToast.classList.toggle("error", !msg.ok);
    tasteToast.classList.toggle("above-panel", activePanel !== null && activePanel !== "tune");
    tasteToast.classList.toggle("low", activePanel === null && dock.classList.contains("hidden"));
    tasteToast.hidden = false;
    requestAnimationFrame(() => tasteToast.classList.add("show"));
    scheduleTasteToastHide(msg.can_undo ? 4800 : 2600);
  }

  tasteToast.addEventListener("mouseenter", () => clearTimeout(tasteToastTimer));
  tasteToast.addEventListener("mouseleave", () => scheduleTasteToastHide(2200));
  tasteToastUndo.onclick = () => {
    if (!lastUndoId) return;
    send({ type: "taste_undo", id: lastUndoId });
    lastUndoId = 0;
    hideTasteToast();
  };

  function openPanel(name) {
    const next = activePanel === name ? null : name;
    for (const [key, { el, btn }] of Object.entries(panels)) {
      const on = key === next;
      el.hidden = !on;
      btn.classList.toggle("active", on);
    }
    activePanel = next;
    tasteToast.classList.toggle("above-panel", activePanel !== null && activePanel !== "tune");
    if (next === "palette") paletteUI.draw();
    if (next === "images") refreshImages();
  }

  function closePanels() {
    if (activePanel) openPanel(null);
  }

  $("btn-prev").onclick = () => onStepScene(-1);
  $("btn-next").onclick = () => onStepScene(1);
  likeBtn.onclick = () => send({ type: "taste_react", sign: 1 });
  dislikeBtn.onclick = () => send({ type: "taste_react", sign: -1 });
  $("btn-scenes").onclick = () => openPanel("scenes");
  $("btn-palette").onclick = () => openPanel("palette");
  $("btn-tune").onclick = () => openPanel("tune");
  $("btn-images").onclick = () => openPanel("images");
  $("btn-tv").onclick = () => openPanel("tv");
  $("btn-fs").onclick = () => onToggleFullscreen();
  $("params-reset").onclick = () => onResetParams();
  document.querySelectorAll("[data-close]").forEach((btn) => { btn.onclick = closePanels; });

  // Панель «ТВ и экраны»
  const tvQuality = $("tv-quality");
  tvQuality.querySelectorAll("button").forEach((btn) => {
    btn.onclick = () => onQualityMode?.(btn.dataset.quality);
  });
  $("tv-clean-btn").onclick = () => onToggleCleanMode?.(true);
  $("tv-popup-btn").onclick = () => window.open("/?tv=1", "_blank", "noopener");

  async function copyUrl(text, btn) {
    if (!text) return;
    const prev = btn.textContent;
    try {
      await navigator.clipboard.writeText(text);
      btn.textContent = "Скопировано";
    } catch {
      btn.textContent = "Не удалось";
    }
    setTimeout(() => { btn.textContent = prev; }, 1400);
  }
  $("tv-copy-screen").onclick = () => copyUrl($("tv-url-screen").textContent, $("tv-copy-screen"));
  $("tv-copy-remote").onclick = () => copyUrl($("tv-url-remote").textContent, $("tv-copy-remote"));
  $("tv-lan-cmd").onclick = () => {
    navigator.clipboard?.writeText("start.bat --lan").catch(() => {});
  };

  function screensLabel(n) {
    const mod10 = n % 10, mod100 = n % 100;
    if (mod10 === 1 && mod100 !== 11) return `${n} экран`;
    if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${n} экрана`;
    return `${n} экранов`;
  }

  document.addEventListener("fullscreenchange", () => {
    $("btn-fs").innerHTML = document.fullscreenElement ? ICONS.fsExit : ICONS.fs;
  });

  // Автосмена сцен
  const autoMode = $("auto-mode");
  const autoInterval = $("auto-interval");
  autoMode.querySelectorAll("button").forEach((btn) => {
    btn.onclick = () => send({ type: "screen_auto", mode: btn.dataset.mode });
  });
  autoInterval.onchange = () => send({ type: "screen_auto", interval: Number(autoInterval.value) });

  function updateActiveSceneCard() {
    for (const card of $("scene-grid").children) {
      card.classList.toggle("active", card.dataset.scene === currentSceneName);
    }
  }

  function renderSceneGrid() {
    const grid = $("scene-grid");
    $("scenes-count").textContent = sceneList.length ? `${sceneList.length}` : "";
    const sig = JSON.stringify(sceneList.map((s) => [s.name, s.title, s.palette, presetColors.get(s.palette) || null]));
    if (sig === gridSignature) return updateActiveSceneCard();
    gridSignature = sig;
    grid.replaceChildren(...sceneList.map((scene) => {
      const card = document.createElement("button");
      card.type = "button";
      card.dataset.scene = scene.name;
      card.className = "scene-card" + (scene.name === currentSceneName ? " active" : "");
      const thumb = document.createElement("div");
      thumb.className = "scene-card-thumb";
      thumb.innerHTML = sceneThumbSvg(scene.name, presetColors.get(scene.palette));
      const meta = document.createElement("div");
      meta.className = "scene-card-meta";
      const name = document.createElement("span");
      name.className = "scene-card-name";
      name.textContent = scene.title;
      const pal = document.createElement("span");
      pal.className = "scene-card-pal";
      pal.textContent = scene.palette;
      meta.append(name, pal);
      card.append(thumb, meta);
      card.onclick = () => onSelectScene(scene.name);
      return card;
    }));
  }

  function renderAutoControls() {
    autoMode.querySelectorAll("button").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.mode === screenState.mode);
    });
    const nearest = INTERVALS.reduce((best, v) =>
      Math.abs(v - screenState.interval) < Math.abs(best - screenState.interval) ? v : best, INTERVALS[0]);
    autoInterval.value = String(nearest);
    autoInterval.hidden = screenState.mode !== "timer";
    $("auto-dot").hidden = screenState.mode === "off";
    updateTasteTooltips();
  }

  // ---------- Коллекция изображений ----------

  let imgState = { items: [], options: {} };
  let imgItemsSignature = "";
  let imgBusy = false;
  let imgWrites = Promise.resolve();
  const imgStatus = $("image-status");
  const imgGallery = $("image-gallery");
  const imgDropzone = $("image-dropzone");
  const imgPicker = $("image-picker");
  const imgControls = [
    [$("img-fit"), "fit"],
    [$("img-focus-x"), "focus_x"],
    [$("img-focus-y"), "focus_y"],
    [$("img-interval"), "interval"],
  ];

  const reportImgError = (error) => { imgStatus.textContent = error.message || String(error); };
  const patchImages = (data) => {
    imgWrites = imgWrites.catch(() => {}).then(() => imageAPI("PATCH", data)).then(drawImages).catch(reportImgError);
    return imgWrites;
  };

  for (const [el, key] of imgControls) {
    el.onchange = () => patchImages({ [key]: Number(el.value) });
    if (el.type === "range") el.oninput = () => setRangeFill(el);
  }

  async function uploadFiles(files) {
    if (imgBusy || !files?.length) return;
    imgBusy = true;
    imgPicker.disabled = true;
    const errors = [];
    try {
      for (const [i, file] of [...files].entries()) {
        imgStatus.textContent = `Подготовка ${i + 1} из ${files.length}: ${file.name}`;
        try { drawImages(await imageAPI("POST", await prepareImage(file))); }
        catch (error) { errors.push(`${file.name}: ${error.message}`); }
      }
      imgStatus.textContent = errors.length
        ? errors.join(" · ")
        : "Готово. Нажмите на картинку, чтобы показать её на экране.";
    } finally {
      imgBusy = false;
      imgPicker.disabled = false;
      imgPicker.value = "";
    }
  }

  imgPicker.onchange = () => uploadFiles(imgPicker.files);
  imgDropzone.addEventListener("dragover", (e) => { e.preventDefault(); imgDropzone.classList.add("dropping"); });
  imgDropzone.addEventListener("dragleave", () => imgDropzone.classList.remove("dropping"));
  imgDropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    imgDropzone.classList.remove("dropping");
    uploadFiles(e.dataTransfer.files);
  });

  function drawImages(next) {
    imgState = next;
    $("images-count").textContent = `${next.items.length}/24`;
    for (const [el, key] of imgControls) {
      if (document.activeElement !== el && next.options[key] !== undefined) {
        el.value = String(next.options[key]);
        if (el.type === "range") setRangeFill(el);
      }
    }
    const itemsSig = JSON.stringify(next.items);
    if (itemsSig === imgItemsSignature) {
      for (const card of imgGallery.children) {
        card.classList.toggle("selected", card.dataset.id === next.options.selected);
      }
      return;
    }
    imgItemsSignature = itemsSig;
    imgGallery.replaceChildren(...next.items.map((item) => {
      const card = document.createElement("div");
      card.dataset.id = item.id;
      card.className = "image-card" + (next.options.selected === item.id ? " selected" : "");

      const thumb = document.createElement("button");
      thumb.type = "button";
      thumb.className = "image-thumb";
      thumb.title = `Показать «${item.name}»`;
      const img = document.createElement("img");
      img.src = `/api/images/${item.id}.jpg`;
      img.alt = item.name;
      img.loading = "lazy";
      thumb.append(img);
      thumb.onclick = async () => {
        try {
          drawImages(await imageAPI("PATCH", { selected: item.id }));
          onSelectScene("image");
        } catch (error) { reportImgError(error); }
      };

      const swatches = document.createElement("div");
      swatches.className = "image-swatches";
      for (const c of item.colors) {
        const s = document.createElement("span");
        s.style.background = rgbCss(c);
        swatches.append(s);
      }

      const meta = document.createElement("div");
      meta.className = "image-meta";
      const name = document.createElement("span");
      name.className = "image-name";
      name.textContent = item.name;
      name.title = item.name;

      const btns = document.createElement("div");
      btns.className = "image-btns";
      const palBtn = document.createElement("button");
      palBtn.type = "button";
      palBtn.className = "mini-btn";
      palBtn.textContent = "Цвета";
      palBtn.title = "Применить цвета этой картинки к палитре";
      palBtn.onclick = () => {
        item.colors.forEach((color, index) => send({ type: "palette_color", index, color }));
        imgStatus.textContent = "Цвета картинки применены к палитре.";
      };
      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "mini-btn danger";
      delBtn.textContent = "×";
      delBtn.title = "Удалить";
      delBtn.onclick = async () => {
        try { drawImages(await imageAPI("DELETE", undefined, item.id)); }
        catch (error) { reportImgError(error); }
      };
      btns.append(palBtn, delBtn);
      meta.append(name, btns);
      card.append(thumb, swatches, meta);
      return card;
    }));
  }

  async function refreshImages() {
    try { drawImages(await imageAPI()); } catch (error) { reportImgError(error); }
  }

  // ---------- Внешний API для visual.js ----------

  return {
    get hasOpenPanel() { return activePanel !== null; },
    isPointerInside() {
      if (dock.matches(":hover") || dock.contains(document.activeElement)) return true;
      if (!tasteToast.hidden && tasteToast.matches(":hover")) return true;
      if (!activePanel) return false;
      const el = panels[activePanel].el;
      return el.matches(":hover") || el.contains(document.activeElement);
    },
    showTasteFeedback,
    openPanel,
    closePanels,
    setScenes(list) {
      sceneList = list || [];
      renderSceneGrid();
    },
    setCurrentScene(name, title, hasParams, showToast) {
      currentSceneName = name;
      $("tune-title").textContent = title || name;
      $("params-empty").hidden = hasParams;
      $("params-reset").hidden = !hasParams;
      $("btn-images").classList.toggle("hinted", name === "image");
      renderSceneGrid();
      if (showToast && !activePanel && dock.classList.contains("hidden")) {
        toastTitle.textContent = title || name;
        toast.classList.add("show");
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => toast.classList.remove("show"), 1800);
      }
    },
    setScreenState(msg) {
      screenState = { mode: msg.mode || "off", interval: msg.interval || 120 };
      if (msg.scenes?.length) sceneList = msg.scenes;
      renderAutoControls();
      renderSceneGrid();
    },
    setHello(msg) {
      if (msg.device) {
        $("audio-device").textContent = `${msg.device} · ${Math.round((msg.sample_rate || 48000) / 1000)} кГц`;
      }
      const lanOn = !!msg.lan_enabled;
      const tvUrl = msg.tv_url || `${location.origin}/?tv=1`;
      const remoteUrl = msg.remote_url || `${location.origin}/remote`;
      $("tv-url-screen").textContent = tvUrl;
      $("tv-url-remote").textContent = remoteUrl;
      $("tv-open-screen").href = tvUrl;
      $("tv-open-remote").href = remoteUrl;
      const badge = $("tv-lan-badge");
      badge.textContent = lanOn ? "Wi-Fi активен" : "Только ПК";
      badge.classList.toggle("online", lanOn);
      $("tv-lan-hint").hidden = lanOn;
    },
    setClients(count) {
      const n = Math.max(1, Number(count) || 1);
      $("tv-clients").textContent = screensLabel(n);
      $("btn-tv").classList.toggle("hinted", n > 1);
    },
    setQualityMode(mode, scale) {
      tvQuality.querySelectorAll("button").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.quality === mode);
      });
      $("tv-scale-note").textContent = `${Math.round((scale || 1) * 100)}%`;
    },
    setCleanMode(enabled) {
      $("tv-clean-btn").textContent = enabled ? "Вернуть меню (H)" : "Чистый экран (без меню)";
    },
    setPaletteState(msg) {
      if (msg.presets) {
        presetColors = new Map(msg.presets.filter((p) => p.colors).map((p) => [p.name, p.colors]));
        renderSceneGrid();
      }
    },
    setLivePalette(colors) {
      const grad = gradientCss(colors);
      const accent = pickAccent(colors);
      const root = document.documentElement.style;
      if (root.getPropertyValue("--pal-gradient") !== grad) root.setProperty("--pal-gradient", grad);
      if (root.getPropertyValue("--accent") !== accent) {
        root.setProperty("--accent", accent);
        root.setProperty("--accent-soft", `color-mix(in srgb, ${accent} 22%, transparent)`);
      }
    },
    updateMeter(v, connected) {
      meter.classList.toggle("offline", !connected);
      meter.title = connected ? "Звук подключён" : "Нет связи с сервером";
      if (!connected) return;
      const levels = [v.bass, v.mid, v.high, v.level];
      for (let i = 0; i < meterBars.length; i++) {
        const s = Math.min(1, 0.16 + levels[i] * 0.92);
        meterBars[i].style.transform = `scaleY(${s.toFixed(2)})`;
      }
    },
  };
}
