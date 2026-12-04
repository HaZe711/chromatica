// Модель сцены Мастерской 2 (docs/workshop.md) и её отрисовка.
//
// Сцена — по лентам: { version: 2, strips: { <ключ ленты>: { n, clips } } }.
// Время — в долях трека (доля 0 — первая доля разметки). Клипы:
//   group — эффект: пучки со сдвигом (at) и длиной (length) в долях от начала
//           группы, может размножаться копиями (copies);
//   grade — итог: яркость, насыщенность, теплота поверх ленты.
// Пучок — тело на ленте; всё, что в нём меняется, — дорожки ключей
// keys[track] = [[t, значение, переход], …], t — место в жизни пучка (0..1).
// Переход — к следующему ключу. Позиция, размер, мягкость и хвост — доля
// ленты (число) или светодиоды ({ led: k }); позиция { led: -k } — k-й с конца.
// Цвет ключа — градиент по телу пучка от хвоста к голове: позиции на палитре
// (числа) и «#rrggbb».
//
// Тот же расчёт — в chromatica/workshop/show.py (настоящие ленты); тест
// tests/test_workshop.py сверяет кадры обеих реализаций. Модуль без импортов,
// чтобы его можно было загрузить в Node.

export const LANES = [["field", "Фон"], ["objects", "Объекты"], ["accents", "Акценты"], ["grade", "Итог"]];
export const GRIDS = [
  [4, "такт"], [2, "½ такта"], [1, "доля"], [0.5, "1/8"], [0.25, "1/16"], [1 / 3, "триоль"], [0, "без сетки"],
];
export const EASES = [["lin", "ровно"], ["in", "разгон"], ["out", "торможение"], ["inout", "плавно"], ["step", "ступенька"]];
export const TRACKS = [["pos", "Позиция"], ["size", "Размер"], ["color", "Цвет"], ["light", "Яркость"], ["soft", "Мягкость"], ["tail", "Хвост"]];
export const GRADE_TRACKS = [["bright", "Яркость"], ["sat", "Насыщенность"], ["warm", "Теплота"]];
export const UNIT_TRACKS = new Set(["pos", "size", "soft", "tail"]);
export const SYMS = [["none", "обычно"], ["invert", "наоборот"], ["mirror", "зеркало"], ["double", "вдвое"], ["double_mirror", "вдвое зеркально"]];
export const RULES = [["off", "нет"], ["every", "по сетке"], ["kick", "на бочку"], ["snare", "на середину"], ["hat", "на верха"]];
export const DEFAULTS = { pos: 0.5, size: { led: 3 }, color: [0], light: 1, soft: 0, tail: 0, bright: 1, sat: 1, warm: 0 };

let counter = 0;
export const newId = () => `c${Date.now().toString(36)}${(counter++).toString(36)}`;
export const clone = (value) => JSON.parse(JSON.stringify(value));
export const endOf = (clip) => clip.start + clip.length;
const clamp = (x, a, b) => Math.min(Math.max(x, a), b);

// ---------- единицы ----------

export const isLed = (v) => v !== null && typeof v === "object" && "led" in v;

// «0.5», «50%» — доля ленты; «3» — светодиоды; «-5» — пятый с конца (позиция).
export function parseValue(text, track) {
  const s = String(text).trim().replace(",", ".").replace(/св|led/gi, "").trim();
  if (!s) return null;
  if (!UNIT_TRACKS.has(track)) {
    const n = Number(s.replace("%", ""));
    if (!Number.isFinite(n)) return null;
    // Яркость и насыщенность: «50» — это проценты, а не 50 раз ярче.
    return s.endsWith("%") || (track !== "warm" && Math.abs(n) > 2) ? n / 100 : n;
  }
  if (s.endsWith("%")) {
    const n = Number(s.slice(0, -1));
    return Number.isFinite(n) ? n / 100 : null;
  }
  const n = Number(s);
  if (!Number.isFinite(n)) return null;
  if (Number.isInteger(n) && !s.includes(".") && n !== 0) return { led: track === "pos" ? n : Math.abs(n) };
  return n;
}

