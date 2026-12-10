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
from chromatica.palette_gen import (
    FreePaletteSpec,
    MAX_TASTE_EXAMPLES,
    TASTE_WEIGHTS,
    fit_srgb_oklab,
    from_oklab,
    generate_palette,
    infer_scene_spec,
    oklab_palette_distance,
    parse_free_palette,
    prune_conflicting_taste,
    scene_taste_score,
    taste_preset_delta,
    to_oklab,
)

N_COLORS = 6
LUT_SIZE = 60  # кратно N_COLORS: опорные цвета попадают точно в ячейки таблицы
SCENE = "__scene__"  # режим «как у сцены»: палитру выбирает открытая экранная сцена
AUTO = "__auto__"  # автовыбор: палитру выбирает характер музыки
FREE = "__free__"  # свободный режим: палитра генерируется в OKLab прямо из музыки и вкуса
DEFAULT_PRESET = "Радуга"

_NOTE_INDEX = {n: i for i, n in enumerate(("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"))}


def _harmony_hue(harmony) -> float | None:
    """Корень аккорда (или тональности) по квинтовому кругу 0..1 — как uChordHue в visual.js."""
    src = harmony.chord or (harmony.key.split()[0] if harmony.key else "")
    if not src:
        return None
    root = src[:-1] if src.endswith("m") else src
    idx = _NOTE_INDEX.get(root)
    return ((idx * 7) % 12) / 12.0 if idx is not None else None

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

# ---------- LUT и палитра ----------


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


@dataclass(slots=True)
class MusicalPortrait:
    """Музыкальный портрет части трека (для относительного грейдинга глав)."""

    energy: float = 0.0
    brightness: float = 0.5
    valence: float = 0.0  # -0.5 минор … +0.5 мажор (с учётом key_confidence)
    pitch_h: float = 0.5  # 0..1 высота мелодии
    pitch_w: float = 0.0  # 0..1 уверенность наличия мелодии


def portrait_from_features(f: Features) -> MusicalPortrait:
    sure = float(np.clip(f.harmony.key_confidence / 0.4, 0.0, 1.0))
    valence = (float(np.clip(f.harmony.mood, 0.0, 1.0)) - 0.5) * sure
    has_pitch = f.pitch.hz > 0.0 and f.pitch.confidence >= 0.25 and f.pitch.melody >= 0.3
    return MusicalPortrait(
        energy=float(np.clip(f.energy, 0.0, 1.0)),
        brightness=float(np.clip(f.brightness, 0.0, 1.0)),
        valence=valence,
        pitch_h=f.pitch.height if has_pitch else 0.5,
        pitch_w=float(np.clip(f.pitch.melody * f.pitch.confidence, 0.0, 1.0)) if has_pitch else 0.0,
    )


def compute_chapter_grade(
    current: MusicalPortrait, home: MusicalPortrait, chapter: int,
) -> tuple[float, float, float]:
    """Сдвиг (светлота, теплота, насыщенность) главы относительно домашней части A.

    Опирается на то, как изменилась музыка: выше/мажорнее/энергичнее — светлее,
    теплее и сочнее; тише/минорнее/ниже — прохладнее и глубже. Если музыкальные
    оси почти совпали (сменилась лишь аранжировка), даёт мягкий контраст по температуре.
    """
    if chapter <= 0:
        return (0.0, 0.0, 0.0)
    d_energy = float(np.clip(current.energy - home.energy, -1.0, 1.0))
    d_val = float(np.clip(current.valence - home.valence, -1.0, 1.0))
    d_bright = float(np.clip(current.brightness - home.brightness, -1.0, 1.0))
    pitch_trust = min(current.pitch_w, home.pitch_w)
    d_pitch = float(np.clip(current.pitch_h - home.pitch_h, -1.0, 1.0)) * pitch_trust

    grade_l = float(np.clip(0.20 * d_val + 0.14 * d_pitch + 0.10 * d_bright + 0.06 * d_energy, -0.10, 0.12))
    grade_w = float(np.clip(0.85 * d_val + 0.40 * d_energy + 0.30 * d_bright, -0.45, 0.45))
    grade_s = float(np.clip(0.32 * d_energy + 0.14 * d_val, -0.18, 0.22))

    # Если часть отличается лишь фактурой/ритмом (оси почти равны A),
    # добавляем деликатный чередующийся контраст температуры, чтобы главы читались.
    if abs(grade_w) < 0.12 and abs(grade_l) < 0.03:
        sign = 1.0 if (chapter % 2 == 1) else -1.0
        grade_w += sign * 0.18
        grade_l += sign * 0.025
    return (grade_l, grade_w, grade_s)


