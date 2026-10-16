"""Эффекты для одной ленты."""

from __future__ import annotations

import numpy as np

from chromatica.analysis.features import Features
from chromatica.effects.base import Effect, half_length, hsv_to_rgb, mirror, resample


class Spectrum(Effect):
    """Мел-спектр, отражённый от центра: басы посередине, верха по краям.

    Палитра медленно плывёт по кругу и подталкивается ударами бочки.
    """

    name = "spectrum"
    title = "Спектр"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._hue = 0.0
        self._kicks = 0

    def render(self, f: Features, dt: float) -> np.ndarray:
        half = half_length(self.n_leds)
        self._hue += dt * 0.02
        if f.kick_count != self._kicks:
            self._kicks = f.kick_count
            self._hue += 0.04
        values = resample(f.spectrum, half)
        hue = self._hue + np.linspace(0.0, 0.6, half)
        rgb = hsv_to_rgb(hue, 1.0 - 0.3 * values**4, values**1.3)
        return mirror(rgb, self.n_leds)


class Scroll(Effect):
    """Цвет текущего звука рождается в центре и уплывает к краям.

    Красный — бас, зелёный — середина, синий — верха. На ударах поток
    ускоряется, поэтому ритм виден как «волны».
    """

    name = "scroll"
    title = "Поток"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._trail = np.zeros((half_length(n_leds), 3), np.float32)
        self._carry = 0.0

    def render(self, f: Features, dt: float) -> np.ndarray:
        trail = self._trail
        speed = 30.0 + 220.0 * f.kick + 60.0 * f.level  # светодиодов в секунду
        self._carry += speed * dt
        steps = min(int(self._carry), len(trail))
        self._carry -= steps
        color = np.array([f.bass**2, f.mid**2 * 0.8, f.high**2], np.float32)
        color = np.clip(color + 0.5 * f.kick * f.bass, 0.0, 1.0)
        if steps:
            trail[steps:] = trail[:-steps].copy()
            trail[:steps] = color
        else:
            trail[0] = np.maximum(trail[0], color)
        trail *= np.exp(-dt / 2.0)
        return mirror(trail, self.n_leds)


class Energy(Effect):
    """Полоса от центра: длина по громкости, цвет по балансу баса и верхов,
    вспышка на каждый удар бочки."""

    name = "energy"
    title = "Энергия"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._hue = 0.0

    def render(self, f: Features, dt: float) -> np.ndarray:
        half = half_length(self.n_leds)
        self._hue += dt * (0.01 + 0.05 * f.high)
        length = f.level * half * (0.7 + 0.3 * f.bass)
        position = np.arange(half, dtype=np.float32)
        body = np.clip(length - position, 0.0, 1.0)  # мягкий край
        along = position / max(half - 1, 1)
        hue = self._hue + 0.35 * along * (0.5 + f.high)
        value = body * (0.35 + 0.65 * f.level) * (1.0 - 0.4 * along)
        rgb = hsv_to_rgb(hue, 1.0 - 0.6 * f.kick * (1.0 - along), value)
        rgb += (0.6 * f.kick * np.exp(-along * 6.0))[:, None]  # белая вспышка в центре
        return mirror(np.clip(rgb, 0.0, 1.0), self.n_leds)


EFFECTS: dict[str, type[Effect]] = {cls.name: cls for cls in (Scroll, Spectrum, Energy)}