export function formatValue(v, track) {
  if (isLed(v)) return `${v.led} св`;
  if (UNIT_TRACKS.has(track)) return `${+(v * 100).toFixed(1)}%`;
  if (track === "warm") return (+v.toFixed(2)).toString();
  return `${+(v * 100).toFixed(0)}%`;
}

// Значение в светодиодах ленты из m светодиодов (позиция — координата 0..m-1).
export function toLed(v, track, m) {
  if (isLed(v)) {
    if (track !== "pos") return Math.abs(v.led);
    return v.led > 0 ? v.led - 1 : m + v.led;
  }
  const x = Number(v) || 0;
  return track === "pos" ? x * (m - 1) : x * m;
}

// Обратно: светодиоды в той же системе, что у образца.
export function fromLed(x, track, m, like) {
  if (isLed(like)) {
    if (track !== "pos") return { led: Math.max(Math.round(x), 1) };
    const k = Math.round(x);
    return like.led < 0 ? { led: Math.min(k - m, -1) } : { led: Math.max(k + 1, 1) };
  }
  const f = track === "pos" ? x / Math.max(m - 1, 1) : x / Math.max(m, 1);
  return Math.round(f * 1000) / 1000;
}

// ---------- ключи ----------

export function ease(f, kind) {
  if (kind === "in") return f * f;
  if (kind === "out") return 1 - (1 - f) * (1 - f);
  if (kind === "inout") return f * f * (3 - 2 * f);
  if (kind === "step") return 0;
  return f;
}

// Между какими ключами u и насколько: [ключ слева, ключ справа, f].
function segment(keys, u) {
  if (u <= keys[0][0]) return [keys[0], keys[0], 0];
  const last = keys[keys.length - 1];
  if (u >= last[0]) return [last, last, 0];
  let i = 0;
  while (i < keys.length - 2 && keys[i + 1][0] <= u) i++;
  const a = keys[i], b = keys[i + 1];
  const span = b[0] - a[0];
  return [a, b, span > 0 ? ease((u - a[0]) / span, a[2]) : 0];
}

const keysOf = (item, track) => (item.keys?.[track]?.length ? item.keys[track] : [[0, DEFAULTS[track]]]);

export function numAt(item, track, u, m = 0) {
  const [a, b, f] = segment(keysOf(item, track), u);
  const va = UNIT_TRACKS.has(track) ? toLed(a[1], track, m) : Number(a[1]);
  const vb = UNIT_TRACKS.has(track) ? toLed(b[1], track, m) : Number(b[1]);
  return va + (vb - va) * f;
}

// Значение ключа в том виде, в каком оно хранится (для нового ключа посередине).
export function valueAt(item, track, u, m) {
  const keys = keysOf(item, track);
  if (track === "color") {
    const [a, b, f] = segment(keys, u);
    return clone((f < 0.5 ? a : b)[1]);
  }
  const x = numAt(item, track, u, m);
  if (!UNIT_TRACKS.has(track)) return Math.round(x * 1000) / 1000;
  return fromLed(x, track, m, segment(keys, u)[0][1]);
}

export function sortKeys(keys) {
  keys.sort((a, b) => a[0] - b[0]);
  return keys;
}

// ---------- цвет ----------

export function hexRgb(value) {
  const s = String(value).replace("#", "");
  const c = [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16) / 255);
  return c.some((x) => !Number.isFinite(x)) ? [1, 1, 1] : c;
}

export const rgbHex = (c) => `#${c.map((x) => Math.round(clamp(x, 0, 1) * 255).toString(16).padStart(2, "0")).join("")}`;

