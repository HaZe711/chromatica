"""Синтетический трек для проверки без музыки: ничего не играет в колонки,
только подаётся в анализ в реальном времени.

Бочка на каждую долю 124 BPM, хэты на слабые доли, бас-линия и пэд со сменой
аккорда каждый такт; каждые 8 тактов — 2 такта «брейка» без бочки.
"""

from __future__ import annotations

import threading
import time

import numpy as np

BPM = 124.0
CHORDS = [(220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (196.0, 246.9, 293.7), (164.8, 207.7, 246.9)]


class DemoSource:
    def __init__(self, sample_rate: int = 48000, block_size: int = 512):
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.device_name = f"демо-трек {BPM:g} BPM"
        self._running = False
        self._thread: threading.Thread | None = None
        self._rng = np.random.default_rng(7)

    def start(self, on_block) -> None:
        self._on_block = on_block
        self._running = True
        self._thread = threading.Thread(target=self._run, name="demo-audio", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def render(self, start: int, count: int) -> np.ndarray:
        """Сэмплы трека с номера start; чистая функция времени."""
        sr = self.sample_rate
        t = (start + np.arange(count)) / sr
        beat_len = 60.0 / BPM
        beat = t / beat_len
        bar = np.floor(beat / 4).astype(int)
        in_beat = (beat % 1.0) * beat_len  # секунд от начала доли
        breakdown = (bar % 8) >= 6

        # Частота бочки 50 + 110·e^(-30τ) Гц; фаза — её интеграл от начала доли.
        kick_phase = 2 * np.pi * (50.0 * in_beat + 110.0 / 30.0 * (1.0 - np.exp(-in_beat * 30.0)))
        kick = np.sin(kick_phase) * np.exp(-in_beat * 9.0) * np.where(breakdown, 0.0, 0.9)

        off = ((beat + 0.5) % 1.0) * beat_len
        hat = self._rng.standard_normal(count)
        hat = np.diff(hat, prepend=hat[0]) * np.exp(-off * 70.0) * 0.12

        chord = np.array([CHORDS[b % len(CHORDS)] for b in bar])
        pad = sum(np.sin(2 * np.pi * chord[:, i] * t) for i in range(3)) * 0.06
        pad *= np.where(breakdown, 1.6, 1.0)

        bass_freq = chord[:, 0] / 4.0
        bass_gate = np.exp(-((beat * 2) % 1.0) * beat_len * 6.0)
        bass = np.sign(np.sin(2 * np.pi * bass_freq * t)) * bass_gate * np.where(breakdown, 0.0, 0.12)

        return (kick + hat + pad + bass).astype(np.float32)

    def _run(self) -> None:
        position = 0
        block_time = self.block_size / self.sample_rate
        next_time = time.perf_counter()
        while self._running:
            self._on_block(self.render(position, self.block_size))
            position += self.block_size
            next_time += block_time
            delay = next_time - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
