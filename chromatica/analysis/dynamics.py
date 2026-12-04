"""Драматургия энергии вживую: провал, нарастание, дроп.

Каждую долю запоминаются громкость, бас, самые верха (там живут шумовые
райзеры и тарелки) и сколько было ударов. Сравнение идёт с тем, что обычно
для этого трека (медиана за последние ~64 доли):

- провал — несколько долей без бочки, а бас заметно ниже обычного;
- нарастание — верха и плотность ударов растут доля за долей (райзер, дробь
  малого ускоряется), громкость не падает;
- дроп — бас ступенькой возвращается к обычному уровню вместе с бочкой;
  если при этом обрываются верха (кончился райзер) или только что был провал
  или нарастание — уверенность выше. Одно событие на дроп.

У каждого вывода есть уверенность 0..1 — эффекты могут откликаться на слабые
слабее.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from chromatica.analysis.events import EventLog

HISTORY_BEATS = 64
BREAKDOWN_BASS_DB = 6.0  # насколько бас ниже обычного в провале…
BREAKDOWN_BEATS = 4  # …и сколько долей подряд без бочки
BUILD_BEATS = 6  # по скольким долям смотрим рост
BUILD_SLOPE_DB = 0.4  # рост верхов, дБ на долю, при котором уверенность в нарастании — 50%
DROP_JUMP_DB = 8.0  # скачок баса над последними долями, при котором уверенность в дропе — 50%
DROP_MEMORY_BEATS = 16  # провал или нарастание в пределах стольких долей делают дроп вероятнее
DROP_STEP_DB = 2.0  # бас вырос хотя бы на столько от предыдущей доли — ступенька, а не продолжение подъёма
RISER_CUT_DB = 10.0  # верха упали на столько за долю — оборвался райзер
DROP_REFRACTORY = 16  # долей между событиями дропа


@dataclass(slots=True, frozen=True)
class Dynamics:
    build: float = 0.0  # уверенность, что идёт нарастание
    build_beats: int = 0  # сколько долей оно уже длится
    breakdown: float = 0.0  # уверенность, что идёт провал
    drop: float = 0.0  # уверенность последнего дропа, гаснет за такт
    intensity: float = 0.0  # громкость доли относительно обычной для трека, 0..1

    def to_dict(self) -> dict:
        return {
            "build": round(self.build, 3),
            "build_beats": self.build_beats,
            "breakdown": round(self.breakdown, 3),
            "drop": round(self.drop, 3),
            "intensity": round(self.intensity, 3),
        }


class DynamicsTracker:
    """`add_hop(...)` на каждый хоп, `end_beat()` — на каждую новую долю часов."""

    def __init__(self, events: EventLog | None = None):
        self.events = events
        self._sum = np.zeros(3)  # громкость, бас, верха (дБ) за текущую долю
        self._hops = 0
        self._kicks = 0
        self._hits = 0
        self._beats: deque[tuple[float, float, float, int, int]] = deque(maxlen=HISTORY_BEATS)
        self._since_quiet = 10**6  # долей с последнего провала или нарастания
        self._build_beats = 0
        self._since_drop = 10**6
        self.state = Dynamics()

    def add_hop(self, loud_db: float, bass_db: float, top_db: float, kick: bool, hit: bool) -> None:
        self._sum += (loud_db, bass_db, top_db)
        self._hops += 1
        self._kicks += bool(kick)
        self._hits += bool(hit)

    def end_beat(self) -> Dynamics:
        if not self._hops:
            return self.state
        loud, bass, top = self._sum / self._hops
        self._beats.append((loud, bass, top, self._kicks, self._hits))
        self._sum[:] = 0
        self._hops = self._kicks = self._hits = 0
        if len(self._beats) < 2 * BUILD_BEATS:
            return self.state

        rows = np.array(self._beats)
        louds, basses, tops, kicks, hits = rows.T
        usual_loud, usual_bass = float(np.median(louds)), float(np.median(basses))
        spread = max(float(np.percentile(louds, 90) - np.percentile(louds, 10)), 3.0)
        intensity = float(np.clip(0.5 + (loud - usual_loud) / (2 * spread), 0.0, 1.0))

        # Провал: бочки нет несколько долей, бас ниже обычного.
        recent = slice(-BREAKDOWN_BEATS, None)
        no_kick = kicks[recent].sum() == 0
        depth = usual_bass - float(basses[recent].mean())
        breakdown = float(np.clip(depth / (2 * BREAKDOWN_BASS_DB), 0.0, 1.0)) if no_kick else 0.0

        # Нарастание: верха и плотность ударов растут, громкость не падает.
        x = np.arange(BUILD_BEATS)
        top_slope = float(np.polyfit(x, tops[-BUILD_BEATS:], 1)[0])
        loud_slope = float(np.polyfit(x, louds[-BUILD_BEATS:], 1)[0])
        half = BUILD_BEATS // 2
        denser = float(hits[-half:].mean() - hits[-BUILD_BEATS:-half].mean())
        rising = top_slope / (top_slope + BUILD_SLOPE_DB) if top_slope > 0 else 0.0
        build = rising * (1.0 if loud_slope > -0.2 else 0.5) * (1.0 if denser >= 0 else 0.6)
        self._build_beats = self._build_beats + 1 if build >= 0.5 else 0

        # Дроп: бас и бочка резко вернулись.
        # Сравниваем с самым тихим басом за последние два такта: к концу нарастания
        # дробь и райзер уже подтягивают низ, и скачок от соседних долей мал.
        before = float(np.percentile(basses[-1 - 2 * BREAKDOWN_BEATS : -1], 25))
        jump = bass - before
        drop = 0.0
        # Бочка — в последних двух долях (удар часто ложится чуть до границы доли),
        # бас ступенькой вернулся к обычному уровню, а не просто чуть подрос.
        step = bass - float(basses[-2])
        if kicks[-2:].sum() > 0 and jump > 0 and step >= DROP_STEP_DB and bass >= usual_bass - 3.0:
            riser_cut = float(tops[-2]) - top >= RISER_CUT_DB
            context = 1.0 if (self._since_quiet <= DROP_MEMORY_BEATS or riser_cut) else 0.5
            drop = jump / (jump + DROP_JUMP_DB) * context
        self._since_drop += 1

        was = self.state
        self._since_quiet = 0 if (breakdown >= 0.5 or build >= 0.5) else self._since_quiet + 1
        if self.events is not None:
            if breakdown >= 0.5 and was.breakdown < 0.5:
                self.events.emit("breakdown", breakdown)
            if self._build_beats == 2:  # две доли подряд — уже не случайность
                self.events.emit("build", build)
            if drop >= 0.5 and self._since_drop > DROP_REFRACTORY:
                self.events.emit("drop", drop)
                self._since_drop = 0
        decayed = max(drop, was.drop * 0.75)
        self.state = Dynamics(build, self._build_beats, breakdown, decayed if decayed > 0.05 else 0.0, intensity)
        return self.state

    def reset(self) -> None:
        self.__init__(self.events)