// Палитра по кругу, как Palette.sample: lut — [[r, g, b], …] 0..1.
export function paletteRgb(lut, t) {
  if (!lut?.length) return [0.55, 0.48, 1];
  const p = ((t % 1) + 1) % 1 * lut.length;
  const i = Math.floor(p), f = p - i;
  const a = lut[i % lut.length], b = lut[(i + 1) % lut.length];
  return [0, 1, 2].map((k) => a[k] * (1 - f) + b[k] * f);
}

const stopRgb = (stop, lut, hue) => (typeof stop === "number" ? paletteRgb(lut, stop + hue) : hexRgb(stop));

// Градиент из m цветов: к большему числу — пересчётом.
function resample(stops, m) {
  if (stops.length === m) return stops;
  if (stops.length === 1) return Array.from({ length: m }, () => stops[0]);
  return Array.from({ length: m }, (_, i) => gradientAt(stops, m > 1 ? i / (m - 1) : 0));
}

export function gradientAt(stops, g) {
  if (stops.length === 1) return stops[0];
  const p = clamp(g, 0, 1) * (stops.length - 1);
  const i = Math.min(Math.floor(p), stops.length - 2), f = p - i;
  return [0, 1, 2].map((k) => stops[i][k] * (1 - f) + stops[i + 1][k] * f);
}

export function colorsAt(item, u, lut, hue = 0) {
  const [a, b, f] = segment(keysOf(item, "color"), u);
  const sa = a[1].map((s) => stopRgb(s, lut, hue)), sb = b[1].map((s) => stopRgb(s, lut, hue));
  const m = Math.max(sa.length, sb.length);
  const ra = resample(sa, m), rb = resample(sb, m);
  return ra.map((c, i) => [0, 1, 2].map((k) => c[k] * (1 - f) + rb[i][k] * f));
}

// ---------- копии ----------

export const unitLength = (group) => Math.max(1e-3, ...group.beams.map((b) => b.at + b.length));

// Где начинается каждая копия содержимого группы (доли от её начала) и чем она отличается.
export function instances(group) {
  const c = group.copies;
  let times = [0];
  if (c && c.rule && c.rule !== "off") {
    if (c.rule === "every") {
      times = [];
      const every = Math.max(Number(c.every) || 1, 1 / 16);
      const accel = clamp(Number(c.accel) || 0, 0, 0.95);
      for (let t = 0; t < group.length - 1e-6 && times.length < 512;) {
        times.push(t);
        t += Math.max(every * (1 - accel * t / group.length), every * 0.05);
      }
    } else {
      times = (c.times || []).map((t) => t - group.start).filter((t) => t >= -1e-6 && t < group.length - 1e-6);
    }
  }
  const n = times.length;
  const ramp = c?.ramp || [1, 1];
  return times.map((at, i) => ({
    at,
    hue: i * (Number(c?.hue) || 0),
    shift: c?.shift ? { value: c.shift, times: i } : null,
    strength: n > 1 ? ramp[0] + (ramp[1] - ramp[0]) * i / (n - 1) : ramp[0],
    flip: Boolean(c?.alternate) && i % 2 === 1,
  }));
}

// ---------- кадр ----------

function profile(d, half, soft, tail) {
  const ad = Math.abs(d);
  let a;
  if (soft <= 0) a = clamp(half + 0.5 - ad, 0, 1);
  else {
    a = clamp((half + soft / 2 + 0.5 - ad) / (soft + 1), 0, 1);
    a = a * a * (3 - 2 * a);
  }
  if (d < 0 && tail > 0) {
    const t = clamp(1 - (-d - half) / tail, 0, 1);
    a = Math.max(a, t * t);
  }
  return a;
}

// Сдвиг копии: светодиоды со знаком или доля ленты.
export const shiftLed = (v, m) => (isLed(v) ? v.led : (Number(v) || 0) * (m - 1));

