"""Базовый класс эффектов ленты и общие помощники."""

from __future__ import annotations

import numpy as np

from chromatica.analysis.features import Features
from chromatica.palette import Palette
from chromatica.room import Space


class Effect:
    """Эффект рисует кадр ленты: массив [n_leds, 3] float32 в диапазоне [0, 1].

    Значения перцептивные (до гамма-коррекции): 0.5 должно выглядеть как
    «половина яркости». Цвета берутся из общей палитры `palette.sample(t)`.
    """

    name = ""
    title = ""
    background = False  # фоновый: без вспышек, в тишине тихо светится, а не гаснет
    service = False  # служебный (настройка, проверка), а не светомузыка
    space: Space | None = None  # места светодиодов в комнате; ставит лента перед каждым кадром

    def __init__(self, n_leds: int):
        self.n_leds = n_leds

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        raise NotImplementedError


def hsv_to_rgb(h, s, v) -> np.ndarray:
    """Векторный HSV -> RGB; h по кругу [0, 1). Возвращает [..., 3]."""
    h, s, v = np.broadcast_arrays(np.asarray(h, np.float32) % 1.0, s, v)
    k = (np.array([5.0, 3.0, 1.0], np.float32) + h[..., None] * 6.0) % 6.0
    rgb = v[..., None] - v[..., None] * s[..., None] * np.clip(np.minimum(k, 4.0 - k), 0.0, 1.0)
    return rgb.astype(np.float32)


def resample(values: np.ndarray, n: int) -> np.ndarray:
    """Линейно растягивает или сжимает массив до n точек."""
    src = np.linspace(0.0, 1.0, len(values))
    return np.interp(np.linspace(0.0, 1.0, n), src, values).astype(np.float32)


def half_length(n_leds: int) -> int:
    return (n_leds + 1) // 2


def mirror(half: np.ndarray, n_leds: int) -> np.ndarray:
    """Отражает половину ленты от центра: half[0] оказывается посередине."""
    if n_leds % 2:
        return np.concatenate((half[:0:-1], half))
    return np.concatenate((half[::-1], half))
