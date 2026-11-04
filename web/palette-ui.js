// Интерфейс общей палитры: выбор пресета, живой градиент, шесть цветов,
// «Сохранить как пресет», «Вернуть к исходному», «Удалить», адаптивность.
// Один и тот же блок стоит на пульте и на экране визуализации.

const SCENE = "__scene__";
const AUTO = "__auto__";

export const toHex = (rgb) =>
  "#" + rgb.map((c) => Math.round(Math.min(Math.max(c, 0), 1) * 255).toString(16).padStart(2, "0")).join("");
const fromHex = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);

const MARKUP = `
  <canvas class="pal-live" title="Текущая палитра — то, что сейчас видят ленты и экран"></canvas>
  <div class="pal-controls">
    <select class="pal-preset" title="Пресет палитры"></select>
    <div class="pal-swatches"></div>
    <label class="pal-toggle" title="Цвета выбранной палитры подстраиваются под характер музыки: яркий тембр — холоднее, гулкий бас — теплее, энергичная музыка — насыщеннее">
      <input class="pal-adaptive" type="checkbox"><span>Подстройка</span>
    </label>
  </div>
  <div class="pal-auto" hidden>
    <div class="pal-auto-head">Участвуют в автовыборе — кликом можно убрать или вернуть:</div>
    <div class="pal-candidates"></div>
  </div>
  <div class="pal-why"></div>
  <div class="pal-actions">
    <button class="pal-learn" title="Запомнить характер последних ~15 секунд музыки как пример для текущей палитры — автовыбор будет брать её на похожей музыке">Подходит к этой музыке</button>
    <button class="pal-forget"></button>
    <button class="pal-save">Сохранить как пресет…</button>
    <button class="pal-reset">Вернуть к исходному</button>
    <button class="pal-delete">Удалить пресет</button>
  </div>
  <div class="pal-note"></div>`;

export function createPaletteUI(root, send) {
  root.classList.add("palette-ui");
  root.innerHTML = MARKUP;  // разметка постоянная, пользовательские данные вставляются через textContent
  const $ = (selector) => root.querySelector(selector);
  const canvas = $(".pal-live");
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
    gradient.addColorStop(1, toHex(lut[0]));  // палитра по кругу
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, width, height);
  }

  function setState(p) {
    state = p;
    const select = $(".pal-preset");
    const option = (value, text) => Object.assign(document.createElement("option"), { value, textContent: text });
    // Перестраиваем только при изменениях: состояние приходит раз в секунду,
    // и пересборка закрывала бы открытый список.
    const selectKey = JSON.stringify([p.scene_palette, p.auto_current, p.presets]);
    if (select.dataset.key !== selectKey) {
      select.dataset.key = selectKey;
      select.replaceChildren(
        option(SCENE, `Как у сцены (${p.scene_palette})`),
        option(AUTO, `Автовыбор (сейчас: ${p.auto_current})`),
        ...p.presets.map((preset) => option(preset.name, preset.builtin ? preset.name : `★ ${preset.name}`)),
      );
    }
    if (document.activeElement !== select) select.value = p.mode === SCENE || p.mode === AUTO ? p.mode : p.preset;

    // Автовыбор: пресеты-участники кнопками-переключателями.
    const auto = p.mode === AUTO;
    $(".pal-auto").hidden = !auto;
    const chipsKey = JSON.stringify([p.auto_candidates, p.auto_current, p.presets]);
    if (auto && $(".pal-candidates").dataset.key !== chipsKey) {
      $(".pal-candidates").dataset.key = chipsKey;
      const chosen = new Set(p.auto_candidates);
      $(".pal-candidates").replaceChildren(...p.presets.map(({ name, builtin }) => {
        const chip = Object.assign(document.createElement("button"), {
          className: "pal-chip" + (chosen.has(name) ? " on" : "") + (name === p.auto_current ? " current" : ""),
          textContent: builtin ? name : `★ ${name}`,
          title: name === p.auto_current ? "Сейчас выбрана" : "",
        });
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
        const input = Object.assign(document.createElement("input"), { type: "color", title: "Изменить цвет" });
        input.oninput = () => send({ type: "palette_color", index, color: fromHex(input.value) });
        return input;
      }));
    }
    p.colors.forEach((rgb, i) => {
      const input = swatches.children[i];
      if (document.activeElement !== input) input.value = toHex(rgb);
    });

    $(".pal-adaptive").checked = p.adaptive;
    const userPreset = p.mode !== SCENE && p.presets.some((x) => x.name === p.preset && !x.builtin);
    $(".pal-reset").disabled = !p.modified;
    $(".pal-delete").disabled = !userPreset;
    // Почему выбрано: где сейчас музыка и какие пресеты к ней ближе всего.
    const mood = p.mood.map((v, i) => `${p.mood_labels[i]} ${v.toFixed(2)}`).join(" · ");
    const ranking = p.ranking.map(([name, d]) => `${name} ${d.toFixed(2)}`).join(" · ");
    $(".pal-why").textContent = auto ? `Музыка: ${mood}  →  ближе всего: ${ranking}` : `Музыка: ${mood}`;

    const examples = p.examples[p.current] || 0;
    $(".pal-learn").textContent = `«${p.current}» подходит к этой музыке`;
    $(".pal-forget").textContent = `Забыть примеры (${examples})`;
    $(".pal-forget").hidden = !examples;

    if (noteTimer) return;  // свежий ответ на «подходит» показываем несколько секунд
    if (p.modified) note(`«${p.preset}» изменён — можно сохранить как свой пресет или вернуть к исходному`);
    else if (auto && p.auto_reason) note(`Автовыбор: «${p.auto_current}» — ${p.auto_reason}`);
    else note("");
  }

  function setLut(value) {
    lut = value;
    draw();
  }

  $(".pal-preset").onchange = (event) => send({ type: "palette_select", name: event.target.value });
  $(".pal-adaptive").onchange = (event) => send({ type: "palette_adaptive", enabled: event.target.checked });
  $(".pal-reset").onclick = () => send({ type: "palette_reset" });
  $(".pal-learn").onclick = () => send({ type: "palette_learn" });
  $(".pal-forget").onclick = () => {
    if (state && confirm(`Забыть все примеры для «${state.current}»?`)) send({ type: "palette_forget", name: state.current });
  };
  $(".pal-delete").onclick = () => {
    if (state && confirm(`Удалить пресет «${state.preset}»?`)) send({ type: "palette_delete", name: state.preset });
  };
  $(".pal-save").onclick = () => {
    const builtin = state?.presets.find((x) => x.name === state.preset)?.builtin;
    const suggestion = state && state.mode !== SCENE && !builtin ? state.preset : "";
    const name = prompt("Название пресета:", suggestion);
    if (name && name.trim()) send({ type: "palette_save", name: name.trim() });
  };
  window.addEventListener("resize", draw);

  // Принимает сообщения ядра; возвращает true, если сообщение про палитру.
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
