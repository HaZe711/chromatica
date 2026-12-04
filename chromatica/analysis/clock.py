"""Музыкальные часы: темп, доля, такт, фраза и память частей трека — вживую.

Анализатор говорит, что происходит *сейчас*; часы пытаются понять, *где мы
в музыке*: на какой доле такта, в каком такте фразы, звучала ли уже эта часть,
и что вероятно будет дальше.

- Темп — автокорреляция огибающей онсетов за последние 8 секунд с мягким
  предпочтением 120 BPM; фаза доли подстраивается, как ФАПЧ, к тому сдвигу,
  при котором онсеты лучше всего ложатся на сетку долей.
- Сильная доля такта — та, на которой чаще всего меняется гармония
  (хрома) и бьёт бас.
- Доли запоминаются (тембр + хрома, где была бочка). По ним ищутся повторы:
  если последние доли похожи на доли L долей назад, то следующий такт,
  вероятно, будет похож на то, что шло за ними.
- Границы и буквы частей (A, B, C…) ищет PartTracker, чтобы эффекты могли
  показывать одинаковые части одинаково.
- Где ждать бочку в следующем такте — голосование подсказок (прошлый такт,
  повтор, то же место в прошлом звучании части); ожидание проверяется, когда
  такт наступает, и сравнивается с наивным «как в прошлом такте».

Всё это — эксперимент, поэтому у каждого вывода есть уверенность, и эффекты
должны при низкой уверенности вести себя как обычно.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field, replace

import numpy as np

from chromatica.analysis.parts import PartTracker, beat_groups

BEATS_PER_BAR = 4
PHRASE_BARS = 8
STEPS_PER_BAR = 16
MEMORY_BARS = 256
MEMORY_BEATS = 1024  # ~8 минут при 125 BPM
CONTEXT_BEATS = 16  # с чем сравниваем прошлое: последние 4 такта
MIN_LAG_BEATS = 4
MIN_BPM, MAX_BPM = 60.0, 190.0
# Темп ищется по онсетам всех полос, а положение долей — по огибающей с
# усиленным басом: иначе доли цепляются за хэты на слабых долях.
BASS_WEIGHT = 1.5
PHASE_PATIENCE = 4.0  # секунд расхождения, после которых часы принимают новую фазу долей
BACKBEAT_WEIGHT = 0.5  # вес малого барабана на 2-й и 4-й долях в поиске начала такта
REPEAT = 0.35  # с какого сходства контекста повтор годится для предсказания
EXPECT_REPEAT = 0.18  # как часто сбывается «часть кончится так же, как в прошлый раз»
EXPECT_PHRASE = 0.17  # …и «на начале следующей 8-тактовой фразы»
STEPS_PER_BEAT = 4
KICK_HINTS = ("bar", "two_bars", "repeat", "part")
KICK_SHARPNESS = 4  # насколько сильнее слушать того подсказчика, кто угадывает лучше


@dataclass(slots=True, frozen=True)
class ClockState:
    """Положение в музыке на текущий момент."""

    bpm: float = 0.0
    confidence: float = 0.0  # уверенность в темпе и фазе, 0..1
    beat: int = 0  # номер доли с начала
    phase: float = 0.0  # 0..1 внутри доли
    bar: int = 0  # номер такта
    bar_beat: int = 0  # доля внутри такта, 0..3
    downbeat_confidence: float = 0.0
    phrase_bar: int = 0  # такт внутри фразы, 0..7
    section: int = -1  # метка части: 0 = A, 1 = B…; -1 — пока не знаем
    source: str = "live"  # live — вживую, track — по офлайн-анализу трека
    part_start: int = -1  # доля, с которой началась текущая часть
    tentative: int = -1  # доля предварительной (ещё не подтверждённой) границы, -1 — нет
    novelty: float = 0.0  # во сколько раз последние доли отличаются от предыдущих (~1 — обычно)
    # Уверенности 0..1 — для эффектов: на слабую можно откликаться слабее.
    change: float = 0.0  # что прямо сейчас началась новая часть
    tentative_confidence: float = 0.0  # что предварительная граница настоящая
    part_confidence: float = 0.0  # что граница, с которой началась текущая часть, настоящая
    # Ожидание смены части: через сколько долей (-1 — не знаем) и насколько это вероятно.
    # Подсказки слабые: сбываются примерно каждое пятое–шестое (вдвое чаще случайного).
    change_in: int = -1
    change_expected: float = 0.0

    @property
    def bar_phase(self) -> float:
        return (self.bar_beat + self.phase) / BEATS_PER_BAR

    def ahead(self, seconds: float) -> ClockState:
        """Где будем через `seconds`, если темп не изменится: свет отправляется
        заранее, чтобы с учётом задержки до ленты вспыхнуть ровно в долю."""
        if seconds <= 0 or self.bpm <= 0:
            return self
        position = self.phase + seconds * self.bpm / 60.0
        whole = int(position)
        beats_in_bar = self.bar_beat + whole
        bars = beats_in_bar // BEATS_PER_BAR
        return replace(
            self,
            beat=self.beat + whole,
            phase=position - whole,
            bar=self.bar + bars,
            bar_beat=beats_in_bar % BEATS_PER_BAR,
            phrase_bar=(self.phrase_bar + bars) % PHRASE_BARS,
        )

    def to_dict(self) -> dict:
        return {
            "bpm": round(self.bpm, 1),
            "confidence": round(self.confidence, 3),
            "beat": self.beat,
            "phase": round(self.phase, 3),
            "bar": self.bar,
            "bar_beat": self.bar_beat,
            "downbeat_confidence": round(self.downbeat_confidence, 3),
            "phrase_bar": self.phrase_bar,
            "section": self.section,
            "source": self.source,
            "part_start": self.part_start,
            "tentative": self.tentative,
            "novelty": round(self.novelty, 2),
            "change": round(self.change, 3),
            "tentative_confidence": round(self.tentative_confidence, 3),
            "part_confidence": round(self.part_confidence, 3),
            "change_in": self.change_in,
            "change_expected": round(self.change_expected, 3),
        }


def _unit(v: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(v))
    return v / norm if norm > 1e-9 else v * 0.0


@dataclass
class _Beat:
    index: int
    vector: np.ndarray  # единичный вектор: форма тембра + хрома этой доли
    loudness: float
    section: int = -1
    kicks: int = 0  # на какие четверти доли пришлась бочка: биты 0..3


@dataclass
class _Bar:
    index: int
    beat: int  # первая доля такта
    vector: np.ndarray  # единичный вектор: форма тембра + хрома по долям
    loudness: float  # средняя громкость такта, дБ
    kicks: int
    onsets: int
    novelty: float = 0.0  # насколько такт отличается от предыдущего
    section: int = -1
    hits: list[int] = field(default_factory=list)  # шаги сетки 16, на которые пришлись удары бочки


class MusicClock:
    """Кормится каждым хопом анализатора: `update(...)` возвращает `ClockState`.

    `snapshot()` и `bar_message()` можно звать из других потоков.
    """

    def __init__(self, dt: float, n_mels: int):
        self.dt = dt
        self.n_mels = n_mels
        self._lock = threading.Lock()
        self.on_bar = None  # колбэк(clock) из потока анализа после каждого такта

        n = int(round(8.0 / dt))
        self._env = np.zeros(n, np.float32)  # кольцо огибающей онсетов: для темпа
        self._beat_env = np.zeros(n, np.float32)  # то же с усиленным басом: для фазы долей
        width = max(1, int(round(0.015 / dt)))
        self._smooth = np.exp(-0.5 * (np.arange(-2 * width, 2 * width + 1) / width) ** 2)
        self._smooth /= self._smooth.sum()
        self._pos = 0
        self._filled = 0
        self._since_tempo = 0.0
        self._since_phase = 0.0

        self.period = 0.5  # секунд на долю
        self._candidate = 0.0
        self.tempo_confidence = 0.0
        self.phase_confidence = 0.0
        self._phase_doubt = 0.0  # сколько секунд фаза расходится с найденной по онсетам
        self._beat_pos = 0.0  # непрерывный счёт долей
        self._beat_int = 0  # последняя наступившая доля: фаза может чуть откатиться назад

        # Текущая доля: копим признаки, чтобы на её конце понять, сильная ли она.
        self._beat_chroma = np.zeros(12, np.float32)
        self._beat_mel = np.zeros(n_mels, np.float32)
        self._beat_loud = 0.0
        self._beat_bass = 0.0
        self._beat_snare = 0.0
        self._beat_onsets = 0
        self._beat_hops = 0
        self._beat_kicks = 0
        self._beats: deque[tuple[np.ndarray, np.ndarray, float, int]] = deque(maxlen=BEATS_PER_BAR)
        self._prev_chroma = np.zeros(12, np.float32)
        self._slot_score = np.zeros(BEATS_PER_BAR, np.float32)
        self._change_mean = 0.1
        self._bass_mean = 1.0
        self._snare_mean = 1.0
        self.downbeat_slot = 0
        self.downbeat_confidence = 0.0

        # Текущий такт.
        self.bar = 0
        self._bar_kicks: list[int] = []
        self._bar_onsets = 0
        self._bar_beat = 0

        # Память долей: повторы ищутся сдвигом в долях, поэтому не зависят от
        # того, верно ли найдено начало такта.
        self.beat_memory: deque[_Beat] = deque(maxlen=MEMORY_BEATS)
        self._beat_raw_count = 0
        self._beat_raw_mean = np.zeros(n_mels + 12, np.float32)
        self._beat_raw_var = np.ones(n_mels + 12, np.float32)

        # Память тактов: для матрицы сходства и проверки ожидания бочки.
        self.bars: deque[_Bar] = deque(maxlen=MEMORY_BARS)
        self._raw_count = 0
        self._raw_mean = np.zeros(n_mels + 12 * BEATS_PER_BAR, np.float32)
        self._raw_var = np.ones(n_mels + 12 * BEATS_PER_BAR, np.float32)
        self._phrase_score = np.zeros(PHRASE_BARS, np.float32)
        self.phrase_offset = 0
        self.parts = PartTracker()
        self.events = None  # EventLog: сюда часы пишут смены частей
        self._change_in, self._change_expected = -1, 0.0
        self.section = -1
        self.lags: list[tuple[int, float]] = []  # (сдвиг в долях, сходство)
        # Сетка из 16 шагов: где в следующем такте ждать бочку (0..1). Собирается
        # из подсказчиков — тактов прошлого, взятых с разными сдвигами, — с весами
        # по тому, как каждый угадывал на этом треке.
        self.grid = np.zeros(STEPS_PER_BAR, np.float32)
        self._kick_skill = {name: 0.5 for name in KICK_HINTS}
        self._kick_hints: dict[str, np.ndarray] = {}
        self._grid_stats = {"bars": 0, "hits": 0, "predicted": 0, "true_pos": 0, "naive_true_pos": 0, "naive_predicted": 0}
        self.beat_errors: deque[float] = deque(maxlen=64)  # бочка относительно предсказанной доли, мс

        self.state = ClockState()

    # ---------- каждый хоп ----------

    def update(self, flux: float, bass_flux: float, kick: bool, onset: bool, mel_db: np.ndarray, chroma: np.ndarray, loudness: float) -> ClockState:
        dt = self.dt
        self._env[self._pos] = flux
        self._beat_env[self._pos] = flux + BASS_WEIGHT * bass_flux
        self._pos = (self._pos + 1) % self._env.size
        self._filled = min(self._filled + 1, self._env.size)

        self._since_tempo += dt
        self._since_phase += dt
        if self._filled * dt >= 4.0:
            if self._since_tempo >= 0.5:
                self._since_tempo = 0.0
                self._estimate_tempo()
            if self._since_phase >= 0.25:
                self._since_phase = 0.0
                self._correct_phase()

        self._beat_pos += dt / self.period
        if int(self._beat_pos) > self._beat_int:
            self._beat_int = int(self._beat_pos)
            self._end_beat()

        phase = self._beat_pos - self._beat_int  # может быть чуть меньше 0 после подстройки
        if kick:
            # Где бочка легла относительно предсказанной сетки долей, в мс.
            offset = (phase if phase < 0.5 else phase - 1.0) * self.period * 1000.0
            if self.tempo_confidence > 0.2:
                self.beat_errors.append(offset)
            step = int((self._bar_beat + max(phase, 0.0)) / BEATS_PER_BAR * STEPS_PER_BAR) % STEPS_PER_BAR
            self._bar_kicks.append(step)
            self._beat_kicks |= 1 << min(STEPS_PER_BEAT - 1, int(max(phase, 0.0) * STEPS_PER_BEAT))
        if onset:
            self._bar_onsets += 1
            self._beat_onsets += 1

        self._beat_chroma += chroma
        self._beat_mel += mel_db
        self._beat_loud += loudness
        self._beat_bass = max(self._beat_bass, bass_flux)
        self._beat_snare = max(self._beat_snare, flux - 0.5 * bass_flux)  # удар не в басу: малый, хлопок
        self._beat_hops += 1

        self.state = ClockState(
            bpm=60.0 / self.period,
            confidence=min(self.tempo_confidence, self.phase_confidence),
            beat=self._beat_int,
            phase=min(max(self._beat_pos - self._beat_int, 0.0), 0.999),
            bar=self.bar,
            bar_beat=self._bar_beat,
            downbeat_confidence=self.downbeat_confidence,
            phrase_bar=(self.bar - self.phrase_offset) % PHRASE_BARS,
            section=self.section,
            part_start=self.parts.boundaries[-1].beat if self.parts.boundaries else 0,
            tentative=self.parts.tentative.beat if self.parts.tentative else -1,
            novelty=self.parts.score,
            change=self.parts.change,
            tentative_confidence=self.parts.tentative.confidence if self.parts.tentative else 0.0,
            part_confidence=self.parts.boundaries[-1].confidence if self.parts.boundaries else 0.0,
            change_in=self._change_in,
            change_expected=self._change_expected,
        )
        return self.state

    def _ordered_env(self, ring: np.ndarray | None = None) -> np.ndarray:
        env = np.roll(self._env if ring is None else ring, -self._pos)[-self._filled :]
        env = np.convolve(env, self._smooth, mode="same")  # гасим дрожание в пару хопов
        return env - env.mean()

    def _estimate_tempo(self) -> None:
        x = self._ordered_env()
        n = x.size
        spectrum = np.fft.rfft(x, 2 * n)
        ac = np.fft.irfft(np.abs(spectrum) ** 2)[:n]
        if ac[0] <= 1e-9:
            return
        ac = ac / ac[0]
        lo = int(60.0 / MAX_BPM / self.dt)
        hi = min(int(60.0 / MIN_BPM / self.dt) + 1, n // 2 - 1)
        lags = np.arange(lo, hi)
        bpm = 60.0 / (lags * self.dt)
        prior = np.exp(-0.5 * (np.log2(bpm / 120.0) / 0.9) ** 2)
        # Настоящий период повторяется на 2 и 4 долях (полтакта и такт): так доля
        # отличается от «триольной» задержки в полторы доли.
        score = (ac[lags] + 0.5 * ac[np.minimum(lags * 2, n - 1)] + 0.35 * ac[np.minimum(lags * 4, n - 1)]) * prior
        i = int(np.argmax(score))
        lag = float(lags[i])
        if 0 < i < len(lags) - 1:  # параболическое уточнение пика
            a, b, c = score[i - 1], score[i], score[i + 1]
            denom = a - 2 * b + c
            if abs(denom) > 1e-12:
                lag += 0.5 * (a - c) / denom
        period = lag * self.dt
        strength = float(np.clip(ac[lags[i]] * 2.0, 0.0, 1.0))

        if abs(period - self.period) / self.period < 0.04:
            self.period += (period - self.period) * 0.3
            self._candidate = 0.0
            self.tempo_confidence += (strength - self.tempo_confidence) * 0.3
        elif self._candidate and abs(period - self._candidate) / self._candidate < 0.04:
            # Новый темп подтвердился дважды подряд: переходим на него.
            self.period = period
            self._candidate = 0.0
            self.tempo_confidence = strength * 0.5
        else:
            self._candidate = period
            self.tempo_confidence *= 0.85

    def _correct_phase(self) -> None:
        x = np.maximum(self._ordered_env(self._beat_env), 0.0)
        n = x.size
        p = self.period / self.dt  # хопов на долю
        k = np.arange(int(min(4.0, n * self.dt - 0.5) / self.period))
        if not k.size:
            return
        candidates = np.arange(0.0, p, 1.0)
        idx = n - 1 - candidates[:, None] - k[None, :] * p
        weights = 0.85 ** k
        score = (np.interp(idx, np.arange(n), x) * weights).sum(axis=1)
        if score.max() <= 1e-9:
            self.phase_confidence *= 0.9
            return
        best = float(candidates[int(np.argmax(score))])
        # Последняя доля была best хопов назад, значит фаза сейчас должна быть best/p.
        target = best / p
        error = (self._beat_pos % 1.0) - target
        error -= round(error)
        # Резкое расхождение (в брейке без бочки фаза тянется к хэтам на слабых
        # долях) не принимаем сразу: часы идут по инерции, пока расхождение не
        # продержится PHASE_PATIENCE секунд. Иначе в счёт долей вкрадывается лишняя.
        if abs(error) < 0.15:
            self._phase_doubt = 0.0
            gain = 0.35
        else:
            self._phase_doubt += 0.25
            gain = 0.35 if self._phase_doubt >= PHASE_PATIENCE else 0.02
        self._beat_pos -= gain * error
        contrast = float((score.max() - score.mean()) / (score.max() + 1e-9))
        self.phase_confidence += (min(1.0, contrast * 1.6) - self.phase_confidence) * 0.3

    # ---------- каждая доля ----------

    def _end_beat(self) -> None:
        hops = max(self._beat_hops, 1)
        chroma = _unit(self._beat_chroma / hops)
        mel = self._beat_mel / hops
        loud = self._beat_loud / hops
        bass = self._beat_bass
        snare = max(self._beat_snare, 0.0)
        onsets = self._beat_onsets
        self._beat_onsets = 0
        self._beat_chroma = np.zeros(12, np.float32)
        self._beat_mel = np.zeros(self.n_mels, np.float32)
        self._beat_loud = 0.0
        self._beat_bass = 0.0
        self._beat_snare = 0.0
        self._beat_hops = 0

        # Сильная доля: смена гармонии и удар баса относительно обычного, а
        # малый барабан — на 2-й и 4-й долях (в поп-музыке это самый надёжный признак).
        change = 1.0 - float(chroma @ self._prev_chroma)
        self._prev_chroma = chroma
        self._change_mean += (change - self._change_mean) * 0.05
        self._bass_mean += (bass - self._bass_mean) * 0.05
        self._snare_mean += (snare - self._snare_mean) * 0.05
        slot = (self._beat_int - 1) % BEATS_PER_BAR
        backbeat = BACKBEAT_WEIGHT * (snare / (self._snare_mean + 1e-6) - 1.0)
        evidence = np.zeros(BEATS_PER_BAR, np.float32)
        evidence[slot] += change / (self._change_mean + 1e-6) + 0.5 * bass / (self._bass_mean + 1e-6) - backbeat
        evidence[(slot - 1) % BEATS_PER_BAR] += backbeat  # громкий малый: эта доля — вторая или четвёртая
        evidence[(slot - 3) % BEATS_PER_BAR] += backbeat
        evidence[(slot - 2) % BEATS_PER_BAR] -= backbeat
        self._slot_score *= 0.97
        self._slot_score = np.maximum(self._slot_score + 0.03 * evidence, 0.0)
        best = int(np.argmax(self._slot_score))
        if best != self.downbeat_slot and self._slot_score[best] > self._slot_score[self.downbeat_slot] * 1.15:
            self.downbeat_slot = best
        total = float(self._slot_score.sum())
        self.downbeat_confidence = float(np.clip((self._slot_score[self.downbeat_slot] / total - 0.25) * 2.5, 0, 1)) if total > 0 else 0.0

        self._beats.append((chroma, mel, loud, bass))
        # Граница части — по каждой доле, чтобы заметить смену как можно раньше.
        with self._lock:
            change = self.parts.add_beat(self._beat_int - 1, beat_groups(mel, chroma, loud, bass, snare, onsets), self._bar_beat)
            self.section = self.parts.section
            self._expect_change()
        if change is not None and self.events is not None:
            status = "cancelled" if change.score < 0 else "confirmed" if change.confirmed else "tentative"
            self.events.emit("part", change.confidence if status != "cancelled" else 0.0, status=status, beat=change.beat, label=change.label)
        self._remember_beat(chroma, mel, loud)
        bar_beat = (self._beat_int - self.downbeat_slot) % BEATS_PER_BAR
        if bar_beat == 0 and len(self._beats) == BEATS_PER_BAR:
            self._end_bar()
        self._bar_beat = bar_beat

    def _expect_change(self) -> None:
        """Когда ждать смену части. Проверено на 16 треках: «так же, как в прошлый
        раз» сбывается в ~18% случаев, «на начале 8-тактовой фразы по часам» — в
        ~17%, случайно — ~9%. Отсчёт фраз от начала части не лучше случая."""
        index = self._beat_int - 1
        left = self.parts.expected_end(index)
        if left > 0:
            self._change_in, self._change_expected = left, EXPECT_REPEAT
            return
        bar_beat = (self._beat_int - self.downbeat_slot) % BEATS_PER_BAR
        phrase_bar = (self.bar - self.phrase_offset) % PHRASE_BARS
        self._change_in = (PHRASE_BARS - phrase_bar) * BEATS_PER_BAR - bar_beat
        self._change_expected = EXPECT_PHRASE * self.downbeat_confidence

    def _remember_beat(self, chroma: np.ndarray, mel: np.ndarray, loud: float) -> None:
        raw = np.concatenate((_unit(mel - mel.mean()) * 0.8, chroma))
        self._beat_raw_count += 1
        rate = 1.0 / min(self._beat_raw_count, 256)
        self._beat_raw_mean += (raw - self._beat_raw_mean) * rate
        self._beat_raw_var += ((raw - self._beat_raw_mean) ** 2 - self._beat_raw_var) * rate
        vector = _unit((raw - self._beat_raw_mean) / np.sqrt(self._beat_raw_var + 1e-4))
        with self._lock:
            self.beat_memory.append(_Beat(self._beat_int - 1, vector.astype(np.float32), loud, self.section, self._beat_kicks))
        self._beat_kicks = 0

    # ---------- каждый такт ----------

    def _end_bar(self) -> None:
        beats = list(self._beats)
        mel = np.mean([b[1] for b in beats], axis=0)
        shape = _unit(mel - mel.mean())
        chroma = np.concatenate([b[0] for b in beats]) / 2.0
        raw = np.concatenate((shape * 0.8, chroma))
        # Нормировка по треку: без неё все такты одной песни почти одинаковы.
        self._raw_count += 1
        rate = 1.0 / min(self._raw_count, 64)
        self._raw_mean += (raw - self._raw_mean) * rate
        self._raw_var += ((raw - self._raw_mean) ** 2 - self._raw_var) * rate
        vector = _unit((raw - self._raw_mean) / np.sqrt(self._raw_var + 1e-4))
        loud = float(np.mean([b[2] for b in beats]))
        bar = _Bar(self.bar, self._beat_int - BEATS_PER_BAR, vector, loud, len(self._bar_kicks), self._bar_onsets, hits=sorted(set(self._bar_kicks)))
        self._update_grid(bar.hits)
        self._bar_kicks = []
        self._bar_onsets = 0

        with self._lock:
            prev = self.bars[-1] if self.bars else None
            self.bars.append(bar)
            if prev is not None:
                bar.novelty = 1.0 - self._similarity(bar, prev)
                self._phrase_score *= 0.95
                self._phrase_score[bar.index % PHRASE_BARS] += bar.novelty
                self.phrase_offset = int(np.argmax(self._phrase_score))
            self._find_repeats()
            bar.section = self.section
            self._predict_grid()
            self.bar += 1
        if self.on_bar is not None:
            self.on_bar(self)

    def _similarity(self, a: _Bar, b: _Bar) -> float:
        cos = float(a.vector @ b.vector)
        return cos * (1.0 - 0.5 * min(1.0, abs(a.loudness - b.loudness) / 12.0))

    def _update_grid(self, hits: list[int]) -> None:
        actual = np.zeros(STEPS_PER_BAR, bool)
        actual[hits] = True
        near = actual | np.roll(actual, 1) | np.roll(actual, -1)  # допуск ±1 шаг (±1/16 такта)
        predicted = self.grid > 0.5
        for name, hint in self._kick_hints.items():
            self._kick_skill[name] += (_grid_f1(hint, actual) - self._kick_skill[name]) * 0.1
        naive = np.zeros(STEPS_PER_BAR, bool)
        if self.bars:
            naive[self.bars[-1].hits] = True
        s = self._grid_stats
        s["bars"] += 1
        s["hits"] += int(actual.sum())
        s["predicted"] += int(predicted.sum())
        s["true_pos"] += int((near & predicted).sum())
        s["naive_predicted"] += int(naive.sum())
        s["naive_true_pos"] += int((near & naive).sum())

    def _beat_at(self, index: int) -> _Beat | None:
        memory = self.beat_memory
        pos = len(memory) - 1 - (memory[-1].index - index) if memory else -1
        if 0 <= pos < len(memory) and memory[pos].index == index:
            return memory[pos]
        return next((b for b in memory if b.index == index), None)  # счёт долей перескочил

    def _past_grid(self, lag: int) -> np.ndarray | None:
        """Рисунок бочки следующего такта, если он повторит такт `lag` долей назад."""
        first = self.beat_memory[-1].index + 1 - lag
        grid = np.zeros(STEPS_PER_BAR, bool)
        for k in range(BEATS_PER_BAR):
            beat = self._beat_at(first + k)
            if beat is None:
                return None
            for step in range(STEPS_PER_BEAT):
                grid[k * STEPS_PER_BEAT + step] = bool(beat.kicks >> step & 1)
        return grid

    def _part_lags(self) -> list[int]:
        """Сдвиги до прошлых звучаний текущей части: «то же место в прошлый раз».

        Если в прошлый раз часть была той же длины, такой сдвиг заранее знает,
        когда она кончится и что пойдёт следом."""
        segments = self.parts.segments
        if len(segments) < 2:
            return []
        current = segments[-1]
        return [current.start - s.start for s in reversed(segments[:-1])
                if s.label == current.label and current.start - s.start >= BEATS_PER_BAR][:2]

    def _predict_grid(self) -> None:
        """Где ждать бочку в следующем такте: голосование подсказчиков с весами по их точности."""
        if not self.beat_memory:
            return
        hints = {"bar": self._past_grid(BEATS_PER_BAR), "two_bars": self._past_grid(2 * BEATS_PER_BAR)}
        good = [lag for lag, score in self.lags if score > REPEAT and lag >= BEATS_PER_BAR]
        if good:
            hints["repeat"] = self._past_grid(good[0])
        part = self._part_lags()
        if part:
            hints["part"] = self._past_grid(part[0])
        self._kick_hints = {name: hint for name, hint in hints.items() if hint is not None}
        if not self._kick_hints:
            self.grid[:] = 0
            return
        weights = {name: max(self._kick_skill[name], 0.05) ** KICK_SHARPNESS for name in self._kick_hints}
        total = sum(weights.values())
        self.grid = (sum(weights[name] * hint.astype(np.float32) for name, hint in self._kick_hints.items()) / total).astype(np.float32)

    def _find_repeats(self) -> None:
        """На что похожи последние 16 долей: сдвиги в долях с наибольшим сходством.

        Сдвиг в долях, а не в тактах: повтор найдётся, даже если начало такта
        определено неверно или в треке был лишний полутакт."""
        memory = self.beat_memory
        n = len(memory)
        if n < CONTEXT_BEATS + MIN_LAG_BEATS + BEATS_PER_BAR:
            self.lags = []
            return
        vectors = np.stack([b.vector for b in memory])
        sim = vectors @ vectors[-CONTEXT_BEATS:].T  # [все доли, последние 16]
        lags = np.arange(MIN_LAG_BEATS, n - CONTEXT_BEATS + 1)
        k = np.arange(CONTEXT_BEATS)
        score = sim[n - 1 - k[None, :] - lags[:, None], CONTEXT_BEATS - 1 - k[None, :]].mean(axis=1)
        # Только локальные пики: сдвиги 159 и 160 долей — это один и тот же повтор.
        peaks = [i for i in range(len(score)) if score[i] >= score[max(0, i - 2) : i + 3].max()]
        peaks.sort(key=lambda i: -score[i])
        self.lags = [(int(lags[i]), float(score[i])) for i in peaks[:4]]

    # ---------- для интерфейса ----------

    def metrics(self) -> dict:
        s = self._grid_stats
        precision = s["true_pos"] / max(s["predicted"], 1)
        recall = s["true_pos"] / max(s["hits"], 1)
        naive_precision = s["naive_true_pos"] / max(s["naive_predicted"], 1)
        naive_recall = s["naive_true_pos"] / max(s["hits"], 1)
        errors = np.abs(np.array(self.beat_errors)) if self.beat_errors else np.zeros(0)
        return {
            "checked_bars": s["bars"],
            "grid_f1": round(2 * precision * recall / max(precision + recall, 1e-9), 3),
            "naive_grid_f1": round(2 * naive_precision * naive_recall / max(naive_precision + naive_recall, 1e-9), 3),
            "kick_offset_ms": round(float(np.median(errors)), 1) if errors.size else None,
            "kick_skill": {name: round(skill, 2) for name, skill in self._kick_skill.items()},
        }

    def bar_message(self) -> dict:
        """Последний такт: строка матрицы сходства, предсказания, метрики."""
        with self._lock:
            bar = self.bars[-1]
            row = [round(self._similarity(bar, other), 2) for other in self.bars]
            return {
                "bar": self._bar_dict(bar),
                "row": row,
                "lags": [[lag, round(s, 3)] for lag, s in self.lags],
                "grid": np.round(self.grid, 2).tolist(),
                "phrase_offset": self.phrase_offset,
                "metrics": self.metrics(),
                "boundaries": self._boundaries(),
            }

    def snapshot(self) -> dict:
        """Всё накопленное: для только что подключившегося клиента."""
        with self._lock:
            bars = list(self.bars)
            matrix = [[round(self._similarity(a, b), 2) for b in bars[: i + 1]] for i, a in enumerate(bars)]
            return {
                "bars": [self._bar_dict(b) for b in bars],
                "matrix": matrix,
                "lags": [[lag, round(s, 3)] for lag, s in self.lags],
                "grid": np.round(self.grid, 2).tolist(),
                "phrase_offset": self.phrase_offset,
                "metrics": self.metrics(),
                "boundaries": self._boundaries(),
            }

    def _boundaries(self) -> list[dict]:
        return [
            {"beat": b.beat, "found_at": b.found_at, "delay": b.found_at - b.beat + 1, "score": round(b.score, 2), "label": b.label,
             "nearest": b.nearest, "similarity": round(b.similarity, 2), "confidence": round(b.confidence, 2)}
            for b in self.parts.boundaries[-64:]
        ]

    def reset_memory(self) -> None:
        """Забыть всё услышанное: такты, части, повторы и статистику.
        Темп и фаза долей остаются — они и так подстраиваются за секунды."""
        with self._lock:
            self.bars.clear()
            self.beat_memory.clear()
            self._beat_raw_count = 0
            self._beat_raw_mean[:] = 0
            self._beat_raw_var[:] = 1
            self._raw_count = 0
            self._raw_mean[:] = 0
            self._raw_var[:] = 1
            self._phrase_score[:] = 0
            self.phrase_offset = 0
            self.parts.reset()
            self.section = -1
            self.lags = []
            self._kick_hints = {}
            self._kick_skill = {name: 0.5 for name in KICK_HINTS}
            self.grid[:] = 0
        self.reset_metrics()

    def reset_metrics(self) -> None:
        with self._lock:
            for key in self._grid_stats:
                self._grid_stats[key] = 0
            self.beat_errors.clear()

    @staticmethod
    def _bar_dict(bar: _Bar) -> dict:
        return {
            "index": bar.index,
            "beat": bar.beat,
            "loudness": round(bar.loudness, 2),
            "novelty": round(bar.novelty, 3),
            "section": bar.section,
            "kicks": bar.kicks,
            "onsets": bar.onsets,
            "hits": bar.hits,
        }


def chroma_matrix(sample_rate: int, n_fft: int) -> np.ndarray:
    """Матрица [12, n_fft//2+1]: какой бин БПФ к какой ноте относится (110–4000 Гц)."""
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sample_rate)
    matrix = np.zeros((12, freqs.size), np.float32)
    valid = (freqs >= 110.0) & (freqs <= 4000.0)
    pitch = np.round(12.0 * np.log2(freqs[valid] / 440.0)).astype(int) % 12  # 0 = ля
    matrix[pitch, np.nonzero(valid)[0]] = 1.0
    return matrix


def _grid_f1(predicted: np.ndarray, actual: np.ndarray) -> float:
    """Насколько рисунок бочки угадан (допуск ±1 шаг); пустой такт угадан пустым — 1."""
    if not predicted.any() and not actual.any():
        return 1.0
    near_actual = actual | np.roll(actual, 1) | np.roll(actual, -1)
    near_predicted = predicted | np.roll(predicted, 1) | np.roll(predicted, -1)
    precision = (predicted & near_actual).sum() / max(predicted.sum(), 1)
    recall = (actual & near_predicted).sum() / max(actual.sum(), 1)
    return float(2 * precision * recall / max(precision + recall, 1e-9))
