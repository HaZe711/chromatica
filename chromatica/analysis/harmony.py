"""Гармония вживую: аккорд, тональность и «настроение» (мажорность) — для цвета.

Каждую долю часы отдают хрому — сколько энергии у каждой из 12 нот:

- аккорд — какое из 24 трезвучий (мажорные и минорные) ближе всего к хроме
  доли; при смене — событие «chord»;
- тональность — по хроме, накопленной за последние ~30 долей, профилями
  Крумхансла (насколько каждая ступень «своя» в мажоре и миноре);
- настроение — насколько звучание мажорное: 1 — светлый мажор, 0 — минор.
  Пригодится для выбора тёплых и холодных цветов.

Как подсказка высоты голоса тональность не помогла (pitch.py), а для цвета
годится: это характер музыки, а не выбор между нотами.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from chromatica.analysis.events import EventLog

NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
KEY_BEATS = 32.0  # за сколько долей накапливается хрома для тональности
KEY_HOLD = 8  # новая тональность должна лидировать столько долей подряд
CHORD_MIN = 0.55  # сходство с трезвучием, ниже которого аккорд не называем

# Шаблоны трезвучий: мажор (0, 4, 7) и минор (0, 3, 7) от каждой ноты.
_TEMPLATES = []
_NAMES = []
for root in range(12):
    for intervals, suffix in (((0, 4, 7), ""), ((0, 3, 7), "m")):
        t = np.zeros(12)
        t[[(root + i) % 12 for i in intervals]] = 1.0
        _TEMPLATES.append(t / np.linalg.norm(t))
        _NAMES.append(NOTES[root] + suffix)
_TEMPLATES = np.array(_TEMPLATES)


@dataclass(slots=True, frozen=True)
class Harmony:
    chord: str = ""  # «Am», «F»… пусто — не уверены
    chord_confidence: float = 0.0
    key: str = ""  # «A минор», «C мажор»
    key_confidence: float = 0.0
    mood: float = 0.5  # 1 — мажор, 0 — минор

    def to_dict(self) -> dict:
        return {
            "chord": self.chord,
            "chord_confidence": round(self.chord_confidence, 3),
            "key": self.key,
            "key_confidence": round(self.key_confidence, 3),
            "mood": round(self.mood, 3),
        }


def _key_scores(chroma: np.ndarray) -> np.ndarray:
    """Корреляция хромы с 24 профилями: [12 мажорных, 12 минорных]."""
    out = np.zeros(24)
    for tonic in range(12):
        out[tonic] = np.corrcoef(chroma, np.roll(MAJOR_PROFILE, tonic))[0, 1]
        out[12 + tonic] = np.corrcoef(chroma, np.roll(MINOR_PROFILE, tonic))[0, 1]
    return np.nan_to_num(out)


class HarmonyTracker:
    """`add_beat(chroma)` на каждую долю."""

    def __init__(self, events: EventLog | None = None):
        self.events = events
        self._key_chroma = np.zeros(12)
        self._beats = 0
        self._key = -1
        self._leader, self._lead_beats = -1, 0
        self._mood = 0.5
        self.state = Harmony()

    def add_beat(self, chroma: np.ndarray) -> Harmony:
        chroma = np.maximum(np.asarray(chroma, float), 0.0)
        total = float(chroma.sum())
        if total <= 1e-9:
            return self.state
        chroma = chroma / total
        self._beats += 1

        # Аккорд доли.
        similarity = _TEMPLATES @ (chroma / (np.linalg.norm(chroma) + 1e-12))
        best = int(np.argmax(similarity))
        sure = float(np.clip((similarity[best] - CHORD_MIN) / (1.0 - CHORD_MIN), 0.0, 1.0))
        chord = _NAMES[best] if sure > 0 else ""
        if chord and chord != self.state.chord and self.events is not None:
            self.events.emit("chord", sure, chord=chord)

        # Тональность — по накопленной хроме, с удержанием: не прыгает от одной доли.
        self._key_chroma += (chroma - self._key_chroma) / min(self._beats, KEY_BEATS)
        scores = _key_scores(self._key_chroma)
        order = np.argsort(scores)[::-1]
        leader = int(order[0])
        self._lead_beats = self._lead_beats + 1 if leader == self._leader else 1
        self._leader = leader
        if self._key < 0 or (leader != self._key and self._lead_beats >= KEY_HOLD):
            changed = self._key >= 0
            self._key = leader
            if changed and self.events is not None:
                self.events.emit("key", float(scores[order[0]] - scores[order[1]]) * 5, key=self._key_name(leader))
        margin = float(scores[self._key] - max(scores[i] for i in range(24) if i != self._key))
        key_sure = float(np.clip(scores[self._key], 0.0, 1.0) * np.clip(0.5 + margin * 5, 0.0, 1.0))

        # Настроение: лучший мажорный профиль против лучшего минорного, сглаженно.
        major = float(scores[:12].max() - scores[12:].max())
        self._mood += (float(np.clip(0.5 + major * 2.5, 0.0, 1.0)) - self._mood) * 0.1

        self.state = Harmony(chord, sure, self._key_name(self._key), key_sure if self._beats >= 8 else 0.0, self._mood)
        return self.state

    @staticmethod
    def _key_name(index: int) -> str:
        return f"{NOTES[index % 12]} {'мажор' if index < 12 else 'минор'}"

    def reset(self) -> None:
        self.__init__(self.events)
