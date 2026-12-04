// Ленты: поиск WLED в сети, добавление по адресу, настройки каждой ленты.

import { drawStrip, element, on, send, state, stripPixels } from "/static/core.js";
import { createPlaceEditor, createRoomMap } from "/static/pages/roommap.js";

export default {
  id: "strips",
  title: "Ленты",
  icon: "strips",
  build(root) {
    const scanButton = element("button", { className: "primary", textContent: "Найти в сети", onclick: scan });
    const address = element("input", { type: "text", placeholder: "IP-адрес, например 192.168.0.101", onkeydown: (e) => { if (e.key === "Enter") add(address.value); } });
    const found = element("div", { className: "found" });
    const list = element("div", { className: "strip-settings" });
    const none = element("div", { className: "empty", textContent: "Лент нет. Найдите их в сети или добавьте по адресу." });

    // ---------- синхронизация света со звуком ----------
    const leadValue = element("span", { className: "num" });
    const lead = element("input", {
      type: "range", min: -100, max: 400, step: 5, value: 0,
      oninput: () => { leadValue.textContent = `${lead.value} мс`; send({ type: "master", lead_ms: Number(lead.value) }); },
    });
    // Служебные эффекты (метроном, проверка разметки) включаются на все ленты,
    // а прежние эффекты лент запоминаются и возвращаются той же кнопкой.
    let saved = null;  // key -> эффект до включения служебного
    let active = "";
    const services = {
      metronome: element("button", { textContent: "Включить метроном", onclick: () => service("metronome") }),
      room_check: element("button", { textContent: "Проверить разметку", onclick: () => service("room_check") }),
    };
    const serviceLabels = { metronome: "Включить метроном", room_check: "Проверить разметку" };
    function service(name) {
      const devices = state.devices?.devices || [];
      if (active === name) {
        for (const d of devices) if (saved.has(d.key)) send({ type: "set_device", key: d.key, effect: saved.get(d.key) });
        saved = null;
        active = "";
      } else {
        saved ||= new Map(devices.map((d) => [d.key, d.effect]));
        send({ type: "set_effect", name });
        active = name;
      }
      for (const [key, button] of Object.entries(services)) {
        button.textContent = active === key ? "Вернуть эффекты" : serviceLabels[key];
        button.classList.toggle("primary", active === key);
      }
    }
    const metronome = services.metronome;
    const room = createRoomMap();
    root.append(
      element("div", { className: "card" },
        element("h2", { textContent: "Добавить ленту" }),
        element("div", { className: "row" }, scanButton, address, element("button", { textContent: "Добавить", onclick: () => add(address.value) })),
        element("p", { className: "hint", textContent: "Лента узнаётся по MAC-адресу: если роутер выдаст ей другой IP, Chromatica найдёт её сама." }),
        found),
      element("div", { className: "card" },
        element("div", { className: "card-head" },
          element("h2", { textContent: "Синхронизация со звуком" }),
          metronome),
        element("label", { className: "field" }, "Опережение света", lead, leadValue),
        element("p", { className: "hint", textContent: "Пока звук захватывается, анализируется и доходит до ленты по сети, проходят десятки миллисекунд — без поправки свет вспыхивает чуть позже удара. Включите метроном (все ленты вспыхивают белым в каждую долю, сильная доля ярче) на музыке с чёткой бочкой и двигайте ползунок, пока вспышки не совпадут с ударами на слух. Эффекты, которые идут по долям, используют это опережение; реакция на сами удары (бочка, громкость) приходит после звука и опережения не получает." })),
      element("div", { className: "card" },
        element("div", { className: "card-head" },
          element("h2", { textContent: "Комната" }),
          services.room_check),
        room.root,
        element("p", { className: "hint", textContent: "Где висит каждая лента — чтобы эффекты и будущий режиссёр рисовали по комнате, а не по номерам светодиодов: волна от экрана поднимается на верхнюю ленту и уходит на правую стену. Размеры — от центра монитора, в метрах; место ленты задаётся в её настройках ниже. Кольцо на схеме — первый светодиод (куда входит провод данных). «Проверить разметку»: через комнату проходят красная плоскость слева направо, зелёная снизу вверх и синяя от монитора к вам — если на лентах полоса идёт так же, всё размечено верно." })),
      element("div", { className: "card" }, element("h2", { textContent: "Настройки лент" }), none, list),
    );

    let scanning = false;
    function scan() {
      if (scanning) return;
      scanning = true;
      scanButton.disabled = true;
      scanButton.replaceChildren(element("span", { className: "spinner" }), " Ищу…");
      found.replaceChildren(element("div", { className: "hint", textContent: "Опрашиваю адреса локальной сети, это занимает несколько секунд." }));
      send({ type: "strips_scan" });
    }

    function add(host) {
      if (!host.trim()) return;
      send({ type: "strip_add", host: host.trim() });
      address.value = "";
    }

    on("strips_found", ({ found: items }) => {
      scanning = false;
      scanButton.disabled = false;
      scanButton.textContent = "Найти в сети";
      found.replaceChildren(...(items.length ? items.map((item) => element("div", { className: "found-row" },
        element("b", { textContent: item.name || item.host }),
        element("span", { className: "muted grow", textContent: `${item.host} · ${item.mac} · ${item.leds} LED · ${item.arch}` }),
        item.known
          ? element("span", { className: "badge", textContent: "уже добавлена" })
          : element("button", { className: "primary", textContent: "Добавить", onclick: (e) => { e.target.disabled = true; add(item.host); } }),
      )) : [element("div", { className: "hint", textContent: "WLED в сети не найден. Проверьте, что ленты включены и в той же сети, или добавьте по адресу." })]));
    });

    let rows = new Map();
    let autoScan = false;  // лент нет — при первом открытии страницы сразу ищем их в сети

    function row(device) {
      const key = device.key;
      const set = (values) => send({ type: "set_device", key, ...values });
      const label = element("input", { type: "text", title: "Название ленты в Chromatica", onchange: () => set({ label: label.value }) });
      const status = element("span", { className: "dot" });
      const facts = element("div", { className: "facts" });
      const canvas = element("canvas");
      const fps = element("input", { type: "number", min: 1, max: 120, step: 1, onchange: () => set({ fps: fps.value ? Number(fps.value) : null }) });
      const reverse = element("input", { type: "checkbox", onchange: () => set({ reverse: reverse.checked }) });
      const shiftValue = element("span", { className: "num" });
      const shift = element("input", { type: "range", min: 0, step: 1, oninput: () => { shiftValue.textContent = shift.value; set({ shift: Number(shift.value) }); } });
      const wled = element("a", { textContent: "Открыть WLED ↗", target: "_blank", rel: "noopener" });
      const placeEditor = createPlaceEditor(set);
      const box = element("div", { className: "strip-row" },
        element("div", { className: "title-line" },
          status, label,
          element("button", { textContent: "Мигнуть", title: "Лента пару секунд мигает белым — чтобы понять, какая это", onclick: () => send({ type: "strip_identify", key }) }),
          wled,
          element("button", { className: "danger", textContent: "Удалить", onclick: () => { if (confirm(`Удалить ленту «${rows.get(key)?.device.name}»?`)) send({ type: "strip_remove", key }); } })),
        facts,
        canvas,
        element("div", { className: "fields" },
          element("label", { className: "field", title: "Сколько кадров в секунду слать на ленту. Пусто — по типу платы" }, "Кадров/с", fps),
          element("label", { className: "field toggle", title: "Лента подключена с другого конца: картинка разворачивается" }, reverse, "Развернуть"),
          element("label", { className: "field", title: "Сдвинуть центр картинки вдоль ленты (например, если вход ленты не посередине)" }, "Сдвиг", shift, shiftValue)),
        placeEditor.root);
      return { box, canvas, label, status, facts, fps, reverse, shift, shiftValue, wled, placeEditor };
    }

    function render(message) {
      const strips = message.devices.filter((d) => !d.preview);
      none.hidden = strips.length > 0;
      const next = new Map();
      for (const device of strips) {
        const r = rows.get(device.key) || row(device);
        next.set(device.key, r);
        r.device = device;
        if (document.activeElement !== r.label) r.label.value = device.label;
        r.label.placeholder = device.wled_name || device.host;
        r.status.className = `dot ${device.online ? "on" : "off"}`;
        r.status.title = device.online ? "В сети" : "Не отвечает";
        const fact = (name, value) => value ? [element("span", {}, `${name} `, element("b", { textContent: value }))] : [];
        r.facts.replaceChildren(
          ...fact("", device.online ? "в сети" : "не в сети"),
          ...fact("IP", device.host), ...fact("MAC", device.mac.replace(/(..)(?!$)/g, "$1:")),
          ...fact("светодиодов", String(device.n_leds)), ...fact("плата", device.arch), ...fact("WLED", device.version),
          ...fact("кадров/с", String(device.fps)));
        if (document.activeElement !== r.fps) r.fps.value = device.fps_override ?? "";
        r.fps.placeholder = String(device.default_fps);
        r.reverse.checked = device.reverse;
        r.shift.max = Math.max(0, device.n_leds - 1);
        if (document.activeElement !== r.shift) r.shift.value = device.shift;
        r.shiftValue.textContent = r.shift.value;
        r.wled.href = `http://${device.host}/`;
        r.placeEditor.update(device);
      }
      rows = next;
      list.replaceChildren(...[...next.values()].map((r) => r.box));
      if (autoScan) {
        autoScan = false;
        if (!strips.length) scan();
      }
    }
    on("devices", render);
    on("devices", room.update);
    on("devices", (m) => {
      if (document.activeElement !== lead && m.master) {
        lead.value = m.master.lead_ms ?? 0;
        leadValue.textContent = `${lead.value} мс`;
      }
    });

    return {
      draw() {
        room.draw();
        for (const [key, r] of rows) drawStrip(r.canvas, stripPixels(key), !r.device.online);
      },
      show() {
        if (state.devices) {
          if (!state.devices.devices.some((d) => !d.preview) && !scanning) scan();
        } else autoScan = true;  // список лент ещё не пришёл
      },
    };
  },
};
