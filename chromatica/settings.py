"""Настройки лент, которые переживают перезапуск: эффект, яркость, вкл/выкл.

Хранятся в settings.json в корне проекта, по адресу ленты.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

SETTINGS_PATH = Path(__file__).resolve().parent.parent / "settings.json"

log = logging.getLogger(__name__)


class Settings:
    def __init__(self, path: Path = SETTINGS_PATH):
        self.path = path
        self.devices: dict[str, dict] = {}
        try:
            self.devices = json.loads(path.read_text(encoding="utf-8")).get("devices", {})
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            log.warning("Не удалось прочитать %s: %s", path, error)

    def device(self, key: str) -> dict:
        return self.devices.get(key, {})

    def update_device(self, key: str, values: dict) -> None:
        self.devices.setdefault(key, {}).update(values)
        try:
            self.path.write_text(json.dumps({"devices": self.devices}, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as error:
            log.warning("Не удалось сохранить %s: %s", self.path, error)
