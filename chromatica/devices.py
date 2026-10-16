"""Ленты: что показываем, сколько светодиодов и как часто слать кадры."""

from __future__ import annotations

import json
import logging
import urllib.request
from dataclasses import dataclass, field

from chromatica.effects.base import Effect
from chromatica.effects.strip import EFFECTS
from chromatica.output.ddp import DdpOutput

# Сколько кадров в секунду плата стабильно принимает по Wi-Fi.
# ESP8266 с 207 светодиодами показывает до ~43 (потолок — «FPS limit» 42 в WLED);
# с 450 светодиодами он держал лишь 25. Длинной ленте может понадобиться `IP@FPS`.
DEFAULT_FPS = {"esp8266": 40.0, "esp32": 60.0}

log = logging.getLogger(__name__)


@dataclass
class Device:
    name: str
    n_leds: int
    fps: float
    output: DdpOutput | None = None  # None: только превью
    host: str = ""
    arch: str = ""
    brightness: float = 1.0
    enabled: bool = True  # False: кадры не шлются, лента показывает собственные эффекты WLED
    effect: Effect | None = field(default=None, repr=False)
    next_send: float = 0.0

    @property
    def key(self) -> str:
        return self.host or "preview"

    @property
    def effect_name(self) -> str:
        return self.effect.name if self.effect else ""

    def set_effect(self, name: str) -> bool:
        if name not in EFFECTS or name == self.effect_name:
            return False
        self.effect = EFFECTS[name](self.n_leds)
        return True

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "host": self.host,
            "arch": self.arch,
            "n_leds": self.n_leds,
            "fps": self.fps,
            "effect": self.effect_name,
            "brightness": self.brightness,
            "enabled": self.enabled,
        }


def probe_wled(host: str, timeout: float = 2.0) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://{host}/json/info", timeout=timeout) as response:
            return json.load(response)
    except (OSError, ValueError) as error:
        log.warning("WLED %s не отвечает: %s", host, error)
        return None


def wled_device(host: str, fps: float | None = None) -> Device | None:
    """Создаёт ленту по адресу WLED, узнав у неё число светодиодов и тип платы."""
    info = probe_wled(host)
    if info is None:
        return None
    arch = str(info.get("arch", "")).lower()
    device = Device(
        name=info.get("name") or host,
        n_leds=int(info["leds"]["count"]),
        fps=fps or DEFAULT_FPS.get(arch, 30.0),
        output=DdpOutput(host),
        host=host,
        arch=arch,
    )
    log.info("Лента %s (%s): %d светодиодов, %g кадров/с", host, arch, device.n_leds, device.fps)
    return device


def preview_device(n_leds: int) -> Device:
    return Device(name="Превью", n_leds=n_leds, fps=60.0)
