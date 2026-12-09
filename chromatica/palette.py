"""Палитры для экранной визуализации.

Палитра — 6 опорных цветов по кругу. Из них строится таблица (LUT) плавного
градиента в OKLab: перцептивном пространстве, где переходы между цветами не
проваливаются в серое. Цвета хранятся в тех же перцептивных значениях 0..1,
что рисуют эффекты (до гамма-коррекции ленты).
"""

from __future__ import annotations

import threading
from collections import deque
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

# Сдержанные циклические гаммы: светлый акцент окружён родственными оттенками.
PRESETS.update({
    "Перламутр": [(0.31, 0.25, 0.48), (0.59, 0.48, 0.70), (0.88, 0.72, 0.76), (0.96, 0.88, 0.75), (0.62, 0.80, 0.79), (0.35, 0.48, 0.65)],
    "Патина": [(0.06, 0.25, 0.29), (0.12, 0.53, 0.53), (0.50, 0.78, 0.69), (0.94, 0.80, 0.46), (0.65, 0.43, 0.22), (0.16, 0.34, 0.39)],
    "Полночь": [(0.07, 0.10, 0.29), (0.20, 0.23, 0.57), (0.42, 0.40, 0.76), (0.64, 0.78, 0.90), (0.16, 0.57, 0.65), (0.09, 0.27, 0.43)],
    "Медь и чернила": [(0.07, 0.16, 0.24), (0.12, 0.32, 0.41), (0.42, 0.62, 0.63), (0.91, 0.74, 0.53), (0.76, 0.40, 0.25), (0.34, 0.22, 0.30)],
    "Гранат": [(0.27, 0.06, 0.18), (0.57, 0.12, 0.28), (0.81, 0.32, 0.39), (0.94, 0.72, 0.48), (0.43, 0.40, 0.62), (0.22, 0.18, 0.38)],
    "Собор": [(0.09, 0.21, 0.56), (0.08, 0.42, 0.40), (0.88, 0.66, 0.22), (0.66, 0.11, 0.17), (0.34, 0.12, 0.44), (0.14, 0.16, 0.42)],
})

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

WARM_HUE = np.deg2rad(50.0)  # «тёплое» направление в OKLab (янтарь)


ADAPT_AXES = ("light", "warmth", "saturation")
FULL_ADAPT = {axis: 1.0 for axis in ADAPT_AXES}


def adapt(colors: np.ndarray, f: Features, weights: dict | None = None) -> np.ndarray:
    """Подстраивает палитру под настроение музыки (обоснование — docs/research).

    Цвет связан с музыкой через эмоцию, у которой две оси:
    - валентность (мажор ↔ минор) — светлота и теплота: мажор светлее и теплее,
      минор темнее и холоднее; чем меньше анализ уверен в тональности, тем слабее;
    - возбуждение (энергия) — насыщенность.
    Оси складываются: быстрый минор — тёмный и насыщенный (драма, мощь), а не
    «грустный»; медленный минор — тёмный, холодный и приглушённый.
    Тембр — как высота: звонкий светлее и чуть теплее, гулкий бас темнее.
    В брейкдауне палитра приглушается — выдох. Быстрая драматургия (вспышка на
    дропе) — дело шейдеров: палитра меняется плавно, за секунды.

    weights — сила каждой оси для сцены 0..1 (`// adapt:` в файле сцены):
    light — светлота, warmth — теплота, saturation — насыщенность.
    """
    w = {**FULL_ADAPT, **(weights or {})}
    lab = to_oklab(colors)
    lightness, a, b = lab[:, 0], lab[:, 1], lab[:, 2]

    sure = float(np.clip(f.harmony.key_confidence / 0.4, 0.0, 1.0))
    valence = (float(np.clip(f.harmony.mood, 0.0, 1.0)) - 0.5) * sure  # -0.5 минор … 0.5 мажор
    timbre = float(np.clip(f.brightness, 0.0, 1.0)) - 0.5  # -0.5 гулко … 0.5 звонко
    breakdown = float(np.clip(f.dynamics.breakdown, 0.0, 1.0))

    # Насыщенность — возбуждение, светлота — приятность (Valdez & Mehrabian).
    saturation = (0.75 + 0.5 * f.energy) * (1.0 + 0.3 * valence) * (1.0 - 0.35 * breakdown)
    light = 1.0 + 0.2 * valence + 0.12 * timbre
    a = a * (1.0 + (saturation - 1.0) * w["saturation"])
    b = b * (1.0 + (saturation - 1.0) * w["saturation"])
    lightness = lightness * (1.0 + (light - 1.0) * w["light"])

    # Теплота — сдвигом цветовой температуры, как баланс белого: вся палитра
    # уходит к янтарю или к синеве. Поворот оттенка по кругу вёл синий через
    # лиловый, а жёлтый — через болотно-зелёный.
    warmth = (0.8 * valence + 0.3 * timbre) * w["warmth"]  # > 0: теплее
    a = a + warmth * 0.025
    b = b + warmth * 0.07
    adapted = np.stack([lightness, a, b], axis=1)
    return from_oklab(adapted).astype(np.float32)