// Пучок в момент u своей жизни — в out (Float32Array n*3, складывается).
export function drawBeam(out, n, beam, u, lut, mods = {}) {
  const rep = Math.max(Math.round(beam.repeat || 1), 1);
  const r = rep > 1 ? (u >= 1 ? 1 : (u * rep) % 1) : u;
  const sym = beam.sym || "none";
  const doubled = sym === "double" || sym === "double_mirror";
  const m = doubled ? Math.floor(n / 2) : n;
  if (m < 1) return;
  const light = numAt(beam, "light", r) * (beam.strength ?? 1) * (mods.strength ?? 1);
  if (light <= 0) return;
  const shift = mods.shift ? shiftLed(mods.shift.value, m) * mods.shift.times : 0;
  const c = numAt(beam, "pos", r, m) + shift;
  const ahead = numAt(beam, "pos", Math.min(r + 0.002, 1), m) - numAt(beam, "pos", Math.max(r - 0.002, 0), m);
  const dir = ahead < 0 ? -1 : 1;
  const size = Math.max(numAt(beam, "size", r, m), 0);
  const half = size / 2;
  const soft = Math.max(numAt(beam, "soft", r, m), 0);
  const tail = Math.max(numAt(beam, "tail", r, m), 0);
  const stops = colorsAt(beam, r, lut, mods.hue || 0);
  const reach = half + soft + 1;
  const lo = Math.max(Math.floor(Math.min(c - reach, c - dir * (half + tail) - 1)), 0);
  const hi = Math.min(Math.ceil(Math.max(c + reach, c - dir * (half + tail) + 1)), m - 1);
  for (let x = lo; x <= hi; x++) {
    const d = (x - c) * dir;
    const a = profile(d, half, soft, tail) * light;
    if (a <= 0) continue;
    const col = gradientAt(stops, size > 0 ? (d + half) / size : 1);
    let targets;
    if (sym === "invert") targets = [m - 1 - x];
    else if (sym === "mirror") targets = [x, m - 1 - x];
    else if (sym === "double") targets = [x, x + m];
    else if (sym === "double_mirror") targets = [x, n - 1 - x];
    else targets = [x];
    if (targets.length === 2 && targets[0] === targets[1]) targets.pop();
    for (let i of targets) {
      if (mods.flip) i = n - 1 - i;
      out[i * 3] += col[0] * a;
      out[i * 3 + 1] += col[1] * a;
      out[i * 3 + 2] += col[2] * a;
    }
  }
}

// Что из группы светит в долю b: вызывает fn(пучок, u, копия).
export function eachLive(group, b, fn) {
  const local = b - group.start;
  if (local < 0 || local >= group.length) return;
  for (const inst of instances(group)) {
    for (const beam of group.beams) {
      if (beam.hidden) continue;
      const age = local - inst.at - beam.at;
      if (age >= 0 && age < beam.length) fn(beam, age / beam.length, inst);
    }
  }
}

export function applyGrade(out, clip, b) {
  const u = (b - clip.start) / clip.length;
  const bright = numAt(clip, "bright", u), sat = numAt(clip, "sat", u), warm = numAt(clip, "warm", u);
  const k = clamp(warm, -1, 1) * 0.25;
  for (let i = 0; i < out.length; i += 3) {
    let r = out[i], g = out[i + 1], bl = out[i + 2];
    if (sat !== 1) {
      const top = Math.max(r, g, bl);
      r = top + (r - top) * sat; g = top + (g - top) * sat; bl = top + (bl - top) * sat;
    }
    out[i] = r * (1 + k) * bright;
    out[i + 1] = g * bright;
    out[i + 2] = bl * (1 - k) * bright;
  }
}

// Кадр ленты из n светодиодов в долю b: Float32Array n*3, 0..1.
// solo — рисовать только эту группу (редактор), без итога.
export function renderFrame(clips, n, b, lut, solo = null) {
  const out = new Float32Array(n * 3);
  for (const clip of solo ? [solo] : clips) {
    if (clip.type !== "group" || b < clip.start || b >= endOf(clip)) continue;
    eachLive(clip, b, (beam, u, inst) => drawBeam(out, n, beam, u, lut, inst));
  }
  if (!solo) {
    for (const clip of clips) if (clip.type === "grade" && b >= clip.start && b < endOf(clip)) applyGrade(out, clip, b);
  }
  for (let i = 0; i < out.length; i++) out[i] = clamp(out[i], 0, 1);
  return out;
}

