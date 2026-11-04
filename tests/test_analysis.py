import numpy as np
import pytest

from chromatica.analysis.features import Analyzer, mel_filterbank

SR = 48000
HOP = 512


def kick(duration=0.3):
    t = np.arange(int(SR * duration)) / SR
    freq = 50.0 + 120.0 * np.exp(-t * 35.0)  # падение высоты, как у настоящей бочки
    phase = 2 * np.pi * np.cumsum(freq) / SR
    return 0.9 * np.sin(phase) * np.exp(-t * 10.0)


def hihat(rng, duration=0.06):
    noise = rng.standard_normal(int(SR * duration))
    noise = np.diff(noise, prepend=0.0)  # грубый ФВЧ
    return 0.15 * noise * np.exp(-np.arange(noise.size) / SR * 60.0)


def pad(duration):
    t = np.arange(int(SR * duration)) / SR
    chord = sum(np.sin(2 * np.pi * f * t) for f in (220.0, 277.2, 329.6))
    return 0.08 * chord * (0.8 + 0.2 * np.sin(2 * np.pi * 0.5 * t))


def mix(duration, kick_times, hat_times, rng):
    signal = pad(duration)
    for times, make in ((kick_times, kick), (hat_times, lambda: hihat(rng))):
        for t0 in times:
            part = make()
            start = int(t0 * SR)
            end = min(start + part.size, signal.size)
            signal[start:end] += part[: end - start]
    return signal.astype(np.float32)


def run(signal):
    analyzer = Analyzer(SR, hop=HOP)
    frames, kicks, onsets = [], [], []
    last_kick = last_onset = 0
    for i in range(0, signal.size - HOP + 1, HOP):
        f = analyzer.process(signal[i : i + HOP])
        if f.kick_count != last_kick:
            kicks.append(f.time)
            last_kick = f.kick_count
        if f.onset_count != last_onset:
            onsets.append(f.time)
            last_onset = f.onset_count
        frames.append(f)
    return frames, np.array(kicks), np.array(onsets)


def test_kicks_detected_without_false_hits():
    rng = np.random.default_rng(1)
    kick_times = np.arange(1.0, 8.0, 0.5)
    hat_times = kick_times[:-1] + 0.25
    _, kicks, onsets = run(mix(8.5, kick_times, hat_times, rng))

    assert len(kicks) == len(kick_times), kicks
    lag = kicks - kick_times
    assert np.all((lag >= 0.0) & (lag < 0.06)), lag
    # Хэты дают онсеты, но не удары бочки.
    assert len(onsets) >= len(kick_times) + len(hat_times) - 2


def test_silence_stays_dark():
    frames, kicks, onsets = run(np.zeros(SR * 3, np.float32))
    last = frames[-1]
    assert len(kicks) == 0 and len(onsets) == 0
    assert last.level == 0.0 and last.spectrum.max() == 0.0


def test_quiet_noise_floor_is_not_amplified():
    rng = np.random.default_rng(2)
    noise = (rng.standard_normal(SR * 3) * 1e-5).astype(np.float32)  # около -100 дБ
    frames, kicks, _ = run(noise)
    assert len(kicks) == 0
    assert frames[-1].spectrum.max() < 0.05


@pytest.mark.parametrize("freq", [100.0, 1000.0, 8000.0])
def test_sine_lights_matching_band(freq):
    t = np.arange(SR * 2) / SR
    frames, _, _ = run((0.5 * np.sin(2 * np.pi * freq * t)).astype(np.float32))
    _, centers = mel_filterbank(SR, 2048, 64, 30.0, 16000.0)
    peak = int(np.argmax(frames[-1].spectrum))
    assert abs(np.log2(centers[peak] / freq)) < 0.25
    bands = frames[-1]
    expected = 0 if freq < 150 else 1 if freq < 2000 else 2
    values = [bands.bass, bands.mid, bands.high]
    assert int(np.argmax(values)) == expected, values


def test_demo_track_kicks_follow_tempo():
    from chromatica.audio.demo import BPM, DemoSource

    source = DemoSource(sample_rate=SR, block_size=HOP)
    signal = np.concatenate([source.render(i, HOP) for i in range(0, SR * 8, HOP)])
    _, kicks, _ = run(signal)
    beat = 60.0 / BPM
    intervals = np.diff(kicks)
    # Блоки рендерятся по отдельности: на стыках не должно быть щелчков-«ударов».
    assert len(kicks) >= int(8 / beat) - 2
    assert np.all(np.abs(intervals - beat) < 0.03), intervals


def test_mood_descriptors():
    from chromatica.audio.demo import DemoSource

    source = DemoSource(sample_rate=SR, block_size=HOP)
    dance = np.concatenate([source.render(i, HOP) for i in range(0, SR * 11, HOP)])
    frames, _, _ = run(dance)
    groove = frames[-1]
    assert groove.punch > 0.6 and groove.energy > 0.5, (groove.punch, groove.energy)

    frames, _, _ = run(np.concatenate([dance, np.zeros(SR * 40, np.float32)]))
    calm = frames[-1]
    assert calm.punch < 0.05 and calm.density < 0.05 and calm.energy < 0.05

    rng = np.random.default_rng(3)
    t = np.arange(SR * 8) / SR
    hiss = np.diff(rng.standard_normal(SR * 8 + 1)).astype(np.float32) * 0.1
    rumble = (0.5 * np.sin(2 * np.pi * 60 * t)).astype(np.float32)
    assert run(hiss)[0][-1].brightness > run(rumble)[0][-1].brightness + 0.4


def test_brightness_is_mid_range_on_music_like_spectrum():
    # Шум со спадом ~6 дБ/октаву (как «коричневый») — между гулким и звонким;
    # прежняя формула на таком спектре прилипала к нулю.
    rng = np.random.default_rng(4)
    brown = np.cumsum(rng.standard_normal(SR * 10))
    brown = brown - np.convolve(brown, np.ones(4800) / 4800, mode="same")  # убираем дрейф
    brown = (brown / np.abs(brown).max() * 0.5).astype(np.float32)
    brightness = run(brown)[0][-1].brightness
    assert 0.15 < brightness < 0.75, brightness