def adapt(
    colors: np.ndarray,
    f: Features,
    weights: dict | None = None,
    chapter_grade: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> np.ndarray:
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
    chapter_grade — устойчивый сдвиг главы (светлота, теплота, насыщенность)
    относительно домашней части трека.
    """
    w = {**FULL_ADAPT, **(weights or {})}
    lab = to_oklab(colors)
    lightness, a, b = lab[:, 0], lab[:, 1], lab[:, 2]

    sure = float(np.clip(f.harmony.key_confidence / 0.4, 0.0, 1.0))
    valence = (float(np.clip(f.harmony.mood, 0.0, 1.0)) - 0.5) * sure  # -0.5 минор … 0.5 мажор
    timbre = float(np.clip(f.brightness, 0.0, 1.0)) - 0.5  # -0.5 гулко … 0.5 звонко
    breakdown = float(np.clip(f.dynamics.breakdown, 0.0, 1.0))
    grade_l, grade_w, grade_s = chapter_grade

    # Насыщенность — возбуждение, светлота — приятность (Valdez & Mehrabian).
    saturation = (0.75 + 0.5 * f.energy) * (1.0 + 0.3 * valence) * (1.0 - 0.35 * breakdown) * (1.0 + grade_s)
    light = 1.0 + 0.2 * valence + 0.12 * timbre + grade_l
    a = a * (1.0 + (saturation - 1.0) * w["saturation"])
    b = b * (1.0 + (saturation - 1.0) * w["saturation"])
    lightness = lightness * (1.0 + (light - 1.0) * w["light"])

    # Теплота — сдвигом цветовой температуры, как баланс белого: вся палитра
    # уходит к янтарю или к синеве. Поворот оттенка по кругу вёл синий через
    # лиловый, а жёлтый — через болотно-зелёный.
    warmth = (0.8 * valence + 0.3 * timbre + grade_w) * w["warmth"]  # > 0: теплее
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


def palette_contrast(a_colors, b_colors) -> float:
    """Визуальный контраст двух палитр в OKLab, 0..1 (0 — одинаковые, ~1 — тепло↔холод)."""
    lab_a = to_oklab(np.asarray(a_colors, np.float64))
    lab_b = to_oklab(np.asarray(b_colors, np.float64))
    warm_a, chroma_a = palette_character(a_colors)
    warm_b, chroma_b = palette_character(b_colors)
    ab_diff = min(float(np.linalg.norm(lab_a[:, 1:].mean(axis=0) - lab_b[:, 1:].mean(axis=0))) / 0.16, 1.0)
    warm_diff = abs(warm_a - warm_b) * 0.5
    light_diff = min(abs(float(lab_a[:, 0].mean() - lab_b[:, 0].mean())) / 0.25, 1.0)
    chroma_diff = min(abs(chroma_a - chroma_b) / 0.12, 1.0)
    return float(np.clip(0.45 * ab_diff + 0.30 * warm_diff + 0.15 * light_diff + 0.10 * chroma_diff, 0.0, 1.0))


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


@dataclass
class _ChapterInfo:
    chapter: int
    last_seen: float
    mood: np.ndarray
    grade: tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass
class _PendingPart:
    part_start: int
    confidence: float
    wait: float
    settled: bool = False


def _clamp_float(value: object, lo: float, hi: float, default: float) -> float:
    try:
        x = float(value)
    except (TypeError, ValueError):
        return default
    if not np.isfinite(x):
        return default
    return float(min(max(x, lo), hi))


def _chapter_letter(chapter: int) -> str:
    if chapter < 0:
        return ""
    return chr(ord("A") + (chapter % 26))


def _octave_bpm_diff(bpm: float, ref_bpm: float) -> float:
    """Отличие темпа от опорного с учётом кратности 2× и 0.5× (ошибок октавы детектора)."""
    if bpm <= 0.0 or ref_bpm <= 0.0:
        return 0.0
    ratio = bpm / ref_bpm
    return min(abs(ratio - 1.0), abs(ratio - 2.0), abs(ratio - 0.5))


class PaletteManager:
    """Текущая палитра и её настройки.

    Два независимых уровня адаптивности:
    - откуда базовые цвета: пресет (возможно, изменённый вручную), палитра
      открытой сцены или автовыбор пресета по характеру музыки;
    - подстройка (adaptive): лёгкий сдвиг цветов внутри выбранной палитры.
    Колорскрипт (colorscript) ведёт цвет по главам трека (PartTracker + защита от
    склеек треков без паузы): в AUTO даёт контраст между соседними частями и
    возвращает палитру знакомой части, а в фиксированном режиме (при adaptive=True)
    делает деликатный грейдинг главы в рамках `// adapt:` сцены.
    Живая палитра плавно перетекает к целевой, так что любая смена — переход.
    """

    TRANSITION = 1.2  # секунды (ручной выбор)
    AUTO_SECTION_TRANSITION = 2.0  # секунды (плавный киношный переход между главами)
    AUTO_DWELL = 20.0  # минимум секунд на одной палитре при автовыборе (как было)
    AUTO_DWELL_CS = 18.0  # минимум секунд на одной палитре в колорскрипте
    AUTO_SETTLE = {"track": 6.0, "section": 4.0}  # ждём, пока медленные описатели догонят смену
    AUTO_TRACK_SETTLE_CS = 4.0  # ожидание на новом треке в колорскрипте
    START_SETTLE = 3.0  # секунд звука после тишины на старте перед первым подбором
    AUTO_MARGIN = 0.05  # насколько новый пресет должен быть ближе к музыке, чтобы сменить
    AUTO_DRIFT_CHECK = 30.0  # постепенные изменения проверяем раз в столько секунд
    AUTO_DRIFT_MARGIN = 0.12
    PART_CONFIDENCE = 0.45  # порог уверенности PartTracker (отсекает мелкий шум)
    PART_SETTLE_BEATS = 8  # долей до _resolve_last() в PartTracker (отсекает откаты и уточняет букву)
    PART_SETTLE_MAX = 3.0  # максимум секунд ожидания уточнения границы
    DEFER_WINDOW = 8.0  # если до окончания dwell осталось не больше столько секунд, откладываем смену
    SECTION_TTL = 240.0  # секунд (~1 трек): дольше не звучавшая буква забывается (для склеек без пауз)
    RECENT_WINDOW = 120.0  # окно «недавно использованных» палитр (для длинных миксов без пауз)
    CHAPTER_TOLERANCE = 0.22  # допустимый отход от #1 по mood_distance ради контраста глав
    RETURN_TOLERANCE = 0.24  # допустимый отход от #1 для возврата палитры знакомой части
    RETURN_MOOD_LIMIT = 0.38  # если характер части ушёл дальше, буква считается новой (склейка трека)
    CONTRAST_BONUS = 0.14  # вес визуального контраста в OKLab при выборе новой главы
    REUSE_PENALTY = 0.08  # мягкий штраф палитрам, недавно занятым другими главами
    GAPLESS_MIN_TRACK_AGE = 25.0  # раньше этого после старта трека не считаем смену новым треком
    GAPLESS_CONFIDENCE = 0.65  # порог уверенности границы для эвристики нового трека без паузы
    GAPLESS_BPM_JUMP = 0.12  # сдвиг темпа (с учётом октав 2×/0.5×) → новый трек без паузы
    GAPLESS_BPM_HOLD = 4.0  # столько секунд устойчивого нового темпа → склейка нового трека без паузы
    GAPLESS_MOOD_JUMP = 0.50  # резкий скачок характера на сильной границе → новый трек без паузы
    LEARN_WINDOW = 15.0  # «подходит к этой музыке» — среднее за столько секунд звучания
    LEARN_MIN = 5.0  # меньше этого звука — пример не запоминаем (legacy learn)
    REACT_MIN = 1.5  # минимальный отрезок звука для мгновенного ♡ / 👎 на нижней панели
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
        self.scene_free_explicit: dict = {}  # слот `// free-palette:` открытой сцены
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
        self.mode = mode if mode in (SCENE, AUTO, FREE, "preset") else SCENE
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
        self.scene_free_spec: FreePaletteSpec = infer_scene_spec(self._preset_colors(self.scene_palette))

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
        self._waiting_for_audio = False
        self._auto_reconcile = False
        self._detector = ChangeDetector()

        # Колорскрипт по главам трека и его настраиваемые параметры.
        self.colorscript = bool(saved.get("colorscript", True))
        self.cs_sensitivity = _clamp_float(saved.get("cs_sensitivity", 0.5), 0.0, 1.0, 0.5)
        self.cs_dwell = _clamp_float(saved.get("cs_dwell", self.AUTO_DWELL_CS), 5.0, 60.0, self.AUTO_DWELL_CS)
        self.cs_contrast = _clamp_float(saved.get("cs_contrast", 0.65), 0.0, 1.0, 0.65)
        self._elapsed = 0.0
        self._transition = self.TRANSITION
        self._last_event_id = 0
        self._sound_since = 0.0
        self._silence_since = 0.0
        self._track_started_at = 0.0
        self._track_bpm = 0.0
        self._bpm_jump_held = 0.0
        self._track_mood: np.ndarray | None = None
        self._portrait = MusicalPortrait()
        self._home_portrait: MusicalPortrait | None = None
        self._part_pending: _PendingPart | None = None
        self._last_part_event_at = -1e9
        self._section_chapters: dict[int, _ChapterInfo] = {}  # метка PartTracker → глава трека
        self._section_palettes: dict[int, str] = {}  # номер главы → палитра (для текущей сцены)
        self._palette_used_at: dict[str, float] = {}  # палитра → когда последний раз выбиралась
        self._cs_chapter = 0
        self._cs_grade: tuple[float, float, float] = (0.0, 0.0, 0.0)
        self._grade_since = 0.0
        self._next_chapter = 1
        self._deferred_chapter: tuple[int, bool] | None = None  # (глава, is_return) в ожидании dwell

        # Свободный режим («из музыки») и вкусовой калибратор.
        self.free_colors = np.asarray(self._preset_colors(self.scene_palette), np.float32)
        self.free_reason = ""
        self._free_chapter_colors: dict[int, np.ndarray] = {}
        self._free_home_hue: float | None = None
        self._free_gen_mood: np.ndarray | None = None
        self._free_needs_gen = self.mode == FREE
        self._free_variation = 0
        self._last_chord_hue = 0.0
        self.taste_examples: list[dict] = _clean_taste_examples(saved.get("taste_examples"))
        self._taste_seq = 0
        self._last_taste_undo: dict | None = None

        examples = saved.get("examples", {})
        self.examples: dict[str, list[list[float]]] = {
            name: [list(map(float, e)) for e in points if _valid([e[:3]], 1) and len(e) == len(MOOD_KEYS)][-MAX_EXAMPLES:]
            for name, points in (examples.items() if isinstance(examples, dict) else [])
            if isinstance(points, list) and self._exists(name)
        }
        self.mood = np.zeros(len(MOOD_KEYS))
        self._mood_history: deque[np.ndarray] = deque(maxlen=int(self.LEARN_WINDOW / self.MOOD_SAMPLE))
        self._taste_history: deque[np.ndarray] = deque(maxlen=int(self.LEARN_WINDOW / self.MOOD_SAMPLE))
        self._mood_timer = 0.0
        self._publish_timer = 0.0
        self._live_lab = to_oklab(self.base_colors())

    # ----- чтение -----

    def base_colors(self) -> np.ndarray:
        if self.mode == SCENE:
            return np.asarray(self._preset_colors(self.scene_palette), np.float32)
        if self.mode == AUTO:
            return np.asarray(self._preset_colors(self.auto_current), np.float32)
        if self.mode == FREE:
            return self.free_colors
        return self.colors

    def update(self, f: Features, dt: float) -> Palette:
        """Шаг плавного перехода к целевой палитре; вызывается каждый кадр."""
        dt = max(float(dt), 0.0)
        self._elapsed += dt
        self.mood = mood_vector(f)
        ch = _harmony_hue(f.harmony)
        if ch is not None:
            self._last_chord_hue = ch
        self._mood_timer += dt
        if self._mood_timer >= self.MOOD_SAMPLE:
            self._mood_timer = 0.0
            if f.level > 0.05:  # тишина в пример не входит
                cur_p = portrait_from_features(f)
                fp = np.array(
                    [f.energy, f.punch, f.density, f.brightness, 0.5 + cur_p.valence,
                     cur_p.pitch_h if cur_p.pitch_w > 0.1 else 0.5],
                    np.float64,
                )
                with self._lock:
                    self._mood_history.append(self.mood.copy())
                    self._taste_history.append(fp)
        switched = self._auto_step(f, dt)
        self._publish_timer += dt
        if self._publish_timer >= 1.0:
            self._publish_timer = 0.0
            switched = True  # раз в секунду обновляем на пульте характер музыки и «почему выбрано»
        with self._lock:
            target = self.base_colors()
            if self.adaptive:
                if self.colorscript and self.mode not in (AUTO, FREE) and self.cs_contrast > 0.0:
                    scale = self.cs_contrast / 0.65
                    grade = (
                        float(np.clip(self._cs_grade[0] * scale, -0.15, 0.18)),
                        float(np.clip(self._cs_grade[1] * scale, -0.60, 0.60)),
                        float(np.clip(self._cs_grade[2] * scale, -0.25, 0.30)),
                    )
                else:
                    grade = (0.0, 0.0, 0.0)
                target = adapt(target, f, self.scene_adapt, chapter_grade=grade)
            target_lab = to_oklab(target)
            transition = self._transition
        if switched:
            self._changed(persist=False)
        k = 1.0 - np.exp(-dt / (transition / 3.0)) if dt > 0 else 1.0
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
            scene_taste = [ex for ex in self.taste_examples if not self.scene_name or ex.get("scene") == self.scene_name]
            taste_likes = sum(1 for ex in scene_taste if int(ex.get("sign", 1)) > 0)
            taste_dislikes = len(scene_taste) - taste_likes
            taste_likes_total = sum(1 for ex in self.taste_examples if int(ex.get("sign", 1)) > 0)
            taste_dislikes_total = len(self.taste_examples) - taste_likes_total
            return {
                "mode": self.mode,
                "preset": self.preset,
                "colors": _rounded(self.base_colors()),
                "modified": self.modified and self.mode == "preset",
                "adaptive": self.adaptive,
                "colorscript": self.colorscript,
                "cs_sensitivity": round(self.cs_sensitivity, 2),
                "cs_dwell": round(self.cs_dwell, 1),
                "cs_contrast": round(self.cs_contrast, 2),
                "section_chapter": _chapter_letter(self._cs_chapter) if self._section_chapters else "",
                "scene_name": self.scene_name,
                "scene_palette": self.scene_palette,
                "scene_defaults": [n for n in self.scene_defaults if self._exists(n)],
                "scene_custom_candidates": bool(self.scene_name and self.scene_name in self.scene_candidates),
                "auto_current": self.auto_current,
                "auto_candidates": active,
                "auto_reason": self.auto_reason,
                "free_reason": self.free_reason,
                "taste_count": len(scene_taste),
                "taste_likes": taste_likes,
                "taste_dislikes": taste_dislikes,
                "taste_total": len(self.taste_examples),
                "taste_likes_total": taste_likes_total,
                "taste_dislikes_total": taste_dislikes_total,
                "scene_free_spec": {
                    "style": self.scene_free_spec.style,
                    "light": [round(x, 2) for x in self.scene_free_spec.light],
                    "chroma": [round(x, 2) for x in self.scene_free_spec.chroma],
                    "hues": [round(x, 0) for x in self.scene_free_spec.hues] if self.scene_free_spec.hues else None,
                },
                "mood": [round(float(x), 2) for x in self.mood],
                "mood_labels": list(MOOD_LABELS),
                "ranking": [
                    [name, round(distance, 2)]
                    for distance, name in self._rank_with_taste(active, self.mood)[:3]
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
            "colorscript": self.colorscript,
            "cs_sensitivity": round(self.cs_sensitivity, 2),
            "cs_dwell": round(self.cs_dwell, 1),
            "cs_contrast": round(self.cs_contrast, 2),
            "auto_candidates": list(self.auto_candidates),
            "scene_candidates": {k: list(v) for k, v in self.scene_candidates.items()},
            "examples": self.examples,
            "taste_examples": self.taste_examples,
            "user_presets": self.user_presets,
            "scene_presets": self.scene_presets,
            "scene_choices": self._all_choices(),
        }

    # ----- команды -----

    def select(self, name: str) -> None:
        with self._lock:
            self._transition = self.TRANSITION
            if name == SCENE:
                self.mode = SCENE
            elif name == AUTO:
                self.mode = AUTO
                self._auto_needs_pick = True
                self._waiting_for_audio = False
            elif name == FREE:
                self.mode = FREE
                self._free_needs_gen = True
                self._free_variation = 0
                self._waiting_for_audio = False
            elif self._exists(name):
                self.mode, self.preset = "preset", name
                self.colors = np.asarray(self._preset_colors(name), np.float32)
                self.modified = False
        self._changed()

    def set_color(self, index: int, rgb) -> None:
        if not 0 <= index < N_COLORS or not _valid([rgb], 1):
            return
        with self._lock:
            if self.mode != "preset":  # правка палитры сцены/авто/свободного превращает её в ручной пресет
                if self.mode == FREE:
                    self.mode, self.preset = "preset", self.scene_palette
                    self.colors = self.free_colors.copy()
                else:
                    source = self.scene_palette if self.mode == SCENE else self.auto_current
                    self.mode, self.preset = "preset", source
                    self.colors = np.asarray(self._preset_colors(source), np.float32)
            self.colors = self.colors.copy()
            self.colors[index] = np.clip(np.asarray(rgb, np.float32), 0.0, 1.0)
            self.modified = True
        self._changed()

    def regenerate(self) -> None:
        """Свободный режим: сгенерировать свежую вариацию под текущую музыку и вкус (кнопка 🎲)."""
        with self._lock:
            if self.mode != FREE:
                return
            self._free_variation += 1
            self._free_generate_current("новая вариация", transition=self.TRANSITION, variation=self._free_variation)
        self._changed(persist=False)

    def save(self, name: str, colors=None, scene_only: bool = False) -> bool:
        """Своя палитра: для всех сцен или (scene_only) только для открытой."""
        name = name.strip()[:40]
        if not name or name in PRESETS or name in (SCENE, AUTO, FREE) or name in self.scene_own:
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
            self._transition = self.TRANSITION
        self._changed()

    def set_colorscript(
        self,
        enabled: bool | None = None,
        *,
        sensitivity: float | None = None,
        dwell: float | None = None,
        contrast: float | None = None,
    ) -> None:
        """Настройки колорскрипта по частям: вкл/выкл, чувствительность, выдержка и контраст глав."""
        changed = False
        with self._lock:
            if enabled is not None:
                enabled = bool(enabled)
                if enabled != self.colorscript:
                    self.colorscript = enabled
                    self._transition = self.TRANSITION
                    self._deferred_chapter = None
                    if self.mode == AUTO:
                        self._auto_reconcile = True
                    changed = True
            if sensitivity is not None:
                val = _clamp_float(sensitivity, 0.0, 1.0, self.cs_sensitivity)
                if val != self.cs_sensitivity:
                    self.cs_sensitivity = val
                    changed = True
            if dwell is not None:
                val = _clamp_float(dwell, 5.0, 60.0, self.cs_dwell)
                if val != self.cs_dwell:
                    self.cs_dwell = val
                    changed = True
            if contrast is not None:
                val = _clamp_float(contrast, 0.0, 1.0, self.cs_contrast)
                if val != self.cs_contrast:
                    self.cs_contrast = val
                    self._transition = self.TRANSITION
                    changed = True
        if changed:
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

    def react(self, sign: int, *, scene_auto: bool = False, min_seconds: float | None = None) -> dict:
        """Единая реакция «Нравится» (+1) / «Не подходит» (-1).

        Запоминает 6D-отпечаток музыки, сцену, 6 цветов, пресет и контекст автосмены сцен,
        гасит противоречивые старые примеры того же отрывка/цветов, сохраняет снимок для «Отменить»,
        а на дизлайк сразу уводит палитру (или просит сервер сменить сцену при автосмене).
        """
        sign = -1 if int(sign) < 0 else 1
        needed = self.REACT_MIN if min_seconds is None else float(min_seconds)
        with self._lock:
            history = list(self._mood_history)
            taste_hist = list(self._taste_history)
            if len(history) * self.MOOD_SAMPLE < needed:
                sec = int(round(needed))
                msg = (
                    f"Мало звука: дайте музыке поиграть хотя бы {sec} секунд"
                    if sec >= 5
                    else "Сейчас тишина — включите музыку, чтобы запомнить вкус"
                )
                return {"ok": False, "sign": sign, "message": msg, "undo_id": 0, "switch_scene": False}

            if taste_hist:
                fp = [round(float(x), 3) for x in np.mean(taste_hist, axis=0)]
            else:
                m4 = [round(float(x), 3) for x in np.mean(history, axis=0)]
                fp = [*m4, 0.5, 0.5]

            self._taste_seq += 1
            undo_id = self._taste_seq
            self._last_taste_undo = {
                "id": undo_id,
                "taste_examples": [dict(ex) for ex in self.taste_examples],
                "examples": {k: [list(pt) for pt in pts] for k, pts in self.examples.items()},
                "scene_candidates": {k: list(v) for k, v in self.scene_candidates.items()},
                "mode": self.mode,
                "preset": self.preset,
                "colors": self.colors.copy(),
                "modified": self.modified,
                "auto_current": self.auto_current,
                "auto_reason": self.auto_reason,
                "free_colors": self.free_colors.copy(),
                "free_reason": self.free_reason,
                "free_variation": self._free_variation,
                "free_chapter_colors": {k: v.copy() for k, v in self._free_chapter_colors.items()},
                "section_palettes": dict(self._section_palettes),
            }

            prev_colors = self.base_colors().copy()
            cur_colors = _rounded(prev_colors)
            cur_preset = "" if self.mode == FREE else self._current_name()

            self.taste_examples = prune_conflicting_taste(
                self.taste_examples, sign=sign, scene=self.scene_name, features=fp, colors=cur_colors,
            )
            self.taste_examples.append({
                "sign": sign,
                "scene": self.scene_name,
                "features": fp,
                "colors": cur_colors,
                "preset": cur_preset,
                "scene_auto": bool(scene_auto),
            })
            del self.taste_examples[:-MAX_TASTE_EXAMPLES]

            switch_scene = False
            if sign > 0:
                if self.mode != FREE:
                    example = [round(float(x), 3) for x in np.mean(history, axis=0)]
                    points = self.examples.setdefault(cur_preset, [])
                    points.append(example)
                    del points[:-MAX_EXAMPLES]
                    if self.scene_name:
                        pool = self.active_candidates()
                        if cur_preset not in pool:
                            self.scene_candidates[self.scene_name] = [*pool, cur_preset]
                if scene_auto:
                    msg = "Запомнил сцену и цвета для такой музыки"
                elif self.mode == FREE:
                    msg = "Запомнил эти цвета для такой музыки"
                else:
                    msg = f"Запомнил «{cur_preset}» для такой музыки"
            else:
                if scene_auto:
                    switch_scene = True
                    msg = "Сменил сцену и запомнил на будущее"
                elif self.mode == FREE:
                    self._free_generate_current(
                        "подобрал другие цвета (по вкусу)", self.TRANSITION, chapter=self._cs_chapter, variation=0,
                    )
                    if oklab_palette_distance(self.free_colors, prev_colors) < 0.22:
                        self._free_variation += 1
                        self._free_generate_current(
                            "подобрал другие цвета (по вкусу)", self.TRANSITION,
                            chapter=self._cs_chapter, variation=self._free_variation,
                        )
                    msg = "Подобрал другие цвета и запомнил"
                elif self.mode == AUTO:
                    ranked = self._rank_with_taste(self.active_candidates(), self.mood, np.asarray(fp, np.float64))
                    alt = next((name for _d, name in ranked if name != self.auto_current), None)
                    if alt is not None:
                        self._apply_auto_choice(alt, "другой вариант (по вкусу)", self.TRANSITION, chapter=self._cs_chapter)
                        msg = f"Переключил на «{alt}» и запомнил"
                    else:
                        msg = "Запомнил, что эти цвета не подходят"
                else:
                    pool = [n for n in self.active_candidates() if n != cur_preset]
                    if not pool:
                        pool = [n for n in PRESETS if n != cur_preset]
                    ranked = self._rank_with_taste(pool, self.mood, np.asarray(fp, np.float64)) if pool else []
                    alt = ranked[0][1] if ranked else None
                    if alt is not None:
                        self.mode = "preset"
                        self.preset = alt
                        self.colors = np.asarray(self._preset_colors(alt), np.float32)
                        self.modified = False
                        self._transition = self.TRANSITION
                        msg = f"Сменил на «{alt}» и запомнил"
                    else:
                        msg = "Запомнил, что эти цвета не подходят"
        self._changed()
        return {"ok": True, "sign": sign, "message": msg, "undo_id": undo_id, "switch_scene": switch_scene}

    def undo_taste(self, undo_id: int = 0) -> tuple[bool, str]:
        """Отменяет последнюю реакцию ♡ / 👎 (восстанавливая память вкуса и предыдущую палитру)."""
        with self._lock:
            snap = self._last_taste_undo
            if snap is None or (undo_id and snap["id"] != undo_id):
                return False, "Нечего отменять"
            self.taste_examples = [dict(ex) for ex in snap["taste_examples"]]
            self.examples = {k: [list(pt) for pt in pts] for k, pts in snap["examples"].items()}
            self.scene_candidates = {k: list(v) for k, v in snap["scene_candidates"].items()}
            self.mode = snap["mode"]
            self.preset = snap["preset"]
            self.colors = snap["colors"].copy()
            self.modified = snap["modified"]
            self.auto_current = snap["auto_current"]
            self.auto_reason = snap["auto_reason"]
            self.free_colors = snap["free_colors"].copy()
            self.free_reason = snap["free_reason"]
            self._free_variation = snap["free_variation"]
            self._free_chapter_colors = {k: v.copy() for k, v in snap["free_chapter_colors"].items()}
            self._section_palettes = dict(snap["section_palettes"])
            self._transition = self.TRANSITION
            self._last_taste_undo = None
        self._changed()
        return True, "Реакция отменена"

    def clear_taste(self, scope: str = "scene") -> None:
        """Очищает память вкуса для текущей сцены или полностью."""
        with self._lock:
            if scope == "all" or not self.scene_name:
                self.taste_examples.clear()
                self.examples.clear()
            else:
                self.taste_examples = [ex for ex in self.taste_examples if ex.get("scene") != self.scene_name]
            self._last_taste_undo = None
        self._changed()

    def learn(self) -> tuple[bool, str]:
        """Совместимый алиас для положительной оценки ♡ («Подходит к этой музыке»)."""
        res = self.react(1, scene_auto=False, min_seconds=self.LEARN_MIN)
        return bool(res["ok"]), str(res["message"])

    def forget(self, name: str) -> None:
        with self._lock:
            if name == FREE:
                if self.scene_name:
                    self.taste_examples = [ex for ex in self.taste_examples if ex.get("scene") != self.scene_name]
                else:
                    self.taste_examples.clear()
            else:
                self.examples.pop(name, None)
            self._last_taste_undo = None
        self._changed()

    def _rebuild_scene_free_spec(self) -> None:
        extra = list(self.scene_own.values())
        self.scene_free_spec = infer_scene_spec(
            self._preset_colors(self.scene_palette),
            extra_palettes=extra,
            explicit=self.scene_free_explicit,
            adapt_weights=self.scene_adapt,
        )

    def set_scene_palette(
        self, name: str, scene: str = "", defaults: list[str] | None = None, own: dict | None = None,
        adapt_weights: dict | None = None, free_spec: dict | None = None,
    ) -> None:
        """Открыта сцена: её родная палитра, подходящие общие и свои палитры из файла.
        При смене сцены запоминает выбор прошлой и возвращает выбор новой."""
        with self._lock:
            switching = bool(scene) and scene != self.scene_name
            clean_own = {n: _rounded(c) for n, c in _dict(own).items() if isinstance(n, str) and _valid(c)}
            own_changed = own is not None and clean_own != self.scene_own
            free_changed = free_spec is not None and free_spec != self.scene_free_explicit
            if switching:
                if self.scene_name:
                    self.scene_choices[self.scene_name] = self._choice()
                self.scene_name = scene
            if own is not None or switching:
                self.scene_own = clean_own if own is not None else {}
            if adapt_weights is not None or switching:
                self.scene_adapt = {**FULL_ADAPT, **(adapt_weights or {})}
            if free_spec is not None or switching:
                self.scene_free_explicit = dict(free_spec or {})
            name = name if self._exists(name) else DEFAULT_PRESET
            clean_defaults = [n for n in (defaults or []) if self._exists(n)]
            changed = (
                switching
                or own_changed
                or free_changed
                or name != self.scene_palette
                or (defaults is not None and clean_defaults != self.scene_defaults)
            )
            if not changed:
                return
            self.scene_palette = name
            self._rebuild_scene_free_spec()
            if switching:
                self._restore_choice(self.scene_choices.get(scene))
                self._section_palettes.clear()
                self._palette_used_at.clear()
                self._free_chapter_colors.clear()
                self._free_home_hue = None
                self._free_variation = 0
                self._deferred_chapter = None
                self._transition = self.TRANSITION
            elif free_changed and self.mode == FREE:
                self._free_chapter_colors.clear()
                self._free_needs_gen = True
            if defaults is not None:
                self.scene_defaults = clean_defaults
            if self.mode == AUTO and self.auto_current not in self.active_candidates():
                self._auto_needs_pick = True
            if self.mode == FREE and switching:
                self._free_needs_gen = True
        self._changed(persist=False)

    # ----- автовыбор и колорскрипт -----

    def _part_conf_threshold(self) -> float:
        """Порог уверенности границ PartTracker: 0.78 (спокойно) … 0.48 (средне) … 0.18 (чутко)."""
        return 0.78 - 0.60 * self.cs_sensitivity

    def _defer_window(self) -> float:
        return min(self.DEFER_WINDOW, self.cs_dwell * 0.45)

    def _update_portrait(self, f: Features, dt: float) -> None:
        """Плавно обновляет музыкальный портрет текущего участка (энергия, тембр, лад, высота мелодии)."""
        if f.level < 0.05:
            return
        cur = portrait_from_features(f)
        alpha = 1.0 - float(np.exp(-dt / 4.0)) if dt > 0 else 1.0
        p = self._portrait
        p.energy += (cur.energy - p.energy) * alpha
        p.brightness += (cur.brightness - p.brightness) * alpha
        p.valence += (cur.valence - p.valence) * alpha
        if cur.pitch_w > 0.0:
            p.pitch_h += (cur.pitch_h - p.pitch_h) * alpha
        p.pitch_w += (cur.pitch_w - p.pitch_w) * alpha

    def _reset_track_script(self) -> None:
        """Сбрасывает память глав и палитр для нового трека (в т. ч. при склейке без паузы)."""
        self._section_chapters.clear()
        self._section_palettes.clear()
        self._palette_used_at.clear()
        self._free_chapter_colors.clear()
        self._free_home_hue = None
        self._free_variation = 0
        self._cs_chapter = 0
        self._cs_grade = (0.0, 0.0, 0.0)
        self._grade_since = 0.0
        self._home_portrait = None
        self._next_chapter = 1
        self._part_pending = None
        self._deferred_chapter = None
        self._track_started_at = self._elapsed
        self._track_bpm = 0.0
        self._bpm_jump_held = 0.0
        self._track_mood = None

    def _anchor_opening_section(self, f: Features, palette_name: str | None = None) -> None:
        """Фиксирует открывающую часть трека как домашнюю главу A (индекс 0)."""
        p = self._portrait
        self._home_portrait = MusicalPortrait(p.energy, p.brightness, p.valence, p.pitch_h, p.pitch_w)
        label = f.clock.section
        if label >= 0 and label not in self._section_chapters:
            self._section_chapters[label] = _ChapterInfo(0, self._elapsed, self.mood.copy(), (0.0, 0.0, 0.0))
        self._cs_chapter = 0
        self._cs_grade = (0.0, 0.0, 0.0)
        self._grade_since = 0.0
        self._next_chapter = max(self._next_chapter, 1)
        if palette_name:
            self._section_palettes[0] = palette_name
            self._palette_used_at[palette_name] = self._elapsed

    def _is_gapless_new_track(self, f: Features, confidence: float) -> bool:
        """Эвристика нового трека без паузы (crossfade, DJ-микс, склейка альбома)."""
        if confidence < self.GAPLESS_CONFIDENCE:
            return False
        if self._elapsed - self._track_started_at < self.GAPLESS_MIN_TRACK_AGE:
            return False
        tempo_jumped = (
            f.clock.confidence > 0.45
            and self._track_bpm > 0.0
            and _octave_bpm_diff(f.clock.bpm, self._track_bpm) > self.GAPLESS_BPM_JUMP
        )
        if tempo_jumped:
            return True
        if self._track_mood is None or mood_distance(self.mood, self._track_mood) <= self.GAPLESS_MOOD_JUMP:
            return False
        # Если темп не сменился и музыка вернулась в характер уже знакомой части этого трека (припев → куплет),
        # это возврат главы, а не склейка нового трека.
        label = f.clock.section
        info = self._section_chapters.get(label) if label >= 0 else None
        if info is not None and mood_distance(self.mood, info.mood) <= self.RETURN_MOOD_LIMIT:
            return False
        return True

    def _observe_structure(self, f: Features, dt: float) -> tuple[bool, tuple[int, bool, tuple[float, float, float]] | None, bool]:
        """Пассивно отслеживает треки и главы (даже при colorscript=False).
        Возвращает (track_event, settled_chapter=(chapter, is_return, grade), gapless_new_track)."""
        self._update_portrait(f, dt)
        if f.level >= 0.05:
            self._sound_since += dt
            self._silence_since = 0.0
        else:
            self._silence_since += dt
            if self._silence_since >= 1.5:
                self._sound_since = 0.0

        # Если после тишины заиграла музыка, привязываем первую часть трека к главе A.
        if f.level >= 0.05 and self._sound_since >= 2.0 and not self._section_chapters and f.clock.section >= 0:
            self._anchor_opening_section(f)
        elif f.level >= 0.05 and self._cs_chapter == 0 and self._home_portrait is not None and self._part_pending is None:
            # Пока звучит домашняя глава A, мягко уточняем её опорный портрет.
            alpha_h = 1.0 - float(np.exp(-dt / 8.0)) if dt > 0 else 1.0
            h, p = self._home_portrait, self._portrait
            h.energy += (p.energy - h.energy) * alpha_h
            h.brightness += (p.brightness - h.brightness) * alpha_h
            h.valence += (p.valence - h.valence) * alpha_h
            if p.pitch_w > 0.1:
                h.pitch_h += (p.pitch_h - h.pitch_h) * alpha_h
            h.pitch_w += (p.pitch_w - h.pitch_w) * alpha_h

        # Опорные темп и характер трека (для распознавания склеек без паузы).
        sustained_bpm_track = False
        if f.level >= 0.05 and f.clock.confidence > 0.45 and f.clock.bpm > 0.0:
            if self._track_bpm <= 0.0:
                self._track_bpm = f.clock.bpm
                self._bpm_jump_held = 0.0
            elif _octave_bpm_diff(f.clock.bpm, self._track_bpm) <= 0.08:
                self._bpm_jump_held = 0.0
                if self._part_pending is None:
                    alpha = 1.0 - float(np.exp(-dt / 10.0)) if dt > 0 else 1.0
                    self._track_bpm += (f.clock.bpm - self._track_bpm) * alpha
            elif _octave_bpm_diff(f.clock.bpm, self._track_bpm) > self.GAPLESS_BPM_JUMP:
                self._bpm_jump_held += dt
                if (
                    self._bpm_jump_held >= self.GAPLESS_BPM_HOLD
                    and self._elapsed - self._track_started_at >= self.GAPLESS_MIN_TRACK_AGE
                ):
                    sustained_bpm_track = True
            else:
                self._bpm_jump_held = max(0.0, self._bpm_jump_held - dt)
        else:
            self._bpm_jump_held = max(0.0, self._bpm_jump_held - dt)

        if f.level >= 0.05 and self._part_pending is None:
            if self._track_mood is None:
                self._track_mood = self.mood.copy()
            else:
                alpha_m = 1.0 - float(np.exp(-dt / 12.0)) if dt > 0 else 1.0
                self._track_mood = self._track_mood + (self.mood - self._track_mood) * alpha_m

        # Читаем новые события из Features.events по монотонно растущему ev.id.
        track_event = False
        conf_threshold = self._part_conf_threshold()
        if f.events:
            max_id = max(ev.id for ev in f.events)
            if max_id < self._last_event_id:
                self._last_event_id = 0  # новый анализатор (например, в тестах)
            for ev in f.events:
                if ev.id <= self._last_event_id:
                    continue
                self._last_event_id = ev.id
                if ev.kind == "track_start":
                    track_event = True
                elif ev.kind == "part" and ev.data.get("status") == "confirmed":
                    conf = float(ev.confidence)
                    if conf >= conf_threshold:
                        beat = int(ev.data.get("beat", f.clock.part_start))
                        self._part_pending = _PendingPart(part_start=beat, confidence=conf, wait=self.PART_SETTLE_MAX)
                        self._last_part_event_at = self._elapsed

        if track_event:
            self._reset_track_script()
            return True, None, False

        if sustained_bpm_track:
            self._reset_track_script()
            self._track_bpm = f.clock.bpm
            self._track_mood = self.mood.copy()
            return False, None, True

        # Проверяем ожидающую подтверждения границу (ждём _resolve_last() на 8-й доле или таймаут).
        pending = self._part_pending
        if pending is None:
            return False, None, False
        if 0 <= f.clock.part_start < pending.part_start:
            # Границу откатил _resolve_last() в PartTracker — это была ложная тревога.
            self._part_pending = None
            return False, None, False
        pending.wait -= dt
        ready = (f.clock.beat >= pending.part_start + self.PART_SETTLE_BEATS) or (pending.wait <= 0.0)
        if not ready:
            return False, None, False

        self._part_pending = None
        if self._is_gapless_new_track(f, pending.confidence):
            self._reset_track_script()
            if f.clock.confidence > 0.45 and f.clock.bpm > 0.0:
                self._track_bpm = f.clock.bpm
            self._track_mood = self.mood.copy()
            return False, None, True

        # Забываем старые буквы, не звучавшие больше ~одного трека (для непрерывных миксов).
        expired = [k for k, info in self._section_chapters.items() if self._elapsed - info.last_seen > self.SECTION_TTL]
        for k in expired:
            ch = self._section_chapters.pop(k).chapter
            self._section_palettes.pop(ch, None)

        label = f.clock.section
        info = self._section_chapters.get(label) if label >= 0 else None
        if info is not None and mood_distance(self.mood, info.mood) <= self.RETURN_MOOD_LIMIT:
            info.last_seen = self._elapsed
            info.mood = 0.7 * info.mood + 0.3 * self.mood
            self._cs_chapter = info.chapter
            return False, (info.chapter, True, info.grade), False

        # Новая глава: грейдинг считается от отличия текущего портрета от домашней части A.
        if not self._section_chapters:
            chapter = 0
            self._next_chapter = 1
            p = self._portrait
            self._home_portrait = MusicalPortrait(p.energy, p.brightness, p.valence, p.pitch_h, p.pitch_w)
            grade = (0.0, 0.0, 0.0)
        else:
            chapter = self._next_chapter
            self._next_chapter += 1
            home = self._home_portrait or MusicalPortrait()
            grade = compute_chapter_grade(self._portrait, home, chapter)
        if label >= 0:
            self._section_chapters[label] = _ChapterInfo(chapter, self._elapsed, self.mood.copy(), grade)
        self._cs_chapter = chapter
        return False, (chapter, False, grade), False

    def _pick_chapter_palette(self, f: Features, chapter: int, is_return: bool) -> tuple[str | None, str]:
        """Выбирает палитру для главы колорскрипта: возврат знакомой или контраст новой."""
        active = self.active_candidates()
        ranked = self._rank_with_taste(active, mood_vector(f))
        best_dist, best = ranked[0]
        letter = _chapter_letter(chapter)

        # 1. Возврат знакомой части: если её палитра всё ещё в пуле и близка к музыке — возвращаем её.
        if is_return and chapter in self._section_palettes:
            saved = self._section_palettes[chapter]
            if saved == self.auto_current:
                return None, ""
            saved_dist = next((d for d, n in ranked if n == saved), None)
            if saved_dist is not None and saved_dist <= best_dist + self.RETURN_TOLERANCE:
                return saved, f"вернулась часть ({letter})" if letter else "вернулась часть трека"

        # 2. Новая часть: если лидер по настроению уже отличается — берём его.
        if best != self.auto_current:
            current_dist = next((d for d, n in ranked if n == self.auto_current), None)
            if current_dist is None or current_dist - best_dist >= self.AUTO_MARGIN or not is_return:
                return best, f"новая часть ({letter})" if letter else "новая часть трека"

        # 3. Лидер совпал с текущей палитрой — ищем близкую по настроению с контрастом в OKLab.
        chapter_tol = 0.34 * self.cs_contrast
        if chapter_tol <= 1e-4:
            return None, ""
        contrast_bonus = 0.22 * self.cs_contrast
        reuse_penalty = 0.12 * self.cs_contrast
        cur_colors = self._preset_colors(self.auto_current)
        recent_used = {
            name for name, ts in self._palette_used_at.items()
            if name != self.auto_current and self._elapsed - ts <= self.RECENT_WINDOW
        }
        best_alt = None
        best_score = float("inf")
        for dist, name in ranked:
            if name == self.auto_current:
                continue
            if dist > best_dist + chapter_tol:
                break
            contrast = palette_contrast(cur_colors, self._preset_colors(name))
            reuse = reuse_penalty if name in recent_used else 0.0
            score = dist - contrast_bonus * contrast + reuse
            if score < best_score:
                best_score = score
                best_alt = name
        if best_alt is not None:
            return best_alt, f"новая часть ({letter})" if letter else "новая часть трека"
        return None, ""

    def _apply_auto_choice(self, name: str, reason_text: str, transition: float, chapter: int | None = None) -> bool:
        self.auto_current = name
        self.auto_reason = reason_text
        self._auto_since = 0.0
        self._auto_drift_timer = 0.0
        self._transition = transition
        self._palette_used_at[name] = self._elapsed
        if chapter is not None:
            self._section_palettes[chapter] = name
        return True

    def _free_generate_current(
        self, reason_text: str, transition: float, chapter: int | None = None, variation: int = 0,
    ) -> bool:
        """Генерирует новую 6-цветную палитру в OKLab для текущей главы свободного режима."""
        ch = self._cs_chapter if chapter is None else chapter
        p = self._portrait
        home = self._home_portrait
        delta_warm = 0.0
        if ch > 0 and home is not None:
            delta_warm = (p.valence - home.valence) + 0.5 * (p.energy - home.energy) + 0.3 * (p.brightness - home.brightness)
        colors, base_hue = generate_palette(
            energy=float(self.mood[0]),
            punch=float(self.mood[1]),
            density=float(self.mood[2]),
            brightness=float(self.mood[3]),
            valence=p.valence,
            pitch_h=p.pitch_h,
            pitch_w=p.pitch_w,
            chord_hue=self._last_chord_hue,
            spec=self.scene_free_spec,
            chapter=ch,
            home_hue=self._free_home_hue,
            delta_warm=delta_warm,
            contrast_strength=self.cs_contrast,
            taste_examples=self.taste_examples,
            scene_name=self.scene_name,
            variation=variation,
        )
        self.free_colors = colors
        self.free_reason = reason_text
        self._free_gen_mood = self.mood.copy()
        self._auto_since = 0.0
        self._auto_drift_timer = 0.0
        self._transition = transition
        self._free_chapter_colors[ch] = colors.copy()
        if ch == 0 or self._free_home_hue is None:
            self._free_home_hue = base_hue
        return True

    def _free_step(
        self,
        f: Features,
        dt: float,
        detector_event: str | None,
        track_event: bool,
        settled_chapter: tuple[int, bool, tuple[float, float, float]] | None,
        gapless_track: bool,
    ) -> bool:
        """Логика свободного режима поверх колорскрипта глав и защиты от склеек треков."""
        self._auto_since += dt
        self._auto_drift_timer += dt
        dwell = self.cs_dwell if self.colorscript else self.AUTO_DWELL

        # Новый трек после паузы.
        if track_event or (detector_event == "track" and self._elapsed - self._track_started_at > 3.0):
            if not track_event:
                self._reset_track_script()
            self._auto_pending = (self.AUTO_TRACK_SETTLE_CS, "track")
            self._deferred_chapter = None

        # Новый трек без паузы.
        if gapless_track:
            self._auto_pending = None
            self._deferred_chapter = None
            self._anchor_opening_section(f)
            return self._free_generate_current("новый трек", self.AUTO_SECTION_TRANSITION, chapter=0)

        # Fallback ChangeDetector, если колорскрипт выключен или PartTracker молчит (эмбиент).
        if detector_event == "section" and (not self.colorscript or (self._elapsed - self._last_part_event_at) >= 10.0):
            if self._auto_pending is None or self._auto_pending[1] != "track":
                self._auto_pending = (self.AUTO_SETTLE["section"], "section")

        # Первая генерация при включении режима: не залипаем на тишине старта.
        if self._free_needs_gen:
            if f.level < 0.05:
                self._waiting_for_audio = True
                return False
            if self._waiting_for_audio and self._sound_since < self.START_SETTLE:
                return False
            self._free_needs_gen = False
            self._waiting_for_audio = False
            self._auto_pending = None
            self._anchor_opening_section(f)
            return self._free_generate_current("по текущей музыке", self.TRANSITION, chapter=0)

        # Подтверждённая глава от PartTracker (когда колорскрипт включён).
        if self.colorscript and settled_chapter is not None:
            chapter, is_return, _grade = settled_chapter
            if self._auto_since >= dwell:
                self._deferred_chapter = None
                return self._free_apply_chapter(chapter, is_return)
            if dwell - self._auto_since <= self._defer_window():
                self._deferred_chapter = (chapter, is_return)

        # Отложенная глава дождалась конца выдержки.
        if self.colorscript and self._deferred_chapter is not None and self._auto_since >= dwell:
            chapter, is_return = self._deferred_chapter
            self._deferred_chapter = None
            if chapter == self._cs_chapter:
                return self._free_apply_chapter(chapter, is_return)

        # Отложенный старт трека или fallback-секция.
        if self._auto_pending is not None:
            wait, reason = self._auto_pending
            wait -= dt
            if wait > 0:
                self._auto_pending = (wait, reason)
                return False
            self._auto_pending = None
            if reason == "track":
                self._anchor_opening_section(f)
                return self._free_generate_current("новый трек", self.AUTO_SECTION_TRANSITION, chapter=0)
            if self.colorscript and self._is_gapless_new_track(f, 1.0):
                self._reset_track_script()
                if f.clock.confidence > 0.45 and f.clock.bpm > 0.0:
                    self._track_bpm = f.clock.bpm
                self._track_mood = self.mood.copy()
                self._anchor_opening_section(f)
                return self._free_generate_current("новый трек", self.AUTO_SECTION_TRANSITION, chapter=0)
            if self._auto_since >= dwell:
                chapter = self._next_chapter
                self._next_chapter += 1
                self._cs_chapter = chapter
                letter = _chapter_letter(chapter)
                return self._free_generate_current(f"новая часть ({letter})", self.AUTO_SECTION_TRANSITION, chapter=chapter)
            return False

        # Плавный дрейф (в эмбиенте или если музыка заметно ушла от момента генерации без границ частей).
        if self._auto_drift_timer >= self.AUTO_DRIFT_CHECK and self._auto_since >= dwell:
            self._auto_drift_timer = 0.0
            quiet_parts = (not self.colorscript) or (self._elapsed - self._last_part_event_at) >= 18.0
            if quiet_parts and self._free_gen_mood is not None and mood_distance(self.mood, self._free_gen_mood) >= 0.18:
                return self._free_generate_current("музыка сменилась", self.AUTO_SECTION_TRANSITION, chapter=self._cs_chapter)
        return False

    def _free_apply_chapter(self, chapter: int, is_return: bool) -> bool:
        letter = _chapter_letter(chapter)
        if is_return and chapter in self._free_chapter_colors:
            self.free_colors = self._free_chapter_colors[chapter].copy()
            self.free_reason = f"вернулась часть ({letter})" if letter else "вернулась часть трека"
            self._free_gen_mood = self.mood.copy()
            self._auto_since = 0.0
            self._auto_drift_timer = 0.0
            self._transition = self.AUTO_SECTION_TRANSITION
            return True
        reason = f"новая часть ({letter})" if letter else "новая часть трека"
        return self._free_generate_current(reason, self.AUTO_SECTION_TRANSITION, chapter=chapter)

    def _auto_step(self, f: Features, dt: float) -> bool:
        """Следит за сменами в музыке и при необходимости меняет пресет. True — сменил."""
        detector_event = self._detector.update(f, dt)
        with self._lock:
            track_event, settled_chapter, gapless_track = self._observe_structure(f, dt)

            if self.mode == FREE:
                return self._free_step(f, dt, detector_event, track_event, settled_chapter, gapless_track)

            # Режим «как было»: прежняя логика на ChangeDetector и ближайшем #1 без колорскрипта.
            if not self.colorscript:
                if self.mode != AUTO:
                    return False
                self._auto_since += dt
                self._auto_drift_timer += dt
                if self._auto_reconcile:
                    self._auto_reconcile = False
                    self._auto_pending = None
                    return self._auto_switch(f, "start", margin=0.0, force=True, transition=self.TRANSITION)
                if detector_event is not None:
                    self._auto_pending = (self.AUTO_SETTLE[detector_event], detector_event)
                if self._auto_needs_pick:
                    self._auto_needs_pick = False
                    self._auto_pending = None
                    return self._auto_switch(f, "start", margin=0.0, force=True, transition=self.TRANSITION)
                if self._auto_pending is not None:
                    wait, reason = self._auto_pending
                    wait -= dt
                    if wait > 0:
                        self._auto_pending = (wait, reason)
                        return False
                    self._auto_pending = None
                    if reason == "track" or self._auto_since >= self.AUTO_DWELL:
                        return self._auto_switch(f, reason, self.AUTO_MARGIN, transition=self.TRANSITION)
                    return False
                if self._auto_drift_timer >= self.AUTO_DRIFT_CHECK and self._auto_since >= self.AUTO_DWELL:
                    self._auto_drift_timer = 0.0
                    return self._auto_switch(f, "drift", self.AUTO_DRIFT_MARGIN, transition=self.TRANSITION)
                return False

            # Режим «как стало»: колорскрипт по частям трека + защита от тишины и склеек без пауз.
            self._grade_since += dt
            if settled_chapter is not None:
                _ch, _ret, grade = settled_chapter
                if self._grade_since >= self.cs_dwell or _ch == 0:
                    self._cs_grade = grade
                    self._grade_since = 0.0
                    if self.mode != AUTO:
                        self._transition = self.AUTO_SECTION_TRANSITION
            if self.mode != AUTO:
                if track_event or gapless_track:
                    self._cs_grade = (0.0, 0.0, 0.0)
                    self._grade_since = 0.0
                    self._transition = self.AUTO_SECTION_TRANSITION
                return settled_chapter is not None or track_event or gapless_track

            self._auto_since += dt
            self._auto_drift_timer += dt

            # Мгновенная синхронизация после включения колорскрипта.
            if self._auto_reconcile:
                self._auto_reconcile = False
                self._auto_pending = None
                self._deferred_chapter = None
                saved = self._section_palettes.get(self._cs_chapter)
                if saved and saved in self.active_candidates():
                    letter = _chapter_letter(self._cs_chapter)
                    reason = f"часть ({letter})" if letter and self._section_chapters else self.REASONS["start"]
                    return self._apply_auto_choice(saved, reason, self.TRANSITION, chapter=self._cs_chapter)
                choice, reason = self._pick_chapter_palette(f, self._cs_chapter, is_return=False)
                if choice is not None:
                    return self._apply_auto_choice(choice, reason, self.TRANSITION, chapter=self._cs_chapter)
                return self._auto_switch(f, "start", margin=0.0, force=True, transition=self.TRANSITION)

            # Новый трек после паузы (от Analyzer или ChangeDetector, без дублирования).
            if track_event or (detector_event == "track" and self._elapsed - self._track_started_at > 3.0):
                if not track_event:
                    self._reset_track_script()
                self._auto_pending = (self.AUTO_TRACK_SETTLE_CS, "track")
                self._deferred_chapter = None

            # Новый трек без паузы (crossfade / резкий скачок темпа или характера на сильной границе).
            if gapless_track:
                self._auto_pending = None
                self._deferred_chapter = None
                switched = self._auto_switch(f, "track", margin=0.0, force=True, transition=self.AUTO_SECTION_TRANSITION)
                self._anchor_opening_section(f, self.auto_current)
                return switched

            # Fallback ChangeDetector для эмбиента/музыки без бита (если PartTracker давно молчал).
            if detector_event == "section" and (self._elapsed - self._last_part_event_at) >= 10.0:
                if self._auto_pending is None or self._auto_pending[1] != "track":
                    self._auto_pending = (self.AUTO_SETTLE["section"], "section")

            # Первый подбор при включении AUTO: не залипаем на тишине при старте приложения.
            if self._auto_needs_pick:
                if f.level < 0.05:
                    self._waiting_for_audio = True
                    return False
                if self._waiting_for_audio and self._sound_since < self.START_SETTLE:
                    return False
                self._auto_needs_pick = False
                self._waiting_for_audio = False
                self._auto_pending = None
                switched = self._auto_switch(f, "start", margin=0.0, force=True, transition=self.TRANSITION)
                self._anchor_opening_section(f, self.auto_current)
                return switched

            dwell = self.cs_dwell

            # Подтверждённая и уточнённая глава от PartTracker.
            if settled_chapter is not None:
                chapter, is_return, _grade = settled_chapter
                if self._auto_since >= dwell:
                    self._deferred_chapter = None
                    choice, reason = self._pick_chapter_palette(f, chapter, is_return)
                    if choice is not None:
                        return self._apply_auto_choice(choice, reason, self.AUTO_SECTION_TRANSITION, chapter=chapter)
                    self._section_palettes.setdefault(chapter, self.auto_current)
                elif dwell - self._auto_since <= self._defer_window():
                    self._deferred_chapter = (chapter, is_return)

            # Отложенная глава дождалась конца выдержки (если трек всё ещё в этой главе).
            if self._deferred_chapter is not None and self._auto_since >= dwell:
                chapter, is_return = self._deferred_chapter
                self._deferred_chapter = None
                if chapter == self._cs_chapter:
                    choice, reason = self._pick_chapter_palette(f, chapter, is_return)
                    if choice is not None:
                        return self._apply_auto_choice(choice, reason, self.AUTO_SECTION_TRANSITION, chapter=chapter)
                    self._section_palettes.setdefault(chapter, self.auto_current)

            # Отложенный выбор после паузы нового трека или fallback-секции ChangeDetector.
            if self._auto_pending is not None:
                wait, reason = self._auto_pending
                wait -= dt
                if wait > 0:
                    self._auto_pending = (wait, reason)
                    return False
                self._auto_pending = None
                if reason == "track":
                    switched = self._auto_switch(f, "track", margin=0.0, force=True, transition=self.AUTO_SECTION_TRANSITION)
                    self._anchor_opening_section(f, self.auto_current)
                    return switched
                if self._is_gapless_new_track(f, 1.0):
                    self._reset_track_script()
                    if f.clock.confidence > 0.45 and f.clock.bpm > 0.0:
                        self._track_bpm = f.clock.bpm
                    self._track_mood = self.mood.copy()
                    switched = self._auto_switch(f, "track", margin=0.0, force=True, transition=self.AUTO_SECTION_TRANSITION)
                    self._anchor_opening_section(f, self.auto_current)
                    return switched
                if self._auto_since >= dwell:
                    chapter = self._next_chapter
                    self._next_chapter += 1
                    self._cs_chapter = chapter
                    choice, text = self._pick_chapter_palette(f, chapter, is_return=False)
                    if choice is not None:
                        return self._apply_auto_choice(choice, text, self.AUTO_SECTION_TRANSITION, chapter=chapter)
                return False

            # Постепенный дрейф (страховка, если трек меняется плавно без резких границ).
            if self._auto_drift_timer >= self.AUTO_DRIFT_CHECK and self._auto_since >= dwell:
                self._auto_drift_timer = 0.0
                return self._auto_switch(f, "drift", self.AUTO_DRIFT_MARGIN, transition=self.AUTO_SECTION_TRANSITION)
            return False

    def _auto_switch(
        self, f: Features, reason: str, margin: float, force: bool = False, transition: float | None = None,
    ) -> bool:
        ranked = self._rank_with_taste(self.active_candidates(), mood_vector(f))
        best_distance, best = ranked[0]
        if not force:
            if best == self.auto_current:
                return False
            current = next((d for d, n in ranked if n == self.auto_current), None)
            if current is not None and current - best_distance < margin:
                return False  # выигрыш слишком мал — не дёргаем палитру
        return self._apply_auto_choice(
            best, self.REASONS.get(reason, ""), self.TRANSITION if transition is None else transition,
        )

    # ----- внутреннее -----

    def _current_fingerprint(self, mood: np.ndarray | None = None) -> np.ndarray:
        m = self.mood if mood is None else np.asarray(mood, np.float64)
        p = self._portrait
        return np.array([m[0], m[1], m[2], m[3], 0.5 + p.valence, p.pitch_h if p.pitch_w > 0.1 else 0.5], np.float64)

    def _rank_with_taste(self, names, mood: np.ndarray, fp: np.ndarray | None = None) -> list[tuple[float, str]]:
        """Ранжирует пресеты по характеру музыки с учётом лайков и дизлайков TasteProfile."""
        base = rank_presets(self._anchors(names), mood)
        if not self.taste_examples:
            return base
        vec = self._current_fingerprint(mood) if fp is None else fp
        adjusted = []
        for dist, name in base:
            delta = taste_preset_delta(name, self._preset_colors(name), vec, self.scene_name, self.taste_examples)
            adjusted.append((max(0.0, dist + delta), name))
        adjusted.sort(key=lambda item: item[0])
        return adjusted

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
        if self.mode == FREE:
            return FREE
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
        self.mode = mode if mode in (SCENE, AUTO, FREE, "preset") else SCENE
        if self.mode == "preset":
            self.preset = preset
            colors = choice.get("colors")
            self.modified = bool(choice.get("modified")) and _valid(colors)
            self.colors = np.asarray(colors if self.modified else self._preset_colors(preset), np.float32)
        else:
            self.modified = False
        if self.mode == AUTO:
            self._auto_needs_pick = True
        elif self.mode == FREE:
            self._free_needs_gen = True

    def _all_choices(self) -> dict[str, dict]:
        choices = dict(self.scene_choices)
        if self.scene_name:
            choices[self.scene_name] = self._choice()
        return choices

    def _changed(self, persist: bool = True) -> None:
        if self._on_change is not None:
            self._on_change(persist)


def _clean_taste_examples(raw) -> list[dict]:
    if not isinstance(raw, list):
        return []
    result: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        scene = item.get("scene", "")
        feats = item.get("features")
        cols = item.get("colors")
        if not isinstance(scene, str) or not isinstance(feats, list) or len(feats) != len(TASTE_WEIGHTS):
            continue
        try:
            fp = [round(float(x), 3) for x in feats]
        except (TypeError, ValueError):
            continue
        if not all(np.isfinite(fp)) or not _valid(cols):
            continue
        sign = -1 if int(item.get("sign", 1)) < 0 else 1
        preset = item.get("preset", "")
        entry = {
            "sign": sign,
            "scene": scene,
            "features": fp,
            "colors": _rounded(cols),
            "preset": preset if isinstance(preset, str) else "",
            "scene_auto": bool(item.get("scene_auto", False)),
        }
        result.append(entry)
    return result[-MAX_TASTE_EXAMPLES:]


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