def parse_adapt(text: str) -> dict[str, float]:
    """`// adapt: 0.6` — все оси; `// adapt: light=1, warmth=0, saturation=0.7` — по осям."""
    text = text.strip()
    try:
        value = float(text)
        return {axis: float(np.clip(value, 0.0, 1.0)) for axis in ADAPT_AXES}
    except ValueError:
        pass
    result = dict(FULL_ADAPT)
    for part in text.split(","):
        key, _, value = part.partition("=")
        key = key.strip()
        if key in result:
            try:
                result[key] = float(np.clip(float(value), 0.0, 1.0))
            except ValueError:
                pass
    return result


# ---------- автовыбор палитры ----------


def palette_character(colors) -> tuple[float, float]:
    """Характер палитры: (теплота от -1 холодной до 1 тёплой, средняя насыщенность)."""
    lab = to_oklab(np.asarray(colors, np.float64))
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    hue = np.arctan2(lab[:, 2], lab[:, 1])
    total = chroma.sum()
    warmth = float((chroma * np.cos(hue - WARM_HUE)).sum() / total) if total > 1e-6 else 0.0
    return warmth, float(chroma.mean())


# Характер музыки — точка в четырёх измерениях, каждое 0..1.
MOOD_KEYS = ("energy", "punch", "density", "brightness")
MOOD_LABELS = ("энергия", "панч", "плотность", "яркость")
MOOD_WEIGHTS = np.array([1.0, 1.0, 0.8, 0.9])

# Музыкальные профили встроенных пресетов: под какую музыку палитра задумана.
# Пресет может описывать несколько типов музыки, выбирается ближайший пример.
#                          энергия панч плотн. яркость
PROFILES: dict[str, list[tuple[float, float, float, float]]] = {
    "Радуга":   [(0.60, 0.55, 0.55, 0.50)],                            # вечеринка, поп — универсальная
    "Неон":     [(0.80, 0.90, 0.60, 0.60)],                            # электроника, танцевальная
    "Закат":    [(0.45, 0.35, 0.40, 0.35)],                            # тёплый поп, соул, R&B
    "Океан":    [(0.25, 0.10, 0.25, 0.70)],                            # чил, светлый эмбиент
    "Лава":     [(0.85, 0.75, 0.55, 0.20), (0.75, 0.45, 0.85, 0.70)],  # тяжёлый бас; рок и металл
    "Краски":   [(0.50, 0.30, 0.60, 0.50)],                            # инди, живая инструментальная
    "Аврора":   [(0.20, 0.05, 0.15, 0.55)],                            # эмбиент, разреженное
    "Синтвейв": [(0.65, 0.80, 0.40, 0.45)],                            # ровный бит, ретро
    "Янтарь":   [(0.20, 0.05, 0.35, 0.30)],                            # акустика, тёплое и спокойное
}

PROFILES.update({
    "Перламутр": [(0.28, 0.12, 0.30, 0.48)],  # мягкая мелодичная электроника
    "Патина": [(0.58, 0.65, 0.48, 0.38)],  # упругий грув, органическая электроника
    "Полночь": [(0.48, 0.55, 0.30, 0.65)],  # глубокая атмосферная электроника
    "Медь и чернила": [(0.38, 0.25, 0.48, 0.28)],  # тёплая инструментальная музыка
    "Гранат": [(0.65, 0.40, 0.70, 0.42)],  # насыщенная оркестровая музыка
    "Собор": [(0.45, 0.30, 0.55, 0.38)],  # величественная вокальная, неоклассика, арт-поп
})

