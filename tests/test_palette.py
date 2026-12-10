import numpy as np

from chromatica.analysis.features import Features
from chromatica.analysis.dynamics import Dynamics
from chromatica.analysis.harmony import Harmony
from chromatica.palette import (
    DEFAULT_PRESET,
    LUT_SIZE,
    N_COLORS,
    PRESETS,
    SCENE,
    Palette,
    PaletteManager,
    adapt,
    parse_adapt,
    from_oklab,
    to_oklab,
)


def mood(**values) -> Features:
    f = Features.silent(64)
    for key, value in values.items():
        setattr(f, key, value)
    return f


def settle(manager: PaletteManager, f: Features | None = None) -> Palette:
    for _ in range(200):
        palette = manager.update(f or Features.silent(64), 1 / 30)
    return palette


def test_oklab_round_trip():
    rgb = np.random.default_rng(0).random((50, 3))
    assert np.allclose(from_oklab(to_oklab(rgb)), rgb, atol=1e-6)


def test_presets_are_well_formed():
    for name, colors in PRESETS.items():
        assert np.asarray(colors).shape == (N_COLORS, 3), name


def test_lut_passes_through_key_colors_and_wraps():
    palette = Palette.from_colors(PRESETS["Неон"])
    assert palette.lut.shape == (LUT_SIZE, 3)
    for k, color in enumerate(PRESETS["Неон"]):
        assert np.allclose(palette.sample(k / N_COLORS), color, atol=2e-3)
    assert np.allclose(palette.sample(0.0), palette.sample(1.0))
    assert palette.sample(np.linspace(0, 1, 10)).shape == (10, 3)


def warm_minus_cool(colors) -> float:
    """Насколько палитра тёплая: красного больше синего."""
    return float((colors[:, 0] - colors[:, 2]).mean())


def lightness(colors) -> float:
    return float(to_oklab(colors)[:, 0].mean())


def test_adapt_major_is_lighter_and_warmer_than_minor():
    colors = np.asarray(PRESETS["Радуга"], np.float32)
    major = adapt(colors, mood(harmony=Harmony(mood=1.0, key_confidence=1.0), energy=0.5, brightness=0.5))
    minor = adapt(colors, mood(harmony=Harmony(mood=0.0, key_confidence=1.0), energy=0.5, brightness=0.5))
    assert warm_minus_cool(major) > warm_minus_cool(minor) + 0.1
    assert lightness(major) > lightness(minor) + 0.05


def test_adapt_ignores_mode_when_key_is_unsure():
    colors = np.asarray(PRESETS["Радуга"], np.float32)
    unsure_major = adapt(colors, mood(harmony=Harmony(mood=1.0, key_confidence=0.0), energy=0.5, brightness=0.5))
    neutral = adapt(colors, mood(energy=0.5, brightness=0.5))
    assert np.allclose(unsure_major, neutral, atol=1e-4)


def test_adapt_breakdown_desaturates():
    colors = np.asarray(PRESETS["Неон"], np.float32)
    chroma = lambda c: np.hypot(to_oklab(c)[:, 1], to_oklab(c)[:, 2]).mean()
    calm = adapt(colors, mood(energy=0.5, dynamics=Dynamics(breakdown=1.0)))
    usual = adapt(colors, mood(energy=0.5))
    assert chroma(calm) < chroma(usual) * 0.75


def test_adapt_weights_per_axis():
    colors = np.asarray(PRESETS["Аврора"], np.float32)
    major = mood(harmony=Harmony(mood=1.0, key_confidence=1.0), energy=0.9, brightness=0.5)
    off = adapt(colors, major, {"light": 0.0, "warmth": 0.0, "saturation": 0.0})
    assert np.allclose(off, colors, atol=2e-3)
    no_warmth = adapt(colors, major, {"warmth": 0.0})
    assert warm_minus_cool(no_warmth) < warm_minus_cool(adapt(colors, major)) - 0.05


def test_parse_adapt():
    assert parse_adapt("0.6") == {"light": 0.6, "warmth": 0.6, "saturation": 0.6}
    assert parse_adapt("warmth=0, saturation=0.7, мусор=5") == {"light": 1.0, "warmth": 0.0, "saturation": 0.7}
    assert parse_adapt("2") == {"light": 1.0, "warmth": 1.0, "saturation": 1.0}


def test_adapt_bright_timbre_is_lighter_not_colder():
    colors = np.asarray(PRESETS["Радуга"], np.float32)
    ringing = adapt(colors, mood(brightness=1.0, energy=0.5))
    boomy = adapt(colors, mood(brightness=0.0, energy=0.5))
    assert lightness(ringing) > lightness(boomy) + 0.02
    assert warm_minus_cool(ringing) >= warm_minus_cool(boomy)


def test_adapt_neutral_mood_keeps_hue():
    colors = np.asarray(PRESETS["Неон"], np.float32)
    neutral = adapt(colors, mood(energy=0.5, brightness=0.5))
    hue = lambda c: np.arctan2(to_oklab(c)[:, 2], to_oklab(c)[:, 1])
    assert np.allclose(np.angle(np.exp(1j * (hue(neutral) - hue(colors)))), 0.0, atol=0.02)


def test_adapt_energy_controls_saturation():
    colors = np.asarray(PRESETS["Неон"], np.float32)
    chroma = lambda c: np.hypot(to_oklab(c)[:, 1], to_oklab(c)[:, 2]).mean()
    assert chroma(adapt(colors, mood(energy=1.0, brightness=0.5))) > chroma(adapt(colors, mood(energy=0.0, brightness=0.5))) * 1.3


