"""Детекторы для светорежиссёра на синтетике с известной разметкой (tests/synthetic.py)."""

import numpy as np
import pytest

from chromatica.analysis.clock import ClockState
from chromatica.analysis.features import Analyzer
from chromatica.audio.demo import BPM, DemoSource
from synthetic import SR, render


@pytest.fixture(scope="module")
def run():
    signal, truth = render()
    analyzer = Analyzer(SR)
    hits = {"kick": [], "snare": [], "hat": []}
    events, seen, last = [], 0, None
    for i in range(0, len(signal) - analyzer.hop, analyzer.hop):
        f = analyzer.process(signal[i : i + analyzer.hop])
        if last is not None:
            for kind in hits:
                if getattr(f, kind + "_count") != getattr(last, kind + "_count"):
                    hits[kind].append(f.time)
        for e in f.events:
            if e.id > seen:
                seen = e.id
                events.append(e)
        last = f
    return truth, hits, events


def _match(found, true, lag=0.03, tolerance=0.05):
    true, used, hit = np.array(true), set(), 0
    for t in found:
        d = np.abs(true - (t - lag))
        j = int(np.argmin(d))
        if d[j] <= tolerance and j not in used:
            used.add(j)
            hit += 1
    return hit / max(len(true), 1), hit / max(len(found), 1)


def test_drum_hits_in_groove(run):
    truth, hits, _ = run
    end = truth.breakdown[0]  # грув до провала: бочка, малый на 2 и 4, хэты
    for kind, true in (("kick", truth.kicks), ("snare", truth.snares), ("hat", truth.hats)):
        recall, precision = _match([t for t in hits[kind] if t - 0.03 < end], [t for t in true if t < end])
        assert recall >= 0.8 and precision >= 0.7, (kind, recall, precision)


def test_breakdown_build_and_single_drop(run):
    truth, _, events = run
    kinds = {}
    for e in events:
        kinds.setdefault(e.kind, []).append(e.time)
    assert any(truth.breakdown[0] <= t <= truth.breakdown[1] for t in kinds["breakdown"])
    assert any(truth.build[0] <= t <= truth.build[1] for t in kinds["build"])
    drops = [t for t in kinds["drop"] if t < truth.silence[0]]
    assert len(drops) == 1 and 0 <= drops[0] - truth.drop <= 1.0, drops  # один, не позже чем через долю-две


def test_silence_starts_new_track(run):
    truth, _, events = run
    silence = [e.time for e in events if e.kind == "silence"]
    starts = [e.time for e in events if e.kind == "track_start"]
    assert silence and truth.silence[0] - 1.5 <= silence[0] <= truth.silence[1]
    assert len(starts) == 1 and abs(starts[0] - truth.second_start) < 0.2


def test_demo_chords_and_key():
    source, analyzer = DemoSource(48000), Analyzer(48000)
    names, bar = ["Am", "F", "G", "E"], 4 * 60 / BPM
    right = total = 0
    last_beat = -1
    for i in range(0, 48000 * 40, 512):
        f = analyzer.process(source.render(i, 512))
        if f.clock.beat != last_beat and f.time > 15:
            last_beat = f.clock.beat
            total += 1
            right += f.harmony.chord == names[int((f.time - 0.25) / bar) % 4]
    assert right / total >= 0.8
    assert f.harmony.key == "A минор" and f.harmony.mood < 0.5


def test_clock_ahead_rolls_over_beats_and_bars():
    c = ClockState(bpm=120, confidence=1, beat=10, phase=0.8, bar=2, bar_beat=3, phrase_bar=7)
    a = c.ahead(0.2)  # 0.4 доли вперёд
    assert (a.beat, a.bar, a.bar_beat, a.phrase_bar) == (11, 3, 0, 0) and abs(a.phase - 0.2) < 1e-9
    assert c.ahead(0) is c
