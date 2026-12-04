"""Светорежиссёр: решает, какой образ горит, и ведёт драматургию трека.

Три этажа (docs/director.md):

- концепция трека — правила: свой участок палитры на трек, теплее в мажоре
  и холоднее в миноре, общая сила по «характеру» (сдержанно ↔ ярко);
- режиссура — автомат по событиям анализа:
  - новая часть — новый образ, семейство по энергии части и по вкусу;
  - повтор части — её прежний образ, с вариацией и чуть ярче;
  - каждая новая фраза — мягкая вариация;
  - нарастание — бегущий узор поверх образа, ускоряется и белеет;
  - дроп — вспышка и смена образа ударом, на плотный, с новым участком палитры;
  - провал — приглушённая «Мелодия», после него — возврат к прежнему образу;
- руки — сцена со слоями и мотивами в долях (hands.py).

Вкус: лайк или дизлайк образа сдвигает вероятность его семейства в похожей
по энергии ситуации — простой «бандит», без обучения нейросети.

Режиссёр один на все ленты: его двигает эффект «Режиссёр» первой ленты в
кадре, остальные только рисуют свою часть.
"""

from __future__ import annotations

import math
import threading
from collections import deque

import numpy as np

from chromatica.analysis.events import Event
from chromatica.analysis.features import Features
from chromatica.director.hands import Beat, Chase, Flash, Scene, Sweep
from chromatica.director.looks import FAMILIES, Cues, Genes, Look
from chromatica.palette import Palette
from chromatica.room import Space

# Насколько семейство уместно при данной энергии части (до учёта вкуса).
FIT = {
    "low": {"calm": 3.0, "melody": 0.5, "groove": 1.0, "drive": 0.2},  # «Мелодия» — прежде всего для провалов
    "mid": {"groove": 3.0, "calm": 1.0, "drive": 1.0, "melody": 0.3},
    "high": {"drive": 3.0, "groove": 2.0, "calm": 0.3, "melody": 0.1},
}
SITUATIONS = {"low": "тихо", "mid": "средне", "high": "громко"}
STATES = {"part": "по части", "build": "нарастание", "drop": "дроп", "breakdown": "провал"}
TASTE_LIMIT = 4.0  # сколько голосов «за» или «против» вообще учитывается
REPEAT = 0.35  # вес семейства, которое горит сейчас: следующая часть — не то же самое
DROP_BEATS = 16  # столько долей после дропа держится «дроповый» образ
PHRASE_MIN_BEATS = 16  # вариация на новой фразе — не раньше, чем образ провисел столько
BREAKDOWN_KEY = -2  # под этим ключом в памяти — образ провала трека


