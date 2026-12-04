from dataclasses import replace

import numpy as np
import pytest

from chromatica.analysis.features import Features
from chromatica.effects.base import hsv_to_rgb, mirror
from chromatica.effects.strip import EFFECTS as ALL_EFFECTS
from chromatica.palette import PRESETS, Palette
from chromatica.renderer import to_bytes

EFFECTS = {name: cls for name, cls in ALL_EFFECTS.items() if not cls.service}  # светомузыка, без служебных

RAINBOW = Palette.from_colors(PRESETS["Радуга"])


@pytest.fixture(autouse=True)
def fresh_director(monkeypatch):
    """Режиссёр один на приложение: каждому тесту — свой, чтобы тесты не зависели друг от друга."""
    import chromatica.effects.space as space
    from chromatica.director.director import Director

    monkeypatch.setattr(space, "DIRECTOR", Director(seed=0))


def loud(count: int) -> Features:
    spectrum = np.linspace(1.0, 0.2, 64).astype(np.float32)
    return Features(1.0, spectrum, 0.9, 0.6, 0.4, 0.8, 0.5, 1.0, count, count)


@pytest.mark.parametrize("name", sorted(EFFECTS))
@pytest.mark.parametrize("n_leds", [1, 59, 60, 300])
def test_effect_frames_are_valid(name, n_leds):
    effect = EFFECTS[name](n_leds)
    for i in range(30):
        frame = effect.render(loud(i // 10), 1 / 60, RAINBOW)
        assert frame.shape == (n_leds, 3)
        assert frame.dtype == np.float32
        assert np.all((frame >= 0.0) & (frame <= 1.0))
    # На громкой музыке лента светится; фоновые эффекты разгораются медленно, по задумке.
    assert frame.max() > (0.02 if EFFECTS[name].background else 0.1)


@pytest.mark.parametrize("name", sorted(n for n, cls in EFFECTS.items() if not cls.background))
def test_effect_fades_out_in_silence(name):
    effect = EFFECTS[name](60)
    for _ in range(30):
        effect.render(loud(1), 1 / 60, RAINBOW)
    for _ in range(600):
        frame = effect.render(Features.silent(64), 1 / 60, RAINBOW)
    assert to_bytes(frame, gamma=2.2) == bytes(180)


def test_mirror_puts_first_element_in_center():
    half = np.arange(3)
    assert mirror(half, 6).tolist() == [2, 1, 0, 0, 1, 2]
    assert mirror(half, 5).tolist() == [2, 1, 0, 1, 2]


def test_hsv_primaries():
    rgb = hsv_to_rgb(np.array([0.0, 1 / 3, 2 / 3]), 1.0, 1.0)
    assert np.allclose(rgb, np.eye(3), atol=1e-6)


@pytest.mark.parametrize("name", sorted(EFFECTS))
def test_effects_take_colors_from_palette(name):
    blue = Palette.from_colors([(0.0, 0.0, 1.0)] * 6)
    effect = EFFECTS[name](60)
    for i in range(30):
        frame = effect.render(loud(i // 10), 1 / 60, blue)
    lit = frame[frame.max(axis=1) > 0.05]
    # Синяя палитра: синий канал везде преобладает (красный и зелёный — только от белых вспышек).
    assert len(lit) and np.all(lit[:, 2] >= lit[:, 0] - 1e-6) and np.all(lit[:, 2] >= lit[:, 1] - 1e-6)


def test_color_scroll_stays_saturated_on_dense_tracks():
    effect = EFFECTS["scroll_color"](60)
    dense = loud(0)
    dense.bass = dense.mid = dense.high = 1.0  # все полосы на максимуме
    for _ in range(120):
        frame = EFFECTS["scroll"](60).render(dense, 1 / 60, RAINBOW)
        colorful = effect.render(dense, 1 / 60, RAINBOW)
    lit = colorful[colorful.max(axis=1) > 0.2]
    assert len(lit) and (lit.max(axis=1) - lit.min(axis=1)).mean() > 0.5  # не серо-белый
    plain = frame[frame.max(axis=1) > 0.2]
    assert (plain.max(axis=1) - plain.min(axis=1)).mean() < 0.3  # а обычный «Поток» белеет


def test_waves_launch_on_kicks_and_travel_outward():
    effect = EFFECTS["waves"](101)
    quiet = Features.silent(64)
    effect.render(quiet, 1 / 60, RAINBOW)
    kick = Features.silent(64)
    kick.kick_count, kick.kick = 1, 1.0
    effect.render(kick, 1 / 60, RAINBOW)
    peaks = []
    for _ in range(30):
        frame = effect.render(kick, 1 / 60, RAINBOW)  # счётчик не растёт: новых волн нет
        peaks.append(int(np.argmax(frame[50:].max(axis=1))))
    assert peaks[-1] > peaks[0]  # волна уходит от центра к краю


def test_sparkles_ignite_on_onsets():
    effect = EFFECTS["sparkles"](100)
    assert effect.render(Features.silent(64), 1 / 60, RAINBOW).max() == 0.0
    hit = Features.silent(64)
    hit.onset_count, hit.onset = 1, 1.0
    assert (effect.render(hit, 1 / 60, RAINBOW).max(axis=1) > 0.3).sum() >= 1


@pytest.mark.parametrize("name", sorted(n for n, cls in EFFECTS.items() if cls.background))
def test_background_effects_are_gentle(name):
    from chromatica.effects.strip import BACKGROUND_MAX

    effect = EFFECTS[name](60)
    quiet = Features.silent(64)
    frames = [effect.render(quiet, 1 / 60, RAINBOW) for _ in range(120)]
    assert frames[-1].max() > 0.0  # в тишине тихо светится
    for i in range(240):  # резкие удары и громкость на максимуме
        frames.append(effect.render(loud(i), 1 / 60, RAINBOW))
    stack = np.array(frames)
    assert stack.max() <= BACKGROUND_MAX + 1e-6
    # Ни одного резкого скачка: за кадр яркость светодиода меняется меньше чем на 3 %.
    assert np.abs(np.diff(stack, axis=0)).max() < 0.03


def test_metronome_flashes_on_predicted_beat():
    from chromatica.analysis.clock import ClockState

    effect = ALL_EFFECTS["metronome"](30)
    base = Features.silent(64)
    on_beat = effect.render(replace(base, clock=ClockState(bpm=120, confidence=1.0, phase=0.0, bar_beat=0)), 0.016, RAINBOW)
    between = effect.render(replace(base, clock=ClockState(bpm=120, confidence=1.0, phase=0.5, bar_beat=1)), 0.016, RAINBOW)
    unsure = effect.render(replace(base, clock=ClockState(bpm=120, confidence=0.0, phase=0.0)), 0.016, RAINBOW)
    assert on_beat.min() > 0.9 and between.max() < 0.05 and unsure.max() == 0.0
