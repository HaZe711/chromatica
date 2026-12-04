// Анализ: мел-спектр, уровни признаков и история за 6 секунд — то, что видит анализатор.

import { BAND_METERS, PITCH_METERS, drawSpectrum, element, featureMeters, fit, on, state } from "/static/core.js";
import { createPitchBar } from "/static/pages/pitchbar.js";

const HISTORY_SECONDS = 6;
const METERS = [
  ...BAND_METERS,
  ...PITCH_METERS,
  ["level", "громкость", "var(--accent)"], ["kick", "бочка", "var(--kick)"], ["onset", "онсет", "var(--onset)"],
  ...[["energy", "энергия"], ["punch", "панч"], ["density", "плотность"], ["brightness", "яркость тембра"]].map(([key, label]) => [key, label, "var(--muted)"]),
];

export default {
  id: "analysis",
  title: "Анализ",
  icon: "analysis",
  build(root) {
    const css = getComputedStyle(document.documentElement);
    const color = (name) => css.getPropertyValue(name).trim();
    const COLORS = { bass: color("--bass"), mid: color("--mid"), high: color("--high"), onset: color("--onset") };

    const spectrum = element("canvas", { className: "spectrum" });
    const history = element("canvas", { className: "history" });
    const pitchCanvas = element("canvas", { className: "pitch-bar", title: "Высота основной мелодии (обычно вокала): капля стоит на текущей ноте, выше — увереннее и громче" });
    const pitchBar = createPitchBar(pitchCanvas);
    const meters = featureMeters(METERS);
    const legend = element("div", { className: "legend" }, ...[["бас", "--bass"], ["середина", "--mid"], ["верха", "--high"], ["бочка", "--kick"], ["онсет", "--onset"]]
      .map(([label, c]) => {
        const span = element("span", { textContent: label });
        span.style.setProperty("--c", `var(${c})`);
        return span;
      }));

    root.append(
      element("div", { className: "card" }, element("h2", { textContent: "Спектр" }), spectrum, pitchCanvas, meters),
      element("div", { className: "card" }, element("div", { className: "card-head" }, element("h2", { textContent: `История, ${HISTORY_SECONDS} с` }), legend), history),
    );

    // История копится всегда, чтобы при открытии страницы она уже была.
    const items = [];
    let last = null;
    on("frame", (message) => {
      const f = message.features;
      items.push({
        bass: f.bass, mid: f.mid, high: f.high,
        kick: last !== null && f.kick_count !== last.kick_count,
        onset: last !== null && f.onset_count !== last.onset_count,
      });
      const limit = Math.max(60, Math.round(HISTORY_SECONDS * (message.fps || 60)));
      if (items.length > limit) items.splice(0, items.length - limit);
      last = f;
    });

    function drawHistory() {
      const { ctx, width, height, dpr } = fit(history);
      ctx.fillStyle = "#000";
      ctx.fillRect(0, 0, width, height);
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

    return {
      draw() {
        drawSpectrum(spectrum, state.frame?.spectrum);
        pitchBar.draw(state.frame);
        drawHistory();
        meters.update(state.frame);
      },
    };
  },
};
