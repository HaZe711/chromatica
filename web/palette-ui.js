// Интерфейс палитры: живой градиент OKLab, выбор пресета/автовыбора по сценам,
// 6 цветов с генератором гармоний, встроенное сохранение своей палитры (без prompt)
// и визуальные шкалы характера музыки.

const SCENE = "__scene__";
const AUTO = "__auto__";
const FREE = "__free__";

export const toHex = (rgb) =>
  "#" + rgb.map((c) => Math.round(Math.min(Math.max(c, 0), 1) * 255).toString(16).padStart(2, "0")).join("");
const fromHex = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
const rgbCss = (rgb) => `rgb(${rgb.map((v) => Math.round(Math.min(Math.max(v, 0), 1) * 255)).join(",")})`;
const miniGrad = (colors) =>
  colors?.length
    ? `linear-gradient(90deg, ${colors.map((c, i) => `${rgbCss(c)} ${(i / (colors.length - 1) * 100).toFixed(0)}%`).join(",")})`
    : "#8b7bff";

function hslToRgb(h, s, l) {
  h = ((h % 1) + 1) % 1;
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  const f = (t) => {
    t = ((t % 1) + 1) % 1;
    if (t < 1 / 6) return p + (q - p) * 6 * t;
    if (t < 1 / 2) return q;
    if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
    return p;
  };
  return [f(h + 1 / 3), f(h), f(h - 1 / 3)].map((v) => +v.toFixed(4));
}

// Генерирует гармоничную 6-цветную палитру (от глубокой тени до яркого акцента).
function randomHarmony() {
  const base = Math.random();
  const schemes = [
    [0, 0.06, 0.13, 0.48, 0.56, 0.03],    // split-complementary
    [0, 0.05, 0.11, 0.17, 0.24, 0.08],    // analogous
    [0, 0.08, 0.33, 0.42, 0.67, 0.04],    // triadic
    [0, 0.04, 0.12, 0.50, 0.54, 0.94],    // cinematic warm/cool
  ];
  const offsets = schemes[Math.floor(Math.random() * schemes.length)];
  const lights = [0.16, 0.34, 0.54, 0.68, 0.46, 0.24];
  const sats = [0.65, 0.78, 0.85, 0.88, 0.75, 0.62];
  return offsets.map((o, i) =>
    hslToRgb(base + o, Math.min(0.95, sats[i] + (Math.random() - 0.5) * 0.16),
      Math.min(0.84, Math.max(0.11, lights[i] + (Math.random() - 0.5) * 0.1))));
}

