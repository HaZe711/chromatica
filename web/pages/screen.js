// Экран: выбор сцены для всех открытых экранов визуализации и автосмена сцен.

import { element, on, segmented, send } from "/static/core.js";
import { imagePanel } from "/static/pages/image-panel.js";

const INTERVALS = [[30, "30 с"], [60, "1 мин"], [120, "2 мин"], [300, "5 мин"], [600, "10 мин"]];

export default {
  id: "screen",
  title: "Экран",
  icon: "screen",
  build(root) {
    const grid = element("div", { className: "scene-grid" });
    const mode = segmented(
      [["off", "Не менять"], ["timer", "По таймеру"], ["section", "На смене части", "Новая сцена, когда в музыке начинается другая часть (не чаще раза в 20 с)"]],
      "off", (value) => send({ type: "screen_auto", mode: value }));
    const interval = element("select", { onchange: () => send({ type: "screen_auto", interval: Number(interval.value) }) },
      ...INTERVALS.map(([value, label]) => element("option", { value, textContent: label })));
    root.append(
      element("div", { className: "card" },
        element("div", { className: "card-head" },
          element("h2", { textContent: "Сцена" }),
          element("div", { className: "row" },
            element("button", { textContent: "Следующая →", onclick: () => send({ type: "screen_next" }) }),
            element("a", { className: "btn primary", href: "/visual", target: "_blank", rel: "noopener", textContent: "Открыть экран ↗" }))),
        grid,
        element("p", { className: "hint", textContent: "Открытые экраны переключаются сразу. На самом экране: ← → — сцены, F — полный экран, H — спрятать подсказку." })),
      element("div", { className: "card" },
        element("h2", { textContent: "Автосмена сцен" }),
        element("div", { className: "row" }, mode, interval)),
    );

    root.append(imagePanel());

    on("screen", (message) => {
      grid.replaceChildren(...message.scenes.map((scene) => element("button", {
        className: `scene-card${scene.name === message.current ? " active" : ""}`,
        onclick: () => send({ type: "screen_scene", name: scene.name }),
      }, element("span", { className: "t", textContent: scene.title }), element("span", { className: "p", textContent: `палитра: ${scene.palette}` }))));
      mode.set(message.mode);
      interval.value = String(INTERVALS.reduce((best, [v]) => Math.abs(v - message.interval) < Math.abs(best - message.interval) ? v : best, INTERVALS[0][0]));
      interval.hidden = message.mode !== "timer";
    });
    return {};
  },
};
