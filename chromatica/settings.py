"""Настройки, которые переживают перезапуск: ленты, палитра, общие регуляторы,
экран и папка с музыкой.

Хранятся в settings.json в корне проекта, по разделам.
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
        self.data: dict = {}
        self._lock = threading.Lock()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.data = data
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            log.warning("Не удалось прочитать %s: %s", path, error)

    def get(self, section: str, default=None):
        return self.data.get(section, {} if default is None else default)

    def set(self, section: str, value) -> None:
        self.data[section] = value
        self._save()

    def update(self, section: str, values: dict) -> None:
        current = self.data.get(section)
        self.data[section] = {**(current if isinstance(current, dict) else {}), **values}
        self._save()

    @property
    def palette(self) -> dict:
        return self.get("palette")

    def update_palette(self, values: dict) -> None:
        self.set("palette", values)

    def _save(self) -> None:
        with self._lock:
            text = json.dumps(self.data, ensure_ascii=False, indent=2)
            try:
                self.path.write_text(text, encoding="utf-8")
            except OSError as error:
                log.warning("Не удалось сохранить %s: %s", self.path, error)
