"""Сцена Мастерской: кадр ленты по позиции в треке, без накопленного
состояния — перемотка, цикл и предпросмотр показывают ровно то, что будет
при проигрывании.

Модель описана в docs/workshop.md и web/pages/workshop/model.js; там же
(в браузере) — тот же расчёт для шкалы и редактора. tests/test_workshop.py
сверяет кадры обеих реализаций.

Сцена — по лентам: `strips[ключ ленты].clips`. Клип `group` — пучки со
сдвигом и длиной в долях от начала группы, может размножаться копиями;
`grade` — яркость, насыщенность, теплота поверх ленты. У пучка всё, что
меняется, — дорожки ключей `[t, значение, переход]` по его жизни (t 0..1).
Позиция, размер, мягкость, хвост — доля ленты (число) или светодиоды
(`{"led": k}`, у позиции отрицательное — с конца).
"""

from __future__ import annotations

import numpy as np

from chromatica.palette import Palette
from chromatica.room import Space

UNIT_TRACKS = {"pos", "size", "soft", "tail"}
DEFAULTS = {"pos": 0.5, "size": {"led": 3}, "color": [0], "light": 1, "soft": 0, "tail": 0, "bright": 1, "sat": 1, "warm": 0}


class BeatMap:
    """Секунды трека ↔ доли по разметке; до первой и после последней доли — по темпу краёв."""

    def __init__(self, beats: list[float]):
        b = np.asarray(beats, np.float64)
        if b.size < 2:
            b = np.array([0.0, 0.5])
        self.times = b
        self.index = np.arange(b.size, dtype=np.float64)
        self._first = b[1] - b[0]
        self._last = b[-1] - b[-2]

    def to_beat(self, t: float) -> float:
        b = self.times
        if t < b[0]:
            return (t - b[0]) / self._first
        if t > b[-1]:
            return b.size - 1 + (t - b[-1]) / self._last
        return float(np.interp(t, b, self.index))


# ---------- единицы и ключи ----------


def is_led(v) -> bool:
    return isinstance(v, dict) and "led" in v


def to_led(v, track: str, m: int) -> float:
    if is_led(v):
        k = float(v["led"])
        if track != "pos":
            return abs(k)
        return k - 1 if k > 0 else m + k
    x = float(v or 0)
    return x * (m - 1) if track == "pos" else x * m


def shift_led(v, m: int) -> float:
    return float(v["led"]) if is_led(v) else float(v or 0) * (m - 1)


def ease(f: float, kind) -> float:
    if kind == "in":
        return f * f
    if kind == "out":
        return 1 - (1 - f) * (1 - f)
    if kind == "inout":
        return f * f * (3 - 2 * f)
    if kind == "step":
        return 0.0
    return f


def _segment(keys, u: float):
    if u <= keys[0][0]:
        return keys[0], keys[0], 0.0
    if u >= keys[-1][0]:
        return keys[-1], keys[-1], 0.0
    i = 0
    while i < len(keys) - 2 and keys[i + 1][0] <= u:
        i += 1
    a, b = keys[i], keys[i + 1]
    span = b[0] - a[0]
    return a, b, ease((u - a[0]) / span, a[2] if len(a) > 2 else "lin") if span > 0 else 0.0


def _keys(item: dict, track: str):
    keys = (item.get("keys") or {}).get(track)
    return keys if keys else [[0, DEFAULTS[track]]]


def num_at(item: dict, track: str, u: float, m: int = 0) -> float:
    a, b, f = _segment(_keys(item, track), u)
    if track in UNIT_TRACKS:
        va, vb = to_led(a[1], track, m), to_led(b[1], track, m)
    else:
        va, vb = float(a[1]), float(b[1])
    return va + (vb - va) * f


def _hex(value: str) -> np.ndarray:
    s = str(value).lstrip("#")
    try:
        return np.array([int(s[i : i + 2], 16) / 255.0 for i in (0, 2, 4)], np.float64)
    except (ValueError, IndexError):
        return np.ones(3)


