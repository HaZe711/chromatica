import numpy as np
import pytest

from chromatica.analysis.features import Features
from chromatica.effects.base import hsv_to_rgb, mirror
from chromatica.effects.strip import EFFECTS
from chromatica.renderer import to_bytes


def loud(count: int) -> Features:
    spectrum = np.linspace(1.0, 0.2, 64).astype(np.float32)
    return Features(1.0, spectrum, 0.9, 0.6, 0.4, 0.8, 0.5, 1.0, count, count)


@pytest.mark.parametrize("name", sorted(EFFECTS))
@pytest.mark.parametrize("n_leds", [1, 59, 60, 300])
def test_effect_frames_are_valid(name, n_leds):
    effect = EFFECTS[name](n_leds)
    for i in range(30):
        frame = effect.render(loud(i // 10), 1 / 60)
        assert frame.shape == (n_leds, 3)
        assert frame.dtype == np.float32
        assert np.all((frame >= 0.0) & (frame <= 1.0))
    assert frame.max() > 0.1  # на громкой музыке лента светится


@pytest.mark.parametrize("name", sorted(EFFECTS))
def test_effect_fades_out_in_silence(name):
    effect = EFFECTS[name](60)
    for _ in range(30):
        effect.render(loud(1), 1 / 60)
    for _ in range(600):
        frame = effect.render(Features.silent(64), 1 / 60)
    assert to_bytes(frame, gamma=2.2) == bytes(180)


def test_mirror_puts_first_element_in_center():
    half = np.arange(3)
    assert mirror(half, 6).tolist() == [2, 1, 0, 0, 1, 2]
    assert mirror(half, 5).tolist() == [2, 1, 0, 1, 2]


def test_hsv_primaries():
    rgb = hsv_to_rgb(np.array([0.0, 1 / 3, 2 / 3]), 1.0, 1.0)
    assert np.allclose(rgb, np.eye(3), atol=1e-6)