// ---------- время ----------

export class BeatMap {
  constructor(analysis) {
    const beats = analysis.beats.length >= 2 ? analysis.beats : [0, 0.5];
    this.beats = beats;
    this.offset = analysis.downbeat_offset || 0;  // доля, с которой начинается первый такт
    this.first = beats[1] - beats[0];
    this.last = beats[beats.length - 1] - beats[beats.length - 2];
    this.count = beats.length;
  }

  toBeat(t) {
    const b = this.beats;
    if (t <= b[0]) return (t - b[0]) / this.first;
    if (t >= b[b.length - 1]) return b.length - 1 + (t - b[b.length - 1]) / this.last;
    let lo = 0, hi = b.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (b[mid] <= t) lo = mid; else hi = mid;
    }
    return lo + (t - b[lo]) / (b[hi] - b[lo]);
  }

  toTime(beat) {
    const b = this.beats;
    if (beat <= 0) return b[0] + beat * this.first;
    if (beat >= b.length - 1) return b[b.length - 1] + (beat - b.length + 1) * this.last;
    const i = Math.floor(beat);
    return b[i] + (beat - i) * (b[i + 1] - b[i]);
  }

  // Прилипание к сетке: шаг в долях, сетка тактов начинается с первой сильной доли.
  snap(beat, grid) {
    if (!grid) return beat;
    return this.offset + Math.round((beat - this.offset) / grid) * grid;
  }

  bar(beat) {
    return Math.floor((beat - this.offset) / 4);
  }
}

export function hitsInBeats(hits, map) {
  const result = {};
  for (const kind of ["kick", "snare", "hat"]) result[kind] = (hits?.[kind] || []).map((t) => map.toBeat(t));
  return result;
}

export function sectionsInBeats(analysis, map) {
  return analysis.sections.map((s) => ({ ...s, from: map.toBeat(s.start), to: map.toBeat(s.end) }));
}

// Копии клипов на все повторы той части, где они стоят (с тем же сдвигом от её начала).
export function copyToRepeats(clips, sections) {
  if (!clips.length) return [];
  const first = Math.min(...clips.map((c) => c.start));
  const home = sections.find((s) => first >= s.from - 1e-6 && first < s.to);
  if (!home) return [];
  const result = [];
  for (const s of sections) {
    if (s === home || s.label !== home.label) continue;
    const delta = Math.round(s.from - home.from);  // части начинаются с сильной доли: сдвиг — целые доли
    for (const c of clips) {
      if (c.start + delta < s.to - 1e-6) result.push({ ...clone(c), id: newId(), start: c.start + delta });
    }
  }
  return result;
}

// Удары для копий «на бочку» и т. п. — прямо в группу: серверу анализ ударов не нужен.
export function withHitTimes(clips, hits) {
  for (const clip of clips) {
    const rule = clip.copies?.rule;
    if (clip.type === "group" && rule && rule !== "off" && rule !== "every") {
      clip.copies.times = (hits?.[rule] || []).filter((t) => t >= clip.start - 1e-6 && t < endOf(clip)).map((t) => Math.round(t * 1000) / 1000);
    }
  }
  return clips;
}

// ---------- правка ----------

// Растянуть группу без копий: пучки и их сдвиги — пропорционально.
export function stretch(group, length) {
  const k = length / group.length;
  if (!group.copies || group.copies.rule === "off") {
    for (const b of group.beams) { b.at *= k; b.length *= k; }
  }
  group.length = length;
}

