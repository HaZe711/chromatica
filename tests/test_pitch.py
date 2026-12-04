import numpy as np

from chromatica.analysis.pitch import Pitch, PitchTracker, hz_to_midi, note_name

SR, HOP = 48000, 512


def run(signal: np.ndarray) -> list[Pitch]:
    tracker = PitchTracker(SR, HOP)
    return [tracker.update(signal[i : i + HOP].astype(np.float32)) for i in range(0, len(signal) - HOP, HOP)]


def tone(hz: float, seconds: float, harmonics: int = 12) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    return 0.2 * sum(np.sin(2 * np.pi * hz * h * t) / h for h in range(1, harmonics + 1) if hz * h < 8000)


def test_finds_note_of_harmonic_tone_under_drums():
    rng = np.random.default_rng(0)
    voice = tone(220.0, 2.0)  # A3
    drums = np.zeros_like(voice)
    for start in range(0, len(drums), SR // 2):  # хэт каждые полсекунды
        n = min(len(drums) - start, 3000)
        drums[start : start + n] += rng.standard_normal(n) * np.exp(-np.arange(n) / 300) * 0.3
    pitches = run(voice + drums)[20:]
    sure = [p for p in pitches if p.confidence > 0.3]
    assert len(sure) > 0.8 * len(pitches)
    assert np.median([abs(p.midi - hz_to_midi(220.0)) for p in sure]) < 0.25
    assert note_name(sure[-1].midi) == "A3"


def test_noise_and_silence_have_no_pitch():
    rng = np.random.default_rng(1)
    for signal in (rng.standard_normal(SR) * 0.1, np.zeros(SR)):
        pitches = run(signal)[20:]
        assert max(p.confidence for p in pitches) < 0.3
        assert all(p.height == 0.0 for p in pitches if p.hz == 0)


def test_height_maps_note_range():
    assert Pitch(hz=82.4, midi=40.0, confidence=1).height == 0.0
    assert Pitch(hz=1046.5, midi=84.0, confidence=1).height == 1.0
    assert Pitch().to_dict()["note"] == ""
