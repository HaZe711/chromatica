// Треки: библиотека из папки с музыкой, офлайн-разбор, плеер с разметкой частей.
// Пока трек играет здесь, музыкальные часы лент и экрана идут по его разметке.

import { element, fit, formatTime, on, send, sectionColor, sectionName, toast } from "/static/core.js";

export default {
  id: "tracks",
  title: "Треки",
  icon: "tracks",
  build(root) {
    const audio = element("audio", { preload: "auto" });
    const search = element("input", { type: "text", placeholder: "Поиск", oninput: () => renderList() });
    const folderFilter = element("select", { title: "Показать треки одной папки", onchange: () => renderList() });
    const folderList = element("div", { className: "folder-list" });
    let folders = [];

    // ---------- обзор папок ----------
    const browsePath = element("input", { type: "text", placeholder: "Путь к папке", onkeydown: (e) => { if (e.key === "Enter") browse(browsePath.value); } });
    const browseList = element("div", { className: "browse-list" });
    const browseInfo = element("span", { className: "muted" });
    const browser = element("div", { className: "browser", hidden: true },
      element("div", { className: "row" }, browsePath, element("button", { textContent: "Перейти", onclick: () => browse(browsePath.value) })),
      browseList,
      element("div", { className: "row" }, browseInfo,
        element("button", { className: "primary", textContent: "Добавить эту папку", onclick: () => pick("tracks_add_folder") }),
        element("button", { textContent: "Сделать основной", title: "Основная папка — первая в библиотеке; в неё же ложатся перетащенные в окно файлы", onclick: () => pick("tracks_folder") }),
        element("button", { textContent: "Закрыть", onclick: () => { browser.hidden = true; } })));
    let browsing = "";
    async function browse(path) {
      const response = await fetch(`/api/folders?path=${encodeURIComponent(path || "")}`);
      if (!response.ok) return;
      const listing = await response.json();
      browsing = listing.path;
      browsePath.value = listing.path;
      browseInfo.textContent = listing.path ? `треков прямо в этой папке: ${listing.audio}` : "выберите диск или папку";
      browseList.replaceChildren(
        ...(listing.parent !== null ? [element("button", { className: "browse-item", textContent: "⬑ выше", onclick: () => browse(listing.parent) })] : []),
        ...listing.dirs.map((d) => element("button", { className: "browse-item", onclick: () => browse(d.path) },
          element("span", { textContent: `📁 ${d.name}` }), d.audio ? element("span", { className: "muted", textContent: ` ${d.audio} тр.` }) : "")));
    }
    function pick(type) {
      if (!browsing) return;
      send({ type, path: browsing });
      browser.hidden = true;
    }

    // ---------- перетаскивание файлов в окно ----------
    root.addEventListener("dragover", (e) => {
      if (e.dataTransfer?.types.includes("Files")) { e.preventDefault(); root.classList.add("dropping"); }
    });
    root.addEventListener("dragleave", (e) => { if (!root.contains(e.relatedTarget)) root.classList.remove("dropping"); });
    root.addEventListener("drop", async (e) => {
      e.preventDefault();
      root.classList.remove("dropping");
      const files = [...(e.dataTransfer?.files || [])];
      if (!files.length) return;
      const form = new FormData();
      for (const f of files) form.append("file", f, f.name);
      toast(`Добавляю файлов: ${files.length}…`);
      const response = await fetch("/api/tracks/upload", { method: "POST", body: form });
      if (!response.ok) { toast("Не удалось добавить файлы", true); return; }
      const result = await response.json();
      const skipped = result.skipped.length ? `; не аудио: ${result.skipped.join(", ")}` : "";
      toast(result.added.length
        ? `Добавлено треков: ${result.added.length} (в «${result.folder}»), разбор запущен${skipped}`
        : `Ничего не добавлено${skipped}`, !result.added.length);
      if (result.added.length === 1) select(result.added[0]);
    });
    const list = element("div", { className: "track-list" });
    const analyzeAll = element("button", { textContent: "Разобрать все", title: "Поставить в очередь разбора все треки без разметки", onclick: () => {
      for (const t of tracks) if (!t.analyzed && !t.status) send({ type: "track_analyze", id: t.id });
    } });

    const play = element("button", { className: "play primary", textContent: "▶", title: "Играть / пауза (пробел)", onclick: toggle });
    const title = element("div", { className: "t" });
    const artist = element("div", { className: "muted" });
    const time = element("span", { className: "num muted" });
    const info = element("span", { className: "muted" });
    const analyze = element("button", { textContent: "Разобрать", onclick: () => selected && send({ type: "track_analyze", id: selected }) });
    const timeline = element("canvas", { className: "timeline", title: "Клик — перейти к месту" });
    const sections = element("div", { className: "sections" });
    const latencyValue = element("span", { className: "num" });
    const latency = element("input", { type: "range", min: -300, max: 300, step: 10, value: 0, oninput: () => {
      latencyValue.textContent = `${latency.value} мс`;
      send({ type: "track_latency", latency: latency.value / 1000 });
    } });
    const player = element("div", { hidden: true },
      element("div", { className: "player-head" }, play, element("div", { className: "titles" }, title, artist), time, info, analyze),
      timeline, sections,
      element("p", { className: "hint", textContent: "Пока трек играет здесь, доли, такты и части для лент и экрана берутся из разметки трека — точно, без угадывания. Звук идёт в колонки как обычно." }),
      element("label", { className: "field", title: "Если вспышки на лентах опережают звук или отстают от него — подвиньте сетку" }, "Сдвиг сетки", latency, latencyValue));
    const nothing = element("div", { className: "empty", textContent: "Выберите трек слева." });

    root.append(element("div", { className: "tracks-layout" },
      element("div", { className: "card" },
        element("div", { className: "card-head" }, element("h2", { textContent: "Библиотека" }), analyzeAll),
        folderList,
        element("div", { className: "row" },
          element("button", { textContent: "Папки…", title: "Добавить папку с музыкой или сменить основную", onclick: () => { browser.hidden = !browser.hidden; if (!browser.hidden) browse(folders[0] || ""); } }),
          element("button", { textContent: "⟳", title: "Перечитать папки", onclick: () => send({ type: "tracks_rescan" }) }),
          element("span", { className: "hint", textContent: "или перетащите файлы в окно" })),
        browser,
        element("div", { className: "row folder-row", style: { marginTop: "8px" } }, search, folderFilter),
        element("div", { style: { height: "8px" } }),
        list),
      element("div", { className: "card" }, element("h2", { textContent: "Плеер" }), nothing, player),
    ));

    let tracks = [];
    let wanted = null;  // трек из ссылки #/tracks/<id>, пока список не пришёл
    let selected = null;
    let playingId = null;
    const analyses = new Map();
    const requested = new Set();

    const folderOf = (t) => [t.root, t.folder].filter(Boolean).join(" / ");

    function stateText(t) {
      if (t.status?.state === "analyzing") return [`разбор ${Math.round(t.status.progress * 100)}%`, ""];
      if (t.status?.state === "queued") return ["в очереди", ""];
      if (t.status?.state === "error") return ["ошибка", ""];
      return t.analyzed ? ["✓", "done"] : ["", ""];
    }

    function renderList() {
      const query = search.value.trim().toLowerCase();
      const only = folderFilter.value;
      const shown = tracks.filter((t) => (!query || `${t.artist} ${t.title} ${t.path}`.toLowerCase().includes(query)) && (!only || folderOf(t) === only));
      let group = null;
      list.replaceChildren(...(shown.length ? shown.flatMap((t) => {
        const [text, cls] = stateText(t);
        const heading = folderOf(t) !== group && !only ? [element("div", { className: "track-group", textContent: folderOf(t) || "без папки" })] : [];
        group = folderOf(t);
        return [...heading, element("button", {
          className: `track-item${t.id === selected ? " active" : ""}`,
          onclick: () => select(t.id),
          ondblclick: () => { select(t.id); audio.play(); },
        },
        element("span", { className: "title", textContent: `${t.id === playingId && !audio.paused ? "▶ " : ""}${t.title}` }),
        element("span", { className: "artist", textContent: t.artist || folderOf(t) }),
        element("span", { className: `state ${cls}`, textContent: text }))];
      }) : [element("div", { className: "empty", textContent: tracks.length ? "Ничего не найдено" : "В папках нет треков (mp3, flac, wav, ogg, opus). Добавьте папку или перетащите файлы в окно." })]));
    }

    async function loadAnalysis(id) {
      if (analyses.has(id)) return;
      const response = await fetch(`/api/tracks/${id}/analysis`);
      if (response.ok) {
        analyses.set(id, await response.json());
        if (id === selected) renderPlayer();
      }
    }

    function select(id) {
      if (id === selected) return;
      selected = id;
      history.replaceState(null, "", `#/tracks/${id}`);
      const track = tracks.find((t) => t.id === id);
      if (track && !track.analyzed && !track.status && !requested.has(id)) {
        requested.add(id);  // разбор занимает секунды: запускаем сразу, как трек выбрали
        send({ type: "track_analyze", id });
      }
      if (track?.analyzed) loadAnalysis(id);
      if (playingId !== id) {
        const wasPlaying = !audio.paused;
        audio.src = `/api/tracks/${id}/audio`;
        playingId = id;
        if (wasPlaying) audio.play();
      }
      renderList();
      renderPlayer();
    }

    function renderPlayer() {
      const track = tracks.find((t) => t.id === selected);
      nothing.hidden = !!track;
      player.hidden = !track;
      if (!track) return;
      title.textContent = track.title;
      artist.textContent = track.artist;
      const a = analyses.get(track.id);
      const [text] = stateText(track);
      analyze.hidden = track.analyzed || !!track.status;
      analyze.textContent = track.status?.state === "error" ? "Повторить разбор" : "Разобрать";
      info.textContent = a
        ? `${a.tempo.toFixed(0)} BPM · ${a.downbeats.length} тактов · ${new Set(a.sections.map((s) => s.label)).size} разных частей`
        : track.status?.state === "error" ? `не удалось разобрать: ${track.status.message}` : text;
      sections.replaceChildren(...(a ? a.sections.map((s) => element("button", {
        className: "section-chip",
        style: { borderColor: sectionColor(s.label, 0.8), background: sectionColor(s.label, 0.15) },
        title: `${formatTime(s.start)}–${formatTime(s.end)}, громкость части ${Math.round(s.energy * 100)}%`,
        textContent: `${sectionName(s.label)} · ${s.bars} т.`,
        onclick: () => { audio.currentTime = s.start + 0.01; },
      })) : []));
    }

    function toggle() {
      if (!selected) return;
      if (audio.paused) audio.play(); else audio.pause();
    }

    let lastReport = 0;
    function report() {
      if (!playingId) return;
      lastReport = performance.now();
      send({ type: "track_position", id: playingId, position: audio.currentTime, playing: !audio.paused && !audio.ended });
    }
    // Играет только один плеер (здесь или в Мастерской): чужой старт ставит этот на паузу молча.
    let silenced = false;
    window.addEventListener("chromatica-audio", (e) => {
      if (e.detail !== audio && !audio.paused) { silenced = true; audio.pause(); }
    });
    audio.addEventListener("play", () => {
      play.textContent = "❚❚";
      window.dispatchEvent(new CustomEvent("chromatica-audio", { detail: audio }));
      report();
      renderList();
    });
    audio.addEventListener("pause", () => {
      play.textContent = "▶";
      if (silenced) silenced = false; else report();
      renderList();
    });
    audio.addEventListener("seeked", report);
    audio.addEventListener("ended", () => { play.textContent = "▶"; send({ type: "track_stop" }); });
    audio.addEventListener("timeupdate", () => { if (performance.now() - lastReport > 1000) report(); });

    timeline.addEventListener("click", (event) => {
      const rect = timeline.getBoundingClientRect();
      const duration = audio.duration || analyses.get(selected)?.duration;
      if (duration) audio.currentTime = ((event.clientX - rect.left) / rect.width) * duration;
    });

    function drawTimeline() {
      if (player.hidden) return;
      const { ctx, width, height, dpr } = fit(timeline);
      ctx.fillStyle = "#000";
      ctx.fillRect(0, 0, width, height);
      const a = analyses.get(selected);
      const duration = a?.duration || audio.duration;
      time.textContent = `${formatTime(audio.currentTime)} / ${formatTime(duration)}`;
      if (!duration) return;
      const x = (t) => (t / duration) * width;
      const top = 18 * dpr;
      if (a) {
        for (const s of a.sections) {
          ctx.fillStyle = sectionColor(s.label, 0.16 + 0.22 * s.energy);
          ctx.fillRect(x(s.start), 0, x(s.end) - x(s.start), height);
          ctx.fillStyle = sectionColor(s.label, 1);
          ctx.fillRect(x(s.start), 0, Math.max(1, x(s.end) - x(s.start) - 2 * dpr), 3 * dpr);
          ctx.font = `${11 * dpr}px system-ui`;
          ctx.fillText(sectionName(s.label), x(s.start) + 4 * dpr, 14 * dpr);
        }
        ctx.fillStyle = "rgba(255,255,255,0.07)";
        for (const d of a.downbeats) ctx.fillRect(x(d), top, Math.max(1, dpr * 0.5), height - top);
        const peaks = a.peaks;
        const mid = top + (height - top) / 2;
        const amp = (height - top) / 2 - 4 * dpr;
        ctx.fillStyle = "rgba(230,232,238,0.55)";
        const step = Math.max(1, Math.floor(peaks.length / width));
        for (let i = 0; i < peaks.length; i += step) {
          const h = peaks[i] * amp;
          ctx.fillRect(x(i * a.step), mid - h, Math.max(1, x(a.step * step) - 0.5), h * 2);
        }
      }
      ctx.fillStyle = "#fff";
      ctx.fillRect(x(audio.currentTime) - dpr, 0, 2 * dpr, height);
    }

    on("tracks", (message) => {
      tracks = message.tracks;
      folders = message.folders || [message.folder];
      folderList.replaceChildren(...folders.map((f, i) => element("div", { className: "folder-chip", title: f },
        element("span", { textContent: `📁 ${f}` }),
        i === 0 ? element("span", { className: "badge", textContent: "основная" })
          : element("button", { textContent: "×", title: "Убрать папку из библиотеки (файлы не трогаются)", onclick: () => send({ type: "tracks_remove_folder", path: f }) }))));
      const names = [...new Set(tracks.map(folderOf))].sort((a, b) => a.localeCompare(b));
      const current = folderFilter.value;
      folderFilter.replaceChildren(element("option", { value: "", textContent: "все папки" }),
        ...names.map((n) => element("option", { value: n, textContent: `${n || "без папки"} (${tracks.filter((t) => folderOf(t) === n).length})`, selected: n === current })));
      if (document.activeElement !== latency) {
        latency.value = Math.round(message.latency * 1000);
        latencyValue.textContent = `${latency.value} мс`;
      }
      for (const t of tracks) if (t.analyzed) requested.delete(t.id);
      if (selected) {
        const track = tracks.find((t) => t.id === selected);
        if (track?.analyzed) loadAnalysis(selected);
      }
      if (wanted && tracks.some((t) => t.id === wanted)) { select(wanted); wanted = null; }
      renderList();
      renderPlayer();
    });
    on("track_latency", (message) => {
      latency.value = Math.round(message.latency * 1000);
      latencyValue.textContent = `${latency.value} мс`;
    });
    latencyValue.textContent = "0 мс";

    return {
      draw: drawTimeline,
      show() {
        send({ type: "tracks_rescan" });  // новые файлы в папках — сразу в списке
      },
      open(id) {
        if (tracks.some((t) => t.id === id)) select(id);
        else wanted = id;
      },
      key(event) {
        if (event.code === "Space") { event.preventDefault(); toggle(); }
      },
    };
  },
};
