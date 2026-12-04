"""Эффекты на всю комнату: рисуют по местам светодиодов (chromatica/room.py),
а не по номерам, поэтому один жест проходит через все ленты сразу."""

from __future__ import annotations

import numpy as np

from chromatica.analysis.features import Features
from chromatica.director.director import DIRECTOR
from chromatica.effects.base import Effect
from chromatica.palette import Palette
from chromatica.room import Space, Stage, unplaced
from chromatica.workshop.player import PLAYER

TRAVEL_BEATS = 1.5  # за сколько долей импульс доходит до самого дальнего светодиода
SHELL = 0.08  # толщина фронта импульса, доля размаха комнаты
SCREEN_SOFT = 0.5  # лента у экрана — прямо в поле зрения: импульсы на ней мягче


def _space(effect: Effect) -> Space:
    if effect.space is not None and len(effect.space.positions) == effect.n_leds:
        return effect.space
    return Space(unplaced(effect.n_leds).astype(np.float32), Stage(), False)  # эффект создан, лента ещё не передала места


def _beats(f: Features, dt: float) -> float:
    bpm = f.clock.bpm if f.clock.confidence > 0.2 and f.clock.bpm > 0 else 120.0
    return dt * bpm / 60.0


class RoomPulse(Effect):
    """На каждую бочку от экрана по комнате расходится мягкая волна и за полторы
    доли доходит до дальних углов; под ней медленно переливается поле палитры."""

    name = "room_pulse"
    title = "Импульсы по комнате"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._pulses: list[list[float]] = []  # [возраст в долях, сила, оттенок]
        self._kicks = 0
        self._drift = 0.0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        space = _space(self)
        stage = space.stage
        distance = np.linalg.norm(space.positions - stage.focus, axis=1) / stage.reach
        beats = _beats(f, dt)
        self._drift += dt * 0.015
        if f.kick_count != self._kicks:
            self._kicks = f.kick_count
            self._pulses.append([0.0, 0.6 + 0.4 * min(f.kick, 1.0), self._drift])
        for pulse in self._pulses:
            pulse[0] += beats
        self._pulses = [p for p in self._pulses if p[0] / TRAVEL_BEATS < 1.0 + 2 * SHELL][-8:]

        color = palette.sample(self._drift + 0.25 * distance) * (0.05 + 0.12 * f.level)
        soft = SCREEN_SOFT if space.role == "screen" else 1.0
        for age, strength, hue in self._pulses:
            front = age / TRAVEL_BEATS
            shell = np.exp(-(((distance - front) / SHELL) ** 2)) * strength * (1.0 - 0.6 * min(front, 1.0)) * soft
            color = color + palette.sample(hue + 0.2 * distance) * shell[:, None]
        return np.clip(color, 0.0, 1.0).astype(np.float32)


class RoomCheck(Effect):
    """Проверка разметки: через комнату по очереди проходят три плоскости —
    красная слева направо, зелёная снизу вверх, синяя от монитора к вам.
    Если полоса идёт по лентам так же, как по комнате, места заданы верно."""

    name = "room_check"
    title = "Проверка разметки комнаты"
    service = True

    PERIOD = 2.5  # секунд на одну плоскость
    WIDTH = 0.15  # метров

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._time = 0.0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        space = _space(self)
        room = space.stage.room
        self._time += dt
        axis = int(self._time // self.PERIOD) % 3
        progress = (self._time % self.PERIOD) / self.PERIOD
        low, high = room.low[axis], room.high[axis]
        plane = low + progress * (high - low)
        lit = np.clip(1.0 - np.abs(space.positions[:, axis] - plane) / self.WIDTH, 0.0, 1.0)
        out = np.zeros((self.n_leds, 3), np.float32)
        out[:, axis] = lit
        if not space.placed:  # неразмеченная лента: тусклая белая подсказка
            out += 0.04
        return out


class DirectorEffect(Effect):
    """Светорежиссёр на всю комнату (chromatica/director): сам выбирает образы
    по частям трека и ведёт нарастания, дропы и провалы. Режиссёр один на все
    ленты — каждая рисует свою часть его сцены."""

    name = "director"
    title = "Режиссёр (β)"

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        DIRECTOR.frame(f, dt)
        return DIRECTOR.draw(_space(self), palette)


class ShowEffect(Effect):
    """Сцена трека из Мастерской, пока он играет или стоит на паузе в плеере;
    у трека без сцены (и вживую) — режиссёр."""

    name = "show"
    title = "Сцена трека (Мастерская)"

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        frame = PLAYER.render(_space(self), palette)
        if frame is not None:
            return frame
        DIRECTOR.frame(f, dt)
        return DIRECTOR.draw(_space(self), palette)