def _letter(label: int) -> str:
    return "?" if label < 0 else chr(ord("A") + label % 26) + (str(label // 26) if label >= 26 else "")


class Director:
    def __init__(self, seed: int | None = None):
        self.scene = Scene()
        self.rng = np.random.default_rng(seed)
        self.lock = threading.Lock()  # кадры рисует поток отрисовки, состояние читает сервер
        # Настройки (сохраняются).
        self.character = 0.6  # 0 — сдержанно, 1 — ярко
        self.strobes = True  # разрешены ли вспышки
        self.pinned = False  # образ закреплён: смены частей его не меняют
        self.taste: dict[str, dict[str, float]] = {}  # ситуация → семейство → голоса
        # Состояние трека.
        self.look: Look | None = None
        self.label = -1
        self.state = "part"
        self.memory: dict[int, Genes] = {}  # буква части → гены её образа
        self.base_hue = float(self.rng.random())
        self.log: deque[dict] = deque(maxlen=14)
        self._chosen_in = "mid"  # ситуация, в которой выбран текущий образ, — для голосов вкуса
        self._before: Genes | None = None  # образ до провала
        self._build: Chase | None = None
        self._drop_until = -math.inf
        self._look_started = 0.0
        self._loud: float | None = None  # энергия части, сглаженно
        self._kicked = False  # была ли бочка в текущей доле
        self._kick_beats: deque[bool] = deque(maxlen=4)  # была ли бочка в последних долях
        self._whole_beat = 0
        self._calm_since = 0.0
        self._counts: tuple[int, int, int] | None = None
        self._event = 0
        self._bar: int | None = None
        self._last: Features | None = None
        self._time = 0.0
        self._key = ""

    # ---------- настройки ----------

    @property
    def strength(self) -> float:
        return 0.5 + 0.7 * self.character

    def settings(self) -> dict:
        return {"character": self.character, "strobes": self.strobes, "taste": self.taste}

    def configure(self, data: dict) -> None:
        with self.lock:
            if "character" in data:
                self.character = min(max(float(data["character"]), 0.0), 1.0)
            if "strobes" in data:
                self.strobes = bool(data["strobes"])
            if isinstance(data.get("taste"), dict):
                self.taste = {s: {f: float(v) for f, v in fams.items() if f in FAMILIES}
                              for s, fams in data["taste"].items() if s in FIT and isinstance(fams, dict)}

    def pin(self, pinned: bool) -> None:
        with self.lock:
            self.pinned = pinned
            self._note("образ закреплён" if pinned else "образ снова меняется по музыке")

    def vote(self, value: int) -> None:
        """Лайк (+1) или дизлайк (−1) текущему образу."""
        with self.lock:
            if self.look is None:
                return
            family = self.look.genes.family
            votes = self.taste.setdefault(self._chosen_in, {})
            votes[family] = min(max(votes.get(family, 0.0) + value, -TASTE_LIMIT), TASTE_LIMIT)
            title, where = FAMILIES[family].title, SITUATIONS[self._chosen_in]
            if value > 0:
                self._note(f"нравится «{title}», когда {where} — буду выбирать чаще")
            else:
                self._note(f"не нравится «{title}», когда {where} — реже; меняю")
                if not self.pinned:
                    genes = FAMILIES[self._choose_family(change=True)].sample(self.rng, self.look.genes.hue)
                    if self.label >= 0:
                        self.memory[self.label] = genes
                    self._switch(genes, self.scene.beat, release=2.0, attack=2.0)

    # ---------- кадр ----------

    def frame(self, f: Features, dt: float) -> None:
        """Раз за кадр: ход времени, решения, ответ образа. Повторный вызов с
        теми же признаками (следующая лента того же кадра) ничего не делает."""
        if f is self._last:
            return
        with self.lock:
            self._last, self._time = f, f.time
            beat = self.scene.advance(f.clock, dt)
            cues = self._cues(f, beat)
            if self.look is None:
                self._enter_new(beat, "начало: образ по энергии музыки", attack=0.5)
            self._concept(f, beat)
            for event in self._new_events(f):
                self._on_event(event, beat)
            self._dramaturgy(f, beat, cues)
            self.look.update(cues, beat, self.strength, self.strobes)

    def draw(self, space: Space, palette: Palette) -> np.ndarray:
        with self.lock:
            return self.scene.draw(space, palette)

    def status(self) -> dict:
        with self.lock:
            g = self.look.genes if self.look else None
            return {
                "type": "director",
                "look": self.look.title if self.look else "",
                "family": g.family if g else "",
                "genes": g.to_dict() if g else None,
                "part": _letter(self.label),
                "state": self.state,
                "state_title": STATES[self.state],
                "situation": SITUATIONS[self._situation()],
                "pinned": self.pinned,
                "character": self.character,
                "strobes": self.strobes,
                "concept": {"hue": round(self.base_hue, 3), "warmth": round(self.scene.grade.warmth, 2), "key": self._key},
                "parts": {_letter(k): FAMILIES[v.family].title for k, v in sorted(self.memory.items()) if k >= 0},
                "taste": self.taste,
                "log": list(self.log),
            }

    # ---------- восприятие ----------

    def _cues(self, f: Features, beat: Beat) -> Cues:
        counts = (f.kick_count, f.snare_count, f.hat_count)
        last, self._counts = self._counts, counts
        kick, snare, hat = (False, False, False) if last is None else (a != b for a, b in zip(counts, last))
        bar = beat.sure and self._bar is not None and f.clock.bar != self._bar
        self._bar = f.clock.bar if beat.sure else None
        loud = max(f.dynamics.intensity, 0.5 * f.level)  # интенсивность — относительно трека; пока её нет, по громкости
        if self._loud is None:
            self._loud = loud
        self._loud += (loud - self._loud) * (1.0 - math.exp(-beat.step / 8.0))  # энергия части — за пару тактов
        self._kicked |= kick
        if int(beat.now) != self._whole_beat:
            self._whole_beat = int(beat.now)
            self._kick_beats.append(self._kicked)
            self._kicked = False
        return Cues(
            kick=(0.3 + 0.7 * min(f.kick, 1.0)) if kick else 0.0, snare=snare, hat=hat, bar=bar,
            loud=loud, presence=min(f.level * 3.0, 1.0), calm=f.dynamics.breakdown,
            melody=f.pitch.melody, height=f.pitch.height if f.pitch.hz > 0 else 0.5,
        )

    def _new_events(self, f: Features):
        for event in f.events:
            if event.id > self._event:
                self._event = event.id
                yield event

    def _situation(self) -> str:
        loud = 0.5 if self._loud is None else self._loud
        return "low" if loud < 0.4 else "high" if loud > 0.7 else "mid"

    # ---------- концепция ----------

    def _concept(self, f: Features, beat: Beat) -> None:
        """Мажор — теплее, минор — холоднее (насколько уверены в тональности);
        характер — общая яркость."""
        h, grade = f.harmony, self.scene.grade
        follow = 1.0 - math.exp(-beat.step / 8.0)
        grade.warmth += ((h.mood - 0.5) * 2.0 * h.key_confidence - grade.warmth) * follow
        grade.brightness = 0.8 + 0.2 * self.character
        if h.key and h.key != self._key and h.key_confidence > 0.5:
            self._key = h.key
            self._note(f"тональность {h.key}: {'теплее' if h.mood > 0.5 else 'холоднее'}")

    # ---------- режиссура ----------

    def _on_event(self, event: Event, beat: Beat) -> None:
        if event.kind == "track_start":
            self.memory.clear()
            self.label, self.state, self._before = -1, "part", None
            self.base_hue = float(self.rng.random())
            self._enter_new(beat, "новый трек: другой участок палитры, память частей с нуля")
        elif event.kind == "drop":
            self._drop(event.confidence, beat)
        elif event.kind == "part":
            status, label = event.data.get("status"), int(event.data.get("label", -1))
            sure = status == "confirmed" or (status == "tentative" and event.confidence >= 0.5)
            if sure and label >= 0 and label != self.label:
                self._part(label, event.confidence, beat)

    def _part(self, label: int, confidence: float, beat: Beat) -> None:
        previous, self.label = self.label, label
        if beat.now < self._drop_until or self.state == "breakdown":
            self.memory.setdefault(label, self.look.genes)  # часть началась дропом или провалом: этот образ и есть её
            return
        if self.pinned:
            self._note(f"часть {_letter(label)} — образ закреплён, не меняю")
            return
        # Перелистывание: мягкий проход через комнату, сила — по уверенности границы.
        self.scene.add(Sweep(beat.now, axis="x", travel=2.0, width=0.1, tail=0.5, strength=0.5 * confidence * self.strength,
                             hue=self.look.genes.hue + 0.5 if self.look else 0.0))
        if label in self.memory:
            old = self.memory[label]
            genes = old.vary(self.rng, 0.12)
            genes = Genes(**{**genes.to_dict(), "boost": min(old.boost * 1.1, 1.3)})
            self._switch(genes, beat, release=2.0, attack=2.0)
            self._note(f"часть {_letter(label)} повторилась — её образ «{self.look.title}», с вариацией и чуть ярче")
        else:
            self._enter_new(beat, f"новая часть {_letter(label)}" + (f" (после {_letter(previous)})" if previous >= 0 else ""))
        self.memory[label] = self.look.genes

    def _enter_new(self, beat: Beat, why: str, family: str | None = None, attack: float = 2.0, release: float = 2.0) -> None:
        family = family or self._choose_family()
        hue = (self.base_hue + 0.21 * len(self.memory)) % 1.0  # у каждой новой части — свой участок палитры
        self._switch(FAMILIES[family].sample(self.rng, hue), beat, release=release, attack=attack)
        self._note(f"{why} → «{self.look.title}» ({SITUATIONS[self._chosen_in]})")

    def _choose_family(self, situation: str | None = None, change: bool = False) -> str:
        """Семейство по энергии и вкусу; текущее — реже, а при `change` — никогда."""
        situation = situation or self._situation()
        self._chosen_in = situation
        votes = self.taste.get(situation, {})
        names = list(FAMILIES)
        weights = np.array([FIT[situation][n] * math.exp(0.5 * votes.get(n, 0.0)) for n in names])
        if self.look is not None:
            weights[names.index(self.look.genes.family)] *= 0.0 if change else REPEAT
        return names[int(self.rng.choice(len(names), p=weights / weights.sum()))]

    def _switch(self, genes: Genes, beat: Beat, release: float, attack: float) -> None:
        if self.look is not None:
            self.look.stop(beat, release)
        self.look = Look(self.scene, genes, attack=attack)
        self._look_started = beat.now

    def _drop(self, confidence: float, beat: Beat) -> None:
        if confidence < 0.3:
            return
        if self.strobes:
            white = 0.3 + 0.4 * self.character
            self.scene.accent(Flash(beat.now, decay=0.75, white=white, strength=confidence * self.strength, hue=self.base_hue), min_gap=2.0)
        self._end_build(beat, 0.25)
        self.state, self._drop_until, self._before = "drop", beat.now + DROP_BEATS, None
        if self.pinned:
            self._note(f"дроп ({confidence:.0%}) — вспышка, образ закреплён")
            return
        self.base_hue = (self.base_hue + 0.33) % 1.0
        self._enter_new(beat, f"дроп ({confidence:.0%}): вспышка и смена образа ударом",
                        family=self._choose_family("high", change=True), attack=0.0, release=0.25)
        if self.label >= 0:
            self.memory[self.label] = self.look.genes

    def _end_build(self, beat: Beat, release: float) -> None:
        if self._build is not None:
            self._build.stop(beat, release)
            self._build = None

    def _dramaturgy(self, f: Features, beat: Beat, cues: Cues) -> None:
        d, grade = f.dynamics, self.scene.grade
        if self.state == "drop" and beat.now >= self._drop_until:
            self.state = "part"

        # Первый образ выбран, когда энергия ещё не была ясна: если части пока не
        # размечены, а энергия оказалась другой — выбрать заново.
        if (self.label < 0 and self.state == "part" and not self.pinned and beat.now - self._look_started >= 8
                and self._situation() != self._chosen_in):
            self._enter_new(beat, "энергия музыки определилась")

        # Провал: приглушённая «Мелодия». Уверенность в провале у анализа
        # мигает, поэтому держим его сами, пока бочка не вернётся (3 доли из 4).
        if self.state in ("part", "build") and d.breakdown > 0.6:
            self.state, self._calm_since = "breakdown", beat.now
            self._kick_beats.clear()
            self._end_build(beat, 1.0)
            if not self.pinned:
                self._before = self.look.genes
                genes = self.memory.get(BREAKDOWN_KEY) or FAMILIES["melody"].sample(self.rng, self.look.genes.hue)
                self.memory[BREAKDOWN_KEY] = genes
                self._switch(genes, beat, release=2.0, attack=2.0)
            self._note("провал: тише и медленнее, пучок за мелодией")
        elif self.state == "breakdown" and beat.now - self._calm_since >= 4 and sum(self._kick_beats) >= 3:
            self.state = "part"
            if self._before is not None and not self.pinned:
                self._switch(self._before.vary(self.rng, 0.08), beat, release=2.0, attack=2.0)
                self._before = None
            self._note("провал кончился: возвращаю образ части")

        # Нарастание: узор поверх образа (детектор срабатывает часто — только на
        # устойчивое, от 4 долей; гаснет, когда уверенность совсем упала).
        saturation = 1.0
        if self._build is None and d.build > 0.5 and d.build_beats >= 4 and self.state != "drop":
            hue = self.look.genes.hue if self.look else self.base_hue
            self._build = self.scene.add(Chase(beat.now, axis="x", attack=1.0, strength=0.6 * self.strength, hue=hue, roles={"screen": 0.3}))
            if self.state == "breakdown" and self._before is not None and not self.pinned:
                self._switch(self._before, beat, release=4.0, attack=4.0)  # из провала нарастание выводит обратно
                self._before = None
            self.state = "build"
            self._note(f"нарастание ({d.build:.0%}): узор ускоряется и белеет")
        elif self._build is not None and d.build < 0.3:
            self._end_build(beat, 1.0)
            if self.state == "build":
                self.state = "part"
        if self._build is not None:
            self._build.every = 1.0 if d.build_beats < 8 else 0.5 if d.build_beats < 16 else 0.25
            saturation = max(0.5, 1.0 - 0.03 * d.build_beats)
        grade.saturation += (saturation - grade.saturation) * (1.0 - math.exp(-beat.step))

        if self.state == "breakdown":
            cues.calm = max(cues.calm, 0.7)  # образ знает, что сейчас провал, даже когда анализ мигнул

        # Новая фраза в длинной части — мягкая вариация того же образа.
        if (cues.bar and f.clock.phrase_bar == 0 and self.state == "part" and not self.pinned and self.look is not None
                and beat.now - self._look_started >= PHRASE_MIN_BEATS):
            self._switch(self.look.genes.vary(self.rng, 0.08), beat, release=4.0, attack=4.0)
            self._note("новая фраза: вариация")

    def _note(self, text: str) -> None:
        self.log.append({"time": round(self._time, 1), "text": text})


DIRECTOR = Director()  # один на приложение: его рисует эффект «Режиссёр», им управляет вкладка
