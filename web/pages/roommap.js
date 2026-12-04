// Комната на странице «Ленты»: схема в трёх видах с живыми цветами светодиодов
// и редактор места каждой ленты. Координаты — метры, как в chromatica/room.py:
// x вправо от центра монитора, y — высота от пола, z — от стены с монитором к вам.

import { element, fit, segmented, send, state, stripPixels } from "/static/core.js";

const ROLES = [["screen", "у экрана"], ["high", "высоко"], ["side", "сбоку"], ["other", "другое"]];
const CORNERS = [
  ["bottom_center", "снизу посередине"], ["bottom_left", "снизу слева"], ["top_left", "сверху слева"],
  ["top_center", "сверху посередине"], ["top_right", "сверху справа"], ["bottom_right", "снизу справа"],
];

// Виды: что по горизонтали и вертикали экрана (ось, перевернуть).
const ALL_VIEWS = [
  { id: "front", title: "спереди", h: 0, v: 1 },               // x → вправо, y ↑
  { id: "top", title: "сверху", h: 0, v: 2, down: true },      // x → вправо, z ↓ (стена с монитором сверху)
  { id: "side", title: "справа", h: 2, v: 1, flip: true },     // z ← к вам, y ↑: смотрим от правой стены
];

// glow — светодиоды со свечением вокруг (крупное превью), views — какие виды
// показывать: "front", "top", "side" (по умолчанию все три); pixels(device) —
// свои цвета ленты в порядке физических светодиодов (по умолчанию — последний кадр).
export function createRoomMap({ sizes: editable = true, glow = false, views = null, pixels: pixelsOf = (d) => stripPixels(d.key) } = {}) {
  let shown = views;
  const canvas = element("canvas", { className: "room-map" });
  const sizes = {};
  const sizeField = (key, label, title) => {
    const input = element("input", { type: "number", min: 0.1, max: 30, step: 0.1, title,
      onchange: () => send({ type: "room", [key]: Number(input.value) }) });
    sizes[key] = input;
    return element("label", { className: "field", title }, label, input, "м");
  };
  const root = element("div", { className: "room" },
    canvas,
    element("div", { className: "fields" },
      sizeField("left", "До левой стены", "От центра монитора до левой стены"),
      sizeField("right", "До правой", "От центра монитора до правой стены"),
      sizeField("depth", "Вглубь", "От стены с монитором до противоположной"),
      sizeField("height", "Высота", "От пола до потолка")));
  root.lastChild.hidden = !editable;

  function update(message) {
    for (const [key, input] of Object.entries(sizes)) {
      if (document.activeElement !== input) input.value = message.room?.[key] ?? "";
    }
  }

  function draw() {
    const { ctx, width, height, dpr } = fit(canvas);
    const VIEWS = shown ? ALL_VIEWS.filter((v) => shown.includes(v.id)) : ALL_VIEWS;
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, width, height);
    const message = state.devices;
    if (!message?.room) return;
    const r = message.room;
    const low = [-r.left, 0, 0], high = [r.right, r.height, r.depth];
    const span = (axis) => high[axis] - low[axis];
    const pad = 14 * dpr, gap = 26 * dpr, top = 20 * dpr;
    const scale = Math.min(
      (width - 2 * pad - (VIEWS.length - 1) * gap) / VIEWS.reduce((s, v) => s + span(v.h), 0),
      (height - top - pad) / Math.max(...VIEWS.map((v) => span(v.v))));
    // Виды — по центру холста.
    let left = Math.max(pad, (width - VIEWS.reduce((s, v) => s + span(v.h) * scale, 0) - (VIEWS.length - 1) * gap) / 2);
    const strips = message.devices.filter((d) => !d.preview);
    for (const view of VIEWS) {
      const w = span(view.h) * scale, h = span(view.v) * scale;
      const x0 = left, y0 = top;
      const px = (p) => {
        const u = (p[view.h] - low[view.h]) / span(view.h);
        const v = (p[view.v] - low[view.v]) / span(view.v);
        return [x0 + (view.flip ? 1 - u : u) * w, y0 + (view.down ? v : 1 - v) * h];
      };
      ctx.strokeStyle = "#323744";
      ctx.lineWidth = dpr;
      ctx.strokeRect(x0, y0, w, h);
      ctx.fillStyle = "#8a90a0";
      ctx.font = `${11 * dpr}px system-ui, sans-serif`;
      ctx.fillText(view.title, x0, y0 - 6 * dpr);
      // Монитор: стена с ним — на виде сверху вверху, на виде справа слева.
      ctx.fillStyle = "#5a6070";
      const [mx, my] = px([0, 1.1, 0]);
      if (view.v === 1 && view.h === 0) ctx.fillRect(mx - 0.3 * scale, my - 0.17 * scale, 0.6 * scale, 0.34 * scale);
      else if (view.h === 0) ctx.fillRect(mx - 0.3 * scale, my, 0.6 * scale, 3 * dpr);
      else ctx.fillRect(mx - 3 * dpr, my - 0.17 * scale, 3 * dpr, 0.34 * scale);

      for (const device of strips) {
        if (!device.layout) continue;
        const pixels = pixelsOf(device);
        const dot = Math.max(1.5 * dpr, Math.min((glow ? 6 : 3) * dpr, scale * 0.025));
        if (glow && pixels) {
          // Свечение вокруг горящих светодиодов — как ленты светят на стену.
          const radius = Math.max(dot * 5, scale * 0.12);
          ctx.globalCompositeOperation = "lighter";
          device.layout.forEach((cm, i) => {
            const r = pixels[i * 3], g = pixels[i * 3 + 1], b = pixels[i * 3 + 2];
            if (r + g + b < 12) return;
            const [x, y] = px(cm.map((c) => c / 100));
            const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius);
            gradient.addColorStop(0, `rgba(${r},${g},${b},0.35)`);
            gradient.addColorStop(1, `rgba(${r},${g},${b},0)`);
            ctx.fillStyle = gradient;
            ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
          });
          ctx.globalCompositeOperation = "source-over";
        }
        device.layout.forEach((cm, i) => {
          const [x, y] = px(cm.map((c) => c / 100));
          const rgb = pixels ? [pixels[i * 3], pixels[i * 3 + 1], pixels[i * 3 + 2]] : [0, 0, 0];
          ctx.fillStyle = rgb[0] + rgb[1] + rgb[2] ? `rgb(${rgb})` : "#2a2d36";
          ctx.beginPath();
          ctx.arc(x, y, dot, 0, Math.PI * 2);
          ctx.fill();
        });
        // Кольцо — первый светодиод: по нему видно, откуда идёт лента.
        const [sx, sy] = px(device.layout[0].map((c) => c / 100));
        ctx.strokeStyle = "#e6e8ee";
        ctx.beginPath();
        ctx.arc(sx, sy, 5 * dpr, 0, Math.PI * 2);
        ctx.stroke();
        if (view.h === 0 && view.v === 1) {
          ctx.fillStyle = "#e6e8ee";
          ctx.fillText(device.name, sx + 8 * dpr, sy - 6 * dpr);
        }
      }
      left += w + gap;
    }
  }

  return { root, update, draw, setViews(ids) { shown = ids; } };
}

