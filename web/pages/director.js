// Режиссёр: включить на всех лентах, характер, вспышки, закрепить образ, лайк и
// дизлайк; что сейчас горит, что режиссёр решил и почему, что он помнит о
// частях трека и чему научился по голосам.

import { element, on, send, state } from "/static/core.js";
import { createRoomMap } from "/static/pages/roommap.js";

const FAMILY_HINTS = {
  calm: "плывущее поле, проходы по такту, пучок за мелодией",
  groove: "волны от экрана на бочку, удары по боковой ленте, искры",
  drive: "плотно: бегущий узор в долю, сильные волны, акцент на такт",
  melody: "приглушено, пучок плывёт за высотой мелодии",
};
const SITUATIONS = { low: "тихо", mid: "средне", high: "громко" };
const FAMILIES = { calm: "Течение", groove: "Грув", drive: "Напор", melody: "Мелодия" };

export default {
  id: "director",
  title: "Режиссёр",
  icon: "director",
  beta: true,
  build(root) {
    // ---------- включение ----------
    let saved = null;  // эффекты лент до включения режиссёра: key -> эффект
    const enable = element("button", { className: "primary", onclick: toggle });
    function active() {
      const devices = state.devices?.devices || [];
      return devices.length > 0 && devices.every((d) => d.effect === "director");
    }
    function toggle() {
      const devices = state.devices?.devices || [];
      if (active()) {
        if (saved) {
          for (const d of devices) if (saved.has(d.key)) send({ type: "set_device", key: d.key, effect: saved.get(d.key) });
        } else {
          send({ type: "set_effect", name: "spectrum" });  // режиссёра включили в прошлый раз: прежних эффектов не знаем
        }
        saved = null;
      } else {
        saved = new Map(devices.map((d) => [d.key, d.effect]));
        send({ type: "set_effect", name: "director" });
      }
    }

    // ---------- сейчас ----------
    const look = element("div", { className: "director-look", textContent: "—" });
    const hint = element("div", { className: "muted" });
    const chips = element("div", { className: "director-chips" });
    const pin = element("button", { onclick: () => send({ type: "director", pinned: !last?.pinned }) });
    const like = element("button", { textContent: "👍 Нравится", title: "Чаще выбирать этот образ в похожей по энергии музыке", onclick: () => send({ type: "director", vote: 1 }) });
    const dislike = element("button", { textContent: "👎 Не то", title: "Реже выбирать этот образ в похожей музыке и сразу сменить", onclick: () => send({ type: "director", vote: -1 }) });
    const room = createRoomMap({ sizes: false });

    // ---------- настройки ----------
    const characterValue = element("span", { className: "num" });
    const character = element("input", {
      type: "range", min: 0, max: 100, step: 5,
      oninput: () => { characterValue.textContent = describe(character.value / 100); send({ type: "director", character: character.value / 100 }); },
    });
    const strobes = element("input", { type: "checkbox", onchange: () => send({ type: "director", strobes: strobes.checked }) });

    // ---------- память и журнал ----------
    const concept = element("div", { className: "facts" });
    const parts = element("div", { className: "director-chips" });
    const taste = element("div", { className: "facts" });
    const log = element("div", { className: "marks event-feed" });

    root.append(
      element("div", { className: "card" },
        element("div", { className: "card-head" }, element("h2", { textContent: "Сейчас" }), enable),
        look, hint, chips,
        element("div", { className: "row" }, pin, like, dislike),
        room.root),
      element("div", { className: "card" },
        element("h2", { textContent: "Характер" }),
        element("div", { className: "fields" },
          element("label", { className: "field" }, "Сдержанно", character, "Ярко", characterValue),
          element("label", { className: "field toggle", title: "Белые вспышки на дропах и сильных долях" }, strobes, "Вспышки")),
        element("p", { className: "hint", textContent: "Характер — общая сила: насколько ярко и плотно отвечать на музыку. Вспышки — акценты на дропах и сильных долях; режиссёр и так пускает их не чаще раза в пару долей, а на ленте у экрана — вдвое мягче." })),
      element("div", { className: "card" },
        element("h2", { textContent: "Что режиссёр решил и почему" }),
        log,
        element("p", { className: "hint", textContent: "Новая часть — новый образ (семейство по энергии части и по вашим голосам), повтор части — её прежний образ с вариацией и чуть ярче, каждая фраза — мягкая вариация. Нарастание — узор поверх образа, дроп — вспышка и смена образа ударом, провал — приглушённая «Мелодия» до возвращения бочки." })),
      element("div", { className: "card" },
        element("h2", { textContent: "Трек и вкус" }),
        concept,
        element("div", { className: "field" }, "Части трека:"), parts,
        element("div", { className: "field" }, "Голоса:"), taste,
        element("p", { className: "hint", textContent: "«Нравится» и «Не то» относятся к семейству образа при такой энергии музыки (тихо, средне, громко) и сдвигают, как часто режиссёр его выбирает. Голоса сохраняются." })),
    );

    function describe(value) {
      return value < 0.3 ? "сдержанно" : value > 0.7 ? "ярко" : "средне";
    }

    let last = null;
    const chip = (text, title = "") => element("span", { className: "badge", textContent: text, title });
    on("director", (m) => {
      last = m;
      look.textContent = m.look || "—";
      hint.textContent = FAMILY_HINTS[m.family] || "";
      chips.replaceChildren(
        chip(m.state_title, "Что сейчас ведёт режиссёр"),
        chip(`часть ${m.part}`),
        chip(`энергия: ${m.situation}`),
        ...(m.pinned ? [chip("закреплён")] : []));
      pin.textContent = m.pinned ? "Открепить образ" : "Закрепить образ";
      pin.classList.toggle("primary", m.pinned);
      pin.title = m.pinned ? "Снова менять образ по музыке" : "Держать этот образ, не меняя по частям (нарастания и дропы — по-прежнему)";
      if (document.activeElement !== character) {
        character.value = Math.round(m.character * 100);
        characterValue.textContent = describe(m.character);
      }
      strobes.checked = m.strobes;
      const c = m.concept;
      const warmth = c.warmth > 0.15 ? "теплее" : c.warmth < -0.15 ? "холоднее" : "нейтрально";
      concept.replaceChildren(...[
        ["тональность", c.key || "—"], ["цвет", warmth], ["участок палитры", `${Math.round(c.hue * 100)}%`],
      ].map(([k, v]) => element("span", {}, `${k} `, element("b", { textContent: v }))));
      const entries = Object.entries(m.parts);
      parts.replaceChildren(...(entries.length ? entries.map(([letter, title]) => chip(`${letter} — ${title}`)) : [element("span", { className: "muted", textContent: "пока не размечены" })]));
      const votes = Object.entries(m.taste).flatMap(([where, fams]) => Object.entries(fams).filter(([, v]) => v)
        .map(([fam, v]) => element("span", {}, `${SITUATIONS[where]}, ${FAMILIES[fam]} `, element("b", { textContent: v > 0 ? `+${v}` : String(v) }))));
      taste.replaceChildren(...(votes.length ? votes : [element("span", { className: "muted", textContent: "пока нет" })]));
      log.replaceChildren(...[...m.log].reverse().map((e) => element("div", {},
        element("span", { className: "muted", textContent: `${e.time.toFixed(1)} с · ` }), e.text)));
    });
    on("devices", (m) => {
      room.update(m);
      enable.textContent = active() ? "Вернуть эффекты" : "Включить на всех лентах";
      enable.classList.toggle("primary", !active());
    });

    return { draw: room.draw };
  },
};
