// Бегущая спектрограмма с сеткой музыкальных часов поверх: по ней глазами видно,
// попадают ли предсказанные доли и такты в настоящие удары.
//
// Каждый кадр ядра (~60 в секунду) — один столбец: низкие частоты внизу.
// Поверх: тонкие линии — доли, яркие — начала тактов с буквой части,
// белые засечки снизу — удары бочки, зелёные сверху — доли по разметке трека
// (когда он играет в плеере), жёлтые — отметки, поставленные вручную.
// Границы частей: сплошная светлая — подтверждённая, пунктир — предварительная,
// зелёная во всю высоту — граница по разметке трека. Сверху — кривая «отличия»
// последних долей от предыдущих и порог, выше которого часы ставят границу.
// Голубые точки — высота основной мелодии (обычно вокала), ярче — увереннее.

import { fit, sectionColor, sectionName } from "/static/core.js";

const COLUMNS = 600;  // ~10 секунд
const BINS = 64;
// Мел-шкала полос как в анализаторе (features.py): 64 полосы от 30 Гц до 16 кГц.
const mel = (hz) => 2595 * Math.log10(1 + hz / 700);
const MEL_LOW = mel(30), MEL_STEP = (mel(16000) - mel(30)) / (BINS + 1);
const binOf = (hz) => (mel(hz) - MEL_LOW) / MEL_STEP - 1;  // дробный номер полосы снизу

function heat(v) {
  // чёрный → фиолетовый → оранжевый → белый
  const t = Math.min(Math.max(v, 0), 1);
  if (t < 0.4) { const k = t / 0.4; return [20 + 100 * k, 10 + 30 * k, 30 + 150 * k]; }
  if (t < 0.75) { const k = (t - 0.4) / 0.35; return [120 + 135 * k, 40 + 100 * k, 180 - 140 * k]; }
  const k = (t - 0.75) / 0.25;
  return [255, 140 + 115 * k, 40 + 215 * k];
}

