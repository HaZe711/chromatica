// Пульт: эффект для всех лент, карточки лент с превью и главными регуляторами, палитра.

import { createPaletteUI } from "/static/palette-ui.js";
import { drawStrip, element, on, send, state, stripPixels } from "/static/core.js";

export default {
  id: "console",
  title: "Пульт",
  icon: "console",
  build(root) {
    const effects = element("div", { className: "segmented" });
    const grid = element("div", { className: "strip-grid" });
    const empty = element("div", { className: "empty", hidden: true });
    empty.innerHTML = 'Лент пока нет — показано превью. Добавьте ленты на странице <a href="#/strips">«Ленты»</a>.';
    const paletteRoot = element("div");
    root.append(
      element("div", { className: "card" },
        element("div", { className: "card-head" }, element("h2", { textContent: "Ленты" }), effects),
        empty, grid),
      element("div", { className: "card" }, element("h2", { textContent: "Палитра" }), paletteRoot),
    );
    const palette = createPaletteUI(paletteRoot, send);
    on("*", (message) => palette.handle(message));

    let cards = new Map();  // key -> {box, canvas, ...}

    function buildEffects() {
      const list = state.hello?.effects || [];
      const button = ({ name, title }) => element("button", {
        textContent: title, dataset: { name }, title: "Поставить на все ленты",
        onclick: () => send({ type: "set_effect", name }),
      });
      const background = list.filter((e) => e.background);
      effects.replaceChildren(
        element("span", { className: "group", textContent: "всем:" }),
        ...list.filter((e) => !e.background).map(button),
        ...(background.length ? [element("span", { className: "group", textContent: "фон" }), ...background.map(button)] : []),
      );
    }

    function card(device) {
      const canvas = element("canvas");
      const effect = element("select", { title: "Эффект этой ленты", onchange: () => send({ type: "set_device", key: device.key, effect: effect.value }) },
        ...(state.hello?.effects || []).map(({ name, title }) => element("option", { value: name, textContent: title })));
      const percent = element("span", { className: "percent num" });
      const brightness = element("input", {
        className: "brightness", type: "range", min: 0, max: 100, step: 1, title: "Яркость ленты",
        oninput: () => { percent.textContent = `${brightness.value}%`; send({ type: "set_device", key: device.key, brightness: brightness.value / 100 }); },
      });
      const enabled = element("input", { type: "checkbox", onchange: () => send({ type: "set_device", key: device.key, enabled: enabled.checked }) });
      const toggle = element("label", { className: "toggle", title: "Выключено: лента показывает собственные эффекты WLED" }, enabled, "Chromatica");
      const status = element("span", { className: "dot" });
      const name = element("span", { className: "name" });
      const badge = element("span", { className: "badge bad", textContent: "не в сети" });
      const meta = element("span", { className: "meta" });
      const box = element("div", { className: "strip-card" },
        element("div", { className: "head" }, status, name, badge, meta),
        canvas,
        element("div", { className: "controls" }, effect, brightness, percent, device.preview ? null : toggle));
      return { box, canvas, effect, brightness, percent, enabled, status, name, badge, meta };
    }

    function render(message) {
      if (!state.hello) return;
      if (!effects.children.length) buildEffects();
      for (const b of effects.querySelectorAll("button")) b.classList.toggle("active", b.dataset.name === message.effect);
      const next = new Map();
      for (const device of message.devices) {
        const c = cards.get(device.key) || card(device);
        next.set(device.key, c);
        c.effect.value = device.effect;
        if (document.activeElement !== c.brightness) c.brightness.value = Math.round(device.brightness * 100);
        c.percent.textContent = `${c.brightness.value}%`;
        c.enabled.checked = device.enabled;
        c.name.textContent = device.name;
        c.status.className = `dot ${device.preview ? "" : device.online ? "on" : "off"}`;
        c.badge.hidden = device.preview || device.online;
        c.meta.textContent = device.preview ? "только превью" : `${device.n_leds} LED · ${device.fps} к/с`;
        c.box.classList.toggle("released", !device.enabled);
        c.box.classList.toggle("offline", !device.preview && !device.online);
        c.device = device;
      }
      cards = next;
      grid.replaceChildren(...[...next.values()].map((c) => c.box));
      empty.hidden = !message.devices.every((d) => d.preview);
    }

    on("hello", () => { buildEffects(); if (state.devices) render(state.devices); });
    on("devices", render);

    return {
      draw() {
        for (const [key, c] of cards) drawStrip(c.canvas, stripPixels(key));
      },
      show() { palette.draw(); },
    };
  },
};