// Редактор места одной ленты; set(values) шлёт set_device.
export function createPlaceEditor(set) {
  let place = null;
  const change = (values) => set({ place: values === null ? null : { ...(place || {}), ...values } });
  const number = (title, read) => {
    const input = element("input", { type: "number", step: 0.05, title, onchange: () => change(read(Number(input.value))) });
    return input;
  };
  const point = (key, label) => {
    const inputs = [0, 1, 2].map((axis) => number(["x — вправо от центра монитора", "y — высота от пола", "z — от стены с монитором к вам"][axis],
      (value) => { const p = [...(place?.[key] || [0, 0, 0])]; p[axis] = value; return { [key]: p }; }));
    return { key, inputs, root: element("label", { className: "field point" }, label, ...inputs.flatMap((input, i) => [["x", "y", "z"][i], input])) };
  };
  const start = point("start", "Начало"), end = point("end", "Конец"), center = point("center", "Центр экрана");
  const width = number("Ширина рамки, м", (value) => ({ width: value }));
  const height = number("Высота рамки, м", (value) => ({ height: value }));
  const corner = element("select", { onchange: () => change({ corner: corner.value }) },
    ...CORNERS.map(([value, label]) => element("option", { value, textContent: label })));
  const clockwise = element("input", { type: "checkbox", onchange: () => change({ clockwise: clockwise.checked }) });
  const role = element("select", { title: "Для режиссёра: у экрана — мягко и без резких вспышек, высоко — крупные медленные жесты, сбоку — ритм и акценты",
    onchange: () => change({ role: role.value }) }, ...ROLES.map(([value, label]) => element("option", { value, textContent: label })));
  const shape = segmented([["none", "не размечена"], ["line", "прямая"], ["frame", "рамка"]], "none",
    (value) => change(value === "none" ? null : { shape: value }));
  const swap = element("button", { textContent: "⇄ Поменять концы", title: "Начало — где первый светодиод (куда входит провод данных)",
    onclick: () => change({ start: place.end, end: place.start }) });

  const line = element("div", { className: "fields" }, start.root, end.root, swap);
  const frame = element("div", { className: "fields" }, center.root,
    element("label", { className: "field" }, "Ширина", width), element("label", { className: "field" }, "Высота", height),
    element("label", { className: "field", title: "Где первый светодиод (куда входит провод данных), вид спереди" }, "Первый светодиод", corner),
    element("label", { className: "field toggle" }, clockwise, "по часовой (вид спереди)"));
  const roleField = element("label", { className: "field" }, "Роль", role);
  const root = element("div", { className: "place" },
    element("div", { className: "fields" }, element("span", { className: "field" }, "Место в комнате"), shape, roleField),
    line, frame);

  const put = (input, value) => { if (document.activeElement !== input) input.value = value; };
  function update(device) {
    place = device.place;
    shape.set(place ? place.shape : "none");
    line.hidden = place?.shape !== "line";
    frame.hidden = place?.shape !== "frame";
    roleField.hidden = !place;
    if (!place) return;
    for (const p of [start, end, center]) p.inputs.forEach((input, i) => put(input, place[p.key][i]));
    put(width, place.width);
    put(height, place.height);
    put(corner, place.corner);
    put(role, place.role);
    clockwise.checked = place.clockwise;
  }

  return { root, update };
}
