"""Эффекты для одной ленты."""

from __future__ import annotations

import numpy as np

from chromatica.analysis.features import Features
from chromatica.effects.base import Effect, half_length, mirror, resample
from chromatica.effects.space import DirectorEffect, RoomCheck, RoomPulse, ShowEffect
from chromatica.palette import Palette

WHITE = np.ones(3, np.float32)


class Spectrum(Effect):
    """Мел-спектр, отражённый от центра: басы посередине, верха по краям.

    Цвета идут по палитре от центра к краям; палитра медленно плывёт и
    подталкивается ударами бочки, а самые громкие полосы белеют.
    """

    name = "spectrum"
    title = "Спектр"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._shift = 0.0
        self._kicks = 0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        half = half_length(self.n_leds)
        self._shift += dt * 0.02
        if f.kick_count != self._kicks:
            self._kicks = f.kick_count
            self._shift += 0.04
        values = resample(f.spectrum, half)
        color = palette.sample(self._shift + np.linspace(0.0, 0.6, half))
        color += (WHITE - color) * (0.3 * values**4)[:, None]
        return mirror(color * (values**1.3)[:, None], self.n_leds)


class Scroll(Effect):
    """Цвет текущего звука рождается в центре и уплывает к краям.

    Бас, середина и верха смешивают три цвета палитры (у «Радуги» это красный,
    зелёный и синий). На ударах поток ускоряется, поэтому ритм виден как «волны».
    """

    name = "scroll"
    title = "Поток"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._trail = np.zeros((half_length(n_leds), 3), np.float32)
        self._carry = 0.0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        trail = self._trail
        speed = 30.0 + 220.0 * f.kick + 60.0 * f.level  # светодиодов в секунду
        self._carry += speed * dt
        steps = min(int(self._carry), len(trail))
        self._carry -= steps
        bass, mid, high = palette.sample(np.array([0.0, 1 / 3, 2 / 3]))
        color = bass * f.bass**2 + mid * (f.mid**2 * 0.8) + high * f.high**2
        color = np.clip(color + bass * (0.5 * f.kick * f.bass), 0.0, 1.0)
        if steps:
            trail[steps:] = trail[:-steps].copy()
            trail[:steps] = color
        else:
            trail[0] = np.maximum(trail[0], color)
        trail *= np.exp(-dt / 2.0)
        return mirror(trail, self.n_leds)


class Energy(Effect):
    """Полоса от центра: длина по громкости, цвет по палитре и балансу баса и
    верхов, вспышка на каждый удар бочки."""

    name = "energy"
    title = "Энергия"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._shift = 0.0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        half = half_length(self.n_leds)
        self._shift += dt * (0.01 + 0.05 * f.high)
        length = f.level * half * (0.7 + 0.3 * f.bass)
        position = np.arange(half, dtype=np.float32)
        body = np.clip(length - position, 0.0, 1.0)  # мягкий край
        along = position / max(half - 1, 1)
        color = palette.sample(self._shift + 0.35 * along * (0.5 + f.high))
        flash = (f.kick * (1.0 - along))[:, None] * 0.6
        color += (WHITE - color) * flash  # удар выбеливает центр
        value = body * (0.35 + 0.65 * f.level) * (1.0 - 0.4 * along)
        rgb = color * value[:, None] + (0.6 * f.kick * np.exp(-along * 6.0))[:, None]
        return mirror(np.clip(rgb, 0.0, 1.0), self.n_leds)


class ColorScroll(Scroll):
    """«Поток» с насыщенными цветами: вместо смешивания трёх цветов (которое на
    плотных треках уходит в белый) цвет — точка на палитре, куда «тянет»
    преобладающая полоса: бас к началу палитры, середина к трети, верха к двум третям.
    """

    name = "scroll_color"
    title = "Поток (цвет)"

    POSITIONS = np.array([0.0, 1 / 3, 2 / 3])

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._angle = np.array([1.0, 0.0])  # сглаженное направление на круге палитры

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        trail = self._trail
        speed = 30.0 + 220.0 * f.kick + 60.0 * f.level
        self._carry += speed * dt
        steps = min(int(self._carry), len(trail))
        self._carry -= steps

        # Средняя позиция на круге палитры, взвешенная по силе полос; сглаживаем
        # направление, чтобы при равных полосах цвет не метался.
        weights = np.array([f.bass, f.mid, f.high]) ** 2
        angles = 2 * np.pi * self.POSITIONS
        target = np.array([(weights * np.cos(angles)).sum(), (weights * np.sin(angles)).sum()])
        self._angle += (target - self._angle) * (1.0 - np.exp(-dt / 0.15))
        position = np.arctan2(self._angle[1], self._angle[0]) / (2 * np.pi)

        brightness = min(1.0, 0.25 + 0.75 * max(f.bass, f.mid, f.high) ** 1.5 + 0.3 * f.kick)
        color = palette.sample(position) * brightness * f.level**0.8  # в тишине гаснет
        if steps:
            trail[steps:] = trail[:-steps].copy()
            trail[:steps] = color
        else:
            trail[0] = np.maximum(trail[0], color)
        trail *= np.exp(-dt / 2.0)
        return mirror(np.clip(trail, 0.0, 1.0), self.n_leds)


