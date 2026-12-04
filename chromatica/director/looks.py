"""Образы: какие мотивы держит сцена и как они отвечают на музыку.

Образ задаётся «генами» — набором параметров (семейство, оттенок, вдоль чего
идёт поле, чем отвечать на удары…). Гены можно запомнить за частью трека и
при её повторе взять снова, слегка изменив: припев узнаваем, но не копия.

Семейства — характер образа, режиссёр выбирает его по энергии части:

- «Течение» — спокойно: плывущее поле, проходы по такту, пучок за мелодией;
- «Грув» — волны от экрана на бочку, удары бегут по боковой ленте, искры;
- «Напор» — плотно: бегущий узор в долю, сильные волны, акцент на такт;
- «Мелодия» — для провалов: всё приглушено, пучок плывёт за высотой мелодии.

Нарастание и дроп — общая драматургия поверх образа, их ведёт режиссёр.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace

import numpy as np

from chromatica.director.hands import Beam, Beat, Chase, Flash, Motif, Pulse, Scene, Sparks, Sweep, Wash

AXES = ("x", "y", "z", "r")


@dataclass(frozen=True)
class Genes:
    family: str
    hue: float = 0.0  # сдвиг по палитре
    along: str = "r"  # вдоль чего идут цвета поля
    spread: float = 0.35  # какая часть палитры укладывается в комнату
    drift: float = 0.004  # сдвиг палитры поля за долю (знак — направление)
    field: float = 1.0  # сила поля
    pulse: float = 0.0  # сила волн от экрана на бочку (0 — нет)
    travel: float = 1.5  # за сколько долей волна доходит до дальних углов
    snare: str = "none"  # удар в середине: sweep_z, sweep_x, sweep_y или none
    sparks: float = 0.0  # плотность искр на верха
    sweep_bar: bool = False  # проход через комнату на каждый такт
    chase: float = 0.0  # постоянный бегущий узор (сила; 0 — нет)
    chase_axis: str = "x"
    beam: float = 0.0  # пучок за мелодией (сила)
    beam_axis: str = "x"
    accent_bar: bool = False  # вспышка на сильную долю такта
    boost: float = 1.0  # множитель силы: повтор части чуть ярче

    def to_dict(self) -> dict:
        return asdict(self)

    def vary(self, rng: np.random.Generator, amount: float = 0.15) -> Genes:
        """Та же суть, другие детали: оттенок и разброс чуть сдвинуты, иногда
        меняется направление поля или ось одного из мотивов."""
        changes = {
            "hue": float((self.hue + rng.normal(0.0, amount * 0.3)) % 1.0),
            "drift": self.drift * float(rng.choice([1.0, -1.0], p=[0.7, 0.3])),
            "spread": float(np.clip(self.spread * (1.0 + rng.normal(0.0, amount)), 0.1, 0.8)),
        }
        if rng.random() < amount * 2:
            key = str(rng.choice(["along", "chase_axis", "beam_axis"]))
            changes[key] = str(rng.choice(AXES if key == "along" else ("x", "y", "z")))
        return replace(self, **changes)


def _pick(rng: np.random.Generator, options) -> str:
    return str(rng.choice(options))


def _calm(rng: np.random.Generator, hue: float) -> Genes:
    return Genes("calm", hue, along=_pick(rng, ["x", "y", "r"]), spread=rng.uniform(0.25, 0.5),
                 drift=rng.uniform(0.004, 0.01) * rng.choice([1, -1]), field=1.3,
                 sparks=rng.uniform(0.0, 0.01), sweep_bar=bool(rng.random() < 0.6), beam=rng.uniform(0.4, 0.7))


def _groove(rng: np.random.Generator, hue: float) -> Genes:
    return Genes("groove", hue, along=_pick(rng, ["r", "r", "x", "y"]), spread=rng.uniform(0.25, 0.45),
                 drift=rng.uniform(0.003, 0.006) * rng.choice([1, -1]), pulse=rng.uniform(0.6, 1.0),
                 travel=float(rng.choice([1.0, 1.5, 2.0])), snare=_pick(rng, ["sweep_z", "sweep_x", "none"]),
                 sparks=rng.uniform(0.02, 0.06))


def _drive(rng: np.random.Generator, hue: float) -> Genes:
    return Genes("drive", hue, along=_pick(rng, ["r", "x"]), spread=rng.uniform(0.3, 0.6),
                 drift=rng.uniform(0.006, 0.012) * rng.choice([1, -1]), field=0.8, pulse=1.0,
                 travel=float(rng.choice([0.75, 1.0])), snare=_pick(rng, ["sweep_z", "sweep_y"]),
                 sparks=rng.uniform(0.05, 0.1), chase=rng.uniform(0.4, 0.6), chase_axis=_pick(rng, ["x", "y"]),
                 accent_bar=True)


def _melody(rng: np.random.Generator, hue: float) -> Genes:
    return Genes("melody", hue, along=_pick(rng, ["y", "x"]), spread=rng.uniform(0.15, 0.3),
                 drift=rng.uniform(0.002, 0.004) * rng.choice([1, -1]), field=0.5, beam=1.0,
                 beam_axis=_pick(rng, ["x", "y"]))


@dataclass(frozen=True)
class Family:
    name: str
    title: str
    sample: Callable[[np.random.Generator, float], Genes]


FAMILIES: dict[str, Family] = {f.name: f for f in (
    Family("calm", "Течение", _calm),
    Family("groove", "Грув", _groove),
    Family("drive", "Напор", _drive),
    Family("melody", "Мелодия", _melody),
)}


@dataclass(slots=True)
class Cues:
    """Что произошло в музыке за кадр — то, на что отвечает образ."""

    kick: float = 0.0  # сила бочки, 0 — не было
    snare: bool = False
    hat: bool = False
    bar: bool = False  # началась новая доля-«раз»
    loud: float = 0.0  # громкость относительно обычной для трека, 0..1
    presence: float = 0.0  # 0 — тишина
    calm: float = 0.0  # уверенность в провале
    melody: float = 0.0  # звучит ли мелодия и насколько уверенно
    height: float = 0.5  # высота мелодии 0..1


class Look:
    """Живой образ по генам: держит свои постоянные мотивы на сцене и на
    каждый кадр отвечает на подсказки."""

    def __init__(self, scene: Scene, genes: Genes, attack: float = 2.0):
        self.scene, self.genes = scene, genes
        now, g = scene.beat.now, genes
        self.motifs: list[Motif] = []
        self.wash = self._keep(Wash(now, along=g.along, spread=g.spread, drift=g.drift, hue=g.hue, attack=attack, strength=0.0))
        self.sparks = self._keep(Sparks(now, decay=0.5, hue=g.hue, attack=attack, roles={"screen": 0.2, "high": 0.5})) if g.sparks else None
        self.chase = self._keep(Chase(now, axis=g.chase_axis, hue=g.hue, attack=attack, strength=g.chase * g.boost,
                                      roles={"screen": 0.3})) if g.chase else None
        self.beam = self._keep(Beam(now, axis=g.beam_axis, hue=g.hue + 0.5, attack=attack, strength=0.0,
                                    roles={"screen": 0.5})) if g.beam else None
        self._bars = 0

    @property
    def title(self) -> str:
        return FAMILIES[self.genes.family].title

    def _keep(self, motif: Motif) -> Motif:
        self.motifs.append(motif)
        return self.scene.add(motif)

    def stop(self, beat: Beat, release: float) -> None:
        for motif in self.motifs:
            motif.stop(beat, release)

    def update(self, cues: Cues, beat: Beat, strength: float = 1.0, accents: bool = True) -> None:
        """`strength` — характер (сдержанно ↔ ярко), `accents` — разрешены ли вспышки."""
        scene, g = self.scene, self.genes
        quiet = 1.0 - 0.6 * cues.calm
        power = strength * g.boost * quiet
        follow = 1.0 - math.exp(-beat.step)  # плавные величины догоняют цель примерно за долю
        self.wash.strength += ((0.08 + 0.3 * cues.loud) * g.field * quiet * cues.presence - self.wash.strength) * follow
        if self.chase is not None:
            self.chase.every = 0.5 if cues.loud > 0.75 else 1.0
        if self.beam is not None:
            if cues.melody > 0.2:
                self.beam.at = cues.height
            target = g.beam * (0.3 + 0.7 * cues.melody) * cues.presence * strength
            self.beam.strength += (target - self.beam.strength) * follow

        if cues.kick:
            if g.pulse:
                scene.add(Pulse(beat.now, travel=g.travel, strength=g.pulse * (0.5 + 0.5 * cues.kick) * power, hue=g.hue))
            self.wash.breathe((0.4 if g.pulse else 0.2) * power)
        if cues.snare and g.snare != "none":
            scene.add(Sweep(beat.now, axis=g.snare[-1], travel=0.75, strength=0.7 * power, hue=g.hue + 0.5,
                            roles={"screen": 0.0, "high": 0.3}))
        if cues.hat and self.sparks is not None:
            self.sparks.burst(beat, g.sparks * (0.5 + cues.loud) * power)
        if cues.bar:
            self._bars += 1
            if g.sweep_bar:  # проход через всю комнату за такт, туда и обратно
                scene.add(Sweep(beat.now, axis="x", travel=4.0, width=0.08, tail=0.4, back=self._bars % 2 == 1,
                                strength=0.6 * power, hue=g.hue + 0.25))
            if g.accent_bar and accents and cues.loud > 0.5:
                scene.accent(Flash(beat.now, decay=0.25, white=0.3, strength=0.35 * power, hue=g.hue), min_gap=4.0)
