import numpy as np

from chromatica.analysis.clock import ClockState
from chromatica.director.hands import Beat, Chase, Flash, MusicTime, Pulse, Scene, envelope
from chromatica.palette import PRESETS, Palette
from chromatica.room import Placement, Room, Space, make_stage

RAINBOW = Palette.from_colors(PRESETS["Радуга"])


def clock_at(seconds: float, bpm: float, offset: float = 0.0) -> ClockState:
    beats = seconds * bpm / 60 + offset
    return ClockState(bpm=bpm, confidence=1.0, beat=int(beats), phase=beats % 1.0)


def spaces(*placements: Placement, n: int = 40) -> list[Space]:
    stage = make_stage(Room(), [(p, p.positions(n)) for p in placements])
    return [Space(p.positions(n).astype(np.float32), stage, True, p.role) for p in placements]


def test_music_time_locks_to_phase_and_survives_clock_reset():
    time, dt = MusicTime(), 1 / 60
    for i in range(120):
        clock = clock_at(i * dt, 120, offset=0.3)
        beat = time.advance(clock, dt)
    error = (beat.now - clock.phase) % 1.0
    assert min(error, 1.0 - error) < 0.02  # фаза как у часов
    before = beat.now
    beat = time.advance(ClockState(bpm=120, confidence=1.0, beat=0, phase=(beat.now + 1 / 30) % 1.0), dt)
    assert 0 < beat.now - before < 0.1  # номер доли у часов сбросился, а время мотивов — нет


def test_pulse_takes_same_beats_at_any_tempo():
    """Мотив задан в долях: при втрое большем темпе доходит втрое быстрее."""
    screen, far = spaces(Placement(shape="frame", role="screen", center=(0.0, 1.0, 0.0)),
                         Placement(start=(-3.0, 2.5, 3.0), end=(3.0, 2.5, 3.0)))
    arrival = {}
    for bpm in (60, 180):
        scene = Scene()
        scene.add(Pulse(0.0, travel=1.5))
        peak, best, dt = 0.0, 0.0, 1 / 120
        for i in range(1, 400):
            scene.advance(clock_at(i * dt, bpm), dt)
            value = scene.draw(far, RAINBOW).max()
            if value > peak:
                peak, best = value, i * dt
        arrival[bpm] = best
    assert abs(arrival[60] / arrival[180] - 3.0) < 0.25


def test_envelope_and_stop():
    assert envelope(0.5, None, 1.0, 0.0) == 0.5 and envelope(-1, None, 0, 0) == 0
    assert envelope(3.5, 4.0, 0.0, 1.0) == 0.5
    chase = Chase(0.0)
    chase.stop(Beat(now=2.0), release=1.0)
    assert chase.alive(Beat(now=2.9)) and not chase.alive(Beat(now=3.01))


def test_accents_are_rate_limited_and_softer_at_screen():
    screen, side = spaces(Placement(shape="frame", role="screen"), Placement(role="side"))
    scene = Scene()
    scene.beat = Beat(now=10.0)
    assert scene.accent(Flash(10.0)) and not scene.accent(Flash(10.0))
    scene.beat = Beat(now=12.5)
    assert scene.accent(Flash(12.5))
    assert abs(scene.draw(screen, RAINBOW).max() * 2 - scene.draw(side, RAINBOW).max()) < 0.02


def test_chase_speeds_up_without_jump():
    (strip,) = spaces(Placement(start=(-2.0, 2.0, 0.0), end=(2.0, 2.0, 0.0)), n=200)
    scene = Scene()
    chase = scene.add(Chase(0.0, every=1.0))
    dt = 1 / 120
    frames = []
    for i in range(1, 60):
        if i == 30:
            chase.every = 0.25
        scene.advance(clock_at(i * dt, 120), dt)
        frames.append(scene.draw(strip, RAINBOW)[:, 0].copy())
    jumps = [np.abs(b - a).mean() for a, b in zip(frames, frames[1:])]
    assert max(jumps[25:35]) < 4 * np.median(jumps[35:])  # смена скорости — не рывок узора
