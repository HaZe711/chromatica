import numpy as np
import pytest

from chromatica.analysis.clock import ClockState
from chromatica.analysis.dynamics import Dynamics
from chromatica.analysis.events import Event
from chromatica.analysis.features import Features
from chromatica.director.director import Director
from chromatica.director.hands import Flash

DT = 1 / 60
BPM = 120


class Run:
    """Ведёт режиссёра по кадрам 120 BPM; события выдаются один раз, с растущими номерами."""

    def __init__(self, seed: int = 0):
        self.director = Director(seed=seed)
        self.t, self.kicks, self.ids = 0.0, 0, 0

    def frames(self, seconds: float, kick_every: float | None = 0.5, dynamics: Dynamics = Dynamics(), events=()):
        events = list(events)
        for i in range(max(int(seconds / DT), 1)):
            self.t += DT
            if kick_every and int(self.t / kick_every) != int((self.t - DT) / kick_every):
                self.kicks += 1
            batch = ()
            if i == 0 and events:
                batch = tuple(Event(self.ids + k + 1, self.t, kind, conf, data) for k, (kind, conf, data) in enumerate(events))
                self.ids += len(events)
            beats = self.t * BPM / 60
            clock = ClockState(bpm=BPM, confidence=1.0, beat=int(beats), phase=beats % 1.0, bar=int(beats) // 4,
                               bar_beat=int(beats) % 4, phrase_bar=(int(beats) // 4) % 8)
            f = Features(self.t, np.zeros(64, np.float32), 0.5, 0.5, 0.5, 0.8, 0.0, 1.0, self.kicks, self.kicks,
                         clock=clock, dynamics=dynamics, events=batch)
            self.director.frame(f, DT)
            self.director.frame(f, DT)  # вторая лента того же кадра: ничего не меняет
        return self.director


def part(label: int, confidence: float = 0.9):
    return ("part", confidence, {"status": "confirmed", "label": label})


def test_time_advances_once_per_frame():
    run = Run()
    run.frames(1.0)
    assert abs(run.director.scene.beat.now - 2.0) < 0.1  # секунда при 120 BPM — две доли, хотя кадр звали дважды


def test_parts_get_looks_and_repeats_come_back_brighter():
    run = Run(seed=3)
    d = run.frames(2.0, events=[part(0)])
    first = d.look.genes
    d = run.frames(2.0, events=[part(1)])
    assert d.memory[0] == first and d.memory[1] == d.look.genes
    run.frames(2.0, events=[part(0)])
    assert d.look.genes.family == first.family and d.look.genes.boost > first.boost
    assert "повторилась" in d.log[-1]["text"]


def test_drop_flashes_and_changes_look():
    run = Run(seed=1)
    d = run.frames(2.0, events=[part(0)])
    before = d.look.genes.family
    run.frames(0.1, events=[("drop", 0.8, {})])
    assert d.state == "drop" and d.look.genes.family != before
    assert any(isinstance(m, Flash) for m in d.scene.motifs)
    run.frames(9.0)  # 18 долей: дроповое окно (16) прошло
    assert d.state == "part"


def test_no_flash_when_strobes_are_off():
    run = Run()
    run.director.configure({"strobes": False})
    d = run.frames(0.1, events=[("drop", 0.9, {})])
    assert not any(isinstance(m, Flash) for m in d.scene.motifs)


def test_breakdown_holds_until_kicks_return():
    run = Run(seed=2)
    d = run.frames(2.0, events=[part(0)])
    before = d.look.genes
    run.frames(0.5, kick_every=None, dynamics=Dynamics(breakdown=0.9))
    assert d.state == "breakdown" and d.look.genes.family == "melody"
    run.frames(3.0, kick_every=None)  # анализ «мигнул» в ноль, бочки нет — провал держится
    assert d.state == "breakdown"
    run.frames(3.0)
    assert d.state == "part" and d.look.genes.family == before.family


def test_pinned_look_survives_part_changes():
    run = Run(seed=4)
    d = run.frames(2.0, events=[part(0)])
    d.pin(True)
    genes = d.look.genes
    run.frames(2.0, events=[part(1)])
    assert d.look.genes == genes


@pytest.mark.parametrize("value", [1, -1])
def test_votes_change_taste_and_dislike_switches(value):
    run = Run(seed=5)
    d = run.frames(2.0, events=[part(0)])
    family, where = d.look.genes.family, d._chosen_in
    d.vote(value)
    assert d.taste[where][family] == value
    assert (d.look.genes.family == family) == (value > 0)
    again = Director()
    again.configure(d.settings())
    assert again.taste == d.taste


def test_track_start_forgets_parts():
    run = Run()
    d = run.frames(2.0, events=[part(0)])
    run.frames(2.0, events=[part(1)])
    hue = d.base_hue
    run.frames(0.5, events=[("track_start", 1.0, {})])
    assert d.memory == {} and d.label == -1 and d.base_hue != hue
