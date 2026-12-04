// Мастерская: ручная сцена трека по лентам (docs/workshop.md). Вкладка —
// одна лента; на шкале — слои с эффектами и «лента во времени», внизу —
// библиотека и редактор выбранного эффекта. Сцена сохраняется сама и играет
// вместе с треком (эффект «Сцена трека»).
//
// Клавиши: пробел — играть; T — поставить эффект из библиотеки в текущую долю;
// L — цикл по выделению или части; Delete — удалить (ключи, если выбраны
// ключи); Ctrl+Z / Ctrl+Shift+Z — отменить / вернуть; Ctrl+C / Ctrl+V —
// копировать / вставить в курсор; Ctrl+D — повторить следом; Ctrl+A — всё;
// стрелки — сдвиг на шаг сетки; + / − — масштаб; K — ключ под курсором;
// [ / ] — к предыдущему / следующему ключу.

import { drawStrip, element, formatTime, on, segmented, send, state } from "/static/core.js";
import { createRoomMap } from "/static/pages/roommap.js";
import { createEditor } from "/static/pages/workshop/editor.js";
import {
  BeatMap, GRIDS, LANES, clone, copyToRepeats, endOf, fitsLane, hitsInBeats, library, newId, paletteRgb, placeItem,
  renderFrame, rgbHex, sectionsInBeats, withHitTimes,
} from "/static/pages/workshop/model.js";
import { createTimeline } from "/static/pages/workshop/timeline.js";

const HISTORY = 200;
const BUILTIN = library();

