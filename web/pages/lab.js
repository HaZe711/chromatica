// Предсказания: стенд музыкальных часов. Видно, где по мнению часов мы в музыке
// (доля, такт, фраза, часть), на что похожи последние такты и насколько
// ожидание бочки по повторам и частям лучше наивного «как в прошлом такте».

import { BAND_METERS, drawSpectrum, element, featureMeters, fit, formatTime, on, send, sectionColor, sectionName, state } from "/static/core.js";
import { createPitchBar } from "/static/pages/pitchbar.js";
import { createSignals } from "/static/pages/signals.js";
import { createSpectrogram } from "/static/pages/spectrogram.js";

const MEMORY = 256;
const KICK_HINTS = { bar: "прошлый такт", two_bars: "два такта назад", repeat: "повтор", part: "та же часть" };

export default {
  id: "lab",
  title: "Предсказания",
  short: "Прогноз",
  icon: "lab",
  beta: true,
  build(root) {
    const intro = element("details", { className: "card lab-intro" },
      element("summary", { textContent: "Что здесь происходит" }),
      element("p", { textContent: "Музыкальные часы слушают звук и пытаются понять не только «что звучит сейчас», но и «где мы в музыке»: темп и фазу доли (когда будет следующий удар), какая доля такта сильная, где начинается фраза из 8 тактов и какая сейчас часть трека — похожие такты получают одну букву (A, B, C…)." }),
      element("p", { textContent: "Спектрограмма показывает звук за последние 10 секунд с сеткой часов поверх: тонкие линии — доли, яркие — начала тактов, белые засечки снизу — удары бочки. Если сетка съехала с ударов — это сразу видно. Кнопкой «Отметка» (клавиша M) можно пометить момент, например начало новой части на слух, и потом сравнить с тем, что решили часы." }),
      element("p", { textContent: "Повторы ищутся сдвигом в долях, а не в тактах, поэтому находятся, даже если начало такта определено неверно. Каждый такт часы ищут, на что похожи последние 4 такта в прошлом, и по аналогии ждут бочку в следующем такте. Когда такт наступает, ожидание проверяется и сравнивается с наивным «как в прошлом такте». Если повторы и части лучше наивного — гипотеза работает на этой музыке." }),
      element("p", { textContent: "Самая честная проверка — включить разобранный трек на странице «Треки»: тогда рядом показывается эталон из офлайн-разбора, и видно, насколько живые часы с ним совпадают." }));

    // ---------- часы ----------
    const bpm = element("span", { className: "big" });
    const source = element("span", { className: "badge" });
    const beatDots = element("span", { className: "dots" }, ...Array.from({ length: 4 }, () => element("i")));
    const phraseDots = element("span", { className: "dots phrase" }, ...Array.from({ length: 8 }, () => element("i")));
    const section = element("span", { className: "section-badge big" });
    const meter = (label, title) => {
      const fill = element("div", { className: "fill" });
      const value = element("span", { className: "num" });
      const row = element("div", { className: "meter-line", title }, element("span", { textContent: label }), element("div", { className: "bar" }, fill), value);
      row.set = (v) => { fill.style.width = `${Math.round(v * 100)}%`; value.textContent = v.toFixed(2); };
      return row;
    };
    const tempoMeter = meter("Уверенность в доле", "Насколько ровно онсеты ложатся на найденную сетку долей");
    const downbeatMeter = meter("Сильная доля", "Насколько уверенно найдено начало такта");
    const changeMeter = meter("Смена части", "Насколько вероятно, что прямо сейчас началась новая часть (по силе отличия, без учёта чувствительности)");
    const compare = element("div", { className: "compare", hidden: true });

    // ---------- спектр и сетка ----------
    const spectrumCanvas = element("canvas", { className: "spectrum-small" });
    const bandMeters = featureMeters(BAND_METERS);
    const pitchCanvas = element("canvas", { className: "pitch-bar", title: "Высота основной мелодии (обычно вокала): капля стоит на текущей ноте, выше — увереннее и громче" });
    const pitchBar = createPitchBar(pitchCanvas);
    const signals = createSignals();
    const gram = element("canvas", { className: "spectrogram", title: "Спектрограмма за 10 с с сеткой часов" });
    const spectrogram = createSpectrogram(gram);
    const marksList = element("div", { className: "marks" });
    const marks = [];
    const started = performance.now();
    const beatTimes = new Map();  // номер доли -> когда она началась (performance.now)
    function addMark() {
      const f = state.frame;
      if (!f) return;
      const c = f.live_clock || f.clock;
      marks.push({ n: marks.length + 1, at: performance.now(), bar: c.bar, bar_beat: c.bar_beat, section: c.section, ref: f.live_clock ? f.clock.section : null });
      spectrogram.mark(String(marks.length));
      renderParts();
    }

    // ---------- границы частей ----------
    const sensitivityValue = element("span", { className: "num" });
    const sensitivity = element("input", {
      type: "range", min: 0.4, max: 8, step: 0.1, value: 2.5,
      title: "Больше — часы замечают и мелкие смены, но чаще ошибаются; меньше — только явные",
      oninput: () => { sensitivityValue.textContent = Number(sensitivity.value).toFixed(2); send({ type: "parts_sensitivity", value: Number(sensitivity.value) }); },
    });
    on("parts_sensitivity", (m) => {
      if (document.activeElement !== sensitivity) sensitivity.value = m.value;
      sensitivityValue.textContent = Number(m.value).toFixed(2);
    });
    const partsSummary = element("div", { className: "parts-summary" });
    const partsList = element("div", { className: "marks" });
    const since = (at) => formatTime((at - started) / 1000);

    // Отметка и граница часов — об одном и том же, если между ними меньше 2 тактов.
    function matchMarks(boundaries) {
      const bpm = (state.frame?.live_clock || state.frame?.clock)?.bpm || 120;
      const window = 2 * 4 * 60000 / bpm;
      const used = new Set();
      return marks.map((m) => {
        let best = null;
        for (const b of boundaries) {
          const start = beatTimes.get(b.beat);
          if (start === undefined || used.has(b)) continue;
          const d = start - m.at;
          if (Math.abs(d) <= window && (!best || Math.abs(d) < Math.abs(best.d))) best = { b, d, start };
        }
        if (best) used.add(best.b);
        return { mark: m, match: best };
      });
    }

    function renderParts() {
      const boundaries = (latest.boundaries || []).filter((b) => beatTimes.has(b.beat));
      const matched = matchMarks(boundaries);
      const delays = boundaries.map((b) => beatTimes.has(b.found_at) ? (beatTimes.get(b.found_at) - beatTimes.get(b.beat)) / 1000 : null).filter((d) => d !== null);
      const median = (xs) => { const a = [...xs].sort((p, q) => p - q); return a.length ? a[Math.floor(a.length / 2)] : NaN; };
      const firstMark = marks.length ? marks[0].at : Infinity;
      const afterMarks = boundaries.filter((b) => beatTimes.get(b.beat) >= firstMark - 4000);
      const hits = matched.filter((x) => x.match).length;
      partsSummary.replaceChildren(
        element("span", {}, "Границ найдено: ", element("b", { textContent: String(boundaries.length) })),
        element("span", {}, "замечены в среднем через ", element("b", { textContent: Number.isFinite(median(delays)) ? `${median(delays).toFixed(1)} с` : "—" }), " после начала части"),
        ...(marks.length ? [
          element("span", {}, "ваших отметок с границей рядом: ", element("b", { textContent: `${hits} из ${marks.length}` })),
          element("span", {}, "границ без вашей отметки: ", element("b", { textContent: String(Math.max(0, afterMarks.length - hits)) })),
        ] : []));
      const rows = [
        ...boundaries.map((b) => ({ at: beatTimes.get(b.beat), boundary: b })),
        ...matched.map((x) => ({ at: x.mark.at, mark: x.mark, match: x.match })),
      ].sort((a, b) => b.at - a.at).slice(0, 14);
      partsList.replaceChildren(...rows.map((row) => row.mark
        ? element("div", {}, element("b", { textContent: `#${row.mark.n}` }), ` ${since(row.at)} · ваша отметка — `,
            row.match
              ? `часы поставили границу ${Math.abs(row.match.d / 1000).toFixed(1)} с ${row.match.d < 0 ? "до" : "после"} неё (часть ${sectionName(row.match.b.label)})`
              : element("span", { className: "miss", textContent: "часы границу не нашли" }))
        : element("div", {}, element("span", { className: "boundary-chip", textContent: sectionName(row.boundary.label), style: { background: sectionColor(row.boundary.label, 0.85) } }),
            ` ${since(row.at)} · смена части, замечена через ${((beatTimes.get(row.boundary.found_at) - row.at) / 1000 || 0).toFixed(1)} с · уверенность `,
            element("b", { textContent: `${Math.round((row.boundary.confidence || 0) * 100)}%` }),
            ...likeness(row.boundary))));
    }

    // На какую прежнюю часть похожа: повтор (та же буква) или новая, но ближе всего к такой-то.
    function likeness(b) {
      if (b.nearest === undefined || b.nearest < 0) return [" · сравнивать пока не с чем"];
      const percent = `${Math.round(Math.max(b.similarity, 0) * 100)}%`;
      const chip = element("span", { className: "boundary-chip", textContent: sectionName(b.nearest), style: { background: sectionColor(b.nearest, 0.85) } });
      return b.nearest === b.label
        ? [" · повтор, сходство ", element("b", { textContent: percent })]
        : [" · не повтор; ближе всего к ", chip, " — ", element("b", { textContent: percent })];
    }

    // ---------- ритм и повторы ----------
    const grid16 = element("canvas", { className: "grid16" });
    const gridStats = element("div", { className: "hint" });
    const ssm = element("canvas", { className: "ssm", title: "Матрица сходства тактов: светлое — такты похожи. Диагональные линии — повторы" });
    const barsStrip = element("canvas", { className: "bars-strip", title: "Части по тактам, как их видят живые часы" });
    const lags = element("div", { className: "lags" });
    const offset = element("div", { className: "hint" });

    root.append(
      intro,
      element("div", { className: "card" },
        element("div", { className: "card-head" },
          element("h2", { textContent: "Спектр и сетка часов" }),
          element("div", { className: "row" },
            element("button", { className: "primary", textContent: "Отметка (M)", title: "Пометить этот момент — например, на слух началась новая часть", onclick: addMark }),
            element("button", { textContent: "Очистить отметки", onclick: () => { marks.length = 0; renderParts(); } }))),
        spectrumCanvas, pitchCanvas, bandMeters, gram,
        element("div", { className: "legend lab-legend" },
          ...[["доля", "rgba(255,255,255,0.5)"], ["начало такта", "#8b7bff"], ["бочка", "#fff"], ["граница части (пунктир — предварительная)", "#fff"],
            ["отличие от предыдущих долей и порог", "#ffcc4d"], ["высота мелодии (ярче — увереннее)", "#7fe7ff"], ["по разметке трека", "#5be3a0"], ["ваша отметка", "#ffcc4d"]]
            .map(([label, color]) => { const span = element("span", { textContent: label }); span.style.setProperty("--c", color); return span; }))),
      element("div", { className: "card" },
        element("div", { className: "card-head" },
          element("h2", { textContent: "Границы частей" }),
          element("label", { className: "field" }, "Чувствительность", sensitivity, sensitivityValue)),
        element("p", { className: "hint", textContent: "Часы каждую долю сравнивают последние доли с предыдущими по тембру, громкости, гармонии и ритму. Когда отличие выше порога, ставится граница: сначала предварительная (через 2 доли), потом подтверждённая (через 4). Через 2 такта новая часть сравнивается с прежними — похожая (сходство от 60%) получает ту же букву; иначе новую, а рядом видно, на какую прежнюю она всё же больше всего похожа. Части старше ~8 минут (около двух треков) забываются. У каждой границы есть уверенность — насколько вероятно, что смена настоящая: она зависит от силы отличия, но не от чувствительности, поэтому при высокой чувствительности лишние срабатывания появляются, но слабые (на спектрограмме они бледнее). Отмечайте на слух начало каждой новой части клавишей M — так видно, что часы ловят, что пропускают и что выдумывают." }),
        partsSummary, partsList),
      signals.root,
      element("div", { className: "grid-2" },
        element("div", { className: "card clock-view" },
          element("h2", { textContent: "Часы" }),
          element("div", { className: "clock-row" },
            element("div", {}, bpm, " ", element("span", { className: "muted", textContent: "BPM" })),
            element("div", {}, element("div", { className: "hint", textContent: "доли такта" }), beatDots),
            element("div", {}, element("div", { className: "hint", textContent: "такт во фразе" }), phraseDots),
            element("div", {}, element("div", { className: "hint", textContent: "часть" }), section),
            source),
          tempoMeter, downbeatMeter, changeMeter, compare, offset),
        element("div", { className: "card" },
          element("div", { className: "card-head" },
            element("h2", { textContent: "Ритм: бочка по 16 шагам такта" }),
            element("button", { textContent: "Сбросить статистику", title: "Обнулить точность ожидания бочки, не забывая услышанное", onclick: () => send({ type: "clock_reset" }) })),
          grid16,
          element("p", { className: "hint", textContent: "Столбики — насколько часы уверены, что на шаге будет бочка, точки — где она была в последнем такте, линия — где мы сейчас. Ожидание собирается из подсказок: прошлый такт, такт два назад, лучший найденный повтор и то же место, когда текущая часть звучала в прошлый раз. Каждой подсказке часы верят настолько, насколько она угадывала на этом треке." }),
          gridStats)),
      element("div", { className: "card" },
          element("div", { className: "card-head" },
            element("h2", { textContent: "Повторы" }),
            element("button", {
              textContent: "Очистить память",
              title: "Забыть все такты, части и статистику — например, перед новым треком",
              onclick: () => send({ type: "clock_clear" }),
            })),
          ssm, barsStrip,
          element("div", { className: "hint", style: { margin: "8px 0 4px" }, textContent: "Последние 4 такта больше всего похожи на:" }), lags),
    );

    // ---------- данные ----------
    let bars = [];
    let matrix = [];
    let latest = { lags: [], grid: new Array(16).fill(0), metrics: null };
    let visible = false;
    let ssmImage = null;  // матрица меняется раз в такт: картинку строим заново только тогда
    on("frame", (message) => {  // пишем всегда, чтобы при открытии уже было что смотреть
      spectrogram.push(message.features);
      const c = message.features.live_clock || message.features.clock;
      if (!beatTimes.has(c.beat)) {
        beatTimes.set(c.beat, performance.now());
        if (beatTimes.size > 4096) beatTimes.delete(beatTimes.keys().next().value);
      }
    });

    on("clock_snapshot", (m) => {
      bars = m.bars;
      matrix = m.matrix;
      latest = m;
      ssmImage = null;
      spectrogram.setBoundaries(m.boundaries || []);
      renderSide();
      renderParts();
    });
    on("clock_bar", (m) => {
      bars.push(m.bar);
      matrix.push(m.row);
      while (bars.length > MEMORY) { bars.shift(); matrix.shift(); matrix.forEach((row) => row.shift()); }
      while (matrix.length && matrix[matrix.length - 1].length > bars.length) matrix[matrix.length - 1].shift();
      latest = m;
      ssmImage = null;
      spectrogram.setBoundaries(m.boundaries || []);
      if (visible) { renderSide(); renderParts(); }
    });

    function renderSide() {
      lags.replaceChildren(...(latest.lags.length ? latest.lags.map(([lag, s]) => element("div", {},
        element("b", { textContent: lagText(lag) }),
        element("span", { className: s > 0.35 ? "" : "muted", textContent: ` — сходство ${s.toFixed(2)}${s > 0.35 ? "" : " (слабо, не используется)"}` })))
        : [element("span", { className: "muted", textContent: "Нужно хотя бы 6 тактов музыки." })]));
      const m = latest.metrics;
      if (!m) return;
      const hints = Object.entries(m.kick_skill || {}).map(([name, skill]) => `${KICK_HINTS[name] || name} ${skill.toFixed(2)}`).join(" · ");
      gridStats.textContent = `Точность ожидания бочки (F1, допуск ±1/16): ${m.grid_f1.toFixed(2)} · наивное «как в прошлом такте»: ${m.naive_grid_f1.toFixed(2)}` +
        (hints ? `. Как угадывает каждая подсказка (чем точнее, тем больше ей верим): ${hints}` : "");
      offset.textContent = m.kick_offset_ms === null ? "" : `Бочка в среднем в ${m.kick_offset_ms.toFixed(0)} мс от предсказанной доли (для ровного бита в 4/4 — чем меньше, тем точнее часы).`;
    }

    // ---------- сравнение с эталоном трека ----------
    const reference = { samples: [] };
    function updateCompare(f) {
      if (!f.live_clock) {
        compare.hidden = true;
        reference.samples = [];
        return;
      }
      const ref = f.clock, live = f.live_clock;
      let d = live.phase - ref.phase;
      d -= Math.round(d);
      reference.samples.push({ dt: d * 60000 / ref.bpm, tempo: live.bpm / ref.bpm, bar: live.bar_beat === ref.bar_beat, sure: live.confidence > 0.25 });
      if (reference.samples.length > 600) reference.samples.shift();
      const sure = reference.samples.filter((s) => s.sure);
      const median = (xs) => { const a = [...xs].sort((p, q) => p - q); return a.length ? a[Math.floor(a.length / 2)] : NaN; };
      const phase = median(sure.map((s) => Math.abs(s.dt)));
      const tempo = median(sure.map((s) => s.tempo));
      const bar = sure.length ? sure.filter((s) => s.bar).length / sure.length : NaN;
      const ratio = Number.isFinite(tempo) ? (Math.abs(tempo - 1) < 0.03 ? "совпадает" : Math.abs(tempo - 2) < 0.06 ? "вдвое быстрее" : Math.abs(tempo - 0.5) < 0.03 ? "вдвое медленнее" : `×${tempo.toFixed(2)}`) : "—";
      compare.hidden = false;
      compare.replaceChildren(
        element("b", { textContent: "Живые часы против разметки трека (последние 10 с)" }),
        element("span", { textContent: `Темп: по треку ${ref.bpm.toFixed(0)}, живой ${live.bpm.toFixed(0)} — ${ratio}` }),
        element("span", { textContent: `Фаза доли: расхождение ${Number.isFinite(phase) ? phase.toFixed(0) + " мс" : "—"}` }),
        element("span", { textContent: `Сильная доля совпадает: ${Number.isFinite(bar) ? Math.round(bar * 100) + "%" : "—"} времени` }),
        element("span", { className: "hint", textContent: `Часть: по треку ${sectionName(ref.section)}, живая ${sectionName(live.section)} (буквы назначаются независимо, важно, совпадают ли границы и повторы)` }));
    }

    // ---------- отрисовка ----------
    function drawClock(f) {
      const c = f.clock;
      const sure = c.confidence > 0.25;
      bpm.textContent = sure ? c.bpm.toFixed(1) : "—";
      source.textContent = c.source === "track" ? "по разметке трека" : "вживую";
      source.className = `badge${c.source === "track" ? "" : ""}`;
      const flash = (1 - c.phase) ** 2;
      [...beatDots.children].forEach((dot, i) => {
        dot.style.opacity = i === c.bar_beat ? 0.35 + 0.65 * flash : i < c.bar_beat ? 0.3 : 0.1;
      });
      [...phraseDots.children].forEach((dot, i) => { dot.style.opacity = i === c.phrase_bar ? 0.9 : i < c.phrase_bar ? 0.35 : 0.1; });
      section.textContent = sectionName(c.section);
      section.style.borderColor = sectionColor(c.section, 0.8);
      section.style.background = sectionColor(c.section, 0.2);
      const live = f.live_clock || c;
      tempoMeter.set(live.confidence);
      downbeatMeter.set(live.downbeat_confidence);
      changeMeter.set(live.change || 0);
      updateCompare(f);
    }

    function drawGrid(f) {
      const { ctx, width, height, dpr } = fit(grid16);
      ctx.fillStyle = "#000";
      ctx.fillRect(0, 0, width, height);
      const step = width / 16;
      const grid = latest.grid;
      const hits = new Set(bars.length ? bars[bars.length - 1].hits : []);
      for (let i = 0; i < 16; i++) {
        const h = grid[i] * (height - 22 * dpr);
        ctx.fillStyle = i % 4 === 0 ? "rgba(139,123,255,0.9)" : "rgba(139,123,255,0.55)";
        ctx.fillRect(i * step + 2 * dpr, height - 14 * dpr - h, step - 4 * dpr, h);
        ctx.fillStyle = i % 4 === 0 ? "#2c303a" : "#1c1f27";
        ctx.fillRect(i * step + 2 * dpr, height - 10 * dpr, step - 4 * dpr, 2 * dpr);
        if (hits.has(i)) {
          ctx.fillStyle = "#fff";
          ctx.beginPath();
          ctx.arc((i + 0.5) * step, height - 5 * dpr, 3 * dpr, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      const c = f.live_clock || f.clock;
      const x = ((c.bar_beat + c.phase) / 4) * width;
      ctx.fillStyle = "rgba(255,255,255,0.8)";
      ctx.fillRect(x - dpr, 0, 2 * dpr, height - 14 * dpr);
    }

    function drawSsm() {
      const { ctx, width, height } = fit(ssm);
      ctx.fillStyle = "#000";
      ctx.fillRect(0, 0, width, height);
      const n = matrix.length;
      if (!n) return;
      if (!ssmImage) ssmImage = buildSsm(n);
      ctx.imageSmoothingEnabled = false;
      const size = Math.min(width, height);
      ctx.drawImage(ssmImage, (width - size) / 2, (height - size) / 2, size, size);

      const strip = fit(barsStrip);
      strip.ctx.fillStyle = "#000";
      strip.ctx.fillRect(0, 0, strip.width, strip.height);
      const cell = size / n, x0 = (strip.width - size) / 2;
      bars.forEach((bar, i) => {
        strip.ctx.fillStyle = sectionColor(bar.section, 0.85);
        strip.ctx.fillRect(x0 + i * cell, 0, Math.max(1, cell), strip.height);
      });
      strip.ctx.fillStyle = "#ffcc4d";  // отметки на тактах, где их поставили
      for (const m of marks) {
        const i = bars.findIndex((bar) => bar.index >= m.bar);
        if (i >= 0) strip.ctx.fillRect(x0 + i * cell, 0, Math.max(2, strip.dpr * 2), strip.height);
      }
    }

    function buildSsm(n) {
      const image = new ImageData(n, n);
      for (let i = 0; i < n; i++) {
        const row = matrix[i];
        for (let j = 0; j < row.length; j++) {
          const v = Math.min(Math.max((row[j] + 0.1) / 1.0, 0), 1) ** 1.5;
          for (const [a, b] of [[i, j], [j, i]]) {
            const k = (a * n + b) * 4;
            image.data[k] = 30 + 200 * v; image.data[k + 1] = 25 + 180 * v; image.data[k + 2] = 45 + 210 * v; image.data[k + 3] = 255;
          }
        }
      }
      const off = element("canvas", { width: n, height: n });
      off.getContext("2d").putImageData(image, 0, 0);
      return off;
    }

    return {
      show() {
        visible = true;
        send({ type: "clock_snapshot" });
      },
      hide() { visible = false; },
      key(event) {
        if (event.code === "KeyM") addMark();
      },
      draw() {
        const f = state.frame;
        if (!f) return;
        drawClock(f);
        drawSpectrum(spectrumCanvas, f.spectrum);
        pitchBar.draw(f);
        signals.update(f);
        bandMeters.update(f);
        spectrogram.draw();
        drawGrid(f);
        drawSsm();
      },
    };
  },
};

// Сдвиг повтора в долях: «8 тактов назад» или «7 тактов и 3 доли назад».
function lagText(beats) {
  const bars = Math.floor(beats / 4), rest = beats % 4;
  if (!bars) return `${rest} ${plural(rest, "долю", "доли", "долей")} назад`;
  const head = `${bars} ${plural(bars, "такт", "такта", "тактов")}`;
  return rest ? `${head} и ${rest} ${plural(rest, "долю", "доли", "долей")} назад` : `${head} назад`;
}

function plural(n, one, few, many) {
  const m10 = n % 10, m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
  return many;
}