const MARKUP = `
  <canvas class="pal-live" title="Живая палитра (плавный OKLab-градиент)"></canvas>
  <div class="pal-controls">
    <select class="pal-preset" title="Источник палитры"></select>
    <div class="pal-swatches"></div>
    <button type="button" class="pal-dice" title="Подобрать случайную гармонию из 6 цветов">🎲</button>
    <label class="pal-toggle" title="Оттенки и насыщенность мягко подстраиваются под текущий звук">
      <input class="pal-adaptive" type="checkbox"><span>Подстройка</span>
    </label>
  </div>
  <div class="pal-creator" hidden>
    <div class="pal-creator-row">
      <input class="pal-name-input" type="text" maxlength="40" placeholder="Название своей палитры…">
      <button type="button" class="pal-creator-save">Сохранить</button>
      <button type="button" class="pal-creator-cancel">Отмена</button>
    </div>
    <label class="pal-toggle pal-scene-only" title="Палитра будет видна только в этой сцене; иначе — во всех">
      <input class="pal-scene-only-input" type="checkbox" checked><span>Только для этой сцены</span>
    </label>
    <div class="pal-creator-hint">Палитра сохранится с текущими 6 цветами и сразу попадёт в автовыбор этой сцены.</div>
  </div>
  <div class="pal-auto" hidden>
    <div class="pal-auto-bar">
      <span class="pal-auto-head"></span>
      <button type="button" class="pal-reset-cands" hidden title="Вернуть список палитр по умолчанию для этой сцены">По умолчанию</button>
    </div>
    <div class="pal-candidates"></div>
  </div>
  <div class="pal-mood"></div>
  <div class="pal-cs">
    <div class="pal-cs-head">
      <label class="pal-toggle pal-cs-toggle" title="Ведёт цвет по главам трека: контраст и возврат палитр в автовыборе, музыкальный грейдинг глав при фиксированной палитре">
        <input class="pal-cs-enabled" type="checkbox"><span>По частям (колорскрипт)</span>
      </label>
      <span class="pal-cs-badge" hidden></span>
    </div>
    <div class="pal-cs-grid">
      <label class="pal-cs-ctrl" title="Насколько крупная смена в музыке открывает новую главу">
        <span class="pal-cs-row"><span>Чувствительность</span><span class="pal-cs-val" data-cs-val="sensitivity"></span></span>
        <input class="pal-cs-range" data-cs="sensitivity" type="range" min="0" max="1" step="0.05">
      </label>
      <label class="pal-cs-ctrl" title="Минимальное время между сменами глав или палитр (кроме нового трека)">
        <span class="pal-cs-row"><span>Не чаще</span><span class="pal-cs-val" data-cs-val="dwell"></span></span>
        <input class="pal-cs-range" data-cs="dwell" type="range" min="5" max="60" step="1">
      </label>
      <label class="pal-cs-ctrl" title="Насколько заметно отличаются соседние главы (в автовыборе и грейдинге)">
        <span class="pal-cs-row"><span>Контраст глав</span><span class="pal-cs-val" data-cs-val="contrast"></span></span>
        <input class="pal-cs-range" data-cs="contrast" type="range" min="0" max="1" step="0.05">
      </label>
    </div>
  </div>
  <div class="pal-why"></div>
  <div class="pal-actions">
    <span class="pal-taste-stat" title="Сохранённые реакции ♡ и 👎 для текущей сцены"></span>
    <button type="button" class="pal-forget" hidden>Сбросить вкус</button>
    <span class="pal-spacer"></span>
    <button type="button" class="pal-save">+ Своя палитра</button>
    <button type="button" class="pal-reset">Сбросить</button>
    <button type="button" class="pal-delete">Удалить</button>
  </div>
  <div class="pal-note"></div>`;