def _stop(stop, palette: Palette, hue: float) -> np.ndarray:
    if isinstance(stop, (int, float)):
        return palette.sample(float(stop) + hue).astype(np.float64)
    return _hex(stop)


def gradient_at(stops: np.ndarray, g) -> np.ndarray:
    """Цвет градиента [k, 3] в местах g (0..1) — [..., 3]."""
    g = np.clip(np.asarray(g, np.float64), 0.0, 1.0)
    if len(stops) == 1:
        return np.broadcast_to(stops[0], (*g.shape, 3)).copy()
    p = g * (len(stops) - 1)
    i = np.minimum(np.floor(p).astype(int), len(stops) - 2)
    f = (p - i)[..., None]
    return stops[i] * (1 - f) + stops[i + 1] * f


def colors_at(item: dict, u: float, palette: Palette, hue: float = 0.0) -> np.ndarray:
    a, b, f = _segment(_keys(item, "color"), u)
    sa = np.array([_stop(s, palette, hue) for s in a[1]])
    sb = np.array([_stop(s, palette, hue) for s in b[1]])
    m = max(len(sa), len(sb))

    def resample(s: np.ndarray) -> np.ndarray:
        if len(s) == m:
            return s
        return gradient_at(s, np.linspace(0.0, 1.0, m) if m > 1 else np.zeros(1))

    return resample(sa) * (1 - f) + resample(sb) * f


# ---------- копии ----------


def instances(group: dict) -> list[dict]:
    c = group.get("copies") or None
    length = float(group["length"])
    times = [0.0]
    if c and c.get("rule") and c["rule"] != "off":
        if c["rule"] == "every":
            times = []
            every = max(float(c.get("every") or 1), 1 / 16)
            accel = min(max(float(c.get("accel") or 0), 0.0), 0.95)
            t = 0.0
            while t < length - 1e-6 and len(times) < 512:
                times.append(t)
                t += max(every * (1 - accel * t / length), every * 0.05)
        else:
            start = float(group["start"])
            times = [t - start for t in c.get("times") or [] if -1e-6 <= t - start < length - 1e-6]
    n = len(times)
    ramp = (c or {}).get("ramp") or [1, 1]
    hue = float((c or {}).get("hue") or 0)
    shift = (c or {}).get("shift") or 0
    alternate = bool((c or {}).get("alternate"))
    return [
        {
            "at": at,
            "hue": i * hue,
            "shift": (shift, i) if shift else None,
            "strength": ramp[0] + (ramp[1] - ramp[0]) * i / (n - 1) if n > 1 else ramp[0],
            "flip": alternate and i % 2 == 1,
        }
        for i, at in enumerate(times)
    ]


# ---------- кадр ----------


def _profile(d: np.ndarray, half: float, soft: float, tail: float) -> np.ndarray:
    ad = np.abs(d)
    if soft <= 0:
        a = np.clip(half + 0.5 - ad, 0.0, 1.0)
    else:
        a = np.clip((half + soft / 2 + 0.5 - ad) / (soft + 1), 0.0, 1.0)
        a = a * a * (3 - 2 * a)
    if tail > 0:
        t = np.clip(1 - (-d - half) / tail, 0.0, 1.0)
        a = np.where(d < 0, np.maximum(a, t * t), a)
    return a


