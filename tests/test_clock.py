import numpy as np

from chromatica.analysis.clock import BEATS_PER_BAR, ClockState
from chromatica.analysis.features import Analyzer
from chromatica.audio.demo import BPM, DemoSource


def run_demo(seconds: float):
    source = DemoSource()
    analyzer = Analyzer(source.sample_rate)
    audio = source.render(0, int(source.sample_rate * seconds))
    hop = analyzer.hop
    kicks, states, count = [], [], 0
    for i in range(0, audio.size - hop, hop):
        f = analyzer.process(audio[i : i + hop])
        states.append(f.clock)
        if f.kick_count != count:
            count = f.kick_count
            kicks.append(f.clock)  # где была доля, когда пришёл удар бочки
    return analyzer, states, kicks


def test_clock_finds_tempo_and_locks_beats_to_kicks():
    analyzer, states, kicks = run_demo(40.0)
    last = states[-1]
    assert abs(last.bpm - BPM) / BPM < 0.02, last.bpm
    assert last.confidence > 0.5
    # Бочка демо-трека — на каждой доле: удары должны приходиться на начало доли, а не на хэты посередине.
    phases = np.array([min(s.phase, 1.0 - s.phase) for s in kicks[-30:]])
    assert np.median(phases) < 0.12, phases
    assert analyzer.clock.bar >= 40.0 * BPM / 60.0 / BEATS_PER_BAR * 0.6


def test_bars_feed_kick_grid_and_metrics():
    analyzer, _, _ = run_demo(60.0)
    clock = analyzer.clock
    message = clock.bar_message()
    assert len(message["row"]) == len(clock.bars)
    metrics = clock.metrics()
    assert metrics["checked_bars"] > 0
    # Демо-трек повторяется каждые 8 тактов: бочку по повторам и частям ждём не хуже наивного.
    assert metrics["grid_f1"] >= metrics["naive_grid_f1"]
    snapshot = clock.snapshot()
    assert len(snapshot["matrix"]) == len(snapshot["bars"]) == len(clock.bars)


def test_clock_state_bar_phase():
    assert ClockState(bar_beat=2, phase=0.5).bar_phase == 2.5 / BEATS_PER_BAR


def test_reset_memory_forgets_bars_and_stats():
    analyzer, _, _ = run_demo(30.0)
    clock = analyzer.clock
    assert clock.bars and clock.metrics()["checked_bars"] > 0
    clock.reset_memory()
    snapshot = clock.snapshot()
    assert snapshot["bars"] == [] and snapshot["matrix"] == [] and not any(snapshot["grid"])
    assert snapshot["metrics"]["checked_bars"] == 0 and clock.section == -1


def test_part_tracker_finds_step_changes_and_reuses_letters():
    from chromatica.analysis.parts import PartTracker

    rng = np.random.default_rng(3)
    looks = [rng.standard_normal(4) * 3 for _ in range(2)]  # две «части» с разным звучанием

    def groups(look):
        noise = lambda n: rng.standard_normal(n) * 0.5  # noqa: E731
        return {"timbre": look[:2] + noise(2), "level": look[2:3] + noise(1), "harmony": look[3:] + noise(1), "rhythm": noise(1)}

    tracker = PartTracker()
    tracker.sensitivity = 1.0  # строгий режим: только явные смены
    plan = [0] * 32 + [1] * 24 + [0] * 24  # A, B, снова A
    for beat, part in enumerate(plan):
        tracker.add_beat(beat, groups(looks[part]), beat % 4)
    starts = [b.beat for b in tracker.boundaries]
    assert len(starts) == 2 and abs(starts[0] - 32) <= 1 and abs(starts[1] - 56) <= 1, starts
    assert all(b.found_at - b.beat <= 5 for b in tracker.boundaries)  # замечена за пару секунд
    assert [s.label for s in tracker.segments] == [0, 1, 0]  # вернувшаяся часть узнана


