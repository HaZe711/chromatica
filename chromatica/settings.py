"""Настройки, которые переживают перезапуск: ленты (эффект, яркость, вкл/выкл)
и палитра (пресет, правки, свои пресеты, адаптивность).

Хранятся в settings.json в корне проекта.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

SETTINGS_PATH = Path(__file__).resolve().parent.parent / "settings.json"

log = logging.getLogger(__name__)


class Settings:
    def __init__(self, path: Path = SETTINGS_PATH):
        self.path = path
        self.devices: dict[str, dict] = {}
        self.palette: dict = {}
        self._lock = threading.Lock()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self.devices = data.get("devices", {})
            self.palette = data.get("palette", {})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as error:
            log.warning("Не удалось прочитать %s: %s", path, error)

    def device(self, key: str) -> dict:
        return self.devices.get(key, {})

    def update_device(self, key: str, values: dict) -> None:
        self.devices.setdefault(key, {}).update(values)
        self._save()

    def update_palette(self, values: dict) -> None:
        self.palette = values
        self._save()

    def _save(self) -> None:
        data = {"devices": self.devices, "palette": self.palette}
        with self._lock:
            try:
                self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError as error:
                log.warning("Не удалось сохранить %s: %s", self.path, error)
