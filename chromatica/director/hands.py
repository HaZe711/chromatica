"""«Руки» режиссёра: слои и мотивы в музыкальном времени.

Мотив живёт в долях: появляется в доле `start`, длится `length` долей, атака и
затухание — тоже в долях, поэтому один и тот же образ сам ложится в ритм при
любом темпе. Рисует мотив по местам светодиодов в комнате (chromatica/room.py),
так что он проходит через все ленты сразу.

Слои, как в монтаже (docs/director.md):

- поле — заливка пространства: настроение, медленное движение, «вдох» на бочку;
- объекты — импульсы, проходы, бегущий узор, искры: ритм;
- акценты — вспышки на дроп и сильную долю, не чаще заданного;
- итог — общая яркость и «цветокоррекция»: насыщенность и температура.

Сцена одна на всю комнату: эффект каждой ленты двигает её раз за кадр и
рисует свою часть.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from chromatica.analysis.clock import ClockState
from chromatica.palette import Palette
from chromatica.room import Space

FIELD, OBJECTS, ACCENTS = "field", "objects", "accents"
LAYERS = (FIELD, OBJECTS, ACCENTS)
# Лента у экрана — прямо в поле зрения: объекты и акценты на ней мягче, поле — как есть.
SOFT = {"screen": 0.5}
DEFAULT_BPM = 120.0
PHASE_LOCK = 0.15  # доля ошибки фазы, которую счётчик долей выбирает за кадр


@dataclass(slots=True)
class Beat:
    """Музыкальное время кадра."""

    now: float = 0.0  # доли, непрерывно с запуска сцены
    step: float = 0.0  # сколько долей прошло с прошлого кадра
    bpm: float = DEFAULT_BPM
    bar_beat: int = 0  # доля в такте (по часам анализа)
    sure: bool = False  # часы уверены в темпе и фазе


class MusicTime:
    """Непрерывный счётчик долей, подтянутый к фазе музыкальных часов.

    Номер доли у часов может прыгать (новый трек, сброс), а мотивам нужно
    гладкое время: поэтому считаем сами по темпу и мягко выравниваем фазу.
    """

    def __init__(self):
        self.now = 0.0

    def advance(self, clock: ClockState, dt: float) -> Beat:
        sure = clock.confidence > 0.2 and clock.bpm > 0
        bpm = clock.bpm if sure else DEFAULT_BPM
        step = dt * bpm / 60.0
        if sure:
            error = (clock.phase - (self.now + step)) % 1.0
            error -= 1.0 if error >= 0.5 else 0.0
            step += error if abs(error) > 0.25 else PHASE_LOCK * error  # сильно разошлись — сразу на место
        step = max(step, 0.0)
        self.now += step
        return Beat(self.now, step, bpm, clock.bar_beat, sure)


@dataclass
class Points:
    """Светодиоды одной ленты в координатах, удобных мотивам (всё 0..1)."""

    key: int
    n: int
    x: np.ndarray  # слева направо по комнате
    y: np.ndarray  # снизу вверх
    z: np.ndarray  # от стены с монитором к вам
    r: np.ndarray  # расстояние от центра экрана, доля размаха комнаты
    role: str

    @classmethod
    def of(cls, space: Space) -> Points:
        room, stage, p = space.stage.room, space.stage, space.positions
        span = np.maximum(room.high - room.low, 1e-6)
        unit = np.clip((p - room.low) / span, 0.0, 1.0).astype(np.float32)
        r = (np.linalg.norm(p - stage.focus, axis=1) / stage.reach).astype(np.float32)
        return cls(id(space), len(p), unit[:, 0], unit[:, 1], unit[:, 2], r, space.role)

    def axis(self, name: str) -> np.ndarray:
        return getattr(self, name)


def envelope(age: float, length: float | None, attack: float, release: float) -> float:
    """Огибающая в долях: нарастание за `attack`, угасание за `release` к концу `length`."""
    if age < 0:
        return 0.0
    rise = min(age / attack, 1.0) if attack > 0 else 1.0
    if length is None:
        return rise
    left = length - age
    fall = min(max(left / release, 0.0), 1.0) if release > 0 else float(left > 0)
    return rise * fall


class Motif:
    """Мотив: что-то, что живёт в долях и рисует по комнате.

    `roles` — вес мотива на лентах с данной ролью (нет в словаре — 1).
    `hue` — сдвиг по палитре. `length=None` — живёт, пока не остановят (`stop`).
    """

    layer = OBJECTS

    def __init__(self, start: float, length: float | None = None, attack: float = 0.0, release: float = 0.0,
                 strength: float = 1.0, hue: float = 0.0, roles: dict[str, float] | None = None):
        self.start = start
        self.length = length
        self.attack = attack
        self.release = release
        self.strength = strength
        self.hue = hue
        self.roles = roles or {}

    def age(self, beat: Beat) -> float:
        return beat.now - self.start

    def level(self, beat: Beat) -> float:
        return self.strength * envelope(self.age(beat), self.length, self.attack, self.release)

    def alive(self, beat: Beat) -> bool:
        return self.length is None or self.age(beat) < self.length

    def stop(self, beat: Beat, release: float = 1.0) -> None:
        """Погаснуть за `release` долей начиная с этой."""
        self.release = release
        self.length = min(self.length if self.length is not None else math.inf, self.age(beat) + release)

    def step(self, beat: Beat) -> None:
        """Раз за кадр, до рисования."""

    def draw(self, beat: Beat, p: Points, palette: Palette) -> np.ndarray | None:
        """Цвет [n, 3] для ленты (без учёта силы и роли) или None — здесь не видно."""
        raise NotImplementedError


# ---------- поле ----------


class Wash(Motif):
    """Градиент палитры по комнате, медленно плывёт; «вдыхает» по команде.

    `along` — вдоль чего идут цвета: r (от экрана), x, y, z. `spread` — какая
    часть палитры укладывается в комнату, `drift` — сдвиг палитры за долю.
    """

    layer = FIELD

    def __init__(self, start: float, along: str = "r", spread: float = 0.3, drift: float = 0.004, **kw):
        super().__init__(start, **kw)
        self.along, self.spread, self.drift = along, spread, drift
        self.swell = 0.0

    def breathe(self, amount: float) -> None:
        self.swell = min(self.swell + amount, 1.5)

    def step(self, beat: Beat) -> None:
        self.swell *= math.exp(-beat.step / 0.6)  # «выдох» за полдоли

    def draw(self, beat: Beat, p: Points, palette: Palette) -> np.ndarray:
        t = self.hue + self.drift * self.age(beat) + self.spread * p.axis(self.along)
        return palette.sample(t) * (1.0 + self.swell)


# ---------- объекты ----------


class Pulse(Motif):
    """Волна от центра экрана: за `travel` долей доходит до самого дальнего
    светодиода комнаты, по пути слабеет. `width` — толщина фронта (доля размаха)."""

    def __init__(self, start: float, travel: float = 1.5, width: float = 0.08, **kw):
        kw.setdefault("length", travel * (1.0 + 3 * width))
        super().__init__(start, **kw)
        self.travel, self.width = travel, width

    def draw(self, beat: Beat, p: Points, palette: Palette) -> np.ndarray:
        front = self.age(beat) / self.travel
        shell = np.exp(-(((p.r - front) / self.width) ** 2)) * (1.0 - 0.6 * min(front, 1.0))
        return palette.sample(self.hue + 0.2 * p.r) * shell[:, None]


class Sweep(Motif):
    """Проход через комнату: плоскость идёт вдоль оси `axis` за `travel` долей,
    за ней тянется хвост `tail` (доля комнаты). `back=True` — в обратную сторону."""

    def __init__(self, start: float, axis: str = "x", travel: float = 1.0, width: float = 0.04,
                 tail: float = 0.25, back: bool = False, **kw):
        kw.setdefault("length", travel * (1.0 + tail + width))
        super().__init__(start, **kw)
        self.axis, self.travel, self.width, self.tail, self.back = axis, travel, width, tail, back

    def draw(self, beat: Beat, p: Points, palette: Palette) -> np.ndarray:
        c = p.axis(self.axis)
        c = 1.0 - c if self.back else c
        behind = self.age(beat) / self.travel - c  # > 0 — фронт уже прошёл
        light = np.where(behind < 0, np.exp(-((behind / self.width) ** 2)), np.exp(-behind / max(self.tail, 1e-3) * 3))
        return palette.sample(self.hue + 0.15 * c) * light[:, None]


class Chase(Motif):
    """Бегущий узор: полосы вдоль оси, каждые `every` долей мимо точки проходит
    одна полоса (1 → 1/2 → 1/4 — узор ускоряется в ритм). `wavelength` —
    расстояние между полосами (доля комнаты), `duty` — какая часть светится."""

    def __init__(self, start: float, axis: str = "x", every: float = 1.0, wavelength: float = 0.25,
                 duty: float = 0.35, **kw):
        super().__init__(start, **kw)
        self.axis, self.every, self.wavelength, self.duty = axis, every, wavelength, duty
        self._phase = 0.0

    def step(self, beat: Beat) -> None:
        self._phase += beat.step / self.every  # скорость можно менять на ходу без рывка

    def draw(self, beat: Beat, p: Points, palette: Palette) -> np.ndarray:
        c = p.axis(self.axis)
        x = (c / self.wavelength - self._phase) % 1.0
        edge = 0.08
        light = np.clip((self.duty - x) / edge, 0.0, 1.0) * np.clip(x / edge + 1.0, 0.0, 1.0)
        return palette.sample(self.hue + 0.3 * c) * light[:, None]


class Sparks(Motif):
    """Искры: по `burst(доля)` загорается такая доля светодиодов, гаснут за `decay` долей."""

    def __init__(self, start: float, decay: float = 0.5, seed: int = 0, **kw):
        super().__init__(start, **kw)
        self.decay = decay
        self._rng = np.random.default_rng(seed)
        self._bursts: list[tuple[float, float]] = []  # (доля, сколько)
        self._state: dict[int, tuple[float, np.ndarray, np.ndarray]] = {}  # лента → (когда, яркость, оттенок)

    def burst(self, beat: Beat, amount: float) -> None:
        self._bursts = [b for b in self._bursts if beat.now - b[0] < 1.0] + [(beat.now, amount)]

    def draw(self, beat: Beat, p: Points, palette: Palette) -> np.ndarray:
        seen, value, hue = self._state.get(p.key) or (beat.now, np.zeros(p.n, np.float32), np.zeros(p.n, np.float32))
        if len(value) != p.n:
            value, hue = np.zeros(p.n, np.float32), np.zeros(p.n, np.float32)
        value *= math.exp(-max(beat.now - seen, 0.0) / self.decay)
        for when, amount in self._bursts:
            if seen < when <= beat.now or (when == beat.now == seen):
                lit = self._rng.random(p.n) < amount
                value[lit] = 1.0
                hue[lit] = self._rng.random(int(lit.sum())) * 0.3
        self._state[p.key] = (beat.now, value, hue)
        return palette.sample(self.hue + hue) * value[:, None]


class Beam(Motif):
    """«Пучок»: пятно света в точке `at` (0..1) вдоль оси; точку двигает образ
    (например, за высотой мелодии), пятно плывёт за ней плавно."""

    def __init__(self, start: float, axis: str = "x", at: float = 0.5, width: float = 0.07, glide: float = 0.5, **kw):
        super().__init__(start, **kw)
        self.axis, self.at, self.width, self.glide = axis, at, width, glide
        self.pos = at

    def step(self, beat: Beat) -> None:
        self.pos += (self.at - self.pos) * (1.0 - math.exp(-beat.step / self.glide))

    def draw(self, beat: Beat, p: Points, palette: Palette) -> np.ndarray:
        c = p.axis(self.axis)
        light = np.exp(-(((c - self.pos) / self.width) ** 2))
        return palette.sample(self.hue + 0.1 * self.pos + 0.05 * c) * light[:, None]


# ---------- акценты ----------


class Flash(Motif):
    """Вспышка всей комнаты, гаснет за `decay` долей; `white` — насколько белее палитры."""

    layer = ACCENTS

    def __init__(self, start: float, decay: float = 0.5, white: float = 0.5, **kw):
        kw.setdefault("length", decay * 4)
        super().__init__(start, **kw)
        self.decay, self.white = decay, white

    def draw(self, beat: Beat, p: Points, palette: Palette) -> np.ndarray:
        color = palette.sample(np.full(p.n, self.hue, np.float32))
        color += (1.0 - color) * self.white
        return color * math.exp(-self.age(beat) / self.decay)


# ---------- итог ----------


@dataclass
class Grade:
    """Общая «цветокоррекция»: яркость, насыщенность (0 — белый), температура (−1 холодно … +1 тепло)."""

    brightness: float = 1.0
    saturation: float = 1.0
    warmth: float = 0.0

    def apply(self, rgb: np.ndarray) -> np.ndarray:
        if self.saturation != 1.0:
            gray = rgb.max(axis=1, keepdims=True)
            rgb = gray + (rgb - gray) * self.saturation
        if self.warmth:
            w = max(min(self.warmth, 1.0), -1.0) * 0.2
            rgb = rgb * np.array([1.0 + w, 1.0, 1.0 - w], np.float32)
        return rgb * self.brightness


@dataclass
class Scene:
    """Всё, что сейчас горит в комнате: мотивы по слоям и общий итог."""

    motifs: list[Motif] = field(default_factory=list)
    grade: Grade = field(default_factory=Grade)
    clock: MusicTime = field(default_factory=MusicTime)
    beat: Beat = field(default_factory=Beat)
    last_accent: float = -math.inf
    _points: dict[int, tuple[Space, Points]] = field(default_factory=dict)

    def add(self, motif: Motif) -> Motif:
        self.motifs.append(motif)
        return motif

    def accent(self, motif: Motif, min_gap: float = 2.0) -> bool:
        """Акцент — не чаще, чем раз в `min_gap` долей: чтобы не превратиться в стробоскоп."""
        if self.beat.now - self.last_accent < min_gap:
            return False
        self.last_accent = self.beat.now
        self.add(motif)
        return True

    def advance(self, clock: ClockState, dt: float) -> Beat:
        self.beat = beat = self.clock.advance(clock, dt)
        self.motifs = [m for m in self.motifs if m.alive(beat)]
        for motif in self.motifs:
            motif.step(beat)
        return beat

    def points(self, space: Space) -> Points:
        cached = self._points.get(id(space))
        if cached is None or cached[0] is not space:
            if len(self._points) > 32:
                self._points.clear()  # ленты переразметили: старые места больше не нужны
            cached = self._points[id(space)] = (space, Points.of(space))
        return cached[1]

    def draw(self, space: Space, palette: Palette) -> np.ndarray:
        p = self.points(space)
        out = np.zeros((p.n, 3), np.float32)
        for layer in LAYERS:
            soft = 1.0 if layer == FIELD else SOFT.get(p.role, 1.0)
            for motif in self.motifs:
                if motif.layer != layer:
                    continue
                weight = motif.level(self.beat) * motif.roles.get(p.role, 1.0) * soft
                if weight <= 0.0:
                    continue
                rgb = motif.draw(self.beat, p, palette)
                if rgb is not None:
                    out += rgb * weight
        return np.clip(self.grade.apply(out), 0.0, 1.0).astype(np.float32)