def test_scene_mode_follows_scene_palette():
    manager = PaletteManager({"adaptive": False})  # точные цвета, без подстройки
    assert manager.mode == SCENE and PaletteManager().adaptive  # по умолчанию подстройка включена
    manager.set_scene_palette("Краски")
    assert np.allclose(settle(manager).colors, PRESETS["Краски"], atol=2e-3)
    manager.set_scene_palette("нет такой")
    assert manager.scene_palette == DEFAULT_PRESET


def test_edit_save_reset_delete():
    changes = []
    manager = PaletteManager(on_change=changes.append)
    manager.select("Лава")
    manager.set_color(0, [0.0, 0.0, 1.0])
    state = manager.state()
    assert state["modified"] and state["colors"][0] == [0.0, 0.0, 1.0]

    manager.reset()
    assert not manager.modified and np.allclose(manager.colors, PRESETS["Лава"])

    manager.set_color(1, [0.0, 1.0, 0.0])
    assert not manager.save("Лава")  # встроенные пресеты не перезаписываются
    assert manager.save("Моя")
    assert manager.preset == "Моя" and not manager.modified
    manager.set_color(1, [1.0, 1.0, 1.0])
    manager.reset()
    assert np.allclose(manager.colors[1], [0.0, 1.0, 0.0])

    manager.delete("Моя")
    assert "Моя" not in manager.user_presets and manager.preset == DEFAULT_PRESET
    assert changes and all(persist for persist in changes)


def test_editing_scene_palette_switches_to_preset():
    manager = PaletteManager()
    manager.set_scene_palette("Океан")
    manager.set_color(2, [1.0, 0.0, 0.0])
    assert manager.mode == "preset" and manager.preset == "Океан" and manager.modified


def test_settings_round_trip_and_bad_data():
    manager = PaletteManager()
    manager.select("Закат")
    manager.set_color(3, [0.5, 0.5, 0.5])
    manager.save("Серый закат")
    manager.set_adaptive(True)
    restored = PaletteManager(manager.to_settings())
    assert restored.preset == "Серый закат" and restored.adaptive
    assert np.allclose(restored.colors, manager.colors)

    broken = PaletteManager({"preset": "удалённый", "colors": [[1, 2]], "user_presets": {"x": "мусор"}})
    assert broken.preset == DEFAULT_PRESET and broken.user_presets == {}


def test_transition_is_gradual():
    manager = PaletteManager({"adaptive": False})  # точные цвета, без подстройки
    manager.select("Радуга")
    settle(manager)
    manager.select("Океан")
    first = manager.update(Features.silent(64), 1 / 60).colors
    assert not np.allclose(first, PRESETS["Океан"], atol=0.05)
    assert np.allclose(settle(manager).colors, PRESETS["Океан"], atol=2e-3)


# ---------- автовыбор ----------

from chromatica.palette import AUTO, PROFILES, ChangeDetector, palette_character, rank_presets  # noqa: E402


def test_preset_character():
    lava, _ = palette_character(PRESETS["Лава"])
    ocean, _ = palette_character(PRESETS["Океан"])
    assert lava > 0.6 and ocean < -0.4


def music(energy, punch, density, brightness):
    return np.array([energy, punch, density, brightness])


ELECTRONIC = music(0.85, 0.95, 0.6, 0.6)
ACOUSTIC = music(0.2, 0.05, 0.3, 0.3)
ROCK = music(0.75, 0.45, 0.85, 0.75)
AMBIENT = music(0.15, 0.0, 0.1, 0.6)


def best(mood_point, examples=None):
    anchors = {name: list(points) for name, points in PROFILES.items()}
    for name, extra in (examples or {}).items():
        anchors[name] += extra
    return rank_presets(anchors, mood_point)[0][1]


def test_profiles_match_music_types():
    assert best(ELECTRONIC) == "Неон"
    assert best(ACOUSTIC) == "Янтарь"
    assert best(ROCK) not in {"Аврора", "Океан"}
    assert best(AMBIENT) in {"Аврора", "Океан"}


def test_every_builtin_preset_is_reachable():
    # У каждого пресета есть музыка, на которой он побеждает: его же профиль.
    for name, points in PROFILES.items():
        assert best(np.array(points[0])) == name, name


def test_example_overrides_builtin_profile():
    assert best(ROCK) != "Аврора"
    assert best(ROCK, {"Аврора": [list(ROCK)]}) == "Аврора"


def frame(level=0.0, bass=0.0, mid=0.0, high=0.0, **slow) -> Features:
    f = mood(**slow)
    f.level, f.bass, f.mid, f.high = level, bass, mid, high
    return f


def run_detector(detector, f, seconds, dt=1 / 30):
    events = []
    for _ in range(int(seconds / dt)):
        event = detector.update(f, dt)
        if event:
            events.append(event)
    return events


def test_detector_finds_new_track_and_new_section():
    detector = ChangeDetector()
    verse = frame(level=0.5, bass=0.3, mid=0.6, high=0.3)
    drop = frame(level=0.9, bass=0.9, mid=0.5, high=0.8)
    assert run_detector(detector, verse, 30) == []                 # ровная часть: тихо
    assert run_detector(detector, drop, 10) == ["section"]         # дроп — новая часть, один раз
    assert run_detector(detector, frame(level=0.0), 3) == []       # пауза между треками
    assert run_detector(detector, verse, 2) == ["track"]           # и новый трек после неё


