"""Высота основной мелодии (обычно вокала) вживую — без отделения голоса.

Голос, как любой тональный звук, — основной тон f₀ и гармоники на 2f₀, 3f₀…
Для каждой возможной высоты от 80 до 1000 Гц складывается энергия на её
гармониках (с убывающими весами); побеждает высота, чьи гармоники звучат
сильнее всего. Перед этим спектр «отбеливается»: из него вычитается
сглаженная огибающая, так что остаются только пики — барабаны и шум гармоник
не дают и почти не мешают. В поп-музыке основная мелодия почти всегда вокал;
где его нет, это будет мелодия лида.

Уверенность — насколько лучшая высота выделяется над остальными и держится
ли она от хопа к хопу: в паузах, в барабанных брейках и в плотном аккорде без
явной мелодии она низкая.

Подсказка из того, как поёт голос: он держится своего регистра, поэтому
кандидаты далеко от недавней высоты ослабляются — иначе на согласных и в
разрывах голоса выскакивают верха аккомпанемента. По вокалу, отделённому
Demucs, это подняло долю верной высоты с ~52% до ~60%. Проверялись и не
помогли: тональность (квинтовый круг) — ошибки это аккомпанемент, а он играет
в той же тональности; задержка на далёкий скачок.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

FMIN, FMAX = 80.0, 1000.0  # диапазон голоса: от низкого мужского до высокого женского
MAX_HARMONIC_HZ = 5000.0
MIN_HARMONIC_HZ = 150.0  # ниже — бочка и основной тон баса; у голоса гармоники выше всё равно есть
HARMONICS = 10
HARMONIC_DECAY = 0.8  # вес h-й гармоники: 0.8^(h-1)
STEP_CENTS = 20
CONTINUITY = 1.15  # бонус высоте рядом с прошлой (в пределах полутона): мелодия редко скачет
REGISTER_PULL = 0.3  # насколько ослаблять кандидата за октаву от регистра голоса
REGISTER_SECONDS = 2.0  # за сколько регистр подтягивается к новой высоте
REGISTER_FORGET = 4.0  # секунд без уверенной высоты — и регистр забыт (новая часть, другой голос)
MELODY_SECONDS = 0.35  # сглаживание «звучит ли мелодия»: паузы между слогами не в счёт
MELODY_GATE = 0.1  # уверенность высоты, с которой хоп считается «с мелодией»
NOTE_RANGE = (40.0, 84.0)  # MIDI E2..C6: на эту шкалу ложится `height` 0..1
NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def hz_to_midi(hz: float) -> float:
    return 69.0 + 12.0 * np.log2(hz / 440.0)


def note_name(midi: float) -> str:
    n = int(round(midi))
    return f"{NOTES[n % 12]}{n // 12 - 1}"


@dataclass(slots=True, frozen=True)
class Pitch:
    hz: float = 0.0  # 0 — высоты нет (пауза, шум)
    midi: float = 0.0
    confidence: float = 0.0  # 0..1
    # Звучит ли мелодия, сглаженно 0..1 (не дрожит на слогах). Именно мелодия,
    # а не голос: по вокалу, отделённому Demucs, в проигрышах с пианино или
    # органом она тоже «звучит» — без отделения голос от инструмента не отличить.
    melody: float = 0.0

    @property
    def height(self) -> float:
        """Высота 0..1 на шкале E2..C6 — удобно эффектам."""
        if self.hz <= 0:
            return 0.0
        low, high = NOTE_RANGE
        return float(min(max((self.midi - low) / (high - low), 0.0), 1.0))

    def to_dict(self) -> dict:
        return {
            "hz": round(self.hz, 1),
            "midi": round(self.midi, 2),
            "note": note_name(self.midi) if self.hz > 0 else "",
            "confidence": round(self.confidence, 3),
            "height": round(self.height, 3),
            "melody": round(self.melody, 3),
        }


class PitchTracker:
    """`update(samples)` на каждый хоп моно-сэмплов; возвращает `Pitch`."""

    def __init__(self, sample_rate: int, hop: int, n_fft: int = 4096):
        self.sample_rate = sample_rate
        self.hop = hop
        self.n_fft = n_fft
        self._buffer = np.zeros(n_fft, np.float32)
        self._window = np.hanning(n_fft).astype(np.float32)
        bin_hz = sample_rate / n_fft
        self._max_bin = int(MAX_HARMONIC_HZ / bin_hz) + 2
        self._min_bin = int(MIN_HARMONIC_HZ / bin_hz)
        self._smooth = max(3, int(round(120.0 / bin_hz)) | 1)  # ширина огибающей ~120 Гц

        n = int(np.floor(1200 * np.log2(FMAX / FMIN) / STEP_CENTS)) + 1
        self.candidates = FMIN * 2.0 ** (np.arange(n) * STEP_CENTS / 1200.0)
        h = np.arange(1, HARMONICS + 1)
        positions = self.candidates[:, None] * h[None, :] / bin_hz
        weights = HARMONIC_DECAY ** (h - 1.0)
        self._weights = np.where(positions < self._max_bin - 1, weights[None, :], 0.0).astype(np.float32)
        self._low = np.clip(np.floor(positions).astype(int), 0, self._max_bin - 1)
        self._frac = (positions - np.floor(positions)).astype(np.float32)
        # Высокие кандидаты получают меньше гармоник до 5 кГц: делим на сумму их весов.
        self._norm = 1.0 / np.maximum(self._weights.sum(axis=1), 1e-6)

        self._level = 1e-9  # средний уровень сжатого спектра: с ним сравниваются гармоники
        self.strength = 0.0  # во сколько раз гармоники лучшей высоты сильнее среднего уровня
        self._candidate_midi = hz_to_midi(self.candidates)
        self._dt = hop / sample_rate
        self._register: float | None = None  # где сейчас поёт голос, MIDI
        self._unvoiced = 0.0  # сколько секунд нет уверенной высоты
        self._melody = 0.0
        self.candidate_hz = 0.0
        self._previous = -1  # индекс кандидата прошлого хопа
        self._stable = 0.0  # насколько высота держится от хопа к хопу, 0..1
        self.pitch = Pitch()

    def chroma(self) -> np.ndarray:
        """Точная хрома (0 = до) по пикам спектра длинного окна: частота каждого
        пика уточняется между ячейками, и он относится к ближайшей ноте. Хрома по
        ячейкам короткого окна на низких нотах путает соседние полутоны."""
        m = getattr(self, "magnitude", None)
        out = np.zeros(12)
        if m is None:
            return out
        bin_hz = self.sample_rate / self.n_fft
        lo, hi = int(100 / bin_hz), min(int(4000 / bin_hz), len(m) - 2)
        x = m[lo - 1 : hi + 2]
        core = x[1:-1]
        peaks = np.nonzero((core > x[:-2]) & (core >= x[2:]) & (core > 4.0 * np.median(core) + 1e-9))[0] + 1
        if not len(peaks):
            return out
        a, b, c = np.log(x[peaks - 1] + 1e-12), np.log(x[peaks] + 1e-12), np.log(x[peaks + 1] + 1e-12)
        offset = np.clip(0.5 * (a - c) / np.minimum(a - 2 * b + c, -1e-9), -0.5, 0.5)
        hz = (lo - 1 + peaks + offset) * bin_hz
        classes = np.round(12 * np.log2(hz / 261.63)).astype(int) % 12
        np.add.at(out, classes, x[peaks])
        return out

    def salience(self) -> np.ndarray:
        """Сила каждой высоты-кандидата по текущему окну (для отладки и тестов)."""
        spectrum = np.abs(np.fft.rfft(self._buffer * self._window))[: self._max_bin + 1]
        self.magnitude = spectrum  # длинное окно пригодится и гармонии (точная хрома)
        spectrum = np.sqrt(spectrum)  # сжатие: громкий бас не забивает остальное
        kernel = np.ones(self._smooth, np.float32) / self._smooth
        white = np.maximum(spectrum - np.convolve(spectrum, kernel, mode="same"), 0.0)
        white[: self._min_bin] = 0.0
        self._level = float(spectrum[self._min_bin :].mean()) + 1e-9
        # Гармоника редко попадает ровно в бин: берём больший из двух соседних.
        values = np.maximum(white[self._low], white[self._low + 1])
        return (values * self._weights).sum(axis=1) * self._norm

    def update(self, samples: np.ndarray) -> Pitch:
        hop = len(samples)
        self._buffer[:-hop] = self._buffer[hop:]
        self._buffer[-hop:] = samples
        heard = self.salience()
        if self._previous >= 0:  # рядом с прошлой высотой — небольшой бонус
            heard[max(0, self._previous - 5) : self._previous + 6] *= CONTINUITY
        s = heard
        if self._register is not None:  # далеко от регистра голоса — слабее (только для выбора)
            s = heard * (1.0 - REGISTER_PULL * np.minimum(np.abs(self._candidate_midi - self._register) / 12.0, 1.0))
        best = int(np.argmax(s))
        peak = float(heard[best])
        floor = float(np.median(heard))
        clarity = (peak - floor) / (peak + 1e-9) if peak > 1e-6 else 0.0
        self.strength = peak / self._level
        # Уточняем высоту между соседними кандидатами (парабола).
        offset = 0.0
        if 0 < best < len(s) - 1:
            a, b, c = heard[best - 1], heard[best], heard[best + 1]
            denominator = a - 2 * b + c
            if denominator < 0:
                offset = float(np.clip(0.5 * (a - c) / denominator, -0.5, 0.5))
        hz = float(FMIN * 2.0 ** ((best + offset) * STEP_CENTS / 1200.0))
        steady = self._previous >= 0 and abs(best - self._previous) <= 5
        self._stable += ((1.0 if steady else 0.0) - self._stable) * 0.25
        self._previous = best
        # Уверенность — всё сразу: лучшая высота выделяется над прочими, её гармоники
        # заметно сильнее среднего уровня спектра (в шуме и барабанах — нет), и она держится.
        sharp = float(np.clip((clarity - 0.45) / 0.4, 0.0, 1.0))
        strong = float(np.clip((self.strength - 1.0) / 1.5, 0.0, 1.0))
        confidence = sharp * strong * self._stable
        midi = float(hz_to_midi(hz))
        self.candidate_hz = hz  # лучшая высота даже без уверенности — для отладки и сверки

        if confidence >= 0.3:
            self._unvoiced = 0.0
            rate = self._dt / REGISTER_SECONDS
            self._register = midi if self._register is None else self._register + (midi - self._register) * rate
        else:
            self._unvoiced += self._dt
            if self._unvoiced > REGISTER_FORGET:
                self._register = None
        self._melody += ((1.0 if confidence >= MELODY_GATE else 0.0) - self._melody) * (self._dt / MELODY_SECONDS)
        self.pitch = Pitch(hz, midi, confidence, self._melody) if confidence > 0.05 else Pitch(0.0, 0.0, confidence, self._melody)
        return self.pitch