def draw_beam(out: np.ndarray, beam: dict, u: float, palette: Palette, inst: dict | None = None) -> None:
    """Пучок в момент u своей жизни — в out [n, 3] (складывается)."""
    inst = inst or {}
    n = len(out)
    rep = max(int(round(beam.get("repeat") or 1)), 1)
    r = (1.0 if u >= 1 else (u * rep) % 1.0) if rep > 1 else u
    sym = beam.get("sym") or "none"
    m = n // 2 if sym in ("double", "double_mirror") else n
    if m < 1:
        return
    light = num_at(beam, "light", r) * float(beam.get("strength", 1) if beam.get("strength") is not None else 1) * inst.get("strength", 1.0)
    if light <= 0:
        return
    shift = shift_led(inst["shift"][0], m) * inst["shift"][1] if inst.get("shift") else 0.0
    c = num_at(beam, "pos", r, m) + shift
    ahead = num_at(beam, "pos", min(r + 0.002, 1.0), m) - num_at(beam, "pos", max(r - 0.002, 0.0), m)
    direction = -1.0 if ahead < 0 else 1.0
    size = max(num_at(beam, "size", r, m), 0.0)
    half = size / 2
    soft = max(num_at(beam, "soft", r, m), 0.0)
    tail = max(num_at(beam, "tail", r, m), 0.0)
    stops = colors_at(beam, r, palette, inst.get("hue", 0.0))
    x = np.arange(m, dtype=np.float64)
    d = (x - c) * direction
    a = _profile(d, half, soft, tail) * light
    lit = a > 0
    if not lit.any():
        return
    x, d, a = x[lit].astype(int), d[lit], a[lit]
    col = gradient_at(stops, (d + half) / size if size > 0 else np.ones_like(d)) * a[:, None]
    if sym == "invert":
        groups = [m - 1 - x]
    elif sym == "mirror":
        groups = [x, m - 1 - x]
    elif sym == "double":
        groups = [x, x + m]
    elif sym == "double_mirror":
        groups = [x, n - 1 - x]
    else:
        groups = [x]
    for k, idx in enumerate(groups):
        if k == 1:  # второй образ не дублирует первый там, где они совпали
            keep = idx != groups[0]
            idx, part = idx[keep], col[keep]
        else:
            part = col
        if inst.get("flip"):
            idx = n - 1 - idx
        np.add.at(out, idx, part)


def apply_grade(out: np.ndarray, clip: dict, b: float) -> np.ndarray:
    u = (b - float(clip["start"])) / float(clip["length"])
    bright, sat, warm = num_at(clip, "bright", u), num_at(clip, "sat", u), num_at(clip, "warm", u)
    if sat != 1:
        top = out.max(axis=1, keepdims=True)
        out = top + (out - top) * sat
    k = min(max(warm, -1.0), 1.0) * 0.25
    return out * np.array([(1 + k) * bright, bright, (1 - k) * bright])


def render_strip(clips: list[dict], n: int, b: float, palette: Palette) -> np.ndarray:
    out = np.zeros((n, 3), np.float64)
    for clip in clips:
        if clip.get("type") != "group":
            continue
        start, length = float(clip["start"]), float(clip["length"])
        local = b - start
        if not 0 <= local < length:
            continue
        for inst in instances(clip):
            for beam in clip.get("beams") or []:
                if beam.get("hidden"):
                    continue
                age = local - inst["at"] - float(beam["at"])
                if 0 <= age < float(beam["length"]):
                    draw_beam(out, beam, age / float(beam["length"]), palette, inst)
    for clip in clips:
        if clip.get("type") == "grade" and float(clip["start"]) <= b < float(clip["start"]) + float(clip["length"]):
            out = apply_grade(out, clip, b)
    return np.clip(out, 0.0, 1.0).astype(np.float32)


class CompiledShow:
    """Сцена трека, готовая к кадрам: клипы каждой ленты по её ключу."""

    def __init__(self, data: dict, beats: list[float]):
        self.map = BeatMap(beats)
        self.strips: dict[str, list[dict]] = {}
        for key, strip in (data.get("strips") or {}).items():
            clips = [c for c in strip.get("clips") or [] if c.get("type") in ("group", "grade")]
            for c in clips:  # проверить сразу, а не в потоке кадров
                float(c["start"]), float(c["length"])
            self.strips[str(key)] = sorted(clips, key=lambda c: float(c["start"]))

    def render(self, t: float, space: Space, palette: Palette) -> np.ndarray:
        n = len(space.positions)
        clips = self.strips.get(space.key)
        if not clips:
            return np.zeros((n, 3), np.float32)
        return render_strip(clips, n, self.map.to_beat(t), palette)