def test_auto_mode_picks_switches_and_does_not_flicker():
    changes = []
    manager = PaletteManager(on_change=changes.append)
    manager.select(AUTO)
    warm = frame(level=0.6, bass=0.9, mid=0.4, high=0.1, energy=0.85, punch=0.95, density=0.6, brightness=0.6)
    cool = frame(level=0.6, bass=0.1, mid=0.4, high=0.9, energy=0.15, punch=0.0, density=0.1, brightness=0.6)

    for _ in range(30):
        manager.update(warm, 1 / 30)
    first = manager.auto_current
    assert first == "Неон"
    assert np.allclose(manager.base_colors(), PRESETS[first])

    # Характер сменился сразу после выбора: раньше минимального времени палитра не меняется.
    for _ in range(int(10 * 30)):
        manager.update(cool, 1 / 30)
    assert manager.auto_current == first

    # Спустя достаточное время постепенная проверка переключает на холодный пресет.
    for _ in range(int(40 * 30)):
        manager.update(cool, 1 / 30)
    assert manager.auto_current in {"Океан", "Аврора"} and manager.auto_reason

    # Правка цвета в автовыборе превращает текущий пресет в ручной.
    current = manager.auto_current
    manager.set_color(0, [1.0, 1.0, 1.0])
    assert manager.mode == "preset" and manager.preset == current and manager.modified


def test_candidates_limit_auto_choice_and_persist():
    manager = PaletteManager()
    manager.set_candidates(["Неон", "Синтвейв", "нет такого"])
    assert manager.auto_candidates == ["Неон", "Синтвейв"]
    manager.select(AUTO)
    manager.update(frame(level=0.6, energy=0.85, punch=0.9, density=0.6, brightness=0.6), 1 / 30)
    assert manager.auto_current in {"Неон", "Синтвейв"}
    manager.set_candidates([])  # пустой список игнорируется
    restored = PaletteManager(manager.to_settings())
    assert restored.mode == AUTO and restored.auto_candidates == ["Неон", "Синтвейв"]


def test_learn_from_current_music():
    manager = PaletteManager()
    manager.select("Аврора")
    rock = frame(level=0.8, energy=0.75, punch=0.45, density=0.85, brightness=0.75)
    for _ in range(3 * 30):
        manager.update(rock, 1 / 30)
    ok, message = manager.learn()
    assert not ok and "Мало звука" in message  # 3 секунды — маловато

    for _ in range(12 * 30):
        manager.update(rock, 1 / 30)
    ok, message = manager.learn()
    assert ok and manager.examples["Аврора"] == [[0.75, 0.45, 0.85, 0.75]]

    # Теперь на такой музыке автовыбор берёт «Аврору».
    manager.select(AUTO)
    manager.update(rock, 1 / 30)
    assert manager.auto_current == "Аврора"
    assert manager.state()["ranking"][0][0] == "Аврора"

    # Примеры сохраняются и забываются.
    restored = PaletteManager(manager.to_settings())
    assert restored.examples == manager.examples
    restored.forget("Аврора")
    assert "Аврора" not in restored.examples


def test_silence_is_not_learned():
    manager = PaletteManager()
    for _ in range(20 * 30):
        manager.update(frame(level=0.0, energy=0.3), 1 / 30)
    assert not manager.learn()[0]


def test_per_scene_candidates_and_custom_palette_auto_inclusion():
    manager = PaletteManager()
    manager.set_scene_palette("Океан", scene="ripples", defaults=["Океан", "Полночь", "Аврора"])
    assert manager.active_candidates() == ["Океан", "Полночь", "Аврора"]

    # Автовыбор ограничен пулом сцены и не выбирает «Лаву» даже на роке.
    manager.select(AUTO)
    rock = frame(level=0.8, energy=0.85, punch=0.75, density=0.55, brightness=0.20)
    manager.update(rock, 1 / 30)
    assert manager.auto_current in {"Океан", "Полночь", "Аврора"}

    # Новая кастомная палитра сразу добавляется в пул текущей сцены.
    manager.set_color(0, [0.1, 0.2, 0.9])
    assert manager.save("Моя ночь")
    assert "Моя ночь" in manager.active_candidates()
    assert manager.state()["scene_custom_candidates"] is True

    # Персональный список сохраняется и восстанавливается из настроек.
    restored = PaletteManager(manager.to_settings())
    restored.set_scene_palette("Океан", scene="ripples", defaults=["Океан", "Полночь", "Аврора"])
    assert "Моя ночь" in restored.active_candidates()

    # Сброс возвращает дефолт сцены.
    restored.reset_scene_candidates()
    assert restored.active_candidates() == ["Океан", "Полночь", "Аврора"]
    assert restored.state()["scene_custom_candidates"] is False


OWN = {"Сияние": [[0.0, 0.1, 0.2], [0.0, 0.5, 0.4], [0.2, 0.9, 0.5], [0.6, 0.3, 0.9], [0.9, 0.2, 0.6], [0.1, 0.2, 0.3]]}


