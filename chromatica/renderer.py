"""Цикл отрисовки: с постоянной частотой берёт признаки, рисует кадры эффекта для
каждой ленты и рассылает их на устройства и в превью."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

import numpy as np

from chromatica.analysis.features import Features
from chromatica.devices import Device
from chromatica.effects.strip import EFFECTS
from chromatica.engine import Engine
from chromatica.palette import Palette, PaletteManager


def to_bytes(pixels: np.ndarray, brightness: float = 1.0, gamma: float = 1.0) -> bytes:
    values = np.clip(pixels, 0.0, 1.0) ** gamma * (255.0 * brightness)
    return np.rint(values).astype(np.uint8).tobytes()


def place(pixels: np.ndarray, device: Device, now: float) -> np.ndarray:
    """Кадр эффекта → кадр на физической ленте: сдвиг, разворот, мигание «где я»."""
    if now < device.identify_until:
        on = int((device.identify_until - now) * 4.0) % 2 == 0
        return np.full_like(pixels, 1.0 if on else 0.0)
    if device.shift:
        pixels = np.roll(pixels, device.shift, axis=0)
    if device.reverse:
        pixels = pixels[::-1]
    return pixels


MAX_LEAD = 0.5  # секунд: дальше предсказывать долю незачем


class Renderer:
    """Эффект рисуется на каждом тике для всех лент, чтобы анимация шла ровно,
    а на устройство кадр уходит не чаще, чем оно успевает показать."""

    def __init__(
        self,
        engine: Engine,
        devices: list[Device],
        effect: str,
        fps: float = 60.0,
        brightness: float = 1.0,
        gamma: float = 2.2,
        palettes: PaletteManager | None = None,
        on_frame: Callable[[Features, list[bytes], float], None] | None = None,
        on_palette: Callable[[Palette], None] | None = None,
    ):
        self.engine = engine
        self.devices = devices
        self.fps = fps
        self.brightness = brightness
        self.gamma = gamma
        self.palettes = palettes or PaletteManager()
        self.on_frame = on_frame
        self.on_palette = on_palette
        self.palette = Palette.from_colors(self.palettes.base_colors())
        self.measured_fps = 0.0
        self.blackout = False  # «погасить всё»: на ленты уходят чёрные кадры
        self.preview_only = False  # «только на экране»: кадры считаются для превью, на ленты не уходят
        # Опережение, секунд: часы для эффектов сдвигаются вперёд на столько плюс
        # на время с последнего снимка анализа — чтобы свет с учётом задержки
        # захвата звука, сети и самой ленты вспыхивал в долю, а не после неё.
        self.lead = 0.0
        self._running = False
        self._thread: threading.Thread | None = None
        for device in devices:
            if device.effect is None:
                device.set_effect(effect)

    @property
    def effect_name(self) -> str:
        """Общий эффект, если на всех лентах один и тот же, иначе пустая строка."""
        names = {device.effect_name for device in self.devices}
        return names.pop() if len(names) == 1 else ""

    def set_effect(self, name: str) -> None:
        if name in EFFECTS:
            for device in self.devices:
                device.set_effect(name)

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run, name="render", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        period = 1.0 / self.fps
        last = next_tick = window_start = time.perf_counter()
        frames_in_window = 0
        palette_sent = 0.0
        while self._running:
            now = time.perf_counter()
            dt, last = now - last, now
            frames_in_window += 1
            if now - window_start >= 0.5:
                self.measured_fps = frames_in_window / (now - window_start)
                window_start, frames_in_window = now, 0

            ahead = self.lead + (now - getattr(self.engine, "features_at", now))
            features = self.engine.features.ahead(min(max(ahead, 0.0), MAX_LEAD))
            self.palette = palette = self.palettes.update(features, dt)
            if self.on_palette is not None and now - palette_sent >= 0.1:
                self.on_palette(palette)  # палитра меняется медленно: 10 раз в секунду хватает
                palette_sent = now

            previews = []
            for device in self.devices:  # список меняется заменой целиком: читаем один раз
                pixels = place(device.render(features, dt, palette), device, now)
                identify = now < device.identify_until
                brightness = 1.0 if identify else 0.0 if self.blackout else self.brightness * device.brightness
                if device.output is not None and (identify or device.enabled and not self.preview_only) and now >= device.next_send:
                    device.output.send(to_bytes(pixels, brightness, self.gamma))
                    device.next_send = max(device.next_send + 1.0 / device.fps, now - period)
                # В превью уходят перцептивные значения: монитор сам применит гамму.
                previews.append(to_bytes(pixels, brightness))
            if self.on_frame is not None:
                self.on_frame(features, previews, self.measured_fps)

            next_tick += period
            delay = next_tick - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_tick = time.perf_counter()  # отстали: не пытаемся догонять пачкой кадров
