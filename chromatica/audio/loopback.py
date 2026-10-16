"""Захват системного звука через WASAPI loopback (то, что играет на устройстве вывода)."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pyaudiowpatch as pyaudio


class LoopbackSource:
    """Отдаёт моно-блоки float32 с устройства вывода по умолчанию.

    Учтите: пока ничего не играет, WASAPI loopback не присылает данных вовсе,
    поэтому потребитель должен сам считать паузу тишиной.
    """

    def __init__(self, block_size: int = 512):
        self.block_size = block_size
        self.sample_rate = 0
        self.device_name = ""
        self._channels = 0
        self._pa: pyaudio.PyAudio | None = None
        self._stream = None
        self._on_block: Callable[[np.ndarray], None] | None = None

    def start(self, on_block: Callable[[np.ndarray], None]) -> None:
        self._on_block = on_block
        self._pa = pyaudio.PyAudio()
        device = self._pa.get_default_wasapi_loopback()
        self.sample_rate = int(device["defaultSampleRate"])
        self.device_name = device["name"]
        self._channels = int(device["maxInputChannels"])
        self._stream = self._pa.open(
            format=pyaudio.paFloat32,
            channels=self._channels,
            rate=self.sample_rate,
            input=True,
            input_device_index=device["index"],
            frames_per_buffer=self.block_size,
            stream_callback=self._callback,
        )

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop_stream()
            self._stream.close()
            self._stream = None
        if self._pa is not None:
            self._pa.terminate()
            self._pa = None

    def _callback(self, in_data, frame_count, time_info, status):
        samples = np.frombuffer(in_data, np.float32).reshape(-1, self._channels).mean(axis=1)
        self._on_block(samples)
        return None, pyaudio.paContinue
