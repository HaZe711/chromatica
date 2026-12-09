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