export default {
  id: "workshop",
  title: "Мастерская",
  icon: "workshop",
  beta: true,
  build(root) {
    const audio = element("audio", { preload: "auto" });
    let trackId = null;
    let userItems = [];
    let item = BUILTIN[0];
    let clipboard = [];
    const history = [], future = [];
    let pending = null;
    let saveTimer = 0;
    let dirty = true;  // перерисовать в ближайшем кадре
    let silenced = false;  // пауза из-за другого плеера: о позиции не сообщаем

    // ---------- состояние сцены ----------
    const ws = {
      doc: { strips: {} },
      strip: null,  // ключ ленты открытой вкладки
      view: false,  // вкладка «Просмотр»: все ленты, без правки
      selection: new Set(),
      grid: 1,
      playhead: 0,
      analysis: null,
      map: null,
      sections: [],
      hits: {},
      loop: null,
      lut: null,
      focus: "timeline",  // где кликнули последним: Delete и Esc действуют там
      version: 0,  // растёт с каждой правкой: картинки шкалы и редактора пересчитываются
      device: () => state.devices?.devices.find((d) => d.key === ws.strip) || null,
      n: () => ws.device()?.n_leds || ws.doc.strips[ws.strip]?.n || 60,
      clips() {
        if (!ws.strip) return [];
        if (!ws.doc.strips[ws.strip]) ws.doc.strips[ws.strip] = { n: ws.n(), clips: [] };
        return ws.doc.strips[ws.strip].clips;
      },
      setClips(clips) { ws.clips(); ws.doc.strips[ws.strip].clips = clips; },
      selected: () => ws.clips().filter((c) => ws.selection.has(c.id)),
      single: () => (ws.selection.size === 1 ? ws.selected()[0] || null : null),
      select(ids) {
        ws.selection = new Set(ids);
        editor.update();
        ws.redraw();
      },
      toggle(id) {
        if (ws.selection.has(id)) ws.selection.delete(id); else ws.selection.add(id);
        editor.update();
        ws.redraw();
      },
      begin() {
        if (pending === null) pending = JSON.stringify(ws.doc.strips);
      },
      commit() {
        if (pending !== null && pending !== JSON.stringify(ws.doc.strips)) {
          history.push(pending);
          if (history.length > HISTORY) history.shift();
          future.length = 0;
          save();
        }
        pending = null;
        ws.version++;
        renderTabs();
        editor.update();
        ws.redraw();
      },
      cancel() {  // вернуть как было до begin()
        if (pending !== null) ws.doc.strips = JSON.parse(pending);
        pending = null;
        ws.selection = new Set([...ws.selection].filter((id) => ws.clips().some((c) => c.id === id)));
        ws.version++;
        editor.update();
        ws.redraw();
      },
      drop() { pending = null; },  // начали, но ничего не поменяли
      touch() {  // правка на лету (перетаскивание, ползунок): свет и картинки сразу, история — потом
        ws.version++;
        save();
        ws.redraw();
      },
      redraw() { dirty = true; },
      status,
      seek(beat) {
        if (!ws.map) return;
        ws.playhead = beat;
        audio.currentTime = Math.max(ws.map.toTime(beat), 0);
        ws.redraw();
      },
      snap: (beat) => (ws.map ? ws.map.snap(beat, ws.grid) : beat),
      colorOf(clip) {
        if (clip.type === "grade") return "#ffcc4d";
        const stops = clip.beams?.[0]?.keys?.color?.[0]?.[1];
        if (!stops?.length) return "#8b7bff";
        const s = stops[Math.floor(stops.length / 2)];
        return typeof s === "string" ? s : rgbHex(paletteRgb(ws.lut, s));
      },
      addAt(lane, beat) {
        if (!ws.strip) return;
        const clip = placeItem(item, beat, lane);
        if (!fitsLane(clip, lane)) clip.lane = clip.type === "grade" ? "grade" : item.lane;
        ws.begin();
        ws.clips().push(clip);
        ws.selection = new Set([clip.id]);
        ws.commit();
      },
      remove() {
        if (!ws.selection.size) return;
        ws.begin();
        ws.setClips(ws.clips().filter((c) => !ws.selection.has(c.id)));
        ws.selection.clear();
        ws.commit();
      },
      copyToRepeats() {
        const copies = copyToRepeats(ws.selected(), ws.sections);
        if (!copies.length) { status("У этой части нет повторов (или выделенное не внутри части)"); return; }
        ws.begin();
        ws.clips().push(...copies);
        ws.commit();
        status(`Скопировано на повторы: ${copies.length}`);
      },
      saveToLibrary(clip) {
        const name = prompt("Название эффекта", clip.name || "Мой эффект");
        if (!name) return;
        const saved = { ...clone(clip), name, start: 0, mine: true };
        if (saved.copies) delete saved.copies.times;
        userItems.push(saved);
        send({ type: "show_library", items: userItems });
        renderLibrary();
        status(`«${name}» — в библиотеке`);
      },
      frame(b, solo = null) {  // кадр открытой ленты в долю b — для картинок
        return renderFrame(ws.clips(), ws.n(), b, ws.lut, solo);
      },
      frameOf: (clips, n, b) => renderFrame(clips, n, b, ws.lut),
      stripList: () => stripList(),
    };
    const timeline = createTimeline(ws);
    const editor = createEditor(ws);
    timeline.canvas.addEventListener("pointerdown", () => { ws.focus = "timeline"; });
    editor.root.addEventListener("pointerdown", () => { ws.focus = "editor"; });

    // ---------- сохранение и история ----------
    const saved = element("span", { className: "muted" });
    function save() {
      if (!trackId) return;
      saved.textContent = "сохраняю…";
      clearTimeout(saveTimer);
      const id = trackId;
      saveTimer = setTimeout(() => {
        for (const [key, strip] of Object.entries(ws.doc.strips)) {
          withHitTimes(strip.clips, ws.hits);
          const d = state.devices?.devices.find((x) => x.key === key);
          if (d) strip.n = d.n_leds;
        }
        send({ type: "show_save", id, show: { strips: ws.doc.strips } });
        saved.textContent = "сохранено";
      }, 250);
    }
    function undo(back = true) {
      const from = back ? history : future, to = back ? future : history;
      if (!from.length) return;
      to.push(JSON.stringify(ws.doc.strips));
      ws.doc.strips = JSON.parse(from.pop());
      ws.selection = new Set([...ws.selection].filter((id) => ws.clips().some((c) => c.id === id)));
      ws.version++;
      save();
      renderTabs();
      editor.update(true);
      ws.redraw();
    }

    // ---------- трек ----------
    const picker = element("select", { onchange: () => open(picker.value) });
    const play = element("button", { className: "play primary", textContent: "▶", title: "Играть / пауза (пробел)", onclick: toggle });
    const position = element("span", { className: "num" });
    const grid = element("select", { title: "Сетка: к чему прилипают эффекты и ключи (Alt при перетаскивании — без сетки)", onchange: () => { ws.grid = Number(grid.value); ws.redraw(); } },
      ...GRIDS.map(([v, label]) => element("option", { value: v, textContent: label, selected: v === 1 })));
    const loopButton = element("button", { textContent: "Цикл", title: "Цикл по выделенному или по части под курсором (L)", onclick: toggleLoop });
    const lights = element("button", { onclick: toggleLights });
    const onlyScreen = element("button", {
      title: "Свет считается и виден здесь, но на настоящие ленты не уходит — чтобы собирать сцену без лент рядом",
      onclick: () => send({ type: "master", preview_only: !state.devices?.master.preview_only }),
    });
    const message = element("span", { className: "muted ws-status" });
    let statusTimer = 0;
    function status(text) {
      message.textContent = text;
      clearTimeout(statusTimer);
      statusTimer = setTimeout(() => { message.textContent = ""; }, 5000);
    }

    let tracks = [];
    let waiting = null;  // трек выбран, но ещё разбирается: откроется сам

    async function open(id) {
      if (!id || id === trackId) return;
      const track = tracks.find((t) => t.id === id);
      if (track && !track.analyzed) {
        waiting = id;
        if (!track.status) send({ type: "track_analyze", id });
        status("Трек разбирается (обычно меньше минуты) — откроется сам");
        return;
      }
      waiting = null;
      audio.pause();
      trackId = id;
      ws.analysis = null;
      ws.doc = { strips: {} };
      ws.selection.clear();
      history.length = future.length = 0;
      status("Открываю трек…");
      const response = await fetch(`/api/tracks/${id}/analysis`);
      if (!response.ok || trackId !== id) { status("Трек ещё не разобран — разберите его на вкладке «Треки»"); return; }
      const analysis = await response.json();
      ws.analysis = analysis;
      ws.map = new BeatMap(analysis);
      ws.sections = sectionsInBeats(analysis, ws.map);
      audio.src = `/api/tracks/${id}/audio`;
      send({ type: "show_open", id });
      status("Ищу удары в треке (один раз, потом из кэша)…");
      timeline.show(0, Math.min(ws.map.count, 64));
      ws.version++;
      editor.update(true);
      ws.redraw();
    }

    on("show", (m) => {
      if (m.id !== trackId || !ws.map) return;
      ws.hits = hitsInBeats(m.hits || {}, ws.map);
      ws.doc = { strips: m.show?.strips || {} };
      userItems = (m.library || []).filter((x) => x.type === "group" || x.type === "grade");
      renderLibrary();
      renderTabs();
      ws.version++;
      editor.update(true);
      ws.redraw();
      status(`Удары: бочка ${ws.hits.kick.length}, середина ${ws.hits.snare.length}, верха ${ws.hits.hat.length}`);
      const count = Object.values(ws.doc.strips).reduce((s, x) => s + x.clips.length, 0);
      saved.textContent = count ? "сцена загружена" : "новая сцена";
    });
    on("show_hits_progress", (m) => { if (m.id === trackId) status(`Ищу удары в треке… ${Math.round(m.progress * 100)}%`); });
    on("palette", (m) => { ws.lut = m.lut; ws.version++; ws.redraw(); renderLibrary(); });
    on("tracks", (m) => {
      tracks = m.tracks;
      const folderOf = (t) => [t.root, t.folder].filter(Boolean).join(" / ") || "без папки";
      const groups = new Map();
      for (const t of [...tracks].sort((a, b) => `${a.artist}${a.title}`.localeCompare(`${b.artist}${b.title}`))) {
        if (!groups.has(folderOf(t))) groups.set(folderOf(t), []);
        groups.get(folderOf(t)).push(t);
      }
      const shown = trackId || waiting;
      picker.replaceChildren(element("option", { value: "", textContent: tracks.length ? "— выберите трек —" : "нет треков: добавьте папку на вкладке «Треки»" }),
        ...[...groups.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([name, items]) => element("optgroup", { label: name },
          ...items.map((t) => element("option", {
            value: t.id,
            selected: t.id === shown,
            textContent: `${t.artist ? `${t.artist} — ${t.title}` : t.title}${t.analyzed ? "" : t.status?.state === "analyzing" ? ` · разбор ${Math.round(t.status.progress * 100)}%` : " · не разобран"}`,
          })))));
      const pendingTrack = tracks.find((t) => t.id === waiting);
      if (pendingTrack?.analyzed) open(waiting);
      else if (pendingTrack?.status?.state === "error") { status(`Не удалось разобрать: ${pendingTrack.status.message}`); waiting = null; }
      else if (pendingTrack?.status?.state === "analyzing") status(`Разбираю трек… ${Math.round(pendingTrack.status.progress * 100)}%`);
    });

    // ---------- вкладки лент ----------
    const tabs = element("div", { className: "ws-tabs" });
    function stripList() {
      const live = (state.devices?.devices || []).map((d) => ({ key: d.key, name: d.name, n: d.n_leds, online: true }));
      const extra = Object.keys(ws.doc.strips).filter((k) => !live.some((d) => d.key === k))
        .map((k) => ({ key: k, name: `${k} (нет в сети)`, n: ws.doc.strips[k].n, online: false }));
      return [...live, ...extra];
    }
    function renderTabs() {
      const list = stripList();
      if (!list.some((s) => s.key === ws.strip)) {
        ws.strip = list[0]?.key || null;
        ws.selection.clear();
      }
      const viewTab = element("button", {
        className: `ws-tab ws-tab-view${ws.view ? " active" : ""}`,
        title: "Все ленты разом: лента во времени, комната и живые ленты — без правки",
        onclick: () => { if (!ws.view) setView(true); },
      }, "Просмотр");
      tabs.replaceChildren(viewTab, ...list.map((s) => {
        const count = ws.doc.strips[s.key]?.clips.length || 0;
        return element("button", {
          className: `ws-tab${s.key === ws.strip && !ws.view ? " active" : ""}${s.online ? "" : " off"}`,
          title: `${s.n} светодиодов`,
          onclick: () => {
            if (ws.strip === s.key && !ws.view) return;
            if (ws.view) setView(false);
            ws.strip = s.key;
            ws.selection.clear();
            ws.version++;
            renderTabs();
            editor.update(true);
            ws.redraw();
          },
        }, s.name, count ? element("span", { className: "ws-tab-count", textContent: String(count) }) : null);
      }));
      if (!list.length) tabs.append(element("span", { className: "muted", textContent: "Нет лент: добавьте их на вкладке «Ленты» (или включите превью)" }));
    }

    // ---------- проигрывание ----------
    function toggle() {
      if (!trackId) return;
      if (audio.paused) audio.play(); else audio.pause();
    }
    let lastReport = 0;
    function report() {
      if (!trackId) return;
      lastReport = performance.now();
      send({ type: "track_position", id: trackId, position: audio.currentTime, playing: !audio.paused && !audio.ended });
    }
    audio.addEventListener("play", () => {
      play.textContent = "❚❚";
      window.dispatchEvent(new CustomEvent("chromatica-audio", { detail: audio }));
      report();
    });
    audio.addEventListener("pause", () => {
      play.textContent = "▶";
      if (silenced) silenced = false; else report();
    });
    audio.addEventListener("seeked", report);
    audio.addEventListener("ended", () => { play.textContent = "▶"; report(); });
    audio.addEventListener("timeupdate", () => { if (performance.now() - lastReport > 1000) report(); });
    window.addEventListener("chromatica-audio", (e) => {
      if (e.detail !== audio && !audio.paused) { silenced = true; audio.pause(); }
    });

    function toggleLoop() {
      if (ws.loop) { ws.loop = null; loopButton.classList.remove("primary"); ws.redraw(); return; }
      const sel = ws.selected();
      if (sel.length) ws.loop = [Math.min(...sel.map((c) => c.start)), Math.max(...sel.map(endOf))];
      else {
        const s = ws.sections.find((x) => ws.playhead >= x.from && ws.playhead < x.to);
        if (!s) return;
        ws.loop = [s.from, s.to];
      }
      loopButton.classList.add("primary");
      if (ws.playhead < ws.loop[0] || ws.playhead >= ws.loop[1]) ws.seek(ws.loop[0]);
      ws.redraw();
    }

    // Запись нажатием: эффект — в ближайшую долю сетки (без сетки — в 1/16).
    function tap() {
      if (!ws.map || !ws.strip) return;
      const beat = ws.map.snap(ws.playhead, ws.grid || 0.25);
      const clip = placeItem(item, beat, null);
      ws.begin();
      ws.clips().push(clip);
      ws.commit();
      status(`«${item.name}» в такт ${ws.map.bar(beat) + 1}`);
    }

    // ---------- свет на лентах ----------
    let before = null;  // эффекты лент до включения сцены
    const allShow = () => (state.devices?.devices || []).length > 0 && state.devices.devices.every((d) => d.effect === "show");
    function toggleLights() {
      const devices = state.devices?.devices || [];
      if (allShow()) {
        if (before) { for (const d of devices) if (before.has(d.key)) send({ type: "set_device", key: d.key, effect: before.get(d.key) }); }
        else send({ type: "set_effect", name: "director" });
        before = null;
      } else {
        before = new Map(devices.map((d) => [d.key, d.effect]));
        send({ type: "set_effect", name: "show" });
      }
    }
    let devicesKey = "";
    on("devices", (m) => {
      const key = JSON.stringify(m.devices.map((d) => [d.key, d.name, d.n_leds]));
      if (ws.view) room.update(m);
      if (key !== devicesKey) {
        devicesKey = key;
        if (ws.view) renderViewStrips();
        renderTabs();
        ws.version++;
        editor.update(true);
        ws.redraw();
      }
      const only = Boolean(m.master?.preview_only);
      onlyScreen.textContent = only ? "Только на экране ✓" : "Только на экране";
      onlyScreen.classList.toggle("primary", only);
      lights.textContent = allShow() ? "Свет: сцена ✓" : "Свет на ленты";
      lights.classList.toggle("primary", allShow());
      lights.title = allShow() ? "Ленты показывают сцену трека; нажмите, чтобы вернуть прежние эффекты" : "Ленты покажут эту сцену — и при проигрывании, и на паузе в том месте, где стоит курсор";
    });

    // ---------- библиотека ----------
    const libraryList = element("div", { className: "ws-library" });
    function renderLibrary() {
      const row = (x) => {
        const lane = LANES.find(([k]) => k === x.lane)?.[1] || "";
        return element("div", { className: `ws-lib-item${x === item ? " active" : ""}` },
          element("button", {
            className: "ws-lib-pick",
            title: "Двойной клик по слою или T во время проигрывания ставит этот эффект",
            onclick: () => { item = x; renderLibrary(); },
          }, element("span", { className: "ws-swatch", style: `background:${ws.colorOf(x)}` }), x.name, element("span", { className: "muted", textContent: lane })),
          x.mine ? element("button", { className: "ws-lib-x", textContent: "×", title: "Удалить из библиотеки", onclick: () => {
            userItems = userItems.filter((y) => y !== x);
            if (item === x) item = BUILTIN[0];
            send({ type: "show_library", items: userItems });
            renderLibrary();
          } }) : null);
      };
      libraryList.replaceChildren(...BUILTIN.map(row),
        ...(userItems.length ? [element("div", { className: "ws-section", textContent: "Свои" }), ...userItems.map(row)] : []));
    }
    renderLibrary();

    // ---------- живая лента ----------
    const live = element("canvas", { className: "ws-live" });
    const liveName = element("span", { className: "muted" });
    const liveRow = element("div", { className: "ws-live-row" }, liveName, live);
    const bottom = element("div", { className: "ws-bottom" },
      element("div", { className: "card ws-lib-card" }, element("h2", { textContent: "Библиотека" }), libraryList),
      element("div", { className: "card ws-editor-card" }, editor.root));
    function drawLive() {
      if (ws.view) { drawView(); return; }
      if (!ws.strip || !ws.map) return;
      const f = ws.frame(ws.playhead);
      const px = new Uint8ClampedArray(f.length);
      for (let i = 0; i < f.length; i++) px[i] = Math.round(f[i] * 255);
      drawStrip(live, px);
      liveName.textContent = `${ws.device()?.name || ws.strip} · ${ws.n()} св`;
    }

    // ---------- просмотр: все ленты ----------
    // Кадры считаются здесь же, по сцене, — свет на ленты включать не нужно.
    const physical = (d) => {  // кадр ленты в порядке физических светодиодов, как у схемы комнаты
      if (!ws.map) return null;
      const n = d.n_leds;
      const f = renderFrame(ws.doc.strips[d.key]?.clips || [], n, ws.playhead, ws.lut);
      const px = new Uint8ClampedArray(n * 3);
      for (let j = 0; j < n; j++) {
        let k = (j + (d.shift || 0)) % n;
        if (d.reverse) k = n - 1 - k;
        px[k * 3] = f[j * 3] * 255;
        px[k * 3 + 1] = f[j * 3 + 1] * 255;
        px[k * 3 + 2] = f[j * 3 + 2] * 255;
      }
      return px;
    };
    const remembered = (() => { try { return JSON.parse(localStorage.getItem("workshop-view") || "{}"); } catch { return {}; } })();
    const VIEW_SETS = { front: ["front"], front_top: ["front", "top"], all: null };
    const room = createRoomMap({ sizes: false, glow: true, views: VIEW_SETS[remembered.views || "front"], pixels: physical });
    const viewStrips = element("div", { className: "ws-view-strips" });
    let viewRows = [];
    function renderViewStrips() {
      viewRows = stripList().map((s) => ({ s, canvas: element("canvas") }));
      viewStrips.replaceChildren(...viewRows.map((r) => element("div", { className: "ws-view-strip" },
        element("span", { textContent: r.s.name }), r.canvas)));
    }
    function drawView() {
      room.draw();
      for (const r of viewRows) {
        const f = ws.frameOf(ws.doc.strips[r.s.key]?.clips || [], r.s.n, ws.playhead);
        const px = new Uint8ClampedArray(f.length);
        for (let i = 0; i < f.length; i++) px[i] = f[i] * 255;
        drawStrip(r.canvas, px);
      }
    }
    const viewCard = element("div", { className: "card ws-view-card", hidden: true },
      element("div", { className: "card-head" },
        element("h2", { textContent: "Комната" }),
        segmented([["front", "спереди"], ["front_top", "спереди и сверху"], ["all", "три вида"]], remembered.views || "front", (v) => {
          room.setViews(VIEW_SETS[v]);
          try { localStorage.setItem("workshop-view", JSON.stringify({ views: v })); } catch { /* приватный режим */ }
        })),
      room.root, viewStrips);
    function setView(on) {
      ws.view = on;
      ws.selection.clear();
      viewCard.hidden = !on;
      bottom.hidden = on;
      liveRow.hidden = on;
      if (on) { renderViewStrips(); if (state.devices) room.update(state.devices); }
      ws.version++;
      renderTabs();
      editor.update(true);
      ws.redraw();
    }

    // ---------- разметка страницы ----------
    root.append(
      element("div", { className: "card ws-top" },
        element("div", { className: "row" }, picker, play, position, element("label", { className: "field" }, "Сетка", grid), loopButton,
          element("button", { textContent: "−", title: "Мельче (−)", onclick: () => { timeline.zoom(1 / 1.4); ws.redraw(); } }),
          element("button", { textContent: "+", title: "Крупнее (+)", onclick: () => { timeline.zoom(1.4); ws.redraw(); } }),
          lights, onlyScreen, saved, message)),
      tabs,
      element("div", { className: "card ws-timeline-card" }, timeline.canvas, liveRow),
      viewCard,
      bottom,
    );
    renderTabs();
    editor.update(true);

    // ---------- клавиши ----------
    function nudge(dir) {
      const step = ws.grid || 0.25;
      if (!ws.selection.size) { ws.seek(Math.max(ws.map.snap(ws.playhead, step) + dir * step, 0)); return; }
      ws.begin();
      for (const c of ws.selected()) c.start += dir * step;
      ws.commit();
    }
    function paste() {
      if (!clipboard.length || !ws.map || !ws.strip) return;
      const first = Math.min(...clipboard.map((c) => c.start));
      const at = ws.map.snap(ws.playhead, ws.grid);
      const copies = clipboard.map((c) => ({ ...clone(c), id: newId(), start: c.start - first + at }));
      ws.begin();
      ws.clips().push(...copies);
      ws.selection = new Set(copies.map((c) => c.id));
      ws.commit();
    }
    function duplicate() {
      const sel = ws.selected();
      if (!sel.length) return;
      const from = Math.min(...sel.map((c) => c.start)), to = Math.max(...sel.map(endOf));
      const copies = sel.map((c) => ({ ...clone(c), id: newId(), start: c.start + (to - from) }));
      ws.begin();
      ws.clips().push(...copies);
      ws.selection = new Set(copies.map((c) => c.id));
      ws.commit();
    }

    return {
      draw() {
        if (ws.map) {
          if (!audio.paused) {
            ws.playhead = ws.map.toBeat(audio.currentTime);
            if (ws.loop && ws.playhead >= ws.loop[1]) ws.seek(ws.loop[0]);
            timeline.follow(ws.playhead);
            dirty = true;
          }
          const bar = ws.map.bar(ws.playhead);
          position.textContent = `такт ${bar + 1}.${Math.floor(ws.playhead - ws.map.offset - bar * 4) + 1} · ${formatTime(audio.currentTime)}`;
        }
        if (dirty) {
          timeline.draw();
          editor.draw();
          drawLive();
          dirty = false;
        }
      },
      show() {
        renderTabs();
        ws.redraw();
      },
      key(e) {
        const ctrl = e.ctrlKey || e.metaKey;
        const k = e.code;
        if (e.target.closest?.("input, select, textarea")) return;
        if (k === "Space") { e.preventDefault(); toggle(); }
        else if (ws.view && !["KeyL", "Equal", "NumpadAdd", "Minus", "NumpadSubtract", "ArrowLeft", "ArrowRight"].includes(k)) return;
        else if (k === "Delete" || k === "Backspace") { e.preventDefault(); if (ws.focus !== "editor" || !editor.removeKeys()) ws.remove(); }
        else if (ctrl && k === "KeyZ") { e.preventDefault(); undo(!e.shiftKey); }
        else if (ctrl && k === "KeyY") { e.preventDefault(); undo(false); }
        else if (ctrl && k === "KeyC") { clipboard = clone(ws.selected()); status(`Скопировано: ${clipboard.length}`); }
        else if (ctrl && k === "KeyV") { e.preventDefault(); paste(); }
        else if (ctrl && k === "KeyD") { e.preventDefault(); duplicate(); }
        else if (ctrl && k === "KeyA") { e.preventDefault(); ws.select(ws.clips().map((c) => c.id)); }
        else if (ctrl && k === "KeyS") { e.preventDefault(); save(); }
        else if (ctrl) return;
        else if (k === "KeyT") tap();
        else if (k === "KeyK") editor.keyAtPlayhead();
        else if (k === "BracketLeft") editor.jumpKey(-1);
        else if (k === "BracketRight") editor.jumpKey(1);
        else if (k === "KeyL") toggleLoop();
        else if (k === "Escape") { if (ws.focus !== "editor" || !editor.clearKeys()) ws.select([]); }
        else if (k === "ArrowLeft") { e.preventDefault(); nudge(-1); }
        else if (k === "ArrowRight") { e.preventDefault(); nudge(1); }
        else if (k === "Equal" || k === "NumpadAdd") { timeline.zoom(1.4); ws.redraw(); }
        else if (k === "Minus" || k === "NumpadSubtract") { timeline.zoom(1 / 1.4); ws.redraw(); }
      },
    };
  },
};
