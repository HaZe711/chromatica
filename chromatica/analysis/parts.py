"""Границы частей трека вживую: вступление, куплет, переход, припев…

Каждая доля описывается четырьмя группами признаков: тембр (форма спектра),
громкость, гармония (хрома) и ритм (бочка, малый, плотность онсетов). Каждую
долю перебираются возможные точки разреза среди последних долей: насколько
доли «после» отличаются от долей «до». Отличие меряется по каждой группе как
отношение разницы средних к разбросу внутри частей, с поправкой на число долей:
без смены части оно около 1 на любом треке, при смене — в разы больше.

Граница сначала предварительная (через 2 доли), затем подтверждённая (новая
часть 4 доли подряд не похожа на старую) или отменённая (сходство вернулось).
Через 2 такта после границы новая часть сравнивается с прежними: похожая
получает ту же букву. Если не похожа ни на одну, для справки запоминается
ближайшая из прежних и насколько она близка.

Части старше ~двух треков забываются: с ними больше не сравнивают, их буквы
освобождаются для новых частей.

Кроме самих границ трекер выдаёт уверенность 0..1: насколько вероятно, что
смена части настоящая. Она считается от силы отличия без учёта
чувствительности, поэтому при высокой чувствительности слабые срабатывания
появляются, но с низкой уверенностью — эффекты могут откликаться на них
слабее. Калибровка — по разметке 16 треков: при отличии меньше ~4 рядом с
границей эталона оказывается не больше срабатываний, чем случайно.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

GROUPS = ("timbre", "level", "harmony", "rhythm")
BEFORE_BEATS = 16  # с чем сравниваем: 4 такта до разреза
MIN_BEFORE_BEATS = 8
MAX_AFTER_BEATS = 12  # дальше этого кандидат либо подтверждён, либо забыт
TENTATIVE_BEATS = 2
CONFIRM_BEATS = 4
MIN_PART_BEATS = 16  # часть не короче 4 тактов…
SHORT_PART_BEATS = 8  # …кроме очень резкой смены (дроп): тогда не короче 2
SHARP_SCORE = 6.0
TENTATIVE_SCORE = 3.0  # во сколько раз отличие больше обычного (при чувствительности 1)
CONFIRM_SCORE = 4.0
LABEL_BEATS = 8  # через сколько долей после границы решаем, какая это буква
DEFAULT_SENSITIVITY = 2.5  # лишнее срабатывание дёшево: его потом поправят сходство и уверенность
SENSITIVITY_RANGE = (0.4, 8.0)  # выше ~8 срабатываний на реальных треках уже не прибавляется
SAME_PART = 0.6  # сходство средних, с которого часть считается повтором прежней
CHANGE_SCORE = 6.0  # отличие (без учёта чувствительности), при котором уверенность в смене — 50%
PART_MEMORY_BEATS = 1024  # сколько помним части: ~8 минут при 125 BPM, около двух треков


@dataclass
class Boundary:
    beat: int  # доля, с которой началась новая часть
    found_at: int  # доля, на которой граница стала известна
    score: float
    confirmed: bool = False
    label: int = -1
    nearest: int = -1  # самая похожая из прежних частей (для новой буквы — справочно)
    similarity: float = 0.0  # сходство с ней, 0..1; от SAME_PART — та же часть
    confidence: float = 0.0  # насколько вероятно, что смена части настоящая, 0..1


@dataclass
class _Segment:
    start: int
    label: int
    sums: np.ndarray = field(repr=False)
    count: int = 0
    resolved: bool = False  # буква окончательная


def _split_score(a: np.ndarray, b: np.ndarray) -> float:
    """Отличие долей a от долей b по одной группе признаков: ~1 без смены части."""
    na, nb = len(a), len(b)
    between = float(((a.mean(axis=0) - b.mean(axis=0)) ** 2).sum())
    within = float((a.var(axis=0).sum() * na + b.var(axis=0).sum() * nb) / (na + nb))
    return between / (within + 1e-6) / (1.0 / na + 1.0 / nb)


class PartTracker:
    """`add_beat(...)` на каждую долю; возвращает границу, если она появилась,
    подтвердилась или отменилась (поле `confirmed` и список `boundaries`)."""

    def __init__(self, memory: int = 64):
        self.beats: deque[tuple[int, dict[str, np.ndarray], int]] = deque(maxlen=memory)
        self._baseline: deque[float] = deque(maxlen=128)  # обычное отличие на этом треке
        self.boundaries: list[Boundary] = []
        self.tentative: Boundary | None = None
        self.segments: list[_Segment] = []
        self.section = -1
        self.score = 0.0  # текущее отличие последних долей от предыдущих, для графика
        self.change = 0.0  # насколько вероятно, что прямо сейчас началась новая часть, 0..1
        self.sensitivity = DEFAULT_SENSITIVITY  # больше — замечает и мелкие смены, но чаще ошибается
        self._stats_n = 0
        self._mean: np.ndarray | None = None
        self._var: np.ndarray | None = None

    @property
    def last_start(self) -> int:
        return self.boundaries[-1].beat if self.boundaries and self.boundaries[-1].confirmed else -(10**9)

    def add_beat(self, index: int, groups: dict[str, np.ndarray], bar_beat: int) -> Boundary | None:
        self.beats.append((index, groups, bar_beat))
        self._forget(index)
        self._update_segment(groups)
        event = self._detect(index)
        self._resolve_label(index)
        return event

    # ---------- поиск разреза ----------

    def _scores(self, after: int) -> float | None:
        """Отличие последних `after` долей от тех, что были до них (средняя по группам).

        Делится на дрейф внутри окна «до»: при затухании или нарастании любой
        разрез выглядит как отличие, а настоящая граница — ступенька, не склон."""
        n = len(self.beats)
        before = min(BEFORE_BEATS, n - after, self.beats[-1][0] - after + 1 - self.last_start)
        if before < MIN_BEFORE_BEATS:
            return None
        rows = list(self.beats)[n - after - before :]
        scores = []
        half = before // 2
        for group in GROUPS:
            x = np.stack([r[1][group] for r in rows])
            jump = _split_score(x[before:], x[:before])
            drift = _split_score(x[half:before], x[:half])
            scores.append(jump / max(1.0, drift))
        return float(np.mean(scores))

    def _detect(self, index: int) -> Boundary | None:
        raw = {after: self._scores(after) for after in range(TENTATIVE_BEATS, MAX_AFTER_BEATS + 1)}
        raw = {a: s for a, s in raw.items() if s is not None}
        if CONFIRM_BEATS in raw:
            self._baseline.append(raw[CONFIRM_BEATS])
        if not raw or len(self._baseline) < 16:
            self.score = self.change = 0.0
            return None
        base = max(float(np.median(self._baseline)), 1e-6) / self.sensitivity
        scores = {a: s / base for a, s in raw.items()}
        self.score = scores.get(CONFIRM_BEATS, max(scores.values()))
        self.change = change_confidence(self.score / self.sensitivity)  # по последним 4 долям, как кривая на спектрограмме

        # Уже есть кандидат: следим за ним — подтвердить, отменить или ждать.
        if self.tentative is not None:
            after = index - self.tentative.beat + 1
            score = scores.get(after)
            # Если разрез позже объясняет смену лучше, граница переезжает туда:
            # иначе настоящую смену «засчитают» случайному всплеску перед ней.
            better = max(((a, s) for a, s in scores.items() if a < after), key=lambda item: item[1], default=None)
            if better is not None and better[1] > (score or 0.0) * 1.2 and better[1] >= TENTATIVE_SCORE:
                self.tentative.beat = index - better[0] + 1
                after, score = better
            if score is None or after > MAX_AFTER_BEATS or score < TENTATIVE_SCORE * 0.7:
                cancelled, self.tentative = self.tentative, None
                cancelled.score = -1.0  # отменена
                return cancelled
            self.tentative.score = max(self.tentative.score, score)
            self.tentative.confidence = change_confidence(self.tentative.score / self.sensitivity)
            if after >= CONFIRM_BEATS and score >= CONFIRM_SCORE:
                boundary, self.tentative = self.tentative, None
                boundary.found_at = index
                if not self._start_segment(boundary):
                    boundary.score = -1.0  # новая часть оказалась продолжением старой
                    return boundary
                boundary.confirmed = True
                return boundary
            return None

        if index - self.last_start + 1 < SHORT_PART_BEATS + TENTATIVE_BEATS:
            return None
        after, score = max(scores.items(), key=lambda item: item[1] * min(item[0], CONFIRM_BEATS))
        if score < TENTATIVE_SCORE:
            return None
        if index - after + 1 - self.last_start < MIN_PART_BEATS and score < SHARP_SCORE:
            return None
        start = index - after + 1
        # Границы обычно на начале такта: если оно в соседней доле, ставим туда.
        bar_beats = {r[0]: r[2] for r in self.beats}
        for shift in (0, -1, 1):
            if bar_beats.get(start + shift) == 0 and scores.get(index - start - shift + 1, 0.0) > score * 0.8:
                start += shift
                break
        self.tentative = Boundary(beat=start, found_at=index, score=score, confidence=change_confidence(score / self.sensitivity))
        return self.tentative

    # ---------- буквы частей ----------

    @staticmethod
    def _raw(groups: dict[str, np.ndarray]) -> np.ndarray:
        """Признаки доли для сравнения частей между собой."""
        return np.concatenate([groups["timbre"], groups["level"], groups["harmony"] * 3.0])

    def _normalized_mean(self, segment: _Segment) -> np.ndarray:
        # Нормируем по статистике трека на момент сравнения: у первой части
        # она ещё не набралась, когда части только звучали.
        return (segment.sums / max(segment.count, 1) - self._mean) / np.sqrt(self._var + 1e-4)

    def _update_segment(self, groups: dict[str, np.ndarray]) -> None:
        v = self._raw(groups)
        self._stats_n += 1
        if self._mean is None:
            self._mean, self._var = v.copy(), np.ones_like(v)
        rate = 1.0 / min(self._stats_n, 512)
        self._mean += (v - self._mean) * rate
        self._var += ((v - self._mean) ** 2 - self._var) * rate
        if not self.segments:
            self.section = 0
            self.segments.append(_Segment(self.beats[-1][0], 0, np.zeros_like(v), resolved=True))
        segment = self.segments[-1]
        segment.sums = segment.sums + v
        segment.count += 1

    def _start_segment(self, boundary: Boundary) -> bool:
        """Начинает новую часть с границы. False — с первых долей она похожа на ту,
        из которой вышли: значит, тревога ложная и части нет."""
        # Доли от границы до сейчас уже попали в старую часть: переносим их.
        moved = np.sum([self._raw(r[1]) for r in self.beats if r[0] >= boundary.beat], axis=0)
        count = sum(1 for r in self.beats if r[0] >= boundary.beat)
        last = self.segments[-1]
        last.sums, last.count = last.sums - moved, last.count - count
        if not last.resolved:
            self._resolve_last()  # прошлая часть была короткой: решаем её букву сейчас
            last = self.segments[-1]
        segment = _Segment(boundary.beat, -1, moved, count)
        # Букву угадываем сразу по первым долям — эффекты меняются без задержки;
        # через 2 такта догадка проверяется на большем числе долей.
        nearest, similarity = self._nearest(segment)
        guess = nearest if similarity >= SAME_PART else -1
        boundary.nearest, boundary.similarity = nearest, similarity
        if guess == last.label:
            last.sums, last.count = last.sums + moved, last.count + count
            return False
        segment.label = boundary.label = guess if guess >= 0 else self._new_label()
        self.segments.append(segment)
        self.boundaries.append(boundary)
        self.section = segment.label
        return True

    def _new_label(self) -> int:
        """Наименьшая буква, которой нет среди частей в памяти."""
        taken = {s.label for s in self.segments}
        return next(label for label in range(len(taken) + 1) if label not in taken)

    def _forget(self, index: int) -> None:
        """Забывает части, закончившиеся больше PART_MEMORY_BEATS долей назад."""
        while len(self.segments) > 1 and self.segments[1].start < index - PART_MEMORY_BEATS:
            self.segments.pop(0)
        oldest = self.segments[0].start if self.segments else index
        self.boundaries = [b for b in self.boundaries if b.beat >= oldest]

    def _nearest(self, segment: _Segment) -> tuple[int, float]:
        """Самая похожая прежняя часть и сходство с ней (косинус, -1..1)."""
        mean = self._normalized_mean(segment)
        best, best_sim = -1, -2.0
        for other in self.segments:
            if other is segment or other.count < CONFIRM_BEATS:
                continue
            m = self._normalized_mean(other)
            sim = float(mean @ m / (np.linalg.norm(mean) * np.linalg.norm(m) + 1e-9))
            if sim > best_sim:
                best, best_sim = other.label, sim
        return best, best_sim

    def _resolve_last(self) -> None:
        """Окончательная буква последней части — по всем её долям."""
        segment = self.segments[-1]
        segment.resolved = True
        if len(self.segments) < 2:
            return
        previous = self.segments[-2]
        boundary = next((b for b in reversed(self.boundaries) if b.beat == segment.start), None)
        nearest, similarity = self._nearest(segment)
        label = nearest if similarity >= SAME_PART else -1
        if boundary is not None:
            boundary.nearest, boundary.similarity = nearest, similarity
        if label == previous.label:
            # По обе стороны границы — одна и та же часть: тревога была ложной.
            self.segments.pop()
            previous.sums, previous.count = previous.sums + segment.sums, previous.count + segment.count
            if boundary is not None:
                self.boundaries.remove(boundary)
            self.section = previous.label
            return
        if label < 0:  # ни на что не похожа: новая буква (временная могла совпасть с чужой)
            taken = {s.label for s in self.segments[:-1]}
            label = segment.label if segment.label not in taken else self._new_label()
        segment.label = label
        if boundary is not None:
            boundary.label = label
        self.section = label

    def _resolve_label(self, index: int) -> None:
        segment = self.segments[-1]
        if not segment.resolved and index - segment.start + 1 >= LABEL_BEATS:
            self._resolve_last()

    def expected_end(self, index: int) -> int:
        """Через сколько долей, вероятно, кончится текущая часть, если она уже
        звучала: в прошлый раз она длилась столько-то. -1 — подсказки нет."""
        if not self.segments:
            return -1
        current = self.segments[-1]
        elapsed = index - current.start + 1
        for i in range(len(self.segments) - 2, -1, -1):
            other = self.segments[i]
            if other.label == current.label:
                length = self.segments[i + 1].start - other.start
                return length - elapsed if length > elapsed else -1
        return -1

    def reset(self) -> None:
        sensitivity = self.sensitivity
        self.__init__(self.beats.maxlen)
        self.sensitivity = sensitivity


def change_confidence(score: float) -> float:
    """Уверенность в смене части по отличию (во сколько раз больше обычного)."""
    s = max(score, 0.0) ** 3
    return s / (s + CHANGE_SCORE**3)


def beat_groups(mel_db: np.ndarray, chroma: np.ndarray, loudness: float, bass: float, snare: float, onsets: int) -> dict[str, np.ndarray]:
    """Признаки одной доли по группам."""
    bands = mel_db.reshape(16, -1).mean(axis=1) if mel_db.size % 16 == 0 else mel_db
    return {
        "timbre": (bands - bands.mean()).astype(np.float32),
        "level": np.array([loudness], np.float32),
        "harmony": chroma.astype(np.float32),
        "rhythm": np.array([np.log1p(max(bass, 0.0)), np.log1p(max(snare, 0.0)), float(onsets)], np.float32),
    }
