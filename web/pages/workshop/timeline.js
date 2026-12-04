// Шкала Мастерской для одной ленты: такты и части трека, волна, «лента во
// времени» (что лента покажет: по горизонтали время, по вертикали светодиоды,
// первый — внизу) и слои с эффектами.
//
// Мышь: клик по эффекту — выделить (Shift — добавить), перетащить — сдвинуть
// (Ctrl — копия, Alt — без сетки, можно на другой слой), край — растянуть
// (Shift — изменить длину без растяжения пучков). Пустое место: клик —
// перейти, рамка — выделить, двойной клик — поставить эффект из библиотеки.
// Колесо — прокрутка, Ctrl+колесо — масштаб. Шкала сверху и лента во времени —
// перемотка.

import { fit, sectionColor, sectionName } from "/static/core.js";
import { LANES, clone, endOf, fitsLane, instances, newId, numAt, stretch } from "/static/pages/workshop/model.js";

const RULER = 18, SECTIONS = 15, WAVE = 24, RASTER = 64, VIEW_ROW = 48;
const TOP = RULER + SECTIONS + WAVE;
const HEADER = TOP + RASTER + 4;
const ROW = 22, PAD = 3, LABEL = 76, EDGE = 8, MIN_PPB = 4, MAX_PPB = 240;
const RASTER_STEP = 2;  // CSS-пикселей на столбец «ленты во времени»