def _three_looks(seed):
    rng = np.random.default_rng(seed)
    looks = [rng.standard_normal(4) * 3 for _ in range(3)]

    def groups(look):
        noise = lambda n: rng.standard_normal(n) * 0.5  # noqa: E731
        return {"timbre": look[:2] + noise(2), "level": look[2:3] + noise(1), "harmony": look[3:] + noise(1), "rhythm": noise(1)}

    return looks, groups


def test_part_tracker_reports_nearest_part_for_new_letters():
    from chromatica.analysis.parts import SAME_PART, PartTracker

    looks, groups = _three_looks(5)
    tracker = PartTracker()
    tracker.sensitivity = 1.0
    for beat, part in enumerate([0] * 32 + [1] * 32 + [2] * 32 + [0] * 24):
        tracker.add_beat(beat, groups(looks[part]), beat % 4)
    assert [s.label for s in tracker.segments] == [0, 1, 2, 0]
    new, repeat = tracker.boundaries[1], tracker.boundaries[2]
    assert new.nearest in (0, 1) and new.similarity < SAME_PART  # C не повтор, но на что-то похожа больше
    assert repeat.nearest == repeat.label == 0 and repeat.similarity >= SAME_PART


def test_part_tracker_forgets_old_parts(monkeypatch):
    from chromatica.analysis import parts

    monkeypatch.setattr(parts, "PART_MEMORY_BEATS", 40)
    looks, groups = _three_looks(6)
    tracker = parts.PartTracker()
    tracker.sensitivity = 1.0
    for beat, part in enumerate([0] * 32 + [1] * 48 + [2] * 32):
        tracker.add_beat(beat, groups(looks[part]), beat % 4)
    # Первая часть забыта, её буква A свободна и досталась третьей.
    assert [s.label for s in tracker.segments] == [1, 0]
    assert [b.beat for b in tracker.boundaries][0] >= 30


def test_part_tracker_is_quiet_on_steady_music():
    from chromatica.analysis.parts import PartTracker

    rng = np.random.default_rng(4)
    strict, default = PartTracker(), PartTracker()
    strict.sensitivity = 1.0
    for beat in range(200):
        groups = {"timbre": rng.standard_normal(4), "level": rng.standard_normal(1), "harmony": rng.standard_normal(3), "rhythm": rng.standard_normal(2)}
        strict.add_beat(beat, groups, beat % 4)
        default.add_beat(beat, groups, beat % 4)
    assert len(strict.boundaries) <= 1
    # По умолчанию срабатывания бывают, но с низкой уверенностью.
    assert all(b.confidence < 0.5 for b in default.boundaries)


def test_part_tracker_confidence_separates_real_changes():
    from chromatica.analysis.parts import PartTracker

    looks, groups = _three_looks(7)
    tracker = PartTracker()
    for beat, part in enumerate([0] * 32 + [1] * 32 + [0] * 32):
        tracker.add_beat(beat, groups(looks[part]), beat % 4)
    found = [(b.beat, b.confidence) for b in tracker.boundaries]
    near = lambda beat: min(abs(beat - 32), abs(beat - 64))  # noqa: E731
    assert all(any(abs(beat - change) <= 2 for beat, _ in found) for change in (32, 64)), found
    assert all(confidence < 0.5 for beat, confidence in found if near(beat) > 2), found  # лишние — неуверенные
    assert max(confidence for beat, confidence in found if near(beat) <= 2) > 0.9, found


def test_grid_f1_tolerates_one_step():
    from chromatica.analysis.clock import _grid_f1

    actual = np.zeros(16, bool)
    actual[[0, 8]] = True
    shifted = np.roll(actual, 1)
    assert _grid_f1(shifted, actual) == 1.0  # ±1/16 — попадание
    assert _grid_f1(np.roll(actual, 4), actual) == 0.0
    assert _grid_f1(np.zeros(16, bool), np.zeros(16, bool)) == 1.0  # тишину угадали тишиной
