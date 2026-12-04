"""Связка источника звука и анализатора."""

from __future__ import annotations

import queue
import threading
import time
from typing import Protocol

import numpy as np

from chromatica.analysis.features import Analyzer, Features


class AudioSource(Protocol):
    sample_rate: int
    device_name: str

    def start(self, on_block) -> None: ...
    def stop(self) -> None: ...


class Engine:
    """Принимает блоки звука, режет их на хопы и держит последний снимок признаков.

    Анализ идёт в отдельном потоке, чтобы не задерживать аудио-колбэк.
    `features` можно читать из любого потока: это просто замена ссылки.
    """

    def __init__(self, source: AudioSource, hop: int = 512, n_mels: int = 64):
        self.source = source
        self.hop = hop
        self.n_mels = n_mels
        self.features = Features.silent(n_mels)
        self.features_at = time.perf_counter()  # когда посчитан последний снимок
        # Источник точных часов (трек с офлайн-анализом в плеере): объект с
        # clock_state() -> ClockState | None. Пока он есть, его часы идут в признаки.
        self.reference = None
        self._blocks: queue.Queue[np.ndarray] = queue.Queue(maxsize=256)
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.source.start(self._on_block)
        self._analyzer = Analyzer(self.source.sample_rate, hop=self.hop, n_mels=self.n_mels)
        self.clock = self._analyzer.clock
        self._running = True
        self._thread = threading.Thread(target=self._run, name="analysis", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self.source.stop()

    def _on_block(self, samples: np.ndarray) -> None:
        try:
            self._blocks.put_nowait(samples)
        except queue.Full:  # анализ не успевает: лучше потерять блок, чем копить задержку
            pass

    def _run(self) -> None:
        hop = self.hop
        pending = np.zeros(0, np.float32)
        silence_step = 0.05
        silence = np.zeros(int(self.source.sample_rate * silence_step), np.float32)
        while self._running:
            try:
                block = self._blocks.get(timeout=silence_step)
            except queue.Empty:
                block = silence  # нет данных = тишина, иначе признаки «замёрзнут»
            pending = np.concatenate((pending, block))
            while pending.size >= hop:
                features = self._analyzer.process(pending[:hop])
                reference = self.reference
                if reference is not None and (clock := reference.clock_state()) is not None:
                    features = features.with_clock(clock)
                self.features = features
                self.features_at = time.perf_counter()
                pending = pending[hop:]


class SilentSource:
    """Источник без звука: для запуска без аудиоустройства."""

    def __init__(self, sample_rate: int = 48000):
        self.sample_rate = sample_rate
        self.device_name = "тишина"

    def start(self, on_block) -> None:
        pass

    def stop(self) -> None:
        pass
