// Редактор выбранного эффекта Мастерской (docs/workshop.md, раздел 4).
//
// Сверху — название и пучки группы фишками. Слева — пространство-время: по
// горизонтали жизнь группы в долях, по вертикали светодиоды ленты (первый
// внизу); под ней — дорожки ключей открытой вкладки. Справа — вкладки
// свойств (как в ChromaWPF): Путь · Форма · Цвет · Свет · Время · Эффект; на
// вкладке с дорожками всегда выбран ключ, его значение правится сразу.
//
// Пространство-время: ромбик — ключ позиции; тянуть вверх-вниз — позиция,
// по горизонтали — время (Alt — без сетки), с Shift — размер в этом месте.
// Тянуть линию пучка — сдвинуть пучок во времени. Двойной клик — новый ключ
// позиции. Клик по пустому — перейти туда курсором.
// Дорожки: клик по ромбику — выбрать (Shift — добавить), тянуть — сдвинуть
// выбранные ключи; двойной клик — новый ключ со значением, которое там сейчас.

import { element, fit } from "/static/core.js";
import {
  EASES, GRADE_TRACKS, GRIDS, LANES, LIGHT_PRESETS, POSITION_PRESETS, RULES, SYMS, TRACKS, UNIT_TRACKS,
  clone, colorsAt, formatValue, fromLed, gradientAt, makeBeam, newId, numAt, paletteRgb,
  parseValue, rgbHex, sortKeys, toLed, unitLength, unlink, valueAt,
} from "/static/pages/workshop/model.js";

const L = 70;  // ширина подписей дорожек; пространство-время выровнено по ней же
const ROW = 20, DIAMOND = 5, RASTER_STEP = 2;
const GROUP_TABS = [
  ["move", "Путь", "Где пучок: позиция по ключам, симметрия, заготовки движения", ["pos"]],
  ["shape", "Форма", "Размер тела, мягкость краёв, хвост", ["size", "soft", "tail"]],
  ["color", "Цвет", "Градиент по телу пучка по ключам", ["color"]],
  ["light", "Свет", "Яркость по ключам, сила пучка", ["light"]],
  ["time", "Время", "Начало, длина и повтор пучка", null],
  ["effect", "Эффект", "Слой, длина, копии, библиотека", null],
];
const GRADE_TABS = [
  ["grade", "Итог", "Яркость, насыщенность и теплота по ключам", ["bright", "sat", "warm"]],
  ["effect", "Эффект", "Длина, библиотека", null],
];
const UNIT_HINT = {
  pos: "0.5 или 50% — доля ленты · 3 — третий светодиод · −5 — пятый с конца",
  size: "0.2 или 20% — доля ленты · 3 — светодиоды",
};

