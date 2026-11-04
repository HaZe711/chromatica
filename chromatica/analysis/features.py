"""Анализ звука в реальном времени: мел-спектр, автоусиление, онсеты.

Звук подаётся хопами по `hop` сэмплов; на каждом хопе считается БПФ по окну
`n_fft` последних сэмплов и обновляются признаки. Все громкости переводятся в
диапазон [0, 1] плавающим автоусилением, поэтому эффектам не нужно знать,
насколько громко играет музыка.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

BASS_MAX_HZ = 150.0
MID_MAX_HZ = 2000.0
SILENCE_DB = -120.0
SILENCE_POWER = 1e-8

# Яркость тембра — баланс энергии выше 2 кГц и ниже 600 Гц, в дБ. На реальной
# музыке он лежит примерно от -29 (гулкий бас) до -3 (звонкие верха).
TILT_DARK_DB = -25.0
TILT_BRIGHT_DB = -5.0


def hz_to_mel(f):
    return 2595.0 * np.log10(1.0 + np.asarray(f) / 700.0)


def mel_to_hz(m):
    return 700.0 * (10.0 ** (np.asarray(m) / 2595.0) - 1.0)


def mel_filterbank(sample_rate: int, n_fft: int, n_mels: int, fmin: float, fmax: float):
    """Треугольные мел-фильтры с пиком 1.

    Фильтры не нормируются по площади: широкие высокочастотные полосы
    суммируют больше бинов, что примерно компенсирует спад спектра музыки
    (розовый шум даёт почти ровный мел-спектр).

    Возвращает матрицу [n_mels, n_fft // 2 + 1] и центральные частоты полос.
    """
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sample_rate)
    edges = mel_to_hz(np.linspace(hz_to_mel(fmin), hz_to_mel(fmax), n_mels + 2))
    bank = np.zeros((n_mels, freqs.size), np.float32)
    for i in range(n_mels):
        lo, center, hi = edges[i : i + 3]
        rising = (freqs - lo) / (center - lo)
        falling = (hi - freqs) / (hi - center)
        bank[i] = np.clip(np.minimum(rising, falling), 0.0, None)
        if not bank[i].any():  # фильтр уже шага БПФ: берём ближайший бин
            bank[i, np.argmin(np.abs(freqs - center))] = 1.0
    return bank, edges[1:-1]


def ema_coef(tau: float, dt: float) -> float:
    """Коэффициент экспоненциального сглаживания с постоянной времени tau секунд."""
    return 1.0 - float(np.exp(-dt / tau)) if tau > 0 else 1.0


class Envelope:
    """Асимметричное сглаживание: быстрая атака, медленный спад."""

    def __init__(self, shape, dt: float, attack: float, release: float):
        self.value = np.zeros(shape, np.float32)
        self._up = ema_coef(attack, dt)
        self._down = ema_coef(release, dt)

    def update(self, x):
        coef = np.where(x > self.value, self._up, self._down)
        self.value = (self.value + (x - self.value) * coef).astype(np.float32)
        return self.value


class AutoGain:
    """Плавающая нормализация уровней в дБ в диапазон [0, 1].

    Опорный пик каждой полосы мгновенно поднимается и медленно (`release`)
    опускается; значение отображается из окна [пик - range_db, пик].
    Тихую полосу нельзя вытянуть сильнее чем на `max_boost_db` относительно
    самой громкой, а всё, что ниже `gate_db`, считается тишиной.
    """

    def __init__(
        self,
        n: int,
        dt: float,
        release: float = 8.0,
        range_db: float = 36.0,
        max_boost_db: float = 18.0,
        gate_db: float = -80.0,
    ):
        self.peak = np.full(n, gate_db, np.float32)
        self._release = ema_coef(release, dt)
        self.range_db = range_db
        self.max_boost_db = max_boost_db
        self.gate_db = gate_db

    def update(self, db: np.ndarray) -> np.ndarray:
        decayed = self.peak + (db - self.peak) * self._release
        self.peak = np.maximum(np.where(db > self.peak, db, decayed), self.gate_db)
        ref = np.maximum(self.peak, self.peak.max() - self.max_boost_db)
        lo = np.maximum(ref - self.range_db, self.gate_db)
        hi = np.maximum(ref, lo + 6.0)
        return np.clip((db - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


class OnsetDetector:
    """Онсеты по спектральному потоку с адаптивным порогом.

    Порог: среднее + k·СКО потока за последнюю секунду + `min_flux`.
    Пик подтверждается, когда поток начинает падать, поэтому онсет
    сообщается с задержкой в один хоп.
    """

    def __init__(self, dt: float, k: float = 2.0, min_flux: float = 1.0, refractory: float = 0.1, window: float = 1.0):
        self.dt = dt
        self.k = k
        self.min_flux = min_flux
        self.refractory = refractory
        self._history: deque[float] = deque(maxlen=max(4, int(window / dt)))
        self._prev = (0.0, 0.0)  # поток на хопах t-2 и t-1
        self._since_last = float("inf")

    def update(self, flux: float) -> float:
        """Принимает поток текущего хопа, возвращает силу онсета (0, если его нет)."""
        before, candidate = self._prev
        self._since_last += self.dt
        strength = 0.0
        if self._history:
            hist = np.fromiter(self._history, np.float32)
            mean, std = float(hist.mean()), float(hist.std())
            threshold = mean + self.k * std + self.min_flux
            is_peak = candidate > threshold and candidate >= before and candidate > flux
            if is_peak and self._since_last >= self.refractory:
                strength = min(1.0, (candidate - mean) / (4.0 * std + 2.0 * self.min_flux))
                self._since_last = self.dt
        self._history.append(flux)
        self._prev = (candidate, flux)
        return strength


@dataclass(slots=True)
class Features:
    """Снимок признаков звука. Все величины, кроме счётчиков, лежат в [0, 1]."""

    time: float
    spectrum: np.ndarray  # мел-спектр, от низких частот к высоким
    bass: float
    mid: float
    high: float
    level: float
    onset: float  # огибающая последнего онсета: 1 в момент удара, затем затухает
    kick: float  # то же для ударов в басу (бочка)
    onset_count: int  # растущие счётчики: по ним эффект не пропустит удар между кадрами
    kick_count: int
    # Медленные описатели характера музыки за последние ~10 секунд, все в [0, 1].
    energy: float = 0.0  # общая интенсивность: удары, плотность, громкость
    punch: float = 0.0  # как часто бьёт бочка
    density: float = 0.0  # плотность событий (онсетов)
    brightness: float = 0.0  # яркость тембра: 0 — гулкий бас, 1 — звонкие верха

    @classmethod
    def silent(cls, n_mels: int) -> Features:
        return cls(0.0, np.zeros(n_mels, np.float32), 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0)

    def to_dict(self) -> dict:
        return {
            "time": round(self.time, 3),
            "spectrum": np.round(self.spectrum, 3).tolist(),
            "bass": round(self.bass, 3),
            "mid": round(self.mid, 3),
            "high": round(self.high, 3),
            "level": round(self.level, 3),
            "onset": round(self.onset, 3),
            "kick": round(self.kick, 3),
            "onset_count": self.onset_count,
            "kick_count": self.kick_count,
            "energy": round(self.energy, 3),
            "punch": round(self.punch, 3),
            "density": round(self.density, 3),
            "brightness": round(self.brightness, 3),
        }


class Analyzer:
    """Потоковый анализатор: `process(hop)` для каждого очередного хопа сэмплов."""

    def __init__(
        self,
        sample_rate: int,
        hop: int = 512,
        n_fft: int = 2048,
        n_mels: int = 64,
        fmin: float = 30.0,
        fmax: float = 16000.0,
    ):
        self.sample_rate = sample_rate
        self.hop = hop
        self.dt = hop / sample_rate
        self.n_mels = n_mels
        self.time = 0.0

        self._buffer = np.zeros(n_fft, np.float32)
        self._window = np.hanning(n_fft).astype(np.float32)
        # Синус полной шкалы даёт 0 дБ в своём бине.
        self._spec_scale = 1.0 / (self._window.sum() / 2.0) ** 2
        self._bank, centers = mel_filterbank(sample_rate, n_fft, n_mels, fmin, min(fmax, sample_rate / 2))
        bass = centers < BASS_MAX_HZ
        mid = (centers >= BASS_MAX_HZ) & (centers < MID_MAX_HZ)
        self._band_masks = [bass, mid, ~(bass | mid)]
        self._bass_mask = bass

        dt = self.dt
        self._spectrum_gain = AutoGain(n_mels, dt)
        self._band_gain = AutoGain(3, dt, max_boost_db=12.0)
        self._level_gain = AutoGain(1, dt, max_boost_db=0.0)
        self._spectrum_env = Envelope(n_mels, dt, attack=0.01, release=0.12)
        self._band_env = Envelope(3, dt, attack=0.01, release=0.15)
        self._level_env = Envelope(1, dt, attack=0.02, release=0.25)

        self._prev_db = np.full(n_mels, SILENCE_DB, np.float32)
        self._onsets = OnsetDetector(dt, k=2.0, min_flux=1.0, refractory=0.08)
        self._kicks = OnsetDetector(dt, k=2.0, min_flux=2.0, refractory=0.15)
        self._pulse_decay = float(np.exp(-dt / 0.15))
        self._onset_env = 0.0
        self._kick_env = 0.0
        self._onset_count = 0
        self._kick_count = 0

        # Медленные описатели: частоты событий в секунду и баланс верхов и низов.
        self._slow = ema_coef(6.0, dt)
        self._kick_rate = 0.0
        self._onset_rate = 0.0
        self._loudness = 0.0
        freqs = np.fft.rfftfreq(n_fft, 1.0 / sample_rate)
        self._low_bins = (freqs >= 30.0) & (freqs < 600.0)
        self._high_bins = (freqs >= 2000.0) & (freqs < 16000.0)
        self._tilt_db = TILT_DARK_DB + 0.5 * (TILT_BRIGHT_DB - TILT_DARK_DB)

    def process(self, samples: np.ndarray) -> Features:
        """Обрабатывает один хоп моно-сэмплов float32 и возвращает новые признаки."""
        hop = self.hop
        self._buffer[:-hop] = self._buffer[hop:]
        self._buffer[-hop:] = samples
        self.time += self.dt

        power = np.abs(np.fft.rfft(self._buffer * self._window)) ** 2 * self._spec_scale
        mel = self._bank @ power
        db = (10.0 * np.log10(mel + 1e-12)).astype(np.float32)
        gate = self._spectrum_gain.gate_db
        db_gated = np.maximum(db, gate)

        spectrum = self._spectrum_env.update(self._spectrum_gain.update(db))

        band_power = np.array([mel[m].sum() for m in self._band_masks], np.float32)
        band_db = 10.0 * np.log10(band_power + 1e-12)
        bands = self._band_env.update(self._band_gain.update(band_db))

        level_db = np.array([10.0 * np.log10(mel.sum() + 1e-12)], np.float32)
        level = self._level_env.update(self._level_gain.update(level_db))

        rise = np.maximum(db_gated - self._prev_db, 0.0)
        self._prev_db = db_gated
        onset = self._onsets.update(float(rise.mean()))
        kick = self._kicks.update(float(rise[self._bass_mask].mean()))

        self._onset_env *= self._pulse_decay
        self._kick_env *= self._pulse_decay
        if onset:
            self._onset_count += 1
            self._onset_env = max(self._onset_env, onset)
        if kick:
            self._kick_count += 1
            self._kick_env = max(self._kick_env, kick)

        slow = self._slow
        self._kick_rate += ((1.0 / self.dt if kick else 0.0) - self._kick_rate) * slow
        self._onset_rate += ((1.0 / self.dt if onset else 0.0) - self._onset_rate) * slow
        self._loudness += (float(level[0]) - self._loudness) * slow
        low, high = float(power[self._low_bins].sum()), float(power[self._high_bins].sum())
        if low + high > SILENCE_POWER:  # в тишине баланс не определён: держим прежний
            tilt = 10.0 * np.log10((high + 1e-12) / (low + 1e-12))
            self._tilt_db += (tilt - self._tilt_db) * slow
        # Шкалы откалиброваны по реальной музыке: онсетов обычно 0–3 в секунду.
        punch = min(1.0, self._kick_rate / 2.0)  # 2 удара в секунду ≈ танцевальная музыка
        density = min(1.0, self._onset_rate / 3.0)
        energy = min(1.0, 0.45 * punch + 0.35 * density + 0.2 * self._loudness)
        brightness = min(max((self._tilt_db - TILT_DARK_DB) / (TILT_BRIGHT_DB - TILT_DARK_DB), 0.0), 1.0)

        return Features(
            time=self.time,
            spectrum=spectrum.copy(),
            bass=float(bands[0]),
            mid=float(bands[1]),
            high=float(bands[2]),
            level=float(level[0]),
            onset=self._onset_env,
            kick=self._kick_env,
            onset_count=self._onset_count,
            kick_count=self._kick_count,
            energy=energy,
            punch=punch,
            density=density,
            brightness=brightness,
        )