class Sparkles(Effect):
    """Искры: на каждый онсет вспыхивают случайные светодиоды цветами палитры,
    на удар бочки — целый сноп. Под искрами — тихая подложка в цвет палитры."""

    name = "sparkles"
    title = "Искры"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._glow = np.zeros((n_leds, 3), np.float32)
        self._rng = np.random.default_rng()
        self._onsets = 0
        self._kicks = 0
        self._shift = 0.0

    def _ignite(self, count: int, palette: Palette, strength: float) -> None:
        index = self._rng.integers(0, self.n_leds, count)
        colors = palette.sample(self._shift + self._rng.random(count) * 0.5)
        self._glow[index] = np.maximum(self._glow[index], colors * strength)

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        self._shift += dt * 0.03
        if f.onset_count != self._onsets:
            self._onsets = f.onset_count
            self._ignite(max(1, self.n_leds // 25), palette, 0.6 + 0.4 * f.onset)
        if f.kick_count != self._kicks:
            self._kicks = f.kick_count
            self._ignite(max(2, self.n_leds // 6), palette, 1.0)
        self._glow *= np.exp(-dt / 0.35)
        position = np.linspace(0.0, 1.0, self.n_leds)
        base = palette.sample(self._shift + 0.5 + 0.3 * np.sin(position * 6.0 + self._shift * 20.0))
        return np.clip(self._glow + base * (0.08 * f.level), 0.0, 1.0)


class Waves(Effect):
    """Волны: каждый удар бочки запускает от центра волну своего цвета; волны
    расходятся к краям, накладываясь друг на друга. Скорость растёт с энергией."""

    name = "waves"
    title = "Волны"

    MAX_WAVES = 12

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._waves: list[list[float]] = []  # [позиция 0..1, яркость, цвет]
        self._kicks = 0
        self._shift = 0.0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        half = half_length(self.n_leds)
        self._shift += dt * 0.02
        if f.kick_count != self._kicks:
            self._kicks = f.kick_count
            self._shift += 0.11
            self._waves.append([0.0, 0.6 + 0.4 * f.kick, self._shift])
            self._waves = self._waves[-self.MAX_WAVES :]

        speed = 0.5 + 0.9 * f.energy + 0.4 * f.level  # долей полуленты в секунду
        position = np.linspace(0.0, 1.0, half)
        width = 0.04 + 0.06 * f.bass
        out = np.zeros((half, 3), np.float32)
        for wave in self._waves:
            wave[0] += speed * dt
            wave[1] *= np.exp(-dt / 1.2)
            shape = np.exp(-(((position - wave[0]) / width) ** 2)) * wave[1]
            out += palette.sample(wave[2]) * shape[:, None]
        self._waves = [w for w in self._waves if w[0] < 1.3 and w[1] > 0.02]
        out += palette.sample(self._shift + 0.5) * (0.06 * f.level)  # подложка
        return mirror(np.clip(out, 0.0, 1.0), self.n_leds)


class Bar(Effect):
    """Такт (эксперимент на музыкальных часах): полуленты поделены на 4 зоны —
    доли такта. Зона текущей доли вспыхивает точно в долю (по предсказанной
    сетке, а не после удара), прошедшие доли такта тлеют, сильная доля ярче.
    Цвет задаёт часть трека: одинаковые части светятся одинаково, а на начале
    фразы по ленте проходит светлая волна. Пока часы не уверены, эффект
    плавно уходит в простую полосу громкости."""

    name = "bar"
    title = "Такт (β)"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._confidence = 0.0
        self._hue = 0.0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        c = f.clock
        half = half_length(self.n_leds)
        position = np.linspace(0.0, 1.0, half, endpoint=False)
        self._confidence += (min(1.0, c.confidence * 2.0) - self._confidence) * (1.0 - np.exp(-dt / 0.5))
        target = (max(c.section, 0) * 0.23 + c.phrase_bar * 0.015) % 1.0
        delta = (target - self._hue + 0.5) % 1.0 - 0.5
        self._hue += delta * (1.0 - np.exp(-dt / 0.4))  # смена части — плавный переход цвета

        zone = np.minimum((position * 4).astype(int), 3)
        flash = (1.0 - c.phase) ** 2 * (1.0 if c.bar_beat == 0 else 0.7)
        value = np.where(zone == c.bar_beat, 0.25 + 0.75 * flash, np.where(zone < c.bar_beat, 0.18, 0.04))
        value *= 0.4 + 0.6 * f.level
        color = palette.sample(self._hue + 0.06 * zone + 0.1 * position)
        if c.phrase_bar == 0 and c.bar_beat == 0:  # начало фразы: светлая волна к краям
            sweep = np.exp(-(((position - c.phase) / 0.08) ** 2)) * (1.0 - c.phase)
            color = color + (WHITE - color) * (0.7 * sweep)[:, None]
            value = np.maximum(value, sweep)
        tact = color * value[:, None]

        level = np.clip(f.level * half - np.arange(half), 0.0, 1.0)[:, None] * palette.sample(self._hue + 0.2 * position)
        out = tact * self._confidence + level * (0.6 * (1.0 - self._confidence))
        return mirror(np.clip(out, 0.0, 1.0).astype(np.float32), self.n_leds)


# ---------- фоновые эффекты: без вспышек, все изменения плавные ----------

BACKGROUND_MAX = 0.6  # фоновые эффекты не разгораются на полную яркость


class Drift(Effect):
    """Дрейф: градиент палитры медленно течёт вдоль ленты. Скорость чуть растёт
    с энергией музыки, яркость следует за громкостью, сглаженной за пару секунд."""

    name = "drift"
    background = True
    title = "Дрейф"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._offset = 0.0
        self._level = 0.0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        self._level += (f.level - self._level) * (1.0 - np.exp(-dt / 2.0))
        self._offset += dt * (0.02 + 0.05 * f.energy)
        position = np.linspace(0.0, 1.0, self.n_leds)
        color = palette.sample(self._offset + position * 0.8)
        return (color * (BACKGROUND_MAX * (0.15 + 0.85 * self._level))).astype(np.float32)


class Breath(Effect):
    """Дыхание: вся лента мягко дышит цветами палитры. Глубина и темп дыхания
    зависят от сглаженных баса и громкости; ударов и вспышек нет."""

    name = "breath"
    background = True
    title = "Дыхание"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        self._phase = 0.0
        self._bass = 0.0
        self._level = 0.0
        self._shift = 0.0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        smooth = 1.0 - np.exp(-dt / 1.5)
        self._bass += (f.bass - self._bass) * smooth
        self._level += (f.level - self._level) * smooth
        self._phase += dt * 2 * np.pi * (0.08 + 0.12 * self._bass)  # 5–12 вдохов в минуту
        self._shift += dt * 0.01
        breath = 0.5 - 0.5 * np.cos(self._phase)  # 0..1
        position = np.linspace(-1.0, 1.0, self.n_leds)
        color = palette.sample(self._shift + 0.15 * np.abs(position) + 0.1 * breath)
        # Середина ленты чуть ярче краёв, глубина дыхания растёт с громкостью.
        shape = 1.0 - 0.35 * position**2
        value = BACKGROUND_MAX * (0.12 + self._level * (0.35 + 0.5 * breath)) * shape
        return (color * value[:, None]).astype(np.float32)


class Embers(Effect):
    """Угли: тихое неравномерное тление. Каждый светодиод мерцает своим медленным
    шумом в первой трети палитры (у тёплых палитр это угли, у холодных — лёд);
    музыка лишь слегка раздувает жар."""

    name = "embers"
    background = True
    title = "Угли"

    def __init__(self, n_leds: int):
        super().__init__(n_leds)
        rng = np.random.default_rng()
        self._phases = rng.random((3, n_leds)) * 2 * np.pi
        self._speeds = 0.15 + rng.random((3, n_leds)) * 0.5  # колебаний в секунду
        self._hue = rng.random(n_leds) * 0.3
        self._time = 0.0
        self._heat = 0.0

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        self._time += dt
        self._heat += (f.level - self._heat) * (1.0 - np.exp(-dt / 3.0))
        # Сумма трёх медленных синусоид со случайными частотами — непериодичное тление.
        waves = np.sin(self._phases + 2 * np.pi * self._speeds * self._time).mean(axis=0)
        glow = 0.15 + 0.85 * np.clip(0.55 + 0.45 * waves, 0.0, 1.0) ** 2  # уголь не гаснет в ноль
        color = palette.sample(self._hue + 0.08 * glow)
        value = BACKGROUND_MAX * glow * (0.3 + 0.7 * self._heat)
        return (color * value[:, None]).astype(np.float32)


class Metronome(Effect):
    """Метроном для настройки опережения: вся лента вспыхивает белым точно в
    предсказанную долю (сильная доля ярче). Двигайте «Опережение» на странице
    «Ленты», пока вспышки не совпадут с бочкой на слух."""

    name = "metronome"
    title = "Метроном (синхронизация)"
    service = True

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        c = f.clock
        if c.confidence < 0.15:
            return np.zeros((self.n_leds, 3), np.float32)
        flash = np.exp(-c.phase * 10.0) * (1.0 if c.bar_beat == 0 else 0.55)
        return np.full((self.n_leds, 3), flash, np.float32)


EFFECTS: dict[str, type[Effect]] = {
    cls.name: cls
    for cls in (Scroll, ColorScroll, Spectrum, Energy, Sparkles, Waves, Bar, Drift, Breath, Embers, RoomPulse, DirectorEffect, ShowEffect, Metronome, RoomCheck)
}
