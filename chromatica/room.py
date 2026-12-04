"""Комната: где висят ленты и где в пространстве каждый светодиод.

Координаты в метрах, вид — сидя лицом к монитору:

- x — вправо от центра монитора;
- y — высота от пола;
- z — от стены с монитором вглубь комнаты, к вам.

Лента — прямая (начало и конец) или рамка вокруг экрана. Светодиоды
расставлены равномерно по длине, нулевой — в начале. Эффекты получают места
светодиодов в порядке своих пикселей (с учётом «Развернуть» и «Сдвиг»),
поэтому один жест может пройти через все ленты комнаты.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

# Роль ленты по месту — для режиссёра (docs/director.md).
ROLES = ("screen", "high", "side", "other")
SHAPES = ("line", "frame")
# Откуда начинается рамка (вид спереди) и сколько периметра до этой точки,
# если идти от середины низа по часовой стрелке: влево, вверх, вправо, вниз.
CORNERS = ("bottom_center", "bottom_left", "top_left", "top_center", "top_right", "bottom_right")
LIMIT = 30.0  # метров: дальше координаты — опечатка
DEFAULT_FOCUS = (0.0, 1.1, 0.0)  # центр экрана, пока лента за монитором не размечена


def _point(value, default) -> tuple[float, float, float]:
    try:
        x, y, z = (min(max(float(v), -LIMIT), LIMIT) for v in value)
        return (x, y, z)
    except (TypeError, ValueError):
        return default


def _size(value, default: float) -> float:
    try:
        return min(max(float(value), 0.05), LIMIT)
    except (TypeError, ValueError):
        return default


@dataclass
class Placement:
    """Место ленты в комнате. Поля обеих форм хранятся сразу, чтобы при
    переключении формы туда-обратно ничего не терялось."""

    shape: str = "line"
    role: str = "other"
    start: tuple[float, float, float] = (-1.0, 2.0, 0.0)  # прямая
    end: tuple[float, float, float] = (1.0, 2.0, 0.0)
    center: tuple[float, float, float] = (0.0, 1.1, 0.05)  # рамка: центр экрана
    width: float = 0.6
    height: float = 0.35
    corner: str = "bottom_center"
    clockwise: bool = True

    @classmethod
    def from_dict(cls, data: dict) -> Placement:
        d = cls()
        return cls(
            shape=data.get("shape") if data.get("shape") in SHAPES else d.shape,
            role=data.get("role") if data.get("role") in ROLES else d.role,
            start=_point(data.get("start"), d.start),
            end=_point(data.get("end"), d.end),
            center=_point(data.get("center"), d.center),
            width=_size(data.get("width"), d.width),
            height=_size(data.get("height"), d.height),
            corner=data.get("corner") if data.get("corner") in CORNERS else d.corner,
            clockwise=bool(data.get("clockwise", d.clockwise)),
        )

    def to_dict(self) -> dict:
        return asdict(self)

    def path(self) -> np.ndarray:
        """Ломаная от первого светодиода к последнему, [k, 3]."""
        if self.shape == "line":
            return np.array([self.start, self.end], np.float64)
        cx, cy, z = self.center
        w, h = self.width / 2, self.height / 2
        # По часовой (вид спереди) от середины низа.
        loop = [(cx, cy - h), (cx - w, cy - h), (cx - w, cy + h), (cx, cy + h), (cx + w, cy + h), (cx + w, cy - h)]
        i = CORNERS.index(self.corner)
        loop = loop[i:] + loop[:i]
        if not self.clockwise:
            loop = [loop[0], *loop[:0:-1]]
        loop.append(loop[0])
        return np.array([(x, y, z) for x, y in loop], np.float64)

    def positions(self, n: int) -> np.ndarray:
        """Места n светодиодов вдоль ленты, [n, 3] в метрах."""
        path = self.path()
        lengths = np.linalg.norm(np.diff(path, axis=0), axis=1)
        along = np.concatenate(([0.0], np.cumsum(lengths)))
        if along[-1] <= 0:
            return np.repeat(path[:1], n, axis=0)
        # Рамка замкнута: светодиоды по всему периметру; прямая — от начала до конца.
        t = (np.arange(n) + 0.5) / n if self.shape == "frame" else np.linspace(0.0, 1.0, n) if n > 1 else np.array([0.5])
        t = t * along[-1]
        return np.stack([np.interp(t, along, path[:, k]) for k in range(3)], axis=1)


@dataclass
class Room:
    """Размер комнаты от центра монитора: до левой и правой стены, вглубь, высота."""

    left: float = 2.0
    right: float = 2.0
    depth: float = 3.5
    height: float = 2.7

    @classmethod
    def from_dict(cls, data: dict) -> Room:
        d = cls()
        return cls(**{k: _size(data.get(k), getattr(d, k)) for k in ("left", "right", "depth", "height")})

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def low(self) -> np.ndarray:
        return np.array([-self.left, 0.0, 0.0])

    @property
    def high(self) -> np.ndarray:
        return np.array([self.right, self.height, self.depth])


@dataclass
class Stage:
    """Общее для всех лент: комната, точка, откуда «рождается» свет (центр
    экрана), и самое дальнее расстояние от неё до светодиода — чтобы жест,
    рассчитанный «на всю комнату», везде заканчивался одновременно."""

    room: Room = field(default_factory=Room)
    focus: np.ndarray = field(default_factory=lambda: np.array(DEFAULT_FOCUS))
    reach: float = 2.0


@dataclass
class Space:
    """Места светодиодов одной ленты в порядке пикселей эффекта."""

    positions: np.ndarray  # [n, 3], метры
    stage: Stage
    placed: bool  # False: ленту не разметили, места условные
    role: str = "other"
    key: str = ""  # какая это лента (MAC или адрес): эффекты могут светить только на выбранных


def unplaced(n: int) -> np.ndarray:
    """Условное место неразмеченной ленты: прямая на уровне экрана."""
    x = np.linspace(-1.0, 1.0, n) if n > 1 else np.zeros(1)
    return np.stack([x, np.full(n, DEFAULT_FOCUS[1]), np.zeros(n)], axis=1)


def pixel_order(n: int, shift: int, reverse: bool) -> np.ndarray:
    """Какой физический светодиод показывает пиксель эффекта j (см. renderer.place)."""
    k = (np.arange(n) + shift) % max(n, 1)
    return n - 1 - k if reverse else k


def make_stage(room: Room, placed: list[tuple[Placement, np.ndarray]]) -> Stage:
    """Сцена по размеченным лентам: фокус — центр ленты у экрана."""
    screen = [p for place, p in placed if place.role == "screen"]
    focus = screen[0].mean(axis=0) if screen else np.array(DEFAULT_FOCUS)
    points = [p for _, p in placed]
    reach = max((float(np.linalg.norm(p - focus, axis=1).max()) for p in points), default=2.0)
    return Stage(room=room, focus=focus, reach=max(reach, 0.5))
