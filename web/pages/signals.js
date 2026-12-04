// Сигналы для светорежиссёра: всё, на что эффекты могут опираться, одним
// взглядом — удары, драматургия энергии, гармония, мелодия, ожидание смены
// части и лента событий с уверенностью.

import { element, featureMeters, sectionName } from "/static/core.js";

const KINDS = {
  part: "смена части",
  build: "нарастание",
  drop: "дроп",
  breakdown: "провал",
  melody_on: "мелодия вступила",
  melody_off: "мелодия стихла",
  chord: "аккорд",
  key: "тональность",
  silence: "тишина",
  track_start: "новый трек",
};
const STATUS = { tentative: "предварительно", confirmed: "подтверждена", cancelled: "отменена" };

export function createSignals() {
  const lamps = ["kick", "snare", "hat"].map((key) => {
    const lamp = element("span", { className: "lamp" });
    return { key, lamp, row: element("span", { className: "lamp-row" }, lamp, { kick: "бочка", snare: "середина", hat: "верха" }[key]) };
  });
  const dynamics = featureMeters([
    ["dynamics.build", "нарастание", "#ffb44d"],
    ["dynamics.breakdown", "провал", "#6c8cff"],
    ["dynamics.drop", "дроп", "#ff5c6c"],
    ["dynamics.intensity", "интенсивность", "var(--accent)"],
    ["pitch.melody", "мелодия", "var(--pitch)"],
    ["harmony.mood", "мажорность", "#ffd56b"],
  ]);
  const chord = element("b", { className: "chord", textContent: "—" });
  const key = element("span", { className: "muted" });
  const expect = element("span", { className: "muted" });
  const feed = element("div", { className: "marks event-feed" });
  const items = [];
  let seen = 0;

  const root = element("div", { className: "card" },
    element("div", { className: "card-head" },
      element("h2", { textContent: "Сигналы для светорежиссёра" }),
      element("div", { className: "lamps" }, ...lamps.map((l) => l.row))),
    element("div", { className: "harmony-line" }, "Аккорд ", chord, " · ", key, " · ", expect),
    dynamics,
    element("p", { className: "hint", textContent: "Удары: бочка надёжна; «середина» и «верха» — резкие удары в этих полосах (малый, хлопок, хэты — в плотном миксе это скорее акценты, чем точные барабаны). Нарастание, провал и дроп — по громкости, басу, верхам и плотности ударов относительно обычного для трека. Мелодия — звучит ли тон (голос или лид). У каждого события — уверенность: слабые эффекты могут пропускать." }),
    feed);

  function update(frame) {
    if (!frame) return;
    for (const l of lamps) l.lamp.style.opacity = (0.15 + 0.85 * (frame[l.key] || 0)).toFixed(2);
    dynamics.update(frame);
    const h = frame.harmony || {};
    chord.textContent = h.chord || "—";
    chord.style.opacity = (0.4 + 0.6 * (h.chord_confidence || 0)).toFixed(2);
    key.textContent = h.key ? `тональность ${h.key} (${Math.round((h.key_confidence || 0) * 100)}%)` : "тональность —";
    const c = frame.live_clock || frame.clock || {};
    expect.textContent = c.change_in > 0 ? `смена части ожидается через ${c.change_in} ${c.change_in === 1 ? "долю" : c.change_in < 5 ? "доли" : "долей"} (${Math.round(c.change_expected * 100)}%)` : "";

    let added = false;
    for (const e of frame.events || []) {
      if (e.id <= seen) continue;
      seen = e.id;
      // Слабые предварительные и отменённые смены частей композитору нужны, а глазу мешают.
      if (e.kind === "part" && e.status !== "confirmed" && (e.status === "cancelled" || e.confidence < 0.3)) continue;
      items.push(e);
      added = true;
    }
    if (!added) return;
    while (items.length > 14) items.shift();
    feed.replaceChildren(...[...items].reverse().map((e) => element("div", {},
      element("b", { textContent: KINDS[e.kind] || e.kind }),
      e.kind === "part" ? ` ${STATUS[e.status] || ""}${e.label >= 0 ? `, часть ${sectionName(e.label)}` : ""}` : "",
      e.chord ? ` ${e.chord}` : "", e.key ? ` ${e.key}` : "",
      element("span", { className: "muted", textContent: ` · уверенность ${Math.round(e.confidence * 100)}% · ${e.time.toFixed(1)} с` }))));
  }

  return { root, update };
}