// Копии — в обычные пучки группы (их можно править по одному).
export function unlink(group) {
  const beams = [];
  for (const inst of instances(group)) {
    for (const b of group.beams) {
      if (inst.at + b.at >= group.length) continue;
      const copy = { ...clone(b), id: newId(), at: inst.at + b.at, strength: (b.strength ?? 1) * inst.strength };
      copy.length = Math.min(copy.length, group.length - copy.at);
      if (inst.hue) copy.keys.color = copy.keys.color.map(([t, stops, e]) => [t, stops.map((s) => (typeof s === "number" ? s + inst.hue : s)), e]);
      if (inst.flip) copy.sym = { none: "invert", invert: "none", mirror: "mirror", double: "double_mirror", double_mirror: "double" }[copy.sym || "none"];
      if (inst.shift) {
        const v = inst.shift.value;
        const add = (x) => (isLed(x) && isLed(v) ? { led: x.led + v.led * inst.shift.times } : !isLed(x) && !isLed(v) ? x + v * inst.shift.times : x);
        copy.keys.pos = copy.keys.pos.map(([t, x, e]) => [t, add(x), e]);
      }
      beams.push(copy);
    }
  }
  group.beams = beams;
  group.copies = null;
}

// ---------- заготовки ----------

export function makeBeam(over = {}) {
  return {
    id: newId(), name: "Пучок", at: 0, length: 2, sym: "none", repeat: 1, strength: 1,
    ...over,
    keys: { pos: [[0, 0], [1, 1]], size: [[0, { led: 3 }]], color: [[0, [0]]], light: [[0, 1]], soft: [[0, { led: 1 }]], tail: [[0, 0]], ...over.keys },
  };
}

export function makeGroup(name, lane, beams, over = {}) {
  const g = { id: newId(), type: "group", name, lane, start: 0, beams, copies: null, ...over };
  if (g.length === undefined) g.length = unitLength(g);
  return g;
}

export function makeGrade(name, keys, length = 8) {
  return { id: newId(), type: "grade", name, lane: "grade", start: 0, length, keys: { bright: [[0, 1]], sat: [[0, 1]], warm: [[0, 0]], ...keys } };
}

const FLASH = [[0, 0], [0.04, 1, "out"], [1, 0]];
export const POSITION_PRESETS = [
  ["→", "слева направо", { pos: [[0, 0], [1, 1]] }],
  ["←", "справа налево", { pos: [[0, 1], [1, 0]] }],
  ["↔", "бумеранг: туда с торможением и обратно", { pos: [[0, 0, "out"], [0.5, 1, "in"], [1, 0]] }],
  ["⇉", "разгон", { pos: [[0, 0, "in"], [1, 1]] }],
  ["◁▷", "из центра (зеркально)", { pos: [[0, 0.5], [1, 1]] }, "mirror"],
  ["▷◁", "к центру (зеркально)", { pos: [[0, 0], [1, 0.5]] }, "mirror"],
  ["•", "на месте", null],
];
export const LIGHT_PRESETS = [
  ["ровно", [[0, 1]]],
  ["вспышка", FLASH],
  ["нарастает", [[0, 0], [1, 1]]],
  ["гаснет", [[0, 1], [1, 0]]],
  ["вдох", [[0, 0, "inout"], [0.5, 1, "inout"], [1, 0]]],
  ["мигает", [[0, 1, "step"], [0.25, 0, "step"], [0.5, 1, "step"], [0.75, 0, "step"]]],
];

// Встроенное — только основа: из пучка собирается любой эффект, из итога — любая
// правка яркости и цвета; остальное пользователь сохраняет в библиотеку сам.
export function library() {
  return [
    makeGroup("Пучок", "objects", [makeBeam()]),
    makeGrade("Итог", {}),
  ];
}

// Эффект из библиотеки — в клип на дорожке: свежие id, своё начало.
export function placeItem(item, start, lane) {
  const clip = clone(item);
  clip.id = newId();
  clip.start = start;
  if (clip.type === "group") {
    for (const b of clip.beams) b.id = newId();
    if (lane && lane !== "grade") clip.lane = lane;
  }
  return clip;
}

export const fitsLane = (clip, lane) => (clip.type === "grade") === (lane === "grade");
