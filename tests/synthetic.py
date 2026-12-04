"""Синтетический танцевальный трек с известной разметкой — для проверки детекторов.

Грув (бочка на каждую долю, малый на 2 и 4, хэты на слабые восьмые, бас,
пэд с аккордами) → провал (без бочки и баса) → нарастание (дробь малого
ускоряется, шумовой райзер растёт, бас срезан) → дроп (всё сразу и громче) →
тишина → следующий трек в другом темпе.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

SR = 48000
BPM = 124.0
CHORDS = [(220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (196.0, 246.9, 293.7), (164.8, 207.7, 246.9)]  # Am F G E


@dataclass
class Truth:
    kicks: list[float] = field(default_factory=list)
    snares: list[float] = field(default_factory=list)
    hats: list[float] = field(default_factory=list)
    breakdown: tuple[float, float] = (0.0, 0.0)
    build: tuple[float, float] = (0.0, 0.0)
    drop: float = 0.0
    silence: tuple[float, float] = (0.0, 0.0)
    second_start: float = 0.0


def _kick(n, sr):
    t = np.arange(n) / sr
    return np.sin(2 * np.pi * (50 * t + 110 / 30 * (1 - np.exp(-t * 30)))) * np.exp(-t * 9)


def _snare(n, sr, rng):
    t = np.arange(n) / sr
    body = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 25) * 0.5
    # Шум «пружин» — в основном 1–6 кГц, как у настоящего малого: разность убирает низ,
    # короткое сглаживание — самые верха.
    noise = np.convolve(np.diff(rng.standard_normal(n + 1)), np.ones(4) / 4, mode="same") * np.exp(-t * 18) * 0.7
    return body + noise


def _hat(n, sr, rng):
    t = np.arange(n) / sr
    x = rng.standard_normal(n + 2)
    return (x[2:] - 2 * x[1:-1] + x[:-2]) * np.exp(-t * 70) * 0.06  # вторая разность — одни верха


def render(seed: int = 7) -> tuple[np.ndarray, Truth]:
    rng = np.random.default_rng(seed)
    sr, beat = SR, 60.0 / BPM
    bar = 4 * beat
    groove, breakdown, build, drop = 8, 4, 4, 8  # тактов
    total_bars = groove + breakdown + build + drop
    first = np.zeros(int(total_bars * bar * sr) + sr)
    truth = Truth()
    truth.breakdown = (groove * bar, (groove + breakdown) * bar)
    truth.build = ((groove + breakdown) * bar, (groove + breakdown + build) * bar)
    truth.drop = (groove + breakdown + build) * bar

    def add(signal, at, gain=1.0):
        i = int(at * sr)
        n = min(len(signal), len(first) - i)
        if n > 0:
            first[i : i + n] += signal[:n] * gain

    t = np.arange(len(first)) / sr
    for b in range(total_bars):
        start = b * bar
        section = "groove" if b < groove else "breakdown" if b < groove + breakdown else "build" if b < groove + breakdown + build else "drop"
        loud = 1.25 if section == "drop" else 1.0
        chord = CHORDS[b % 4]
        span = slice(int(start * sr), int((start + bar) * sr))
        pad = sum(np.sin(2 * np.pi * f * t[span]) for f in chord) * 0.05 * (1.5 if section == "breakdown" else 1.0)
        first[span] += pad
        if section in ("groove", "drop"):
            gate = np.exp(-((t[span] - start) / beat * 2 % 1) * beat * 6)
            first[span] += np.sign(np.sin(2 * np.pi * chord[0] / 4 * t[span])) * gate * 0.12 * loud
        for k in range(4):
            at = start + k * beat
            if section in ("groove", "drop"):
                add(_kick(int(0.3 * sr), sr), at, 0.9 * loud)
                truth.kicks.append(at)
                if k in (1, 3):
                    add(_snare(int(0.25 * sr), sr, rng), at, loud)
                    truth.snares.append(at)
            if section != "build":
                add(_hat(int(0.06 * sr), sr, rng), at + beat / 2, loud)
                truth.hats.append(at + beat / 2)
        if section == "build":  # дробь: четверти → восьмые → шестнадцатые → тридцать вторые
            step = beat / (2 ** (b - groove - breakdown))
            hits = int(round(bar / step))
            for k in range(hits):
                at = start + k * step
                add(_snare(int(min(0.25, step) * sr), sr, rng), at, 0.5 + 0.5 * (k / hits))
                truth.snares.append(at)
    # Райзер: шум, у которого растут громкость и верха — на всё нарастание.
    a, b = (int(x * sr) for x in truth.build)
    riser = np.diff(rng.standard_normal(b - a + 1))
    ramp = np.linspace(0, 1, b - a)
    first[a:b] += riser * ramp**2 * 0.25

    gap = 2.5
    truth.silence = (len(first) / sr, len(first) / sr + gap)
    second_bpm = 100.0
    second_beat = 60.0 / second_bpm
    second = np.zeros(int(16 * second_beat * sr))
    for k in range(16):
        i = int(k * second_beat * sr)
        n = min(int(0.3 * sr), len(second) - i)
        second[i : i + n] += _kick(n, sr) * 0.9
    truth.second_start = truth.silence[1]
    signal = np.concatenate((first, np.zeros(int(gap * sr)), second))
    signal = np.tanh(signal * 1.2) * 0.8
    return signal.astype(np.float32), truth