MAX_EXAMPLES = 12  # примеров «подходит к этой музыке» на пресет


def mood_vector(f: Features) -> np.ndarray:
    return np.array([getattr(f, key) for key in MOOD_KEYS], np.float64)


def derived_profile(colors) -> list[tuple[float, ...]]:
    """Профиль для своего пресета без примеров — догадка по цветам: тёплые
    палитры к гулкой музыке, холодные к звонкой, насыщенные к энергичной."""
    warmth, chroma = palette_character(colors)
    energy = float(np.clip(chroma / 0.25, 0.0, 1.0))
    return [(energy, energy, energy, float(np.clip(0.5 - warmth / 2, 0.0, 1.0)))]


def mood_distance(a, b) -> float:
    return float(np.sqrt((MOOD_WEIGHTS * (np.asarray(a) - np.asarray(b)) ** 2).sum()))


def rank_presets(anchors: dict[str, list], mood) -> list[tuple[float, str]]:
    """Пресеты по близости к музыке, лучший первым: [(расстояние, имя)].
    anchors — примеры для каждого пресета: встроенный профиль и запомненные случаи."""
    ranked = [(min(mood_distance(mood, a) for a in points), name) for name, points in anchors.items() if points]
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
    AUTO_DRIFT_MARGIN = 0.12
    LEARN_WINDOW = 15.0  # «подходит к этой музыке» — среднее за столько секунд звучания
    LEARN_MIN = 5.0  # меньше этого звука — пример не запоминаем
    MOOD_SAMPLE = 0.5  # как часто записываем характер музыки, секунд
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
            name: colors for name, colors in _dict(saved.get("user_presets")).items() if _valid(colors)
        }
        # Палитры, которые живут только в своей сцене: из файла сцены (scene_own,
        # приходят при её открытии) и свои палитры пользователя «для этой сцены».
        self.scene_name = ""
        self.scene_own: dict[str, list] = {}
        self.scene_adapt: dict[str, float] = dict(FULL_ADAPT)  # сила подстройки для открытой сцены
        self.scene_presets: dict[str, dict[str, list]] = {
            sname: {n: c for n, c in _dict(presets).items() if isinstance(n, str) and _valid(c)}
            for sname, presets in _dict(saved.get("scene_presets")).items() if isinstance(sname, str)
        }
        self.scene_presets = {k: v for k, v in self.scene_presets.items() if v}
        # Что выбрано в каждой сцене: режим, пресет, цвета с правками.
        self.scene_choices: dict[str, dict] = {
            sname: choice for sname, choice in _dict(saved.get("scene_choices")).items()
            if isinstance(sname, str) and isinstance(choice, dict)
        }
        mode = saved.get("mode", SCENE)
        self.mode = mode if mode in (SCENE, AUTO, "preset") else SCENE
        self.preset = saved.get("preset", DEFAULT_PRESET)
        if not self._exists(self.preset):
            self.preset = DEFAULT_PRESET
        colors = saved.get("colors")
        self.colors = np.asarray(colors if _valid(colors) else self._preset_colors(self.preset), np.float32)
        self.modified = bool(saved.get("modified", False))
        self.adaptive = bool(saved.get("adaptive", True))
        self.scene_name = ""
        self.scene_palette = DEFAULT_PRESET
        self.scene_defaults: list[str] = []

        candidates = saved.get("auto_candidates")
        self.auto_candidates = [n for n in candidates if self._exists(n)] if isinstance(candidates, list) else []
        if not self.auto_candidates:
            self.auto_candidates = list(PRESETS)
        raw_scene_cands = saved.get("scene_candidates", {})
        self.scene_candidates: dict[str, list[str]] = {}
        if isinstance(raw_scene_cands, dict):
            for sname, names in raw_scene_cands.items():
                if isinstance(sname, str) and isinstance(names, list):
                    valid = [n for n in dict.fromkeys(names) if self._exists(n)]
                    if valid:
                        self.scene_candidates[sname] = valid
        self.auto_current = self.auto_candidates[0]
        self.auto_reason = ""
        self._auto_since = 0.0
        self._auto_pending: tuple[float, str] | None = None  # (сколько ещё ждать, причина)
        self._auto_drift_timer = 0.0
        self._auto_needs_pick = self.mode == AUTO
        self._detector = ChangeDetector()

        examples = saved.get("examples", {})
        self.examples: dict[str, list[list[float]]] = {
            name: [list(map(float, e)) for e in points if _valid([e[:3]], 1) and len(e) == len(MOOD_KEYS)][-MAX_EXAMPLES:]
            for name, points in (examples.items() if isinstance(examples, dict) else [])
            if isinstance(points, list) and self._exists(name)
        }
        self.mood = np.zeros(len(MOOD_KEYS))
        self._mood_history: deque[np.ndarray] = deque(maxlen=int(self.LEARN_WINDOW / self.MOOD_SAMPLE))
        self._mood_timer = 0.0
        self._publish_timer = 0.0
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
        self.mood = mood_vector(f)
        self._mood_timer += dt
        if self._mood_timer >= self.MOOD_SAMPLE:
            self._mood_timer = 0.0
            if f.level > 0.05:  # тишина в пример не входит
                with self._lock:
                    self._mood_history.append(self.mood.copy())
        switched = self._auto_step(f, dt)
        self._publish_timer += dt
        if self._publish_timer >= 1.0:
            self._publish_timer = 0.0
            switched = True  # раз в секунду обновляем на пульте характер музыки и «почему выбрано»
        with self._lock:
            target = self.base_colors()
            if self.adaptive:
                target = adapt(target, f, self.scene_adapt)
            target_lab = to_oklab(target)
        if switched:
            self._changed(persist=False)
        k = 1.0 - np.exp(-dt / (self.TRANSITION / 3.0)) if dt > 0 else 1.0
        self._live_lab = self._live_lab + (target_lab - self._live_lab) * k
        return Palette.from_colors(from_oklab(self._live_lab))

    def active_candidates(self) -> list[str]:
        """Пул пресетов для автовыбора: настройки текущей сцены → её палитры и подходящие → общий список."""
        if self.scene_name and self.scene_name in self.scene_candidates:
            valid = [n for n in self.scene_candidates[self.scene_name] if self._exists(n)]
            if valid:
                return valid
        # По умолчанию: палитры из файла сцены + подходящие общие из `// palettes:`.
        defaults = list(dict.fromkeys([*self.scene_own, *self.scene_defaults]))
        valid = [n for n in defaults if self._exists(n)]
        if valid:
            return valid
        return list(self.auto_candidates)

    def state(self) -> dict:
        with self._lock:
            active = self.active_candidates()
            return {
                "mode": self.mode,
                "preset": self.preset,
                "colors": _rounded(self.base_colors()),
                "modified": self.modified and self.mode == "preset",
                "adaptive": self.adaptive,
                "scene_name": self.scene_name,
                "scene_palette": self.scene_palette,
                "scene_defaults": [n for n in self.scene_defaults if self._exists(n)],
                "scene_custom_candidates": bool(self.scene_name and self.scene_name in self.scene_candidates),
                "auto_current": self.auto_current,
                "auto_candidates": active,
                "auto_reason": self.auto_reason,
                "mood": [round(float(x), 2) for x in self.mood],
                "mood_labels": list(MOOD_LABELS),
                "ranking": [
                    [name, round(distance, 2)]
                    for distance, name in rank_presets(self._anchors(active), self.mood)[:3]
                ],
                "examples": {name: len(points) for name, points in self.examples.items() if points},
                "current": self._current_name(),
                "presets": self._preset_list(),
            }

    def to_settings(self) -> dict:
        return {
            "mode": self.mode,
            "preset": self.preset,
            "colors": _rounded(self.colors),
            "modified": self.modified,
            "adaptive": self.adaptive,
            "auto_candidates": list(self.auto_candidates),
            "scene_candidates": {k: list(v) for k, v in self.scene_candidates.items()},
            "examples": self.examples,
            "user_presets": self.user_presets,
            "scene_presets": self.scene_presets,
            "scene_choices": self._all_choices(),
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

    def save(self, name: str, colors=None, scene_only: bool = False) -> bool:
        """Своя палитра: для всех сцен или (scene_only) только для открытой."""
        name = name.strip()[:40]
        if not name or name in PRESETS or name in (SCENE, AUTO) or name in self.scene_own:
            return False
        if colors is not None and not _valid(colors):
            return False
        with self._lock:
            base = _rounded(np.clip(np.asarray(colors, np.float32), 0.0, 1.0) if colors is not None else self.base_colors())
            if scene_only and self.scene_name:
                self.scene_presets.setdefault(self.scene_name, {})[name] = base
                self.user_presets.pop(name, None)  # одно имя — одна палитра
            else:
                self.user_presets[name] = base
                self._scene_user().pop(name, None)
            self.mode, self.preset, self.modified = "preset", name, False
            self.colors = np.asarray(base, np.float32)
            # Новая кастомная палитра сразу включается в пул текущей сцены.
            if self.scene_name:
                pool = self.active_candidates()
                if name not in pool:
                    self.scene_candidates[self.scene_name] = [*pool, name]
            elif name not in self.auto_candidates:
                self.auto_candidates.append(name)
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
            scene_user = self._scene_user()
            if name in scene_user:
                del scene_user[name]
                if not scene_user:
                    self.scene_presets.pop(self.scene_name, None)
            elif name in self.user_presets:
                del self.user_presets[name]
            else:
                return
            self.examples.pop(name, None)
            if name in self.auto_candidates:
                self.auto_candidates.remove(name)
                if not self.auto_candidates:
                    self.auto_candidates = list(PRESETS)
            for sname in list(self.scene_candidates):
                cleaned = [n for n in self.scene_candidates[sname] if n != name]
                if cleaned:
                    self.scene_candidates[sname] = cleaned
                else:
                    del self.scene_candidates[sname]
            if self.auto_current == name:
                self.auto_current = self.active_candidates()[0]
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
        """Какие пресеты участвуют в автовыборе (для текущей сцены или глобально)."""
        with self._lock:
            names = [n for n in dict.fromkeys(names) if self._exists(n)]
            if not names:
                return
            if self.scene_name:
                self.scene_candidates[self.scene_name] = names
            else:
                self.auto_candidates = names
            if self.auto_current not in names:
                self._auto_needs_pick = True
        self._changed()

    def reset_scene_candidates(self) -> None:
        """Сбрасывает список участников автовыбора текущей сцены к её дефолту."""
        with self._lock:
            if not self.scene_name or self.scene_name not in self.scene_candidates:
                return
            del self.scene_candidates[self.scene_name]
            if self.auto_current not in self.active_candidates():
                self._auto_needs_pick = True
        self._changed()

    def learn(self) -> tuple[bool, str]:
        """«Эта палитра подходит к этой музыке»: запоминает характер последних
        секунд звучания как пример для текущей палитры."""
        with self._lock:
            history = list(self._mood_history)
            name = self._current_name()
            if len(history) * self.MOOD_SAMPLE < self.LEARN_MIN:
                return False, "Мало звука: дайте музыке поиграть хотя бы 5 секунд"
            example = [round(float(x), 3) for x in np.mean(history, axis=0)]
            points = self.examples.setdefault(name, [])
            points.append(example)
            del points[:-MAX_EXAMPLES]
            if self.scene_name:
                pool = self.active_candidates()
                if name not in pool:
                    self.scene_candidates[self.scene_name] = [*pool, name]
        self._changed()
        return True, f"Запомнил: «{name}» подходит к такой музыке (примеров: {len(points)})"

    def forget(self, name: str) -> None:
        with self._lock:
            self.examples.pop(name, None)
        self._changed()

    def set_scene_palette(
        self, name: str, scene: str = "", defaults: list[str] | None = None, own: dict | None = None,
        adapt_weights: dict | None = None,
    ) -> None:
        """Открыта сцена: её родная палитра, подходящие общие и свои палитры из файла.
        При смене сцены запоминает выбор прошлой и возвращает выбор новой."""
        with self._lock:
            switching = bool(scene) and scene != self.scene_name
            clean_own = {n: _rounded(c) for n, c in _dict(own).items() if isinstance(n, str) and _valid(c)}
            own_changed = own is not None and clean_own != self.scene_own
            if switching:
                if self.scene_name:
                    self.scene_choices[self.scene_name] = self._choice()
                self.scene_name = scene
            if own is not None or switching:
                self.scene_own = clean_own if own is not None else {}
            if adapt_weights is not None or switching:
                self.scene_adapt = {**FULL_ADAPT, **(adapt_weights or {})}
            name = name if self._exists(name) else DEFAULT_PRESET
            clean_defaults = [n for n in (defaults or []) if self._exists(n)]
            changed = (
                switching
                or own_changed
                or name != self.scene_palette
                or (defaults is not None and clean_defaults != self.scene_defaults)
            )
            if not changed:
                return
            self.scene_palette = name
            if switching:
                self._restore_choice(self.scene_choices.get(scene))
            if defaults is not None:
                self.scene_defaults = clean_defaults
            if self.mode == AUTO and self.auto_current not in self.active_candidates():
                self._auto_needs_pick = True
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
        ranked = rank_presets(self._anchors(self.active_candidates()), mood_vector(f))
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

    def _anchors(self, names) -> dict[str, list]:
        """Примеры для каждого пресета: встроенный профиль (или догадка по цветам)
        плюс запомненные «подходит к этой музыке»."""
        result = {}
        for name in names:
            base = PROFILES.get(name) or derived_profile(self._preset_colors(name))
            result[name] = list(base) + self.examples.get(name, [])
        return result

    def _current_name(self) -> str:
        if self.mode == SCENE:
            return self.scene_palette
        if self.mode == AUTO:
            return self.auto_current
        return self.preset

    def _scene_user(self) -> dict[str, list]:
        """Свои палитры пользователя для открытой сцены (пустой словарь — нет)."""
        return self.scene_presets.get(self.scene_name, {}) if self.scene_name else {}

    def _exists(self, name: str) -> bool:
        return name in self.scene_own or name in self._scene_user() or name in self.user_presets or name in PRESETS

    def _preset_colors(self, name: str) -> list:
        return (
            self.scene_own.get(name)
            or self._scene_user().get(name)
            or self.user_presets.get(name)
            or PRESETS.get(name)
            or PRESETS[DEFAULT_PRESET]
        )

    def _preset_list(self) -> list[dict]:
        """Палитры, доступные в открытой сцене: сначала её собственные, потом общие.
        scope: scene — из файла сцены, scene_user — своя для этой сцены,
        user — своя для всех, builtin — встроенная."""
        result, seen = [], set()
        groups = [
            (self.scene_own, "scene"), (self._scene_user(), "scene_user"),
            (self.user_presets, "user"), (PRESETS, "builtin"),
        ]
        for presets, scope in groups:
            for name, colors in presets.items():
                if name in seen:
                    continue
                seen.add(name)
                result.append({"name": name, "builtin": scope in ("scene", "builtin"), "scope": scope, "colors": _rounded(colors)})
        return result

    def _choice(self) -> dict:
        return {"mode": self.mode, "preset": self.preset, "colors": _rounded(self.colors), "modified": self.modified}

    def _restore_choice(self, choice: dict | None) -> None:
        """Выбор сцены; без запомненного — её родная палитра."""
        choice = choice if isinstance(choice, dict) else {}
        mode = choice.get("mode", SCENE)
        preset = choice.get("preset", "")
        if mode == "preset" and not self._exists(preset):
            mode = SCENE
        self.mode = mode if mode in (SCENE, AUTO, "preset") else SCENE
        if self.mode == "preset":
            self.preset = preset
            colors = choice.get("colors")
            self.modified = bool(choice.get("modified")) and _valid(colors)
            self.colors = np.asarray(colors if self.modified else self._preset_colors(preset), np.float32)
        else:
            self.modified = False
        if self.mode == AUTO:
            self._auto_needs_pick = True

    def _all_choices(self) -> dict[str, dict]:
        choices = dict(self.scene_choices)
        if self.scene_name:
            choices[self.scene_name] = self._choice()
        return choices

    def _changed(self, persist: bool = True) -> None:
        if self._on_change is not None:
            self._on_change(persist)


def _rounded(colors: np.ndarray) -> list:
    return np.round(np.asarray(colors, np.float64), 4).tolist()


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _valid(colors, count: int = N_COLORS) -> bool:
    try:
        array = np.asarray(colors, np.float64)
    except (TypeError, ValueError):
        return False
    return array.shape == (count, 3) and bool(np.all(np.isfinite(array)))