export function createSpectrogram(canvas) {
  const image = document.createElement("canvas");
  image.width = COLUMNS;
  image.height = BINS;
  const ictx = image.getContext("2d");
  ictx.fillStyle = "#000";
  ictx.fillRect(0, 0, COLUMNS, BINS);
  const column = ictx.createImageData(1, BINS);
  let count = 0;  // сколько столбцов записано всего
  let events = [];  // {n, type, label?, section?}
  let last = null;
  const beatColumn = new Map();  // номер доли -> столбец, на котором она началась
  const novelty = new Float32Array(COLUMNS);
  const pitchHz = new Float32Array(COLUMNS);
  const pitchSure = new Float32Array(COLUMNS);
  let tentative = -1;
  let tentativeConfidence = 0;
  let boundaries = [];  // [{beat, label}] по возрастанию: окончательные буквы частей
  // Буква части, к которой относится доля: по последней границе не позже неё.
  const labelAt = (beat, fallback) => {
    if (!boundaries.length) return fallback;
    let label = 0;
    for (const b of boundaries) { if (b.beat <= beat) label = b.label; else break; }
    return label;
  };
  const threshold = 4;  // CONFIRM_SCORE в parts.py: отличие уже поделено на чувствительность

  function push(f) {
    const values = f.spectrum;
    for (let i = 0; i < BINS; i++) {
      const [r, g, b] = heat(values[i] ?? 0);
      const k = (BINS - 1 - i) * 4;
      column.data[k] = r; column.data[k + 1] = g; column.data[k + 2] = b; column.data[k + 3] = 255;
    }
    ictx.putImageData(column, count % COLUMNS, 0);

    const live = f.live_clock || f.clock;
    if (!beatColumn.has(live.beat)) beatColumn.set(live.beat, count);
    novelty[count % COLUMNS] = live.novelty || 0;
    pitchHz[count % COLUMNS] = f.pitch?.hz || 0;
    pitchSure[count % COLUMNS] = f.pitch?.confidence || 0;
    tentative = live.tentative;
    tentativeConfidence = live.tentative_confidence || 0;
    if (last) {
      if (live.part_start !== last.live.part_start && live.part_start > 0) events.push({ n: count, type: "part", beat: live.part_start, section: live.section });
      if (f.live_clock && f.clock.part_start !== last.ref?.part_start) events.push({ n: count, type: "refpart", beat: f.clock.part_start, refBeat: true });
      if (live.beat !== last.live.beat && live.confidence > 0.1) {
        events.push(live.bar_beat === 0
          ? { n: count, type: "bar", section: live.section, beat: live.beat }
          : { n: count, type: "beat" });
      }
      if (f.live_clock && f.clock.beat !== last.ref?.beat) events.push({ n: count, type: "ref", bar: f.clock.bar_beat === 0 });
      if (f.kick_count !== last.kicks) events.push({ n: count, type: "kick" });
    }
    last = { live, ref: f.live_clock ? f.clock : null, kicks: f.kick_count };
    count++;
    if (events.length && events[0].n < count - COLUMNS * 2) events = events.filter((e) => e.n >= count - COLUMNS * 2);
    if (beatColumn.size > 400) for (const [beat, n] of beatColumn) { if (n < count - COLUMNS) beatColumn.delete(beat); }
  }

  function mark(label) {
    events.push({ n: count, type: "mark", label });
  }

  function draw() {
    const { ctx, width, height, dpr } = fit(canvas);
    ctx.imageSmoothingEnabled = false;
    // Кольцевой буфер разворачиваем: самое старое слева, свежее справа.
    const head = count % COLUMNS;
    const filled = Math.min(count, COLUMNS);
    const scale = width / COLUMNS;
    const x0 = width - filled * scale;
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, width, height);
    if (count >= COLUMNS) {
      ctx.drawImage(image, head, 0, COLUMNS - head, BINS, 0, 0, (COLUMNS - head) * scale, height);
      ctx.drawImage(image, 0, 0, head, BINS, (COLUMNS - head) * scale, 0, head * scale, height);
    } else {
      ctx.drawImage(image, 0, 0, count, BINS, x0, 0, count * scale, height);
    }

    const xOf = (n) => width - (count - n) * scale;
    ctx.font = `${10 * dpr}px system-ui`;
    for (const e of events) {
      const x = xOf(e.n);
      if (e.type === "beat") {
        ctx.fillStyle = "rgba(255,255,255,0.22)";
        ctx.fillRect(x, 0, Math.max(1, dpr * 0.75), height);
      } else if (e.type === "bar") {
        const label = labelAt(e.beat, e.section);
        ctx.fillStyle = sectionColor(label, 0.95);
        ctx.fillRect(x - dpr * 0.75, 0, 1.5 * dpr, height);
        ctx.fillText(sectionName(label), x + 3 * dpr, 11 * dpr);
      } else if (e.type === "kick") {
        ctx.fillStyle = "#fff";
        ctx.fillRect(x - dpr, height - 7 * dpr, 2 * dpr, 7 * dpr);
      } else if (e.type === "ref") {
        ctx.fillStyle = "#5be3a0";
        ctx.fillRect(x - dpr * 0.75, 0, 1.5 * dpr, (e.bar ? 14 : 7) * dpr);
      } else if (e.type === "part") {
        // Граница стала известна позже, чем началась: рисуем там, где началась новая часть.
        // Отменённые (по обе стороны оказалась одна часть) не рисуем.
        const n = beatColumn.get(e.beat);
        if (n === undefined || (boundariesKnown && !boundaries.some((b) => b.beat === e.beat) && count - e.n > 600 / 10 * 4)) continue;
        const bx = xOf(n);
        const known = boundaries.find((b) => b.beat === e.beat);
        const sure = known?.confidence ?? 1;  // слабые, скорее всего ложные, границы — бледнее
        ctx.fillStyle = `rgba(255,255,255,${0.3 + 0.65 * sure})`;
        ctx.fillRect(bx - 1.5 * dpr, 0, 3 * dpr, height);
        const label = labelAt(e.beat, e.section);
        ctx.fillStyle = sectionColor(label, 1);
        ctx.fillRect(bx + 1.5 * dpr, 14 * dpr, 16 * dpr, 14 * dpr);
        ctx.fillStyle = "#000";
        ctx.fillText(sectionName(label), bx + 5 * dpr, 25 * dpr);
        if (known && known.nearest >= 0 && known.nearest !== label) {  // новая буква: на что всё же похожа
          ctx.fillStyle = sectionColor(known.nearest, 1);
          ctx.fillText(`≈${sectionName(known.nearest)} ${Math.round(Math.max(known.similarity, 0) * 100)}%`, bx + 20 * dpr, 25 * dpr);
        }
      } else if (e.type === "refpart") {
        ctx.fillStyle = "rgba(91,227,160,0.9)";
        ctx.fillRect(x - dpr, 0, 2 * dpr, height);
      } else if (e.type === "mark") {
        ctx.fillStyle = "#ffcc4d";
        ctx.fillRect(x - dpr, 0, 2 * dpr, height);
        ctx.fillText(e.label, x + 3 * dpr, height - 10 * dpr);
      }
    }

    if (tentative >= 0 && beatColumn.has(tentative)) {  // предварительная граница
      const tx = xOf(beatColumn.get(tentative));
      ctx.fillStyle = `rgba(255,255,255,${0.3 + 0.6 * tentativeConfidence})`;
      for (let y = 0; y < height; y += 8 * dpr) ctx.fillRect(tx - dpr, y, 2 * dpr, 4 * dpr);
    }

    // Высота мелодии — точками поверх своей полосы спектра.
    for (let i = 0; i < filled; i++) {
      const k = (count - filled + i) % COLUMNS;
      if (pitchHz[k] <= 0 || pitchSure[k] < 0.15) continue;
      const y = height - (binOf(pitchHz[k]) + 0.5) / BINS * height;
      ctx.fillStyle = `rgba(127,231,255,${0.25 + 0.75 * pitchSure[k]})`;
      ctx.fillRect(width - (filled - i) * scale, y - 1.5 * dpr, Math.max(scale, dpr), 3 * dpr);
    }

    // Кривая отличия в верхней трети: 0 внизу полосы, 2×порог вверху.
    const band = height * 0.32;
    const yOf = (v) => band - Math.min(v / (threshold * 2), 1) * (band - 4 * dpr);
    ctx.fillStyle = "rgba(255,255,255,0.35)";
    for (let x = 0; x < width; x += 6 * dpr) ctx.fillRect(x, yOf(threshold), 3 * dpr, dpr);
    ctx.strokeStyle = "rgba(255,204,77,0.9)";
    ctx.lineWidth = 1.5 * dpr;
    ctx.beginPath();
    for (let i = 0; i < filled; i++) {
      const n = count - filled + i;
      const x = width - (count - n) * scale;
      const y = yOf(novelty[n % COLUMNS]);
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.stroke();
  }

  let boundariesKnown = false;
  function setBoundaries(list) {
    boundaries = [...list].sort((a, b) => a.beat - b.beat);
    boundariesKnown = true;
  }

  return { push, draw, mark, setBoundaries };
}