export function createTimeline(ws) {
  const canvas = document.createElement("canvas");
  canvas.className = "ws-timeline";
  canvas.tabIndex = 0;
  const view = { start: -2, ppb: 24 };  // ppb — CSS-пикселей на долю
  let layout = [];  // нарисованные эффекты: { clip, x, y, w, h }
  let lanesY = [];  // [lane, top, bottom]
  let drag = null;
  let box = null;
  let hover = null;  // эффект под мышью: показать ручки
  const rasters = new Map();  // лента → { canvas, key }

  const toBeat = (px) => view.start + (px - LABEL) / view.ppb;
  const toX = (beat) => LABEL + (beat - view.start) * view.ppb;

  function pack(clips) {
    // Перекрывающиеся эффекты одного слоя — по строкам.
    const rows = [], where = new Map();
    for (const c of [...clips].sort((a, b) => a.start - b.start)) {
      let row = rows.findIndex((end) => end <= c.start + 1e-6);
      if (row < 0) { row = rows.length; rows.push(0); }
      rows[row] = endOf(c);
      where.set(c.id, row);
    }
    return { rows: Math.max(rows.length, 1), where };
  }

  // «Лента во времени»: столбец — кадр ленты; пересчёт только после правок или прокрутки.
  function drawRaster(ctx, W, top, height, strip, clips, n) {
    if (!rasters.has(strip)) rasters.set(strip, { canvas: document.createElement("canvas"), key: "" });
    const raster = rasters.get(strip);
    const cols = Math.max(Math.ceil((W - LABEL) / RASTER_STEP), 1);
    const key = `${ws.version}|${view.start}|${view.ppb}|${cols}|${n}`;
    if (raster.key !== key) {
      raster.key = key;
      raster.canvas.width = cols;
      raster.canvas.height = n;
      const rctx = raster.canvas.getContext("2d");
      const image = rctx.createImageData(cols, n);
      const data = image.data;
      for (let c = 0; c < cols; c++) {
        const f = ws.frameOf(clips, n, toBeat(LABEL + (c + 0.5) * RASTER_STEP));
        for (let i = 0; i < n; i++) {
          const o = ((n - 1 - i) * cols + c) * 4;
          data[o] = f[i * 3] * 255;
          data[o + 1] = f[i * 3 + 1] * 255;
          data[o + 2] = f[i * 3 + 2] * 255;
          data[o + 3] = 255;
        }
      }
      rctx.putImageData(image, 0, 0);
    }
    ctx.imageSmoothingEnabled = n < height;
    ctx.drawImage(raster.canvas, LABEL, top, cols * RASTER_STEP, height);
    ctx.imageSmoothingEnabled = true;
  }

  function draw() {
    if (!ws.analysis) return;
    const clips = ws.view ? [] : ws.clips();
    const packs = LANES.map(([lane]) => pack(clips.filter((c) => c.lane === lane)));
    const strips = ws.view ? ws.stripList() : [];
    const height = ws.view ? TOP + 2 + strips.length * (VIEW_ROW + 4) + 2
      : HEADER + packs.reduce((s, p) => s + p.rows * ROW + 2 * PAD, 0) + 2;
    if (canvas.clientHeight !== height) canvas.style.height = `${height}px`;
    const { ctx, width, dpr } = fit(canvas);
    const W = width / dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#0b0c10";
    ctx.fillRect(0, 0, W, height);
    const map = ws.map;
    const first = Math.floor(view.start), last = Math.ceil(toBeat(W));

    // части
    for (const s of ws.sections) {
      const x0 = Math.max(toX(s.from), LABEL), x1 = toX(s.to);
      if (x1 < LABEL || x0 > W) continue;
      ctx.fillStyle = sectionColor(s.label, 0.35);
      ctx.fillRect(x0, RULER, x1 - x0 - 1, SECTIONS);
      ctx.fillStyle = sectionColor(s.label, 1);
      ctx.font = "11px system-ui, sans-serif";
      ctx.fillText(sectionName(s.label), x0 + 4, RULER + 11);
    }
    // волна
    const a = ws.analysis;
    ctx.fillStyle = "rgba(230,232,238,0.35)";
    const mid = RULER + SECTIONS + WAVE / 2;
    for (let px = LABEL; px < W; px += 2) {
      const t = map.toTime(toBeat(px));
      const v = a.peaks[Math.floor(t / a.step)] || 0;
      ctx.fillRect(px, mid - v * (WAVE / 2 - 2), 1.5, v * (WAVE - 4));
    }
    // лента во времени: на вкладке ленты — одна, на «Просмотре» — все
    const rasterTop = TOP + 2;
    ctx.font = "11px system-ui, sans-serif";
    if (ws.view) {
      strips.forEach((s, i) => {
        const y = rasterTop + i * (VIEW_ROW + 4);
        drawRaster(ctx, W, y, VIEW_ROW, s.key, ws.doc.strips[s.key]?.clips || [], s.n);
        ctx.fillStyle = "#e6e8ee";
        ctx.save();
        ctx.beginPath();
        ctx.rect(0, y, LABEL - 4, VIEW_ROW);
        ctx.clip();
        ctx.fillText(s.name, 8, y + 16);
        ctx.restore();
        ctx.fillStyle = "#8a90a0";
        ctx.fillText(`${s.n} св`, 8, y + 30);
      });
    } else if (ws.strip) {
      drawRaster(ctx, W, rasterTop, RASTER, ws.strip, clips, ws.n());
      ctx.fillStyle = "#8a90a0";
      ctx.fillText("лента", 8, rasterTop + 14);
      ctx.fillText(`${ws.n()} св`, 8, rasterTop + 28);
    }

    // сетка: такты ярче, доли — когда помещаются
    const barEvery = view.ppb * 4 < 30 ? 4 : 1;
    for (let b = first; b <= last; b++) {
      const bar = (b - map.offset) / 4;
      const isBar = Number.isInteger(bar);
      if (!isBar && view.ppb < 10) continue;
      const x = toX(b);
      if (x < LABEL) continue;
      ctx.fillStyle = isBar ? "rgba(255,255,255,0.13)" : "rgba(255,255,255,0.05)";
      ctx.fillRect(x, isBar ? 0 : RULER, 1, rasterTop - RULER);
      ctx.fillRect(x, HEADER, 1, height - HEADER);
      if (isBar && bar % barEvery === 0) {
        ctx.fillStyle = "#8a90a0";
        ctx.font = "10px system-ui, sans-serif";
        ctx.fillText(String(bar + 1), x + 3, 12);
      }
    }
    if (ws.grid && ws.grid < 1 && view.ppb * ws.grid >= 8) {
      ctx.fillStyle = "rgba(255,255,255,0.03)";
      for (let b = map.snap(view.start, ws.grid); b <= last; b += ws.grid) ctx.fillRect(toX(b), HEADER, 1, height - HEADER);
    }

    // слои
    layout = [];
    lanesY = [];
    let y = HEADER;
    LANES.forEach(([lane, title], i) => {
      const h = packs[i].rows * ROW + 2 * PAD;
      lanesY.push([lane, y, y + h]);
      ctx.fillStyle = i % 2 ? "rgba(255,255,255,0.015)" : "rgba(255,255,255,0.035)";
      ctx.fillRect(LABEL, y, W - LABEL, h);
      ctx.fillStyle = "#14161c";
      ctx.fillRect(0, y, LABEL - 2, h);
      ctx.fillStyle = "#8a90a0";
      ctx.font = "12px system-ui, sans-serif";
      ctx.fillText(title, 8, y + 16);
      for (const clip of clips) {
        if (clip.lane !== lane) continue;
        const x0 = toX(clip.start), x1 = toX(endOf(clip));
        if (x1 < LABEL || x0 > W) continue;
        const cy = y + PAD + packs[i].where.get(clip.id) * ROW;
        const rect = { clip, x: x0, y: cy, w: Math.max(x1 - x0, 3), h: ROW - 3 };
        layout.push(rect);
        drawClip(ctx, rect);
      }
      y += h;
    });

    if (box) {
      ctx.strokeStyle = "#e6e8ee";
      ctx.setLineDash([4, 3]);
      ctx.strokeRect(Math.min(box.x0, box.x1), Math.min(box.y0, box.y1), Math.abs(box.x1 - box.x0), Math.abs(box.y1 - box.y0));
      ctx.setLineDash([]);
    }
    if (ws.loop) {
      ctx.fillStyle = "rgba(139,123,255,0.25)";
      ctx.fillRect(toX(ws.loop[0]), 0, toX(ws.loop[1]) - toX(ws.loop[0]), RULER);
    }
    const px = toX(ws.playhead);
    if (px >= LABEL) {
      ctx.fillStyle = "#fff";
      ctx.fillRect(px - 1, 0, 2, height);
    }
    ctx.fillStyle = "#0b0c10";
    ctx.fillRect(0, 0, LABEL - 2, RULER + SECTIONS + WAVE);
  }

  function drawClip(ctx, { clip, x, y, w, h }) {
    const selected = ws.selection.has(clip.id);
    const color = ws.colorOf(clip);
    ctx.globalAlpha = 0.3;
    ctx.fillStyle = color;
    ctx.fillRect(x, y, w, h);
    ctx.globalAlpha = 1;
    if (clip.type === "grade" && w > 6) {
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      for (let i = 0; i <= 24; i++) {
        const u = i / 24;
        const v = Math.min(numAt(clip, "bright", u), 1.5) / 1.5;
        const px = x + u * w, py = y + h - 2 - v * (h - 5);
        if (i) ctx.lineTo(px, py); else ctx.moveTo(px, py);
      }
      ctx.stroke();
    }
    if (clip.type === "group" && clip.copies && clip.copies.rule !== "off") {
      ctx.fillStyle = color;
      for (const { at } of instances(clip)) ctx.fillRect(x + at * view.ppb, y + h - 5, 1.5, 5);
    }
    ctx.strokeStyle = selected ? "#ffffff" : color;
    ctx.lineWidth = selected ? 2 : 1;
    ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
    // Ручки: тянуть край — растянуть эффект (видны у выделенного и под мышью).
    if (selected || hover === clip.id) {
      ctx.fillStyle = "#ffffff";
      const grip = (gx) => { ctx.fillRect(gx, y + 4, 2, h - 8); ctx.fillRect(gx + 3, y + 4, 2, h - 8); };
      if (w > 3 * EDGE) grip(x + 2);
      grip(x + w - 7);
    }
    if (w > 30) {
      ctx.fillStyle = "#e6e8ee";
      ctx.font = "11px system-ui, sans-serif";
      ctx.save();
      ctx.beginPath();
      ctx.rect(x, y, w - 2, h);
      ctx.clip();
      const beams = clip.type === "group" && clip.beams.length > 1 ? ` · ${clip.beams.length}` : "";
      ctx.fillText(`${clip.name || ""}${beams}`, x + 4, y + 13);
      ctx.restore();
    }
  }

  // ---------- мышь ----------

  function hit(px, py) {
    for (let i = layout.length - 1; i >= 0; i--) {
      const r = layout[i];
      if (px >= r.x - 2 && px <= r.x + r.w + 2 && py >= r.y && py <= r.y + r.h) {
        const edge = r.w > 3 * EDGE ? (px - r.x < EDGE ? "left" : r.x + r.w - px < EDGE ? "right" : null) : px > r.x + r.w - EDGE ? "right" : null;
        return { rect: r, edge };
      }
    }
    return null;
  }
  const laneAt = (py) => lanesY.find(([, top, bottom]) => py >= top && py < bottom)?.[0];
  const point = (e) => {
    const r = canvas.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  };
  const snap = (beat, e) => (e.altKey ? beat : ws.map.snap(beat, ws.grid));

  canvas.addEventListener("pointerdown", (e) => {
    if (!ws.map) return;
    canvas.focus();
    const [px, py] = point(e);
    canvas.setPointerCapture(e.pointerId);
    if (py < HEADER || ws.view) {
      drag = { mode: "seek" };
      ws.seek(Math.max(toBeat(px), 0));
      return;
    }
    const found = hit(px, py);
    if (!found) {
      drag = { mode: "box", px, py, moved: false };
      box = null;
      return;
    }
    const { clip } = found.rect;
    if (e.shiftKey && !found.edge) {
      ws.toggle(clip.id);
      drag = null;
      return;
    }
    if (!ws.selection.has(clip.id)) ws.select([clip.id]);
    ws.begin();
    let targets = ws.selected();
    if ((e.ctrlKey || e.metaKey) && !found.edge) {
      const copies = targets.map((c) => ({ ...clone(c), id: newId() }));
      ws.clips().push(...copies);
      ws.select(copies.map((c) => c.id));
      targets = copies;
    }
    const lead = targets.find((c) => c.id === clip.id) || targets[0];
    drag = {
      mode: found.edge ? `trim-${found.edge}` : "move",
      px, lead, moved: false,
      clips: (found.edge ? [lead] : targets).map((c) => ({ c, start: c.start, lane: c.lane, original: clone(c) })),
    };
  });

  canvas.addEventListener("pointermove", (e) => {
    const [px, py] = point(e);
    if (!drag) {
      const found = !ws.view && py >= HEADER && hit(px, py);
      canvas.style.cursor = found ? (found.edge ? "ew-resize" : "grab") : py < HEADER ? "col-resize" : "crosshair";
      const id = found ? found.rect.clip.id : null;
      if (id !== hover) { hover = id; ws.redraw(); }
      return;
    }
    if (drag.mode === "seek") {
      ws.seek(Math.max(toBeat(px), 0));
      return;
    }
    if (drag.mode === "box") {
      if (Math.abs(px - drag.px) + Math.abs(py - drag.py) > 4) drag.moved = true;
      box = drag.moved ? { x0: drag.px, y0: drag.py, x1: px, y1: py } : null;
      ws.redraw();
      return;
    }
    const delta = (px - drag.px) / view.ppb;
    if (Math.abs(px - drag.px) > 2) drag.moved = true;
    const min = ws.grid || 0.125;
    if (drag.mode === "move") {
      const leadStart = drag.clips.find((o) => o.c === drag.lead)?.start ?? drag.clips[0].start;
      const shift = snap(leadStart + delta, e) - leadStart;
      const lane = laneAt(py);
      const sameLane = drag.clips.every((o) => o.lane === drag.clips[0].lane);
      for (const o of drag.clips) {
        o.c.start = o.start + shift;
        if (lane && sameLane && fitsLane(o.c, lane)) o.c.lane = lane;
      }
    } else {
      // Край: от исходного состояния, чтобы растяжение не копило ошибку.
      const o = drag.clips[0];
      const base = o.original;
      const end = base.start + base.length;
      let start = base.start, length = base.length;
      if (drag.mode === "trim-left") {
        start = Math.min(snap(base.start + delta, e), end - min);
        length = end - start;
      } else {
        length = Math.max(snap(end + delta, e) - base.start, min);
      }
      if (o.c.type === "group") {
        o.c.beams = clone(base.beams);
        o.c.length = base.length;
        if (e.shiftKey) o.c.length = length;
        else stretch(o.c, length);
      } else o.c.length = length;
      o.c.start = start;
    }
    ws.touch();
  });

  canvas.addEventListener("pointerup", (e) => {
    const [px, py] = point(e);
    const d = drag;
    drag = null;
    if (!d) return;
    if (d.mode === "box") {
      if (!d.moved) {
        if (!e.shiftKey) ws.select([]);
        ws.seek(Math.max(toBeat(px), 0));
      } else {
        const [x0, x1] = [Math.min(d.px, px), Math.max(d.px, px)];
        const [y0, y1] = [Math.min(d.py, py), Math.max(d.py, py)];
        const ids = layout.filter((r) => r.x < x1 && r.x + r.w > x0 && r.y < y1 && r.y + r.h > y0).map((r) => r.clip.id);
        ws.select(e.shiftKey ? [...ws.selection, ...ids] : ids);
      }
      box = null;
      ws.redraw();
    } else if (d.mode !== "seek") {
      if (d.moved) ws.commit();
      else ws.cancel();  // не сдвинули: и копия по Ctrl не нужна
    }
  });

  canvas.addEventListener("dblclick", (e) => {
    const [px, py] = point(e);
    if (py < HEADER || !ws.map || ws.view) return;
    if (hit(px, py)) { ws.focusEditor(); return; }
    const lane = laneAt(py);
    if (lane) ws.addAt(lane, snap(toBeat(px), e));
  });

  canvas.addEventListener("pointerleave", () => { if (hover) { hover = null; ws.redraw(); } });

  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const [px] = point(e);
    if (e.ctrlKey || e.metaKey) {
      const at = toBeat(px);
      view.ppb = Math.min(Math.max(view.ppb * Math.exp(-e.deltaY * 0.002), MIN_PPB), MAX_PPB);
      view.start = at - (px - LABEL) / view.ppb;
    } else {
      view.start += (e.deltaX + e.deltaY) / view.ppb;
    }
    view.start = Math.max(view.start, -8);
    ws.redraw();
  }, { passive: false });

  return {
    canvas,
    draw,
    view,
    // Держать курсор в кадре, пока трек играет: страницами, чтобы «лента во времени» пересчитывалась редко.
    follow(beat) {
      const W = canvas.clientWidth;
      const right = toBeat(W - 40);
      if (beat > right || beat < view.start) view.start = beat - (W - LABEL) * 0.1 / view.ppb;
    },
    zoom(factor) {
      const center = toBeat((canvas.clientWidth + LABEL) / 2);
      view.ppb = Math.min(Math.max(view.ppb * factor, MIN_PPB), MAX_PPB);
      view.start = center - (canvas.clientWidth - LABEL) / 2 / view.ppb;
    },
    show(from, to) {
      view.ppb = Math.min(Math.max((canvas.clientWidth - LABEL - 20) / Math.max(to - from, 1), MIN_PPB), MAX_PPB);
      view.start = from - 1;
    },
  };
}