def test_scene_own_palettes_live_only_in_their_scene():
    manager = PaletteManager()
    manager.set_scene_palette("Сияние", scene="aurora", defaults=["Океан"], own=OWN)
    assert manager.scene_palette == "Сияние"
    assert np.allclose(manager.base_colors(), OWN["Сияние"])
    names = [p["name"] for p in manager.state()["presets"]]
    assert names[0] == "Сияние" and manager.state()["presets"][0]["scope"] == "scene"
    assert manager.active_candidates() == ["Сияние", "Океан"]
    assert not manager.save("Сияние")  # имя занято палитрой сцены

    manager.set_scene_palette("Океан", scene="ripples", defaults=[], own={})
    assert "Сияние" not in [p["name"] for p in manager.state()["presets"]]
    manager.select("Сияние")  # в чужой сцене её нет
    assert manager.mode == SCENE


def test_each_scene_remembers_its_choice():
    manager = PaletteManager()
    manager.set_scene_palette("Океан", scene="ripples")
    manager.select("Лава")
    manager.set_scene_palette("Медь и чернила", scene="ink")
    assert manager.mode == SCENE  # новая сцена — своя родная палитра
    manager.select("Неон")
    manager.set_color(0, [1.0, 1.0, 1.0])

    manager.set_scene_palette("Океан", scene="ripples")
    assert manager.mode == "preset" and manager.preset == "Лава" and not manager.modified

    restored = PaletteManager(manager.to_settings())
    restored.set_scene_palette("Медь и чернила", scene="ink")
    assert restored.preset == "Неон" and restored.modified and np.allclose(restored.colors[0], [1.0, 1.0, 1.0])


def test_scene_only_custom_palette():
    manager = PaletteManager()
    manager.set_scene_palette("Медь и чернила", scene="ink")
    manager.set_color(0, [0.9, 0.1, 0.1])
    assert manager.save("Красные чернила", scene_only=True)
    preset = next(p for p in manager.state()["presets"] if p["name"] == "Красные чернила")
    assert preset["scope"] == "scene_user" and not preset["builtin"]
    assert "Красные чернила" not in manager.user_presets

    manager.set_scene_palette("Океан", scene="ripples")
    assert "Красные чернила" not in [p["name"] for p in manager.state()["presets"]]

    restored = PaletteManager(manager.to_settings())
    restored.set_scene_palette("Медь и чернила", scene="ink")
    assert restored.preset == "Красные чернила"
    restored.delete("Красные чернила")
    assert restored.scene_presets == {} and restored.mode == "preset" and restored.preset == DEFAULT_PRESET


def test_bad_scene_settings_are_ignored():
    manager = PaletteManager({"scene_presets": {"ink": {"x": "мусор"}, 5: {}}, "scene_choices": {"ink": "мусор"}})
    assert manager.scene_presets == {}
    manager.set_scene_palette("Океан", scene="ink")
    assert manager.mode == SCENE


# ---------- колорскрипт по частям трека ----------

from chromatica.analysis.clock import ClockState  # noqa: E402
from chromatica.analysis.events import Event  # noqa: E402
from chromatica.palette import palette_contrast  # noqa: E402


def _part_frame(
    *, beat: int, part_start: int, section: int, bpm: float = 120.0,
    level: float = 0.7, events: tuple[Event, ...] = (), **slow,
) -> Features:
    f = frame(level=level, bass=0.5, mid=0.5, high=0.5, **slow)
    f.clock = ClockState(
        bpm=bpm, confidence=0.8, beat=beat, bar=beat // 4, bar_beat=beat % 4,
        section=section, part_start=part_start, part_confidence=0.8 if part_start > 0 else 0.0,
    )
    f.events = events
    return f


def test_palette_contrast_orders_opposite_and_same():
    assert palette_contrast(PRESETS["Лава"], PRESETS["Лава"]) == 0.0
    assert palette_contrast(PRESETS["Лава"], PRESETS["Океан"]) > 0.7
    assert palette_contrast(PRESETS["Лава"], PRESETS["Океан"]) > palette_contrast(PRESETS["Лава"], PRESETS["Гранат"])


def test_colorscript_waits_for_real_audio_after_silent_start():
    manager = PaletteManager()
    manager.select(AUTO)
    # Старт в тишине не должен навсегда фиксировать «Океан».
    for _ in range(30):
        manager.update(Features.silent(64), 1 / 30)
    assert manager._auto_needs_pick is True

    # Приходит энергичная электроника: через START_SETTLE (3с) выбирается «Неон».
    edm = frame(level=0.8, bass=0.8, mid=0.5, high=0.6, energy=0.85, punch=0.9, density=0.6, brightness=0.6)
    for _ in range(int(4 * 30)):
        manager.update(edm, 1 / 30)
    assert manager.auto_current == "Неон"


