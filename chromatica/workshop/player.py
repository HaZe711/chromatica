"""Сцены Мастерской на диске и их проигрывание вместе с треком.

Сцена трека — `shows/<id трека>.json`, версия 2: клипы по лентам
(docs/workshop.md, chromatica/workshop/show.py). Сцены версии 1 не читаются.
Своя библиотека эффектов — `shows/_library.json`.

Пока трек играет (или стоит на паузе) в плеере интерфейса, эффект «Сцена
трека» рисует его сцену по позиции в треке.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path

import numpy as np

from chromatica.palette import Palette
from chromatica.room import Space
from chromatica.workshop.show import CompiledShow

SHOWS_DIR = Path(__file__).resolve().parent.parent.parent / "shows"
SHOW_VERSION = 2
LIBRARY = "_library"

log = logging.getLogger(__name__)


def _safe(track_id: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{6,40}", track_id):
        raise ValueError(f"плохой id трека: {track_id!r}")
    return track_id


class ShowPlayer:
    def __init__(self, folder: Path = SHOWS_DIR):
        self.folder = folder
        self.playback = None  # TrackPlayback играющего трека (ставит сервер)
        self.lead: Callable[[], float] = lambda: 0.0  # опережение света, секунд
        self._compiled: dict[str, CompiledShow | None] = {}
        self._lock = threading.Lock()

    # ---------- диск ----------

    def _path(self, name: str) -> Path:
        return self.folder / f"{name}.json"

    def load(self, track_id: str) -> dict | None:
        try:
            data = json.loads(self._path(_safe(track_id)).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) and data.get("version") == SHOW_VERSION else None

    def save(self, track_id: str, show: dict, beats: list[float]) -> None:
        data = {"version": SHOW_VERSION, "track": _safe(track_id), "strips": show.get("strips") or {}}
        self.folder.mkdir(parents=True, exist_ok=True)
        self._path(track_id).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self._compile(track_id, data, beats)

    def library(self) -> list[dict]:
        try:
            data = json.loads(self._path(LIBRARY).read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def save_library(self, items: list[dict]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self._path(LIBRARY).write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    # ---------- кадры ----------

    def _compile(self, track_id: str, data: dict | None, beats: list[float]) -> None:
        show = None
        if data and data.get("version") == SHOW_VERSION and data.get("strips"):
            try:
                show = CompiledShow(data, beats)
            except (TypeError, ValueError, KeyError) as error:
                log.warning("Сцена трека %s не читается: %s", track_id, error)
        with self._lock:
            self._compiled[track_id] = show

    def prepare(self, track_id: str, beats: list[float]) -> None:
        """Подготовить сцену трека к кадрам (читает файл: звать не из потока отрисовки)."""
        if track_id not in self._compiled:
            self._compile(track_id, self.load(track_id), beats)

    def has_show(self, track_id: str) -> bool:
        return self._compiled.get(track_id) is not None

    def render(self, space: Space, palette: Palette) -> np.ndarray | None:
        """Кадр сцены играющего трека или None — сцены нет."""
        playback = self.playback
        if playback is None:
            return None
        with self._lock:
            show = self._compiled.get(playback.track_id)
        if show is None:
            return None
        return show.render(playback.now() + self.lead(), space, palette)


PLAYER = ShowPlayer()  # один на приложение: его рисует эффект «Сцена трека», им управляет Мастерская
