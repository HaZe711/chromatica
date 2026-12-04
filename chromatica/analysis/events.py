"""Поток музыкальных событий для эффектов: смена части, нарастание, дроп, голос…

Кадр признаков — это «что сейчас»; события — «что только что случилось», с
уверенностью 0..1. Эффект (или будущий светорежиссёр) хранит id последнего
обработанного события и берёт из `Features.events` только более новые: так
ни одно событие не потеряется между кадрами. Удары барабанов сюда не идут —
для них есть счётчики в `Features`.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

KEEP_SECONDS = 3.0  # сколько события лежат в кадре: с запасом на редкие кадры
KEEP_MAX = 32


@dataclass(slots=True, frozen=True)
class Event:
    id: int
    time: float  # секунд от начала анализа
    kind: str
    confidence: float = 1.0
    data: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"id": self.id, "time": round(self.time, 3), "kind": self.kind, "confidence": round(self.confidence, 3), **self.data}


class EventLog:
    def __init__(self):
        self._events: deque[Event] = deque(maxlen=KEEP_MAX)
        self._next_id = 1
        self.time = 0.0  # текущее время анализа: его ставит анализатор каждый хоп

    def emit(self, kind: str, confidence: float = 1.0, **data) -> Event:
        event = Event(self._next_id, self.time, kind, float(min(max(confidence, 0.0), 1.0)), data)
        self._next_id += 1
        self._events.append(event)
        return event

    def recent(self) -> tuple[Event, ...]:
        return tuple(e for e in self._events if self.time - e.time <= KEEP_SECONDS)