export function createPaletteUI(root, send) {
  root.classList.add("palette-ui");
  root.innerHTML = MARKUP;
  const $ = (selector) => root.querySelector(selector);
  const canvas = $(".pal-live");
  const creator = $(".pal-creator");
  const nameInput = $(".pal-name-input");
  let state = null;
  let lut = null;
  let noteTimer = 0;

  function flash(text, isError) {
    note(text, isError);
    clearTimeout(noteTimer);
    noteTimer = setTimeout(() => { noteTimer = 0; if (state) setState(state); }, 5000);
  }

  function note(text, isError = false) {
    const el = $(".pal-note");
    el.textContent = text;
    el.classList.toggle("error", isError);
  }

  function openCreator() {
    const current = state?.presets.find((x) => x.name === state.preset);
    nameInput.value = state && state.mode === "preset" && current && !current.builtin ? state.preset : "";
    // Правим свою палитру — сохраняем туда же, где она лежит; новую — по умолчанию для сцены.
    $(".pal-scene-only").hidden = !state?.scene_name;
    $(".pal-scene-only-input").checked = current && !current.builtin ? current.scope === "scene_user" : true;
    creator.hidden = false;
    nameInput.focus();
    nameInput.select();
  }

  function closeCreator() {
    creator.hidden = true;
  }

  function submitCreator() {
    const name = nameInput.value.trim();
    if (!name) {
      flash("Введите название для новой палитры", true);
      nameInput.focus();
      return;
    }
    send({ type: "palette_save", name, scene_only: !!state?.scene_name && $(".pal-scene-only-input").checked });
    closeCreator();
  }

  function draw() {
    const dpr = window.devicePixelRatio || 1;
    const width = Math.max(1, Math.round(canvas.clientWidth * dpr));
    const height = Math.max(1, Math.round(canvas.clientHeight * dpr));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    if (!lut) return;
    const ctx = canvas.getContext("2d");
    const gradient = ctx.createLinearGradient(0, 0, width, 0);
    lut.forEach((rgb, i) => gradient.addColorStop(i / lut.length, toHex(rgb)));
    gradient.addColorStop(1, toHex(lut[0]));
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, width, height);
  }

  function setState(p) {
    state = p;
    const select = $(".pal-preset");
    const option = (value, text) => Object.assign(document.createElement("option"), { value, textContent: text });
    const recSet = new Set(p.scene_defaults?.length ? p.scene_defaults : []);
    const selectKey = JSON.stringify([p.scene_palette, p.auto_current, p.scene_defaults, p.presets.map((x) => [x.name, x.scope])]);
    if (select.dataset.key !== selectKey) {
      select.dataset.key = selectKey;
      // Сначала палитры этой сцены, потом подходящие к ней, свои общие и остальные.
      // ★ — своя палитра пользователя.
      const group = (label, presets) => {
        if (!presets.length) return [];
        const el = Object.assign(document.createElement("optgroup"), { label });
        el.append(...presets.map((preset) => option(preset.name, (preset.builtin ? "" : "★ ") + preset.name)));
        return [el];
      };
      const ofScene = p.presets.filter((x) => x.scope === "scene" || x.scope === "scene_user");
      const shared = p.presets.filter((x) => x.scope === "user" || x.scope === "builtin");
      const fits = shared.filter((x) => recSet.has(x.name));
      const rest = shared.filter((x) => !recSet.has(x.name));
      const list = [
        option(SCENE, `Как у сцены (${p.scene_palette})`),
        option(AUTO, `Автовыбор (${p.auto_current})`),
        option(FREE, "Свободный (из музыки)"),
        ...group("Палитры сцены", ofScene),
        ...group("Подходят к сцене", fits),
        ...group("Свои", rest.filter((x) => x.scope === "user")),
        ...group("Все", rest.filter((x) => x.scope === "builtin")),
      ];
      select.replaceChildren(...list);
    }
    if (document.activeElement !== select) {
      select.value = p.mode === SCENE || p.mode === AUTO || p.mode === FREE ? p.mode : p.preset;
    }

    // Автовыбор: чипсы для текущей сцены с мини-градиентом.
    const auto = p.mode === AUTO;
    const free = p.mode === FREE;
    $(".pal-auto").hidden = !auto;
    $(".pal-auto-head").textContent = p.scene_name
      ? "Палитры в автовыборе для этой сцены (клик — включить/убрать):"
      : "Участвуют в автовыборе (клик — включить/убрать):";
    $(".pal-reset-cands").hidden = !p.scene_custom_candidates;

    const chipsKey = JSON.stringify([p.auto_candidates, p.auto_current, p.presets.map((x) => [x.name, x.builtin, x.colors])]);
    if (auto && $(".pal-candidates").dataset.key !== chipsKey) {
      $(".pal-candidates").dataset.key = chipsKey;
      const chosen = new Set(p.auto_candidates);
      $(".pal-candidates").replaceChildren(...p.presets.map(({ name, builtin, colors }) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "pal-chip" + (chosen.has(name) ? " on" : "") + (name === p.auto_current ? " current" : "");
        chip.title = name === p.auto_current ? "Сейчас выбрана" : "Клик — включить или убрать из автовыбора этой сцены";
        const dot = document.createElement("span");
        dot.className = "pal-chip-dot";
        dot.style.background = miniGrad(colors);
        const label = document.createElement("span");
        label.textContent = builtin ? name : `★ ${name}`;
        chip.append(dot, label);
        chip.onclick = () => {
          const next = chosen.has(name) ? p.auto_candidates.filter((n) => n !== name) : [...p.auto_candidates, name];
          if (next.length) send({ type: "palette_candidates", names: next });
        };
        return chip;
      }));
    }

    const swatches = $(".pal-swatches");
    if (swatches.children.length !== p.colors.length) {
      swatches.replaceChildren(...p.colors.map((_, index) => {
        const wrap = document.createElement("label");
        wrap.className = "pal-swatch";
        wrap.title = "Изменить цвет";
        const input = Object.assign(document.createElement("input"), { type: "color" });
        input.oninput = () => {
          wrap.style.background = input.value;
          send({ type: "palette_color", index, color: fromHex(input.value) });
        };
        wrap.append(input);
        return wrap;
      }));
    }
    p.colors.forEach((rgb, i) => {
      const wrap = swatches.children[i];
      const input = wrap.firstElementChild;
      const hex = toHex(rgb);
      if (document.activeElement !== input) {
        input.value = hex;
        wrap.style.background = hex;
      }
    });

    $(".pal-adaptive").checked = p.adaptive;
    const csOn = p.colorscript !== false;
    $(".pal-cs-enabled").checked = csOn;
    $(".pal-cs-grid").hidden = !csOn;
    const badge = $(".pal-cs-badge");
    badge.hidden = !csOn || !p.section_chapter;
    badge.textContent = p.section_chapter ? `Глава ${p.section_chapter}` : "";
    const csValues = {
      sensitivity: p.cs_sensitivity ?? 0.5,
      dwell: p.cs_dwell ?? 18,
      contrast: p.cs_contrast ?? 0.65,
    };
    const csFormat = {
      sensitivity: (v) => `${Math.round(v * 100)}%`,
      dwell: (v) => `${Math.round(v)} с`,
      contrast: (v) => `${Math.round(v * 100)}%`,
    };
    for (const key of Object.keys(csValues)) {
      const input = root.querySelector(`[data-cs="${key}"]`);
      const out = root.querySelector(`[data-cs-val="${key}"]`);
      if (input && document.activeElement !== input) input.value = String(csValues[key]);
      if (out && document.activeElement !== input) out.textContent = csFormat[key](csValues[key]);
    }
    const userPreset = p.mode === "preset" && p.presets.some((x) => x.name === p.preset && (x.scope === "user" || x.scope === "scene_user"));
    $(".pal-save").textContent = p.modified ? "Сохранить…" : "+ Своя палитра";
    $(".pal-reset").disabled = !p.modified;
    $(".pal-delete").disabled = !userPreset;

    const moodBox = $(".pal-mood");
    if (moodBox.children.length !== p.mood.length) {
      moodBox.replaceChildren(...p.mood_labels.map((label) => {
        const item = document.createElement("div");
        item.className = "pal-mood-item";
        const head = document.createElement("div");
        head.className = "pal-mood-head";
        const nameEl = document.createElement("span");
        nameEl.textContent = label;
        const valEl = document.createElement("span");
        valEl.className = "pal-mood-val";
        head.append(nameEl, valEl);
        const track = document.createElement("div");
        track.className = "pal-mood-track";
        const fill = document.createElement("i");
        track.append(fill);
        item.append(head, track);
        return item;
      }));
    }
    p.mood.forEach((v, i) => {
      const item = moodBox.children[i];
      item.querySelector(".pal-mood-val").textContent = Math.round(v * 100) + "%";
      item.querySelector(".pal-mood-track i").style.width = `${Math.min(100, Math.max(0, v * 100)).toFixed(0)}%`;
    });

    const ranking = p.ranking.map(([name, d]) => `${name} (${d.toFixed(2)})`).join(" · ");
    $(".pal-why").textContent = auto ? `Ближе всего к звуку: ${ranking}` : "";

    const dice = $(".pal-dice");
    dice.title = free ? "Сгенерировать свежую вариацию под текущую музыку" : "Подобрать случайную гармонию из 6 цветов";

    const likes = p.taste_likes ?? 0;
    const dislikes = p.taste_dislikes ?? 0;
    const sceneTaste = likes + dislikes;
    const totalTaste = p.taste_total ?? sceneTaste;
    const stat = $(".pal-taste-stat");
    if (sceneTaste > 0) {
      stat.innerHTML =
        `Вкус: <span class="pal-taste-like">♥ ${likes}</span>` +
        `<span class="pal-taste-sep">·</span>` +
        `<span class="pal-taste-dis">− ${dislikes}</span>`;
      stat.classList.add("has-data");
    } else if (totalTaste > 0) {
      stat.textContent = `Вкус: ${totalTaste} на других сценах`;
      stat.classList.remove("has-data");
    } else {
      stat.textContent = "Вкус: жмите ♥ на панели";
      stat.classList.remove("has-data");
    }
    const forgetBtn = $(".pal-forget");
    if (sceneTaste > 0) {
      forgetBtn.textContent = "Сбросить вкус";
      forgetBtn.title = "Очистить сохранённые реакции ♡ и 👎 для текущей сцены";
      forgetBtn.hidden = false;
    } else if (totalTaste > 0) {
      forgetBtn.textContent = `Сбросить всё (${totalTaste})`;
      forgetBtn.title = "Очистить всю память вкуса для всех сцен";
      forgetBtn.hidden = false;
    } else {
      forgetBtn.hidden = true;
    }

    if (noteTimer) return;
    if (p.modified) note(`«${p.preset}» изменён — можно сохранить как свой пресет или сбросить`);
    else if (free) note(p.free_reason ? `Свободный режим — ${p.free_reason}` : "Свободный режим: палитра создаётся из музыки");
    else if (auto && p.auto_reason) note(`Автовыбор: «${p.auto_current}» — ${p.auto_reason}`);
    else note("");
  }

  function setLut(value) {
    lut = value;
    draw();
  }

  $(".pal-preset").onchange = (event) => send({ type: "palette_select", name: event.target.value });
  $(".pal-adaptive").onchange = (event) => send({ type: "palette_adaptive", enabled: event.target.checked });
  $(".pal-cs-enabled").onchange = (event) => send({ type: "palette_colorscript", enabled: event.target.checked });
  let csTimer = 0;
  root.querySelectorAll(".pal-cs-range").forEach((input) => {
    const key = input.dataset.cs;
    const out = root.querySelector(`[data-cs-val="${key}"]`);
    const format = (v) => (key === "dwell" ? `${Math.round(v)} с` : `${Math.round(v * 100)}%`);
    const push = () => send({ type: "palette_colorscript", [key]: Number(input.value) });
    input.oninput = () => {
      if (out) out.textContent = format(Number(input.value));
      clearTimeout(csTimer);
      csTimer = setTimeout(push, 80);
    };
    input.onchange = () => {
      clearTimeout(csTimer);
      push();
    };
  });
  $(".pal-reset").onclick = () => send({ type: "palette_reset" });
  $(".pal-reset-cands").onclick = () => send({ type: "palette_reset_candidates" });
  $(".pal-dice").onclick = () => {
    if (state?.mode === FREE) {
      send({ type: "palette_regenerate" });
      return;
    }
    const colors = randomHarmony();
    colors.forEach((color, index) => send({ type: "palette_color", index, color }));
  };
  $(".pal-forget").onclick = () => {
    if (!state) return;
    const sceneTaste = (state.taste_likes ?? 0) + (state.taste_dislikes ?? 0);
    const scope = sceneTaste > 0 ? "scene" : "all";
    const label = scope === "scene" ? "память вкуса для этой сцены" : "всю память вкуса для всех сцен";
    if (confirm(`Очистить ${label}?`)) send({ type: "taste_clear", scope });
  };
  $(".pal-delete").onclick = () => {
    if (state && confirm(`Удалить пресет «${state.preset}»?`)) send({ type: "palette_delete", name: state.preset });
  };
  $(".pal-save").onclick = () => (creator.hidden ? openCreator() : closeCreator());
  $(".pal-creator-save").onclick = submitCreator;
  $(".pal-creator-cancel").onclick = closeCreator;
  nameInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); submitCreator(); }
    else if (event.key === "Escape") { event.stopPropagation(); closeCreator(); }
  });
  window.addEventListener("resize", draw);

  function handle(message) {
    if (message.type === "palette") setLut(message.lut);
    else if (message.type === "palette_state") setState(message);
    else if (message.type === "palette_error") flash(message.message, true);
    else if (message.type === "palette_note") flash(message.message, false);
    else return false;
    return true;
  }

  return { handle, draw };
}
