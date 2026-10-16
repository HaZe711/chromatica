"""Палитры: общий набор цветов для лент и экрана.

Палитра — 6 опорных цветов по кругу. Из них строится таблица (LUT) плавного
градиента в OKLab: перцептивном пространстве, где переходы между цветами не
проваливаются в серое. Цвета хранятся в тех же перцептивных значениях 0..1,
что рисуют эффекты (до гамма-коррекции ленты).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np

from chromatica.analysis.features import Features

N_COLORS = 6
LUT_SIZE = 60  # кратно N_COLORS: опорные цвета попадают точно в ячейки таблицы
SCENE = "__scene__"  # режим «как у сцены»: палитру выбирает открытая экранная сцена
AUTO = "__auto__"  # автовыбор: палитру выбирает характер музыки
DEFAULT_PRESET = "Радуга"

PRESETS: dict[str, list[tuple[float, float, float]]] = {
    "Радуга": [(1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 1.0, 1.0), (0.0, 0.0, 1.0), (1.0, 0.0, 1.0)],
    "Неон": [(1.0, 0.1, 0.6), (0.6, 0.1, 1.0), (0.1, 0.4, 1.0), (0.0, 0.9, 1.0), (0.2, 1.0, 0.5), (1.0, 0.9, 0.1)],
    "Закат": [(1.0, 0.75, 0.3), (1.0, 0.45, 0.15), (0.95, 0.2, 0.25), (0.7, 0.1, 0.45), (0.35, 0.1, 0.55), (0.95, 0.55, 0.55)],
    "Океан": [(0.0, 0.2, 0.5), (0.0, 0.45, 0.75), (0.0, 0.75, 0.8), (0.3, 0.95, 0.85), (0.85, 1.0, 0.95), (0.1, 0.3, 0.9)],
    "Лава": [(1.0, 0.95, 0.6), (1.0, 0.7, 0.1), (1.0, 0.35, 0.0), (0.85, 0.1, 0.0), (0.45, 0.02, 0.02), (1.0, 0.5, 0.2)],
    "Краски": [(0.05, 0.10, 0.35), (0.02, 0.32, 0.36), (0.93, 0.88, 0.76), (0.86, 0.55, 0.10), (0.62, 0.05, 0.10), (0.10, 0.04, 0.12)],
    "Аврора": [(0.1, 1.0, 0.5), (0.0, 0.8, 0.7), (0.1, 0.5, 0.9), (0.45, 0.2, 0.9), (0.85, 0.2, 0.75), (0.3, 0.95, 0.3)],
    "Синтвейв": [(1.0, 0.2, 0.75), (0.6, 0.15, 0.95), (0.15, 0.25, 0.9), (0.0, 0.9, 1.0), (1.0, 0.55, 0.2), (1.0, 0.85, 0.3)],
    "Янтарь": [(1.0, 0.8, 0.45), (1.0, 0.6, 0.2), (0.9, 0.4, 0.1), (1.0, 0.7, 0.35), (0.8, 0.35, 0.08), (1.0, 0.9, 0.7)],
}

# ---------- OKLab ----------

_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])
_M1_INV = np.linalg.inv(_M1)
_M2_INV = np.linalg.inv(_M2)


def _to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def to_oklab(rgb: np.ndarray) -> np.ndarray:
    return np.cbrt(_to_linear(np.asarray(rgb, np.float64)) @ _M1.T) @ _M2.T


def from_oklab(lab: np.ndarray) -> np.ndarray:
    lms = (np.asarray(lab, np.float64) @ _M2_INV.T) ** 3
    return _to_srgb(lms @ _M1_INV.T)


def build_lut(colors: np.ndarray, size: int = LUT_SIZE) -> np.ndarray:
    """Циклический градиент: цвет k стоит в позиции k / N_COLORS."""
    lab = to_oklab(colors)
    position = np.arange(size) / size * len(lab)
    index = np.floor(position).astype(int)
    frac = (position - index)[:, None]
    mixed = lab[index % len(lab)] * (1.0 - frac) + lab[(index + 1) % len(lab)] * frac
    return from_oklab(mixed).astype(np.float32)


@dataclass
class Palette:
    colors: np.ndarray  # [N_COLORS, 3]
    lut: np.ndarray  # [LUT_SIZE, 3]

    @classmethod
    def from_colors(cls, colors) -> Palette:
        colors = np.clip(np.asarray(colors, np.float32), 0.0, 1.0)
        return cls(colors, build_lut(colors))

    def sample(self, t) -> np.ndarray:
        """Цвет(а) градиента в позиции t (по кругу: 0 и 1 — один цвет). Возвращает [..., 3]."""
        t = np.asarray(t, np.float32)
        position = (t % 1.0) * len(self.lut)
        index = np.floor(position).astype(int)
        frac = (position - index)[..., None]
        return (self.lut[index % len(self.lut)] * (1.0 - frac) + self.lut[(index + 1) % len(self.lut)] * frac).astype(np.float32)

    def to_dict(self) -> dict:
        return {"colors": np.round(self.colors, 3).tolist(), "lut": np.round(self.lut, 3).tolist()}


# ---------- адаптация ----------

WARM_HUE = np.deg2rad(50.0)
COOL_HUE = np.deg2rad(235.0)


def adapt(colors: np.ndarray, f: Features) -> np.ndarray:
    """Подстраивает палитру под характер музыки.

    Яркий тембр (хэты, синты) уводит оттенки в холодную сторону, гулкий бас —
    в тёплую; энергичная музыка делает цвета насыщеннее, спокойная — мягче.
    """
    lab = to_oklab(colors)
    lightness, a, b = lab[:, 0], lab[:, 1], lab[:, 2]
    chroma = np.hypot(a, b)
    hue = np.arctan2(b, a)

    warmth = f.brightness - 0.5  # > 0: тянем к холодному
    target = COOL_HUE if warmth > 0 else WARM_HUE
    delta = np.angle(np.exp(1j * (target - hue)))  # кратчайший поворот к цели
    hue = hue + delta * min(abs(warmth) * 0.7, 0.35)

    chroma = chroma * (0.6 + 0.6 * f.energy)
    lightness = lightness * (0.92 + 0.12 * f.energy)
    adapted = np.stack([lightness, chroma * np.cos(hue), chroma * np.sin(hue)], axis=1)
    return from_oklab(adapted).astype(np.float32)


# ---------- автовыбор палитры ----------


def palette_character(colors) -> tuple[float, float]:
    """Характер палитры: (теплота от -1 холодной до 1 тёплой, средняя насыщенность)."""
    lab = to_oklab(np.asarray(colors, np.float64))
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    hue = np.arctan2(lab[:, 2], lab[:, 1])
    total = chroma.sum()
    warmth = float((chroma * np.cos(hue - WARM_HUE)).sum() / total) if total > 1e-6 else 0.0
    return warmth, float(chroma.mean())


def music_character(f: Features) -> tuple[float, float]:
    """Какой палитры просит музыка: (теплота, насыщенность 0..1).
    Звонкий тембр — холоднее, гулкий — теплее; энергичная музыка — насыщеннее."""
    return (0.5 - f.brightness) * 2.0, f.energy


def rank_presets(candidates: dict[str, list], f: Features) -> list[tuple[float, str]]:
    """Пресеты по близости к характеру музыки, лучший первым: [(расстояние, имя)]."""
    want_warmth, want_saturation = music_character(f)
    characters = {name: palette_character(colors) for name, colors in candidates.items()}
    chromas = [c for _, c in characters.values()]
    low, high = min(chromas), max(chromas)
    ranked = []
    for name, (warmth, chroma) in characters.items():
        saturation = (chroma - low) / (high - low) if high - low > 1e-6 else 0.5
        distance = (warmth - want_warmth) ** 2 + 0.6 * (saturation - want_saturation) ** 2
        ranked.append((distance, name))
    return sorted(ranked)


class ChangeDetector:
    """Замечает, что музыка сменилась: новый трек (пауза между треками) или новая
    часть трека (звучание последних секунд устойчиво отличается от последних двадцати)."""

    SHORT = 3.0
    LONG = 20.0
    THRESHOLD = 0.22
    HOLD = 1.5  # столько секунд отличие должно держаться
    COOLDOWN = 8.0  # после срабатывания столько секунд новых не принимаем
    SILENCE = 1.5  # пауза дольше этого — граница треков

    def __init__(self):
        self._short: np.ndarray | None = None
        self._long: np.ndarray | None = None
        self._held = 0.0
        self._quiet = 0.0
        self._was_pause = False
        self._cooldown = 0.0

    def update(self, f: Features, dt: float) -> str | None:
        """Возвращает "track", "section" или None."""
        if f.level < 0.05:
            self._quiet += dt
            if self._quiet > self.SILENCE:
                self._was_pause = True
            return None
        self._quiet = 0.0
        if self._was_pause and f.level > 0.15:
            self._was_pause = False
            self._short = self._long = None  # новый трек: начинаем сравнение заново
            return "track"

        x = np.array([f.level, f.bass, f.mid, f.high])
        if self._short is None:
            self._short, self._long = x.copy(), x.copy()
            return None
        self._short += (x - self._short) * (1.0 - np.exp(-dt / self.SHORT))
        self._long += (x - self._long) * (1.0 - np.exp(-dt / self.LONG))
        self._cooldown = max(0.0, self._cooldown - dt)
        if self._cooldown == 0.0 and np.linalg.norm(self._short - self._long) > self.THRESHOLD:
            self._held += dt
            if self._held >= self.HOLD:
                # Новая часть становится точкой отсчёта для обоих средних.
                self._held = 0.0
                self._short, self._long = x.copy(), x.copy()
                self._cooldown = self.COOLDOWN
                return "section"
        else:
            self._held = 0.0
        return None


# ---------- состояние ----------


class PaletteManager:
    """Текущая палитра и её настройки.

    Два независимых уровня адаптивности:
    - откуда базовые цвета: пресет (возможно, изменённый вручную), палитра
      открытой сцены или автовыбор пресета по характеру музыки;
    - подстройка (adaptive): лёгкий сдвиг цветов внутри выбранной палитры.
    Живая палитра плавно перетекает к целевой, так что любая смена — переход.
    """

    TRANSITION = 1.2  # секунды
    AUTO_DWELL = 20.0  # минимум секунд на одной палитре при автовыборе
    AUTO_SETTLE = {"track": 6.0, "section": 4.0}  # ждём, пока медленные описатели догонят смену
    AUTO_MARGIN = 0.05  # насколько новый пресет должен быть ближе к музыке, чтобы сменить
    AUTO_DRIFT_CHECK = 30.0  # постепенные изменения проверяем раз в столько секунд
    AUTO_DRIFT_MARGIN = 0.15
    REASONS = {
        "start": "по текущей музыке",
        "track": "новый трек",
        "section": "новая часть трека",
        "drift": "музыка постепенно сменилась",
    }

    def __init__(self, saved: dict | None = None, on_change=None):
        saved = saved or {}
        self._lock = threading.Lock()
        self._on_change = on_change
        self.user_presets: dict[str, list] = {
            name: colors for name, colors in saved.get("user_presets", {}).items() if _valid(colors)
        }
        mode = saved.get("mode", SCENE)
        self.mode = mode if mode in (SCENE, AUTO, "preset") else SCENE
        self.preset = saved.get("preset", DEFAULT_PRESET)
        if not self._exists(self.preset):
            self.preset = DEFAULT_PRESET
        colors = saved.get("colors")
        self.colors = np.asarray(colors if _valid(colors) else self._preset_colors(self.preset), np.float32)
        self.modified = bool(saved.get("modified", False))
        self.adaptive = bool(saved.get("adaptive", False))
        self.scene_palette = DEFAULT_PRESET

        candidates = saved.get("auto_candidates")
        self.auto_candidates = [n for n in candidates if self._exists(n)] if isinstance(candidates, list) else []
        if not self.auto_candidates:
            self.auto_candidates = list(PRESETS)
        self.auto_current = self.auto_candidates[0]
        self.auto_reason = ""
        self._auto_since = 0.0
        self._auto_pending: tuple[float, str] | None = None  # (сколько ещё ждать, причина)
        self._auto_drift_timer = 0.0
        self._auto_needs_pick = self.mode == AUTO
        self._detector = ChangeDetector()
        self._live_lab = to_oklab(self.base_colors())

    # ----- чтение -----

    def base_colors(self) -> np.ndarray:
        if self.mode == SCENE:
            return np.asarray(self._preset_colors(self.scene_palette), np.float32)
        if self.mode == AUTO:
            return np.asarray(self._preset_colors(self.auto_current), np.float32)
        return self.colors

    def update(self, f: Features, dt: float) -> Palette:
        """Шаг плавного перехода к целевой палитре; вызывается каждый кадр."""
        switched = self._auto_step(f, dt)
        with self._lock:
            target = self.base_colors()
            if self.adaptive:
                target = adapt(target, f)
            target_lab = to_oklab(target)
        if switched:
            self._changed(persist=False)
        k = 1.0 - np.exp(-dt / (self.TRANSITION / 3.0)) if dt > 0 else 1.0
        self._live_lab = self._live_lab + (target_lab - self._live_lab) * k
        return Palette.from_colors(from_oklab(self._live_lab))

    def state(self) -> dict:
        with self._lock:
            return {
                "mode": self.mode,
                "preset": self.preset,
                "colors": _rounded(self.base_colors()),
                "modified": self.modified and self.mode == "preset",
                "adaptive": self.adaptive,
                "scene_palette": self.scene_palette,
                "auto_current": self.auto_current,
                "auto_candidates": list(self.auto_candidates),
                "auto_reason": self.auto_reason,
                "presets": [{"name": name, "builtin": True} for name in PRESETS]
                + [{"name": name, "builtin": False} for name in self.user_presets],
            }

    def to_settings(self) -> dict:
        return {
            "mode": self.mode,
            "preset": self.preset,
            "colors": _rounded(self.colors),
            "modified": self.modified,
            "adaptive": self.adaptive,
            "auto_candidates": list(self.auto_candidates),
            "user_presets": self.user_presets,
        }

    # ----- команды -----

    def select(self, name: str) -> None:
        with self._lock:
            if name == SCENE:
                self.mode = SCENE
            elif name == AUTO:
                self.mode = AUTO
                self._auto_needs_pick = True
            elif self._exists(name):
                self.mode, self.preset = "preset", name
                self.colors = np.asarray(self._preset_colors(name), np.float32)
                self.modified = False
        self._changed()

    def set_color(self, index: int, rgb) -> None:
        if not 0 <= index < N_COLORS or not _valid([rgb], 1):
            return
        with self._lock:
            if self.mode != "preset":  # правка палитры сцены или автовыбора превращает её в выбранный пресет
                source = self.scene_palette if self.mode == SCENE else self.auto_current
                self.mode, self.preset = "preset", source
                self.colors = np.asarray(self._preset_colors(source), np.float32)
            self.colors = self.colors.copy()
            self.colors[index] = np.clip(np.asarray(rgb, np.float32), 0.0, 1.0)
            self.modified = True
        self._changed()

    def save(self, name: str) -> bool:
        name = name.strip()[:40]
        if not name or name in PRESETS or name in (SCENE, AUTO):
            return False
        with self._lock:
            self.user_presets[name] = _rounded(self.base_colors())
            self.mode, self.preset, self.modified = "preset", name, False
            self.colors = np.asarray(self.user_presets[name], np.float32)
        self._changed()
        return True

    def reset(self) -> None:
        """Возвращает цвета выбранного пресета к сохранённым."""
        with self._lock:
            if self.mode == "preset":
                self.colors = np.asarray(self._preset_colors(self.preset), np.float32)
                self.modified = False
        self._changed()

    def delete(self, name: str) -> None:
        with self._lock:
            if name not in self.user_presets:
                return
            del self.user_presets[name]
            if name in self.auto_candidates:
                self.auto_candidates.remove(name)
                if not self.auto_candidates:
                    self.auto_candidates = list(PRESETS)
            if self.auto_current == name:
                self.auto_current = self.auto_candidates[0]
            if self.mode == "preset" and self.preset == name:
                self.preset = DEFAULT_PRESET
                if not self.modified:
                    self.colors = np.asarray(self._preset_colors(DEFAULT_PRESET), np.float32)
        self._changed()

    def set_adaptive(self, enabled: bool) -> None:
        with self._lock:
            self.adaptive = bool(enabled)
        self._changed()

    def set_candidates(self, names: list[str]) -> None:
        """Какие пресеты участвуют в автовыборе (хотя бы один)."""
        with self._lock:
            names = [n for n in dict.fromkeys(names) if self._exists(n)]
            if not names:
                return
            self.auto_candidates = names
            if self.auto_current not in names:
                self._auto_needs_pick = True
        self._changed()

    def set_scene_palette(self, name: str) -> None:
        with self._lock:
            name = name if self._exists(name) else DEFAULT_PRESET
            if name == self.scene_palette:
                return
            self.scene_palette = name
        self._changed(persist=False)

    # ----- автовыбор -----

    def _auto_step(self, f: Features, dt: float) -> bool:
        """Следит за сменами в музыке и при необходимости меняет пресет. True — сменил."""
        event = self._detector.update(f, dt)
        with self._lock:
            if self.mode != AUTO:
                return False
            self._auto_since += dt
            self._auto_drift_timer += dt
            if event is not None:
                self._auto_pending = (self.AUTO_SETTLE[event], event)
            if self._auto_needs_pick:
                self._auto_needs_pick = False
                self._auto_pending = None
                return self._auto_switch(f, "start", margin=0.0, force=True)
            if self._auto_pending is not None:
                wait, reason = self._auto_pending
                wait -= dt
                if wait > 0:
                    self._auto_pending = (wait, reason)
                    return False
                self._auto_pending = None
                if reason == "track" or self._auto_since >= self.AUTO_DWELL:
                    return self._auto_switch(f, reason, self.AUTO_MARGIN)
                return False
            if self._auto_drift_timer >= self.AUTO_DRIFT_CHECK and self._auto_since >= self.AUTO_DWELL:
                self._auto_drift_timer = 0.0
                return self._auto_switch(f, "drift", self.AUTO_DRIFT_MARGIN)
            return False

    def _auto_switch(self, f: Features, reason: str, margin: float, force: bool = False) -> bool:
        candidates = {name: self._preset_colors(name) for name in self.auto_candidates}
        ranked = rank_presets(candidates, f)
        best_distance, best = ranked[0]
        if not force:
            if best == self.auto_current:
                return False
            current = next((d for d, n in ranked if n == self.auto_current), None)
            if current is not None and current - best_distance < margin:
                return False  # выигрыш слишком мал — не дёргаем палитру
        self.auto_current = best
        self.auto_reason = self.REASONS.get(reason, "")
        self._auto_since = 0.0
        self._auto_drift_timer = 0.0
        return True

    # ----- внутреннее -----

    def _exists(self, name: str) -> bool:
        return name in PRESETS or name in self.user_presets

    def _preset_colors(self, name: str) -> list:
        return self.user_presets.get(name) or PRESETS.get(name) or PRESETS[DEFAULT_PRESET]

    def _changed(self, persist: bool = True) -> None:
        if self._on_change is not None:
            self._on_change(persist)


def _rounded(colors: np.ndarray) -> list:
    return np.round(np.asarray(colors, np.float64), 4).tolist()


def _valid(colors, count: int = N_COLORS) -> bool:
    try:
        array = np.asarray(colors, np.float64)
    except (TypeError, ValueError):
        return False
    return array.shape == (count, 3) and bool(np.all(np.isfinite(array)))
