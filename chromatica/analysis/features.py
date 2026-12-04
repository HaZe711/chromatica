"""Анализ звука в реальном времени: мел-спектр, автоусиление, онсеты.

Звук подаётся хопами по `hop` сэмплов; на каждом хопе считается БПФ по окну
`n_fft` последних сэмплов и обновляются признаки. Все громкости переводятся в
диапазон [0, 1] плавающим автоусилением, поэтому эффектам не нужно знать,
насколько громко играет музыка.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace

import numpy as np

from chromatica.analysis.clock import ClockState, MusicClock, chroma_matrix
from chromatica.analysis.dynamics import Dynamics, DynamicsTracker
from chromatica.analysis.events import Event, EventLog
from chromatica.analysis.harmony import Harmony, HarmonyTracker
from chromatica.analysis.pitch import Pitch, PitchTracker

BASS_MAX_HZ = 150.0
MID_MAX_HZ = 2000.0
SNARE_BAND = (1000.0, 8000.0)  # шум малого и хлопка поднимает эту полосу всю сразу
HAT_MIN_HZ = 8000.0  # выше — в миксе почти ничего, кроме хэтов и тарелок
TOP_HZ = 5000.0  # самые верха: здесь растут шумовые райзеры и тарелки на нарастании
QUIET_DB = -60.0  # тише этого — тишина (пауза между треками, а не тихое место в песне)
NEW_TRACK_SILENCE = 2.5  # секунд тишины — и следующий звук считается новым треком
WIDE_RISE_DB = 3.0  # полоса «поднялась», если прибавила столько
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
    snare: float = 0.0  # огибающие и счётчики малого (хлопка) и хэтов — как у бочки
    hat: float = 0.0
    snare_count: int = 0
    hat_count: int = 0
    # Медленные описатели характера музыки за последние ~10 секунд, все в [0, 1].
    energy: float = 0.0  # общая интенсивность: удары, плотность, громкость
    punch: float = 0.0  # как часто бьёт бочка
    density: float = 0.0  # плотность событий (онсетов)
    brightness: float = 0.0  # яркость тембра: 0 — гулкий бас, 1 — звонкие верха
    # Положение в музыке: доля, такт, фраза, часть. Когда играет трек с офлайн-
    # анализом, здесь точная сетка трека, а живая оценка лежит в live_clock.
    clock: ClockState = ClockState()
    live_clock: ClockState | None = None
    # Высота основной мелодии (обычно вокала): hz, midi, confidence, height 0..1.
    pitch: Pitch = Pitch()
    # Драматургия энергии: нарастание, провал, дроп (уверенности 0..1).
    dynamics: Dynamics = Dynamics()
    # Гармония: аккорд, тональность, настроение (мажорность) — для цвета.
    harmony: Harmony = Harmony()
    # Недавние события (см. events.py): эффект берёт те, чей id больше уже виденного.
    events: tuple[Event, ...] = ()

    def with_clock(self, clock: ClockState) -> Features:
        return replace(self, clock=clock, live_clock=self.clock)

    def ahead(self, seconds: float) -> Features:
        """Те же признаки, но часы — на `seconds` вперёд (см. ClockState.ahead)."""
        if seconds <= 0:
            return self
        live = self.live_clock.ahead(seconds) if self.live_clock else None
        return replace(self, clock=self.clock.ahead(seconds), live_clock=live)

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
            "snare": round(self.snare, 3),
            "hat": round(self.hat, 3),
            "snare_count": self.snare_count,
            "hat_count": self.hat_count,
            "energy": round(self.energy, 3),
            "punch": round(self.punch, 3),
            "density": round(self.density, 3),
            "brightness": round(self.brightness, 3),
            "clock": self.clock.to_dict(),
            "live_clock": self.live_clock.to_dict() if self.live_clock else None,
            "pitch": self.pitch.to_dict(),
            "dynamics": self.dynamics.to_dict(),
            "harmony": self.harmony.to_dict(),
            "events": [e.to_dict() for e in self.events],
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
        self._snare_mask = (centers >= SNARE_BAND[0]) & (centers < SNARE_BAND[1])
        self._hat_mask = centers >= HAT_MIN_HZ
        self._body_mask = (centers >= BASS_MAX_HZ) & (centers < SNARE_BAND[0])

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
        self._snares = OnsetDetector(dt, k=2.0, min_flux=0.5, refractory=0.06)
        self._hats = OnsetDetector(dt, k=2.0, min_flux=1.0, refractory=0.05)
        self._prev_mel = np.zeros(n_mels, np.float32)
        self._hit_gain = np.zeros(4, np.float32)  # прибавка энергии хопом раньше (корпус, середина, верха, бас): пик сообщается с задержкой
        self._snare_env = 0.0
        self._hat_env = 0.0
        self._snare_count = 0
        self._hat_count = 0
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

        self._chroma = chroma_matrix(sample_rate, n_fft)
        self.clock = MusicClock(dt, n_mels)
        self.pitch = PitchTracker(sample_rate, hop)
        self.events = EventLog()
        self.clock.events = self.events
        self.dynamics = DynamicsTracker(self.events)
        self.harmony = HarmonyTracker(self.events)
        self._beat_chroma = np.zeros(12)
        self._melody_on = False
        self._top_mask = centers >= TOP_HZ
        self._last_beat = 0
        self._quiet = 0.0  # сколько секунд тишина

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
        flux, bass_flux = float(rise.mean()), float(rise[self._bass_mask].mean())
        onset = self._onsets.update(flux)
        kick = self._kicks.update(bass_flux)
        # Корпус малого (~200 Гц) тоже поднимает низ. Если вместе с ним есть шум
        # малого в середине, а ниже 150 Гц прибавилось мало — это малый, а не бочка
        # (у самой бочки в первый миг тоже силён корпус, но шума в середине нет).
        body, middle, _, low = self._hit_gain
        if kick and low < 0.5 * body and middle > 0.02 * body:
            kick = 0.0
        # Всплески ищутся двумя детекторами: широкий подъём середины (шум малого и
        # хлопка поднимает 1–8 кГц всю сразу, атака голоса — отдельные гармоники)
        # и подъём самых верхов. Кто ударил — по тому, где прибавилось энергии
        # (в обычных единицах, не в дБ: в дБ даже крошечная прибавка в тихой
        # полосе выглядит большой). У хэта верхов в разы больше, чем середины;
        # малый часто совпадает с бочкой, но доля середины у него на порядок выше.
        middle_rise = rise[self._snare_mask]
        wide = float((middle_rise > WIDE_RISE_DB).mean()) * float(middle_rise.mean())
        hit = max(self._snares.update(wide), self._hats.update(float(rise[self._hat_mask].mean())))
        snare = hat = 0.0
        if hit:
            body, middle, top, _ = self._hit_gain
            if top > 3.0 * middle and top > 0.02 * body:
                hat = hit
            elif middle > 0.02 * body:
                snare = hit
        gain = np.maximum(mel - self._prev_mel, 0.0)
        self._hit_gain = np.array([gain[self._body_mask].sum(), gain[self._snare_mask].sum(), gain[self._hat_mask].sum(), gain[self._bass_mask].sum()], np.float32)
        self._prev_mel = mel.astype(np.float32)

        self._onset_env *= self._pulse_decay
        self._kick_env *= self._pulse_decay
        if onset:
            self._onset_count += 1
            self._onset_env = max(self._onset_env, onset)
        if kick:
            self._kick_count += 1
            self._kick_env = max(self._kick_env, kick)
        self._snare_env *= self._pulse_decay
        self._hat_env *= self._pulse_decay
        if snare:
            self._snare_count += 1
            self._snare_env = max(self._snare_env, snare)
        if hat:
            self._hat_count += 1
            self._hat_env = max(self._hat_env, hat)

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

        chroma = self._chroma @ np.sqrt(power)
        self.events.time = self.time
        if level_db[0] < QUIET_DB:
            self._quiet += self.dt
            if self._quiet >= 1.0 and self._quiet - self.dt < 1.0:
                self.events.emit("silence")
        else:
            if self._quiet >= NEW_TRACK_SILENCE:
                # После долгой тишины — новый трек: прежние части и динамика ему чужие.
                self.events.emit("track_start")
                self.clock.reset_memory()
                self.dynamics.reset()
                self.harmony.reset()
            self._quiet = 0.0
        clock = self.clock.update(flux, bass_flux, bool(kick), bool(onset), db_gated, chroma, float(level_db[0]))
        top_db = 10.0 * np.log10(float(mel[self._top_mask].sum()) + 1e-12)
        self.dynamics.add_hop(float(level_db[0]), float(band_db[0]), top_db, bool(kick), bool(snare or hat))
        if clock.beat != self._last_beat and self._quiet < 1.0:
            self._last_beat = clock.beat
            self.dynamics.end_beat()
            self.harmony.add_beat(self._beat_chroma)
            self._beat_chroma[:] = 0
        pitch = self.pitch.update(samples)
        self._beat_chroma += self.pitch.chroma()
        # Мелодия вступила или стихла — с гистерезисом, чтобы не дребезжало.
        if pitch.melody >= 0.5 and not self._melody_on:
            self._melody_on = True
            self.events.emit("melody_on", pitch.melody)
        elif pitch.melody <= 0.2 and self._melody_on:
            self._melody_on = False
            self.events.emit("melody_off")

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
            snare=self._snare_env,
            hat=self._hat_env,
            snare_count=self._snare_count,
            hat_count=self._hat_count,
            energy=energy,
            punch=punch,
            density=density,
            brightness=brightness,
            clock=clock,
            pitch=pitch,
            dynamics=self.dynamics.state,
            harmony=self.harmony.state,
            events=self.events.recent(),
        )