def test_colorscript_contrasts_chapters_and_recalls_returning_section():
    manager = PaletteManager()
    manager.set_scene_palette("Краски", scene="paint", defaults=["Лава", "Краски", "Полночь", "Океан", "Гранат"])
    manager.select(AUTO)
    # Настроение, при котором «Лава» #1, но «Краски» и «Полночь» рядом (в пределах CHAPTER_TOLERANCE).
    groove = dict(energy=0.62, punch=0.45, density=0.68, brightness=0.58)
    for i in range(60):
        manager.update(_part_frame(beat=i // 15, part_start=0, section=0, **groove), 1 / 30)
    verse_a = manager.auto_current
    assert verse_a in {"Лава", "Краски", "Гранат"}

    # Ждём AUTO_DWELL_CS, чтобы на припеве разрешилась смена главы.
    for i in range(int(20 * 30)):
        manager.update(_part_frame(beat=4 + i // 15, part_start=0, section=0, **groove), 1 / 30)

    # Припев B: подтверждённая уверенная граница на доле 44.
    ev_b = (Event(1, 22.0, "part", 0.85, {"status": "confirmed", "beat": 44, "label": 1}),)
    manager.update(_part_frame(beat=48, part_start=44, section=1, events=ev_b, **groove), 1 / 30)
    # Ждём 8 долей от границы (beat 52) — _resolve_last() завершён.
    for b in range(49, 53):
        manager.update(_part_frame(beat=b, part_start=44, section=1, **groove), 0.5)
    chorus_b = manager.auto_current
    assert chorus_b != verse_a, "новая глава должна контрастировать с предыдущей"
    assert "новая часть (B)" in manager.auto_reason

    # Ждём выдержку и возвращаемся в часть A (label=0).
    for i in range(int(20 * 30)):
        manager.update(_part_frame(beat=53 + i // 15, part_start=44, section=1, **groove), 1 / 30)
    ev_a = (Event(2, 44.0, "part", 0.78, {"status": "confirmed", "beat": 94, "label": 0}),)
    manager.update(_part_frame(beat=98, part_start=94, section=0, events=ev_a, **groove), 1 / 30)
    for b in range(99, 103):
        manager.update(_part_frame(beat=b, part_start=94, section=0, **groove), 0.5)
    assert manager.auto_current == verse_a
    assert "вернулась часть (A)" in manager.auto_reason


def test_colorscript_ignores_low_confidence_and_retracted_boundaries():
    manager = PaletteManager()
    manager.set_scene_palette("Краски", scene="paint", defaults=["Лава", "Краски", "Полночь", "Океан"])
    manager.select(AUTO)
    groove = dict(energy=0.62, punch=0.45, density=0.68, brightness=0.58)
    for i in range(int(22 * 30)):
        manager.update(_part_frame(beat=i // 15, part_start=0, section=0, **groove), 1 / 30)
    initial = manager.auto_current

    # Низкоуверенная граница игнорируется.
    weak = (Event(1, 22.0, "part", 0.15, {"status": "confirmed", "beat": 44, "label": 1}),)
    for b in range(48, 56):
        manager.update(_part_frame(beat=b, part_start=44, section=1, events=weak if b == 48 else (), **groove), 0.5)
    assert manager.auto_current == initial

    # Уверенная граница, откаченная _resolve_last() (part_start вернулся назад), тоже игнорируется.
    retracted = (Event(2, 26.0, "part", 0.92, {"status": "confirmed", "beat": 60, "label": 2}),)
    manager.update(_part_frame(beat=64, part_start=60, section=2, events=retracted, **groove), 0.5)
    manager.update(_part_frame(beat=65, part_start=0, section=0, **groove), 0.5)  # откат!
    for b in range(66, 72):
        manager.update(_part_frame(beat=b, part_start=0, section=0, **groove), 0.5)
    assert manager.auto_current == initial


def test_colorscript_detects_gapless_new_track_and_ignores_octave_bpm_glitch():
    manager = PaletteManager()
    manager.set_scene_palette("Краски", scene="paint", defaults=["Лава", "Краски", "Полночь", "Океан", "Неон"])
    manager.select(AUTO)
    track1 = dict(energy=0.80, punch=0.85, density=0.60, brightness=0.60)
    # 26 секунд первого трека в 100 BPM — копим опорный темп и характер.
    for i in range(int(26 * 30)):
        manager.update(_part_frame(beat=i // 18, part_start=0, section=0, bpm=100.0, **track1), 1 / 30)
    assert manager.auto_current == "Неон"

    # Октавный скачок 100 → 200 BPM НЕ должен сбрасывать трек как «новый трек».
    ev_oct = (Event(1, 26.0, "part", 0.80, {"status": "confirmed", "beat": 45, "label": 1}),)
    manager.update(_part_frame(beat=49, part_start=45, section=1, bpm=200.0, events=ev_oct, **track1), 0.5)
    for b in range(50, 55):
        manager.update(_part_frame(beat=b, part_start=45, section=1, bpm=200.0, **track1), 0.5)
    assert manager.auto_reason != "новый трек"

    # Настоящий стык нового трека без паузы: 100 → 134 BPM + спокойный эмбиент, даже ДО окончания dwell!
    track2 = dict(energy=0.20, punch=0.10, density=0.20, brightness=0.70)
    ev_gapless = (Event(2, 29.0, "part", 0.90, {"status": "confirmed", "beat": 58, "label": 2}),)
    manager.update(_part_frame(beat=62, part_start=58, section=2, bpm=134.0, events=ev_gapless, **track2), 0.5)
    for b in range(63, 68):
        manager.update(_part_frame(beat=b, part_start=58, section=2, bpm=134.0, **track2), 0.5)
    assert manager.auto_current == "Океан"
    assert manager.auto_reason == "новый трек"
    assert manager.state()["section_chapter"] == "A"


def test_colorscript_sustained_bpm_shift_resets_gapless_track_without_part_event():
    manager = PaletteManager()
    manager.set_scene_palette("Краски", scene="paint", defaults=["Лава", "Краски", "Полночь", "Океан", "Неон"])
    manager.select(AUTO)
    t1 = dict(energy=0.80, punch=0.85, density=0.60, brightness=0.60)
    for i in range(int(26 * 30)):
        manager.update(_part_frame(beat=i // 18, part_start=0, section=0, bpm=124.0, **t1), 1 / 30)
    assert manager.auto_current == "Неон"

    # Новый трек в 96 BPM приклеился без паузы и даже без part-события: 4.5 с нового темпа сбрасывают трек.
    t2 = dict(energy=0.20, punch=0.10, density=0.20, brightness=0.70)
    for i in range(int(4.5 * 30)):
        manager.update(_part_frame(beat=50 + i // 20, part_start=0, section=0, bpm=96.0, **t2), 1 / 30)
    assert manager.auto_current == "Океан"
    assert manager.auto_reason == "новый трек"


def test_colorscript_fixed_mode_grades_by_music_delta_and_settings():
    from chromatica.palette import MusicalPortrait, compute_chapter_grade

    calm_minor_a = MusicalPortrait(energy=0.25, brightness=0.35, valence=-0.30, pitch_h=0.35, pitch_w=0.8)
    bright_major_b = MusicalPortrait(energy=0.75, brightness=0.70, valence=0.35, pitch_h=0.75, pitch_w=0.8)
    dark_bridge = MusicalPortrait(energy=0.15, brightness=0.20, valence=-0.40, pitch_h=0.20, pitch_w=0.8)

    # Возврат в домашнюю главу A — чистый ноль.
    assert compute_chapter_grade(bright_major_b, calm_minor_a, chapter=0) == (0.0, 0.0, 0.0)

    # Припев энергичнее, мажорнее и выше по мелодии, чем A → светлее, теплее, сочнее.
    g_up = compute_chapter_grade(bright_major_b, calm_minor_a, chapter=1)
    assert g_up[0] > 0.05 and g_up[1] > 0.25 and g_up[2] > 0.10

    # Мрачный тихий бридж после бодрого мажора → прохладнее, глубже и спокойнее (даже для главы B!).
    g_down = compute_chapter_grade(dark_bridge, bright_major_b, chapter=1)
    assert g_down[0] < -0.05 and g_down[1] < -0.25 and g_down[2] < -0.10

    # Проверка применения в adapt(): теплота/светлота следуют за знаком грейдинга, а adapt=0 всё блокирует.
    colors = np.asarray(PRESETS["Краски"], np.float32)
    f = mood(energy=0.5, brightness=0.5)
    home_rgb = adapt(colors, f, chapter_grade=(0.0, 0.0, 0.0))
    up_rgb = adapt(colors, f, chapter_grade=g_up)
    down_rgb = adapt(colors, f, chapter_grade=g_down)
    assert warm_minus_cool(up_rgb) > warm_minus_cool(home_rgb) + 0.03
    assert warm_minus_cool(down_rgb) < warm_minus_cool(home_rgb) - 0.03
    assert lightness(up_rgb) > lightness(down_rgb) + 0.04
    assert np.allclose(adapt(colors, f, {"light": 0.0, "warmth": 0.0, "saturation": 0.0}, chapter_grade=g_up), colors, atol=2e-3)

    # Параметры колорскрипта валидируются, ограничиваются и сохраняются в настройках.
    manager = PaletteManager({"adaptive": True})
    manager.set_colorscript(False, sensitivity=1.5, dwell=2.0, contrast=-0.2)
    state = manager.state()
    assert state["colorscript"] is False
    assert state["cs_sensitivity"] == 1.0
    assert state["cs_dwell"] == 5.0
    assert state["cs_contrast"] == 0.0

    manager.set_colorscript(True, sensitivity=0.85, dwell=12.0, contrast=0.8)
    restored = PaletteManager(manager.to_settings())
    assert restored.colorscript is True
    assert restored.cs_sensitivity == 0.85
    assert restored.cs_dwell == 12.0
    assert restored.cs_contrast == 0.8


def test_colorscript_sensitivity_and_dwell_control_switches():
    manager = PaletteManager()
    manager.set_scene_palette("Краски", scene="paint", defaults=["Лава", "Краски", "Полночь", "Океан"])
    manager.select(AUTO)
    # Низкая чувствительность (0.0 → порог 0.78) и короткая выдержка (6 с).
    manager.set_colorscript(True, sensitivity=0.0, dwell=6.0, contrast=0.8)
    groove = dict(energy=0.62, punch=0.45, density=0.68, brightness=0.58)
    for i in range(int(8 * 30)):
        manager.update(_part_frame(beat=i // 15, part_start=0, section=0, **groove), 1 / 30)
    first = manager.auto_current

    # Граница с conf=0.55 при sensitivity=0.0 игнорируется.
    mid_ev = (Event(1, 8.0, "part", 0.55, {"status": "confirmed", "beat": 16, "label": 1}),)
    for b in range(20, 26):
        manager.update(_part_frame(beat=b, part_start=16, section=1, events=mid_ev if b == 20 else (), **groove), 0.5)
    assert manager.auto_current == first

    # Повышаем чувствительность (0.8 → порог 0.30): граница с conf=0.55 срабатывает уже через 6 с выдержки!
    manager.set_colorscript(sensitivity=0.8)
    ev2 = (Event(2, 12.0, "part", 0.55, {"status": "confirmed", "beat": 30, "label": 2}),)
    for b in range(34, 40):
        manager.update(_part_frame(beat=b, part_start=30, section=2, events=ev2 if b == 34 else (), **groove), 0.5)
    assert manager.auto_current != first


# ---------- свободный режим и вкусовой калибратор ----------

from chromatica.palette import FREE, parse_free_palette, infer_scene_spec, generate_palette  # noqa: E402
from chromatica.palette_gen import FreePaletteSpec, guard_color  # noqa: E402


def test_parse_free_palette_and_infer_scene_specs():
    parsed = parse_free_palette("style=pigment, light=0.14..0.92, chroma=0.05..0.17, hues=140..340, мусор=1")
    assert parsed == {"style": "pigment", "light": [0.14, 0.92], "chroma": [0.05, 0.17], "hues": [140.0, 340.0]}

    # Автовывод сам различает сцены-материалы (Краски → pigment) и сцены-свечения (Неон/Аврора → glow).
    paint_spec = infer_scene_spec(PRESETS["Краски"])
    assert paint_spec.style == "pigment" and paint_spec.light[0] <= 0.28

    nebula_spec = infer_scene_spec(PRESETS["Радуга"])
    assert nebula_spec.style == "glow" and nebula_spec.light[0] >= 0.40

    # У сцены с warmth=0 (как «Аврора») автоматически выводится её родной сектор оттенков.
    aurora_spec = infer_scene_spec(PRESETS["Аврора"], adapt_weights={"warmth": 0.0, "light": 0.7})
    assert aurora_spec.style == "glow" and aurora_spec.hues is not None


def test_free_generator_avoids_swamp_and_respects_scene_slot():
    # Проверка охранника болотно-оливкового сектора (OKLab ~112° на средней светлоте).
    l_g, c_g, h_g = guard_color(0.55, 0.11, 112.0)
    assert not (95.0 <= h_g <= 132.0 and l_g < 0.72), (l_g, c_g, h_g)

    # Слот пигментной сцены: тёмный якорь 0 и светлый пик 3, без «молока».
    pigment = FreePaletteSpec(style="pigment", light=(0.14, 0.92), chroma=(0.05, 0.17))
    cols_p, _ = generate_palette(
        energy=0.6, punch=0.5, density=0.6, brightness=0.5, valence=0.2,
        pitch_h=0.5, pitch_w=0.5, chord_hue=0.3, spec=pigment,
    )
    lab_p = to_oklab(cols_p)
    assert lab_p[0, 0] < 0.30 and lab_p[3, 0] > 0.75

    # Слот с ограничением оттенков (холодная Аврора 140°..330°): все хроматические цвета внутри сектора.
    cool = FreePaletteSpec(style="glow", light=(0.48, 0.88), chroma=(0.10, 0.22), hues=(140.0, 330.0))
    for var in range(6):
        cols_c, _ = generate_palette(
            energy=0.8, punch=0.7, density=0.7, brightness=0.8, valence=0.45,
            pitch_h=0.8, pitch_w=0.9, chord_hue=0.1 * var, spec=cool, variation=var,
        )
        lab_c = to_oklab(cols_c)
        assert float(lab_c[:, 0].min()) >= 0.42
        hues = np.degrees(np.arctan2(lab_c[:, 2], lab_c[:, 1])) % 360.0
        for h in hues:
            assert 135.0 <= h <= 335.0, f"оттенок {h:.1f}° вышел за сектор 140..330"


def test_free_mode_chapters_recall_regenerate_and_taste_calibrator():
    manager = PaletteManager()
    manager.set_scene_palette(
        "Краски", scene="paint",
        free_spec={"style": "pigment", "light": [0.14, 0.92], "chroma": [0.05, 0.17]},
    )
    manager.select(FREE)
    # 20 секунд спокойного минора (глава A) — копится история для learn() и проходит dwell.
    calm = dict(energy=0.25, punch=0.15, density=0.25, brightness=0.35)
    for i in range(int(20 * 30)):
        f = _part_frame(beat=i // 15, part_start=0, section=0, **calm)
        f.harmony = Harmony(chord="Am", mood=0.2, key_confidence=0.9)
        manager.update(f, 1 / 30)
    cols_a = manager.base_colors().copy()
    assert cols_a.shape == (N_COLORS, 3)

    # Припев B: генерируется заметно контрастная палитра.
    ev_b = (Event(1, 20.0, "part", 0.85, {"status": "confirmed", "beat": 40, "label": 1}),)
    chorus = dict(energy=0.80, punch=0.75, density=0.75, brightness=0.75)
    for b in range(44, 50):
        f = _part_frame(beat=b, part_start=40, section=1, events=ev_b if b == 44 else (), **chorus)
        f.harmony = Harmony(chord="G", mood=0.85, key_confidence=0.9)
        manager.update(f, 0.5)
    cols_b = manager.base_colors().copy()
    assert palette_contrast(cols_a, cols_b) > 0.25
    assert "новая часть (B)" in manager.free_reason

    # Возврат в часть A возвращает сгенерированные цвета A.
    for i in range(int(20 * 30)):
        f = _part_frame(beat=50 + i // 15, part_start=40, section=1, **chorus)
        manager.update(f, 1 / 30)
    ev_a = (Event(2, 43.0, "part", 0.85, {"status": "confirmed", "beat": 90, "label": 0}),)
    for b in range(94, 100):
        f = _part_frame(beat=b, part_start=90, section=0, events=ev_a if b == 94 else (), **calm)
        manager.update(f, 0.5)
    assert np.allclose(manager.base_colors(), cols_a, atol=1e-4)
    assert "вернулась часть (A)" in manager.free_reason

    # Кнопка 🎲 (regenerate) создаёт свежую вариацию.
    manager.regenerate()
    cols_var = manager.base_colors().copy()
    assert not np.allclose(cols_var, cols_a, atol=0.05)

    # Калибратор вкуса: 10 секунд спокойного минора + запоминаем тёплую «Лаву» на сцене paint.
    for i in range(int(10 * 30)):
        f = _part_frame(beat=100 + i // 15, part_start=90, section=0, **calm)
        f.harmony = Harmony(chord="Am", mood=0.2, key_confidence=0.9)
        manager.update(f, 1 / 30)
    manager.select("Лава")
    ok, _ = manager.learn()
    assert ok and manager.state()["taste_count"] == 1
    assert manager.taste_examples[-1]["scene"] == "paint"

    # На похожей музыке в FREE режиме генератор притягивается к тёплому вкусу, не ломая слот сцены.
    base_warm, _ = generate_palette(
        energy=0.25, punch=0.15, density=0.25, brightness=0.35, valence=-0.3,
        pitch_h=0.5, pitch_w=0.0, chord_hue=0.6, spec=manager.scene_free_spec,
        taste_examples=[], scene_name="paint",
    )
    pulled_warm, _ = generate_palette(
        energy=0.25, punch=0.15, density=0.25, brightness=0.35, valence=-0.3,
        pitch_h=0.5, pitch_w=0.0, chord_hue=0.6, spec=manager.scene_free_spec,
        taste_examples=manager.taste_examples * 3, scene_name="paint",
    )
    assert warm_minus_cool(pulled_warm) > warm_minus_cool(base_warm) + 0.08

    # Вкусовые примеры сохраняются в settings и очищаются через forget(FREE).
    restored = PaletteManager(manager.to_settings())
    assert len(restored.taste_examples) == 1
    restored.set_scene_palette("Краски", scene="paint")
    restored.forget(FREE)
    assert restored.taste_examples == []


def test_taste_profile_dislike_repels_free_and_auto_and_resolves_conflicts_with_undo():
    from chromatica.palette import AUTO
    from chromatica.palette_gen import oklab_palette_distance, scene_taste_score

    manager = PaletteManager()
    manager.set_scene_palette(
        "Краски", scene="paint",
        free_spec={"style": "pigment", "light": [0.14, 0.92], "chroma": [0.05, 0.17]},
    )
    manager.select(FREE)
    calm = dict(energy=0.25, punch=0.15, density=0.25, brightness=0.35)
    for i in range(int(6 * 30)):
        f = _part_frame(beat=i // 15, part_start=0, section=0, **calm)
        f.harmony = Harmony(chord="Am", mood=0.2, key_confidence=0.9)
        manager.update(f, 1 / 30)

    # 1. Дизлайк в FREE мгновенно уводит палитру прочь от не понравившихся цветов.
    disliked_cols = manager.base_colors().copy()
    res = manager.react(-1, scene_auto=False)
    assert res["ok"] and not res["switch_scene"] and res["undo_id"] > 0
    new_cols = manager.base_colors().copy()
    assert oklab_palette_distance(disliked_cols, new_cols) > 0.22
    assert manager.state()["taste_dislikes"] == 1
    assert manager.state()["taste_likes"] == 0

    # Генерация на похожей музыке впредь обходит зону отталкивания дизлайка.
    regen_cols, _ = generate_palette(
        energy=0.25, punch=0.15, density=0.25, brightness=0.35, valence=-0.3,
        pitch_h=0.5, pitch_w=0.0, chord_hue=0.25, spec=manager.scene_free_spec,
        taste_examples=manager.taste_examples, scene_name="paint",
    )
    assert oklab_palette_distance(disliked_cols, regen_cols) > 0.18

    # 2. Undo полностью возвращает прежние цвета и память вкуса.
    ok, _ = manager.undo_taste(res["undo_id"])
    assert ok
    assert np.allclose(manager.base_colors(), disliked_cols, atol=1e-4)
    assert manager.taste_examples == []

    # 3. Конфликт вкусов: лайк, затем дизлайк похожих цветов на той же музыке гасит старый лайк.
    res_like = manager.react(1, scene_auto=False)
    assert res_like["ok"] and manager.state()["taste_likes"] == 1
    res_dis = manager.react(-1, scene_auto=False)
    assert res_dis["ok"]
    assert manager.state()["taste_likes"] == 0
    assert manager.state()["taste_dislikes"] == 1

    # 4. Дизлайк без автосмены сцен не штрафует рейтинг сцены, а с автосменой — штрафует.
    fp = np.array([0.25, 0.15, 0.25, 0.35, 0.2, 0.5], np.float64)
    assert scene_taste_score("paint", fp, manager.taste_examples) == 0.0
    res_auto_dis = manager.react(-1, scene_auto=True)
    assert res_auto_dis["ok"] and res_auto_dis["switch_scene"]
    assert scene_taste_score("paint", fp, manager.taste_examples) < -0.4

    # 5. В AUTO дизлайк сразу переключает на другой пресет и штрафует дизлайкнутый в рейтинге.
    manager.clear_taste("all")
    manager.select(AUTO)
    for i in range(int(6 * 30)):
        f = _part_frame(beat=i // 15, part_start=0, section=0, **calm)
        f.harmony = Harmony(chord="Am", mood=0.2, key_confidence=0.9)
        manager.update(f, 1 / 30)
    first_auto = manager.auto_current
    res_auto = manager.react(-1, scene_auto=False)
    assert res_auto["ok"] and manager.auto_current != first_auto
    # Сброс и сохранение через settings сохраняют знак и контекст.
    restored = PaletteManager(manager.to_settings())
    assert restored.taste_examples[-1]["sign"] == -1
    assert restored.taste_examples[-1]["preset"] == first_auto
    restored.clear_taste("all")
    assert restored.taste_examples == []