export function createEditor(ws) {
  const ed = { beamId: null, keys: new Set(), track: "pos", tab: "move", keyTab: "move" };
  let drag = null;
  const cache = { canvas: document.createElement("canvas"), key: "" };

  const empty = element("div", { className: "empty", textContent: "Выберите эффект на шкале — или поставьте из библиотеки двойным кликом по слою." });
  const title = element("input", { type: "text", className: "ws-ed-title", title: "Название эффекта", onchange: () => edit((c) => { c.name = title.value; }) });
  const kind = element("span", { className: "muted ws-ed-kind" });
  const chips = element("div", { className: "ws-chips" });
  const space = element("canvas", { className: "ws-space" });
  const dope = element("canvas", { className: "ws-dope" });
  const tabsBar = element("div", { className: "ws-ptabs" });
  const props = element("div", { className: "ws-props" });
  const side = element("div", { className: "ws-side-panel" }, tabsBar, props);
  const center = element("div", { className: "ws-ed-center" }, space, dope);
  const body = element("div", { className: "ws-ed-body" }, center, side);
  const removeButton = element("button", { className: "ws-mini danger", textContent: "Удалить эффект", title: "Убрать эффект со шкалы (или Delete после клика по нему на шкале)", onclick: () => ws.remove() });
  const head = element("div", { className: "ws-ed-head" }, title, kind, chips, removeButton);
  const root = element("div", { className: "ws-editor" }, empty, head, body);
  ws.focusEditor = () => root.scrollIntoView({ behavior: "smooth", block: "nearest" });

  // ---------- что правим ----------

  const clip = () => ws.single();
  const isGroup = () => clip()?.type === "group";
  const beam = () => (isGroup() ? clip().beams.find((b) => b.id === ed.beamId) || null : null);
  const tabs = () => (isGroup() ? GROUP_TABS : GRADE_TABS);
  const allTracks = () => (isGroup() ? TRACKS : GRADE_TRACKS);
  const tabOf = (id) => tabs().find(([t]) => t === id) || tabs()[0];
  // Дорожки под картинкой: открытой вкладки или последней вкладки с ключами.
  const rows = () => {
    const list = tabOf(ed.tab)[3] || tabOf(ed.keyTab)[3] || [allTracks()[0][0]];
    return allTracks().filter(([t]) => list.includes(t));
  };
  // Владелец ключей: пучок (время — от начала группы) или сам итог.
  function target() {
    const c = clip();
    if (!c) return null;
    if (c.type === "grade") return { item: c, at: 0, length: c.length, rep: 1 };
    const b = beam();
    return b ? { item: b, at: b.at, length: b.length, rep: Math.max(Math.round(b.repeat || 1), 1) } : null;
  }
  const m = () => {
    const b = beam();
    return b && (b.sym === "double" || b.sym === "double_mirror") ? Math.floor(ws.n() / 2) : ws.n();
  };
  const keysOf = (item, track) => {
    if (!item.keys) item.keys = {};
    if (!item.keys[track]?.length) item.keys[track] = [[0, clone(valueAt(item, track, 0, m()))]];
    return item.keys[track];
  };
  // Ключ по месту в жизни пучка: t (0..1 одного повтора) ↔ доля от начала группы.
  const keyLocal = (tg, t) => tg.at + (t / tg.rep) * tg.length;
  const localKey = (tg, local) => Math.min(Math.max(((local - tg.at) / tg.length) * tg.rep, 0), 1);
  const trackOfKey = (tg, k) => allTracks().find(([t]) => (tg.item.keys?.[t] || []).includes(k))?.[0];

  function edit(fn, live = false) {
    const c = clip();
    if (!c) return;
    ws.begin();
    fn(c);
    if (live) ws.touch(); else ws.commit();
  }

  // ---------- геометрия ----------

  function geom(canvas) {
    const c = clip();
    const W = canvas.clientWidth;
    const len = Math.max(c?.length || 1, 1e-3);
    const scale = (W - L - 10) / len;
    return { W, toX: (local) => L + local * scale, fromX: (px) => (px - L) / scale, scale };
  }
  const snapLocal = (local, e) => (e?.altKey || !ws.grid ? local : Math.round(local / ws.grid) * ws.grid);
  const point = (canvas, e) => {
    const r = canvas.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  };

  // ---------- пространство-время ----------

  const spaceH = () => Math.max(space.clientHeight, 60);
  const toY = (led, n) => 4 + (1 - (led + 0.5) / n) * (spaceH() - 8);
  const fromY = (py, n) => (1 - (py - 4) / (spaceH() - 8)) * n - 0.5;

  // Где пучок на ленте в момент u его жизни (центр, в светодиодах ленты).
  function centerAt(b, u) {
    const rep = Math.max(Math.round(b.repeat || 1), 1);
    const r = rep > 1 ? (u >= 1 ? 1 : (u * rep) % 1) : u;
    const mm = b.sym === "double" || b.sym === "double_mirror" ? Math.floor(ws.n() / 2) : ws.n();
    const c = numAt(b, "pos", r, mm);
    return { c: b.sym === "invert" ? mm - 1 - c : c, size: numAt(b, "size", r, mm) };
  }

  function drawSpace() {
    const c = clip();
    const { ctx, width, dpr } = fit(space);
    const W = width / dpr, H = spaceH();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#0b0c10";
    ctx.fillRect(0, 0, W, H);
    if (!c || c.type !== "group") return;
    const g = geom(space);
    const n = ws.n();
    const cols = Math.max(Math.ceil((W - L) / RASTER_STEP), 1);
    const key = `${ws.version}|${c.id}|${cols}|${n}`;
    if (cache.key !== key) {
      cache.key = key;
      cache.canvas.width = cols;
      cache.canvas.height = n;
      const cctx = cache.canvas.getContext("2d");
      const image = cctx.createImageData(cols, n);
      for (let col = 0; col < cols; col++) {
        const f = ws.frame(c.start + g.fromX(L + (col + 0.5) * RASTER_STEP), c);
        for (let i = 0; i < n; i++) {
          const o = ((n - 1 - i) * cols + col) * 4;
          image.data[o] = f[i * 3] * 255;
          image.data[o + 1] = f[i * 3 + 1] * 255;
          image.data[o + 2] = f[i * 3 + 2] * 255;
          image.data[o + 3] = 255;
        }
      }
      cctx.putImageData(image, 0, 0);
    }
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(cache.canvas, L, toY(n - 0.5, n), cols * RASTER_STEP, toY(-0.5, n) - toY(n - 0.5, n));
    ctx.imageSmoothingEnabled = true;

    ctx.fillStyle = "rgba(255,255,255,0.08)";
    for (let b = 0; b <= c.length + 1e-6; b += 1) ctx.fillRect(g.toX(b), 0, 1, H);
    ctx.fillStyle = "#8a90a0";
    ctx.font = "11px system-ui, sans-serif";
    ctx.fillText(`${n}`, 8, toY(n - 1, n) + 4);
    ctx.fillText("1", 8, toY(0, n) + 4);
    ctx.fillText("св.", 8, H / 2 + 4);

    // пути пучков (первой копии): выбранный ярко, с размером и ключами
    const selected = beam();
    const path = (b, offset) => {
      ctx.beginPath();
      for (let i = 0; i <= 96; i++) {
        const u = i / 96;
        const p = centerAt(b, u);
        const x = g.toX(b.at + u * b.length), y = toY(p.c + offset * p.size / 2, n);
        if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y);
      }
      ctx.stroke();
    };
    for (const b of c.beams) {
      if (b.hidden) continue;
      const on = b === selected;
      ctx.strokeStyle = on ? "rgba(255,255,255,0.95)" : "rgba(255,255,255,0.3)";
      ctx.lineWidth = on ? 1.5 : 1;
      path(b, 0);
      if (!on) continue;
      if (ed.tab === "shape") {
        ctx.setLineDash([3, 3]);
        ctx.strokeStyle = "rgba(255,255,255,0.5)";
        path(b, -1);
        path(b, 1);
        ctx.setLineDash([]);
      }
      const tg = target();
      for (const k of keysOf(b, "pos")) {
        diamond(ctx, g.toX(keyLocal(tg, k[0])), toY(centerAt(b, k[0] / tg.rep).c, n), ed.keys.has(k), "#ffffff");
      }
    }
    playhead(ctx, g, H);
  }

  function diamond(ctx, x, y, selected, color) {
    ctx.beginPath();
    ctx.moveTo(x, y - DIAMOND);
    ctx.lineTo(x + DIAMOND, y);
    ctx.lineTo(x, y + DIAMOND);
    ctx.lineTo(x - DIAMOND, y);
    ctx.closePath();
    ctx.fillStyle = selected ? "#ffcc4d" : color;
    ctx.fill();
    ctx.strokeStyle = "#0b0c10";
    ctx.lineWidth = 1;
    ctx.stroke();
  }

  function playhead(ctx, g, h) {
    const c = clip();
    const local = ws.playhead - c.start;
    if (local < 0 || local > c.length) return;
    ctx.fillStyle = "rgba(255,255,255,0.8)";
    ctx.fillRect(g.toX(local) - 0.5, 0, 1, h);
  }

  function posKeyAt(px, py) {
    const b = beam(), tg = target();
    if (!b) return null;
    const g = geom(space), n = ws.n();
    for (const k of keysOf(b, "pos")) {
      const x = g.toX(keyLocal(tg, k[0])), y = toY(centerAt(b, k[0] / tg.rep).c, n);
      if (Math.abs(px - x) + Math.abs(py - y) <= DIAMOND + 3) return k;
    }
    return null;
  }

  function beamAt(px, py) {
    const c = clip();
    const g = geom(space), n = ws.n();
    const local = g.fromX(px);
    const order = [...c.beams].sort((a, b) => (a === beam() ? -1 : b === beam() ? 1 : 0));
    for (const b of order) {
      if (b.hidden || local < b.at || local > b.at + b.length) continue;
      if (Math.abs(toY(centerAt(b, (local - b.at) / b.length).c, n) - py) <= 6) return b;
    }
    return null;
  }

  function pickBeam(id) {
    if (id === ed.beamId) return;
    ed.beamId = id;
    ed.keys.clear();
    update();
    ws.redraw();
  }

  space.addEventListener("pointerdown", (e) => {
    const c = clip();
    if (!c || c.type !== "group") return;
    const [px, py] = point(space, e);
    space.setPointerCapture(e.pointerId);
    const k = posKeyAt(px, py);
    if (k) {
      ed.keys = new Set([k]);
      ed.track = "pos";
      if (ed.tab !== "move" && ed.tab !== "shape") ed.tab = ed.keyTab = "move";
      ws.begin();
      drag = { mode: "pos", key: k, px, py, moved: false };
      renderSide();
      ws.redraw();
      return;
    }
    const b = beamAt(px, py);
    if (b) {
      pickBeam(b.id);
      ws.begin();
      drag = { mode: "beam", beam: b, at: b.at, px, moved: false };
      return;
    }
    drag = { mode: "seek", px };
  });

  space.addEventListener("pointermove", (e) => {
    const [px, py] = point(space, e);
    if (!drag) {
      space.style.cursor = posKeyAt(px, py) ? "move" : clip()?.type === "group" && beamAt(px, py) ? "grab" : "crosshair";
      return;
    }
    if (Math.abs(px - drag.px) > 2 || (drag.py !== undefined && Math.abs(py - drag.py) > 2)) drag.moved = true;
    if (!drag.moved || drag.mode === "seek") return;
    const g = geom(space);
    if (drag.mode === "beam") {
      const c = clip();
      drag.beam.at = Math.max(snapLocal(drag.at + (px - drag.px) / g.scale, e), 0);
      if (!c.copies || c.copies.rule === "off") c.length = Math.max(c.length, unitLength(c));
      ws.touch();
      return;
    }
    const b = beam(), tg = target(), mm = m(), n = ws.n();
    const k = drag.key;
    k[0] = localKey(tg, snapLocal(g.fromX(px), e));
    let led = fromY(py, n);
    if (b.sym === "invert") led = mm - 1 - led;
    if (e.shiftKey) {
      // Shift: размер в этом месте — двойное расстояние от центра до мыши.
      const size = keysOf(b, "size");
      let sk = size.find((x) => Math.abs(x[0] - k[0]) < 1e-3);
      if (!sk) { sk = [k[0], clone(valueAt(b, "size", k[0], mm))]; size.push(sk); sortKeys(size); }
      sk[1] = fromLed(Math.max(Math.abs(led - toLed(k[1], "pos", mm)) * 2, 1), "size", mm, sk[1]);
    } else {
      k[1] = fromLed(Math.min(Math.max(led, 0), mm - 1), "pos", mm, k[1]);
    }
    sortKeys(keysOf(b, "pos"));
    ws.touch();
    renderSide();
  });

  space.addEventListener("pointerup", (e) => {
    const d = drag;
    drag = null;
    if (!d) return;
    if (d.mode === "seek") {
      if (!d.moved) ws.seek(clip().start + geom(space).fromX(point(space, e)[0]));
      return;
    }
    if (d.moved) ws.commit(); else ws.drop();
  });

  space.addEventListener("dblclick", (e) => {
    const b = beam(), tg = target();
    if (!b) return;
    const [px, py] = point(space, e);
    const local = snapLocal(geom(space).fromX(px), e);
    if (local < b.at || local > b.at + b.length) { ws.status("Ключ ставится в жизни выбранного пучка — между его началом и концом"); return; }
    const mm = m();
    let led = fromY(py, ws.n());
    if (b.sym === "invert") led = mm - 1 - led;
    const t = localKey(tg, local);
    const like = valueAt(b, "pos", t, mm);
    edit(() => {
      const keys = keysOf(b, "pos");
      const k = [t, fromLed(Math.min(Math.max(led, 0), mm - 1), "pos", mm, like)];
      keys.push(k);
      sortKeys(keys);
      ed.keys = new Set([k]);
      ed.track = "pos";
      ed.tab = ed.keyTab = "move";
    });
  });

  // ---------- дорожки ключей ----------

  function rowRange(item, track) {
    if (track === "pos") return [0, m() - 1];
    if (UNIT_TRACKS.has(track)) {
      let top = 1;
      for (let i = 0; i <= 32; i++) top = Math.max(top, numAt(item, track, i / 32, m()));
      return [0, top];
    }
    if (track === "warm") return [-1, 1];
    let top = 1;
    for (const k of item.keys?.[track] || []) top = Math.max(top, Number(k[1]));
    return [0, top];
  }

  function drawDope() {
    const list = rows();
    const H = list.length * ROW + 4;
    if (dope.clientHeight !== H) dope.style.height = `${H}px`;
    const { ctx, width, dpr } = fit(dope);
    const W = width / dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#0b0c10";
    ctx.fillRect(0, 0, W, H);
    const tg = target();
    if (!tg) return;
    const g = geom(dope);
    const x0 = g.toX(tg.at), x1 = g.toX(tg.at + tg.length);
    list.forEach(([track, label], i) => {
      const y = 2 + i * ROW;
      const active = track === ed.track;
      ctx.fillStyle = active ? "rgba(139,123,255,0.14)" : i % 2 ? "rgba(255,255,255,0.02)" : "rgba(255,255,255,0.04)";
      ctx.fillRect(0, y, W, ROW - 1);
      ctx.fillStyle = "rgba(255,255,255,0.05)";
      ctx.fillRect(x0, y, x1 - x0, ROW - 1);
      ctx.fillStyle = active ? "#e6e8ee" : "#8a90a0";
      ctx.font = "12px system-ui, sans-serif";
      ctx.fillText(label, 6, y + 14);
      if (track === "color") {
        for (let x = Math.max(x0, L); x < x1; x += 2) {
          const u = (x - x0) / Math.max(x1 - x0, 1);
          const r = tg.rep > 1 ? (u * tg.rep) % 1 : u;
          ctx.fillStyle = rgbHex(gradientAt(colorsAt(tg.item, r, ws.lut), 0.5));
          ctx.fillRect(x, y + 5, 2, ROW - 11);
        }
      } else {
        const [lo, hi] = rowRange(tg.item, track);
        ctx.strokeStyle = "rgba(139,123,255,0.8)";
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        for (let i2 = 0; i2 <= 64; i2++) {
          const u = i2 / 64;
          const r = tg.rep > 1 ? (u >= 1 ? 1 : (u * tg.rep) % 1) : u;
          const v = (numAt(tg.item, track, r, m()) - lo) / Math.max(hi - lo, 1e-6);
          const px = x0 + u * (x1 - x0), py = y + ROW - 4 - v * (ROW - 8);
          if (i2) ctx.lineTo(px, py); else ctx.moveTo(px, py);
        }
        ctx.stroke();
      }
      for (const k of tg.item.keys?.[track] || []) diamond(ctx, g.toX(keyLocal(tg, k[0])), y + ROW / 2, ed.keys.has(k), "#c9c3ff");
    });
    playhead(ctx, g, H);
  }

  function dopeHit(px, py) {
    const tg = target();
    if (!tg) return null;
    const list = rows();
    const i = Math.floor((py - 2) / ROW);
    if (i < 0 || i >= list.length) return null;
    const track = list[i][0];
    const g = geom(dope);
    const k = (tg.item.keys?.[track] || []).find((x) => Math.abs(g.toX(keyLocal(tg, x[0])) - px) <= DIAMOND + 2);
    return { track, key: k || null };
  }

  dope.addEventListener("pointerdown", (e) => {
    const [px, py] = point(dope, e);
    const h = dopeHit(px, py);
    if (!h) return;
    dope.setPointerCapture(e.pointerId);
    ed.track = h.track;
    if (!h.key) {
      if (!e.shiftKey) ed.keys.clear();
      drag = { mode: "seek", px };
      renderSide();
      ws.redraw();
      return;
    }
    if (e.shiftKey) {
      if (ed.keys.has(h.key)) ed.keys.delete(h.key); else ed.keys.add(h.key);
    } else if (!ed.keys.has(h.key)) ed.keys = new Set([h.key]);
    ws.begin();
    drag = { mode: "keys", lead: h.key, px, moved: false, orig: new Map([...ed.keys].map((k) => [k, k[0]])) };
    renderSide();
    ws.redraw();
  });

  dope.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const [px] = point(dope, e);
    if (Math.abs(px - drag.px) > 2) drag.moved = true;
    if (!drag.moved || drag.mode !== "keys") return;
    const tg = target(), g = geom(dope);
    const leadT = drag.orig.get(drag.lead);
    const local = snapLocal(keyLocal(tg, leadT) + (px - drag.px) / g.scale, e);
    const dt = localKey(tg, local) - leadT;
    for (const [k, t] of drag.orig) k[0] = Math.min(Math.max(t + dt, 0), 1);
    for (const [track] of allTracks()) if (tg.item.keys?.[track]) sortKeys(tg.item.keys[track]);
    ws.touch();
    renderSide();
  });

  dope.addEventListener("pointerup", (e) => {
    const d = drag;
    drag = null;
    if (!d) return;
    if (d.mode === "seek") {
      if (!d.moved) ws.seek(clip().start + geom(dope).fromX(point(dope, e)[0]));
      return;
    }
    if (d.moved) ws.commit(); else ws.drop();
  });

  dope.addEventListener("dblclick", (e) => {
    const [px, py] = point(dope, e);
    const h = dopeHit(px, py);
    if (!h || h.key) return;
    insertKey(h.track, snapLocal(geom(dope).fromX(px), e));
  });

  function insertKey(track, local) {
    const tg = target();
    if (!tg) return;
    if (local < tg.at - 1e-6 || local > tg.at + tg.length + 1e-6) { ws.status("Ключ ставится в жизни пучка — между его началом и концом (курсор сейчас вне его)"); return; }
    const t = localKey(tg, local);
    edit(() => {
      const keys = keysOf(tg.item, track);
      const same = keys.find((k) => Math.abs(k[0] - t) < 1e-3);
      if (same) { ed.keys = new Set([same]); return; }
      const k = [t, clone(valueAt(tg.item, track, t, m()))];
      const left = [...keys].reverse().find((x) => x[0] <= t);
      if (left?.[2]) k.push(left[2]);
      keys.push(k);
      sortKeys(keys);
      ed.keys = new Set([k]);
      ed.track = track;
    });
  }

  // ---------- вкладки свойств ----------

  const prop = (label, ...inputs) => [element("span", { className: "ws-prop-label", textContent: label }), element("div", { className: "ws-prop-value" }, ...inputs)];
  const wide = (...children) => element("div", { className: "ws-prop-wide" }, ...children);
  function select(options, value, onPick) {
    return element("select", { onchange: (e) => onPick(e.target.value) },
      ...options.map(([v, label]) => element("option", { value: String(v), textContent: label, selected: String(v) === String(value) })));
  }
  function text(value, onSet, width = 76) {
    return element("input", { type: "text", value, style: `width:${width}px`, onchange: (e) => onSet(e.target.value) });
  }
  function number(value, step, onSet, width = 64) {
    return element("input", { type: "number", value: String(+Number(value).toFixed(3)), step: String(step), style: `width:${width}px`, onchange: (e) => onSet(Number(e.target.value)) });
  }
  function range(value, min, max, step, onLive) {
    return element("input", {
      type: "range", min: String(min), max: String(max), step: String(step), value: String(value),
      oninput: (e) => edit(() => onLive(Number(e.target.value)), true),
      onchange: () => { ws.commit(); },
    });
  }
  const beats = (x) => `${+x.toFixed(3)}`;
  const small = (label, hint, onclick, cls = "") => element("button", { className: `ws-mini ${cls}`, textContent: label, title: hint, onclick });

  // На вкладке с дорожками всегда выбран ключ: ближайший слева от курсора на активной дорожке.
  function ensureKey(tg, list) {
    if ([...ed.keys].some((k) => list.includes(trackOfKey(tg, k)))) return;
    if (!list.includes(ed.track)) ed.track = list[0];
    const keys = keysOf(tg.item, ed.track);
    const now = localKey(tg, ws.playhead - clip().start);
    ed.keys = new Set([[...keys].reverse().find((k) => k[0] <= now + 1e-6) || keys[0]]);
  }

  function keyEditor(tg, list) {
    ensureKey(tg, list);
    const keys = [...ed.keys];
    const track = trackOfKey(tg, keys[0]) || ed.track;
    ed.track = track;
    const out = [];
    if (list.length > 1) {
      const names = Object.fromEntries(allTracks());
      out.push(wide(element("div", { className: "segmented ws-seg" }, ...list.map((t) => element("button", {
        className: t === track ? "active" : "", textContent: names[t],
        onclick: () => { ed.track = t; ed.keys.clear(); renderSide(); ws.redraw(); },
      })))));
    }
    const trackKeys = keysOf(tg.item, track);
    if (keys.length === 1) {
      const k = keys[0];
      const i = trackKeys.indexOf(k);
      const go = (d) => { const next = trackKeys[i + d]; if (next) { ed.keys = new Set([next]); ws.seek(clip().start + keyLocal(tg, next[0])); renderSide(); } };
      out.push(...prop("Ключ",
        small("‹", "Предыдущий ключ ([)", () => go(-1)),
        element("span", { className: "muted", textContent: `${i + 1} из ${trackKeys.length}` }),
        small("›", "Следующий ключ (])", () => go(1)),
        small("+", "Ключ под курсором (K)", () => insertKey(track, ws.playhead - clip().start)),
        small("×", "Удалить ключ (Delete)", removeKeys, "danger")));
      out.push(...prop("Время", text(beats((k[0] / tg.rep) * tg.length), (v) => {
        const x = Number(String(v).replace(",", "."));
        if (!Number.isFinite(x)) return;
        edit(() => { k[0] = Math.min(Math.max((x / tg.length) * tg.rep, 0), 1); sortKeys(tg.item.keys[track]); });
      }, 56), element("span", { className: "muted", textContent: "д. от начала" })));
      if (track === "color") out.push(wide(colorStops(k)));
      else {
        out.push(...prop("Значение", text(formatValue(k[1], track), (v) => {
          const x = parseValue(v, track);
          if (x === null) { ws.status("Не понял значение: доля (0.5), проценты (50%) или светодиоды (3)"); renderSide(); return; }
          edit(() => { k[1] = x; });
        })));
      }
    } else {
      out.push(...prop("Ключей", element("span", { textContent: String(keys.length) }), small("×", "Удалить выбранные ключи (Delete)", removeKeys, "danger")));
    }
    const easeNow = keys.every((k) => (k[2] || "lin") === (keys[0][2] || "lin")) ? keys[0][2] || "lin" : "";
    out.push(...prop("Дальше", select([...(easeNow ? [] : [["", "—"]]), ...EASES], easeNow, (v) => edit(() => {
      for (const k of keys) { if (v === "lin") k.length = Math.min(k.length, 2); else k[2] = v; }
    }))));
    if (UNIT_HINT[track] || UNIT_TRACKS.has(track)) out.push(wide(element("div", { className: "hint", textContent: UNIT_HINT[track] || UNIT_HINT.size })));
    return out;
  }

  function paletteBackground() {
    const stops = Array.from({ length: 9 }, (_, i) => rgbHex(paletteRgb(ws.lut, i / 8)));
    return `linear-gradient(90deg, ${stops.join(", ")})`;
  }

  function colorStops(k) {
    const wrap = element("div", { className: "ws-stops" });
    k[1].forEach((stop, i) => {
      const isHex = typeof stop === "string";
      const input = isHex
        ? element("input", { type: "color", value: stop, oninput: (e) => edit(() => { k[1][i] = e.target.value; }, true), onchange: () => ws.commit() })
        : element("input", { type: "range", min: "0", max: "1", step: "0.01", value: String(((stop % 1) + 1) % 1), className: "ws-palette-range", style: `background:${paletteBackground()}`,
          oninput: (e) => edit(() => { k[1][i] = Number(e.target.value); }, true), onchange: () => ws.commit() });
      wrap.append(element("div", { className: "ws-stop" },
        element("span", { className: "ws-swatch", style: `background:${isHex ? stop : rgbHex(paletteRgb(ws.lut, stop))}` }), input,
        small(isHex ? "палитра" : "свой", isHex ? "Брать цвет из палитры сцены" : "Задать свой цвет", () => edit(() => {
          k[1][i] = isHex ? 0 : rgbHex(paletteRgb(ws.lut, stop));
        })),
        k[1].length > 1 ? small("×", "Убрать цвет из градиента", () => edit(() => { k[1].splice(i, 1); })) : null));
    });
    wrap.append(element("div", { className: "row" },
      small("+ цвет", "Добавить цвет в градиент", () => edit(() => { k[1].push(clone(k[1][k[1].length - 1])); })),
      element("span", { className: "hint", textContent: "от хвоста к голове" })));
    return wrap;
  }

  function moveTab(tg, b) {
    return [
      wide(element("div", { className: "ws-presets" }, ...POSITION_PRESETS.map(([label, hint, keys, sym]) => small(label, hint, () => edit(() => {
        b.keys.pos = keys ? clone(keys.pos) : [[0, clone(valueAt(b, "pos", 0, m()))]];
        if (sym) b.sym = sym;
        else if (keys && b.sym === "mirror") b.sym = "none";
        ed.keys.clear();
      }))))),
      ...prop("Симметрия", select(SYMS, b.sym || "none", (v) => edit(() => { b.sym = v; }))),
      ...keyEditor(tg, ["pos"]),
    ];
  }

  function lightTab(tg, b) {
    return [
      wide(element("div", { className: "ws-presets" }, ...LIGHT_PRESETS.map(([label, keys]) => small(label, "", () => edit(() => { b.keys.light = clone(keys); ed.keys.clear(); }))))),
      ...prop("Сила", range(b.strength ?? 1, 0, 1.5, 0.05, (v) => { b.strength = v; })),
      ...keyEditor(tg, ["light"]),
    ];
  }

  function timeTab(c, b) {
    const grow = () => { if (!c.copies || c.copies.rule === "off") c.length = Math.max(c.length, unitLength(c)); };
    return [
      ...prop("Имя", text(b.name || "", (v) => edit(() => { b.name = v; }), 130)),
      ...prop("Начало", number(b.at, ws.grid || 0.25, (v) => edit(() => { b.at = Math.max(v, 0); grow(); })), element("span", { className: "muted", textContent: "д." })),
      ...prop("Длина", number(b.length, ws.grid || 0.25, (v) => edit(() => { b.length = Math.max(v, 1 / 16); grow(); })), element("span", { className: "muted", textContent: "д." })),
      ...prop("Повтор", number(b.repeat || 1, 1, (v) => edit(() => { b.repeat = Math.max(Math.round(v) || 1, 1); }), 56), element("span", { className: "muted", textContent: "раз за жизнь" })),
      wide(element("div", { className: "row" },
        small("Копия пучка", "Ещё один такой же пучок в группе", () => edit(() => {
          const copy = { ...clone(b), id: newId(), name: `${b.name || "Пучок"} 2` };
          c.beams.splice(c.beams.indexOf(b) + 1, 0, copy);
          ed.beamId = copy.id;
          ed.keys.clear();
        })),
        c.beams.length > 1 ? small("Удалить пучок", "", () => edit(() => {
          c.beams = c.beams.filter((x) => x !== b);
          ed.beamId = c.beams[0]?.id || null;
          ed.keys.clear();
        }), "danger") : null)),
    ];
  }

  function effectTab(c) {
    const out = [...prop("Длина", number(c.length, ws.grid || 0.25, (v) => edit(() => { c.length = Math.max(v, 1 / 16); }), 64), element("span", { className: "muted", textContent: "д." }))];
    if (c.type === "group") {
      out.push(...prop("Слой", select(LANES.filter(([k]) => k !== "grade"), c.lane, (v) => edit(() => { c.lane = v; }))));
      const cp = c.copies || { rule: "off" };
      const set = (fn) => edit(() => {
        if (!c.copies) c.copies = { rule: "off", every: 1, accel: 0, hue: 0, shift: 0, ramp: [1, 1], alternate: false };
        fn(c.copies);
      });
      out.push(...prop("Копии", select(RULES, cp.rule, (v) => set((x) => {
        x.rule = v;
        if (v !== "off" && c.length <= unitLength(c) + 1e-6) c.length = Math.max(c.length, 8);  // копиям нужно место
      }))));
      if (cp.rule === "every") {
        out.push(...prop("Шаг", select(GRIDS.filter(([v]) => v), cp.every || 1, (v) => set((x) => { x.every = Number(v); }))));
        out.push(...prop("Разгон", range(cp.accel || 0, 0, 0.9, 0.05, (v) => { c.copies.accel = v; })));
      }
      if (cp.rule !== "off") {
        out.push(
          ...prop("Оттенок", number(cp.hue || 0, 0.01, (v) => set((x) => { x.hue = v; }), 64), element("span", { className: "muted", textContent: "на копию" })),
          ...prop("Сдвиг", text(cp.shift ? formatValue(cp.shift, "pos") : "0", (v) => {
            const x = String(v).trim() === "0" ? 0 : parseValue(v, "pos");
            if (x !== null) set((y) => { y.shift = x; });
          }, 64), element("span", { className: "muted", textContent: "на копию" })),
          ...prop("Сила", number(Math.round((cp.ramp?.[0] ?? 1) * 100), 5, (v) => set((x) => { x.ramp = [v / 100, x.ramp?.[1] ?? 1]; }), 56),
            element("span", { className: "muted", textContent: "→" }),
            number(Math.round((cp.ramp?.[1] ?? 1) * 100), 5, (v) => set((x) => { x.ramp = [x.ramp?.[0] ?? 1, v / 100]; }), 56), element("span", { className: "muted", textContent: "%" })),
          wide(element("label", { className: "field toggle" }, element("input", { type: "checkbox", checked: Boolean(cp.alternate), onchange: (e) => set((x) => { x.alternate = e.target.checked; }) }), "через одну — наоборот")),
          wide(small("Отвязать копии", "Копии станут обычными пучками группы — их можно править по одному", () => edit(() => {
            unlink(c);
            ed.beamId = c.beams[0]?.id || null;
            ed.keys.clear();
          }))));
      }
    }
    out.push(wide(element("div", { className: "row" },
      small("В библиотеку", "Сохранить эффект, чтобы ставить его на любые треки", () => ws.saveToLibrary(c)),
      small("На повторы части", "Скопировать на все повторы этой части трека, с тем же сдвигом от её начала", () => ws.copyToRepeats()))));
    return out;
  }

  function renderSide() {
    const c = clip();
    if (!c) { props.replaceChildren(); return; }
    const focused = document.activeElement;
    if (focused && props.contains(focused) && focused.type === "range" && drag === null) return;  // не мешать ползунку
    tabsBar.replaceChildren(...tabs().map(([id, label, hint, list]) => element("button", {
      className: id === ed.tab ? "active" : "", textContent: label, title: hint,
      onclick: () => {
        ed.tab = id;
        if (list) { ed.keyTab = id; ed.keys.clear(); }
        renderSide();
        ws.redraw();
      },
    })));
    const tg = target(), b = beam();
    let parts = [];
    if (c.type === "grade") parts = ed.tab === "grade" ? keyEditor(tg, ["bright", "sat", "warm"]) : effectTab(c);
    else if (!b) parts = effectTab(c);
    else if (ed.tab === "move") parts = moveTab(tg, b);
    else if (ed.tab === "shape") parts = keyEditor(tg, ["size", "soft", "tail"]);
    else if (ed.tab === "color") parts = keyEditor(tg, ["color"]);
    else if (ed.tab === "light") parts = lightTab(tg, b);
    else if (ed.tab === "time") parts = timeTab(c, b);
    else parts = effectTab(c);
    props.replaceChildren(...parts);
  }

  function renderHead() {
    const c = clip();
    if (document.activeElement !== title) title.value = c.name || "";
    kind.textContent = c.type === "grade" ? `итог · ${beats(c.length)} д.` : `${LANES.find(([k]) => k === c.lane)?.[1]} · ${beats(c.length)} д.`;
    if (c.type !== "group") { chips.replaceChildren(); return; }
    chips.replaceChildren(
      ...c.beams.map((b) => element("span", { className: `ws-chip${b.id === ed.beamId ? " active" : ""}${b.hidden ? " hidden" : ""}` },
        element("button", { className: "ws-chip-name", title: "Выбрать пучок", onclick: () => pickBeam(b.id) },
          element("span", { className: "ws-swatch", style: `background:${rgbHex(gradientAt(colorsAt(b, 0, ws.lut), 1))}` }), b.name || "Пучок"),
        element("button", { className: "ws-chip-eye", textContent: b.hidden ? "○" : "●", title: b.hidden ? "Показать" : "Скрыть", onclick: () => edit(() => { b.hidden = !b.hidden; }) }))),
      element("button", { className: "ws-mini", textContent: "+ пучок", title: "Добавить пучок в группу", onclick: () => edit(() => {
        const b = makeBeam({ name: `Пучок ${c.beams.length + 1}`, length: Math.min(unitLength(c), c.length) });
        c.beams.push(b);
        ed.beamId = b.id;
        ed.keys.clear();
      }) }));
  }

  function update(reset = false) {
    const c = clip();
    empty.hidden = Boolean(c);
    head.hidden = body.hidden = !c;
    if (!c) { ed.keys.clear(); return; }
    if (c.type === "group" && !c.beams.some((b) => b.id === ed.beamId)) { ed.beamId = c.beams[0]?.id || null; ed.keys.clear(); }
    if (!tabs().some(([t]) => t === ed.tab)) ed.tab = ed.keyTab = tabs()[0][0];
    if (!tabs().some(([t]) => t === ed.keyTab)) ed.keyTab = tabs()[0][0];
    const tg = target();
    const all = new Set();
    if (tg) for (const [t] of allTracks()) for (const k of tg.item.keys?.[t] || []) all.add(k);
    ed.keys = new Set([...ed.keys].filter((k) => all.has(k)));
    if (reset) ed.keys.clear();
    if (!allTracks().some(([t]) => t === ed.track)) ed.track = allTracks()[0][0];
    space.hidden = c.type !== "group";
    renderHead();
    renderSide();
  }

  // ---------- для страницы ----------

  function removeKeys() {
    const tg = target();
    if (!tg || !ed.keys.size) return false;
    edit(() => {
      for (const [track] of allTracks()) {
        const keys = tg.item.keys?.[track];
        if (!keys) continue;
        const left = keys.filter((k) => !ed.keys.has(k));
        tg.item.keys[track] = left.length ? left : [keys[0]];  // у дорожки остаётся хотя бы один ключ
      }
      ed.keys.clear();
    });
    return true;
  }

  return {
    root,
    update,
    draw() {
      if (!clip()) return;
      drawSpace();
      drawDope();
    },
    removeKeys,
    clearKeys() {
      if (!ed.keys.size) return false;
      ed.keys.clear();
      renderSide();
      ws.redraw();
      return true;
    },
    keyAtPlayhead() {
      const c = clip();
      if (c) insertKey(rows().some(([t]) => t === ed.track) ? ed.track : rows()[0][0], ws.playhead - c.start);
    },
    jumpKey(dir) {
      const c = clip(), tg = target();
      if (!c || !tg) return;
      const now = ws.playhead - c.start;
      const times = [...new Set(rows().flatMap(([t]) => (tg.item.keys?.[t] || []).map((k) => keyLocal(tg, k[0]))))].sort((a, b) => a - b);
      const next = dir > 0 ? times.find((x) => x > now + 1e-3) : [...times].reverse().find((x) => x < now - 1e-3);
      if (next !== undefined) ws.seek(c.start + next);
    },
  };
}
