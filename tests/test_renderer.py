import time
from types import SimpleNamespace

import numpy as np

from chromatica.analysis.features import Features
from chromatica.devices import Device
from chromatica.renderer import Renderer


class CountingOutput:
    def __init__(self):
        self.frames: list[bytes] = []

    def send(self, rgb: bytes) -> None:
        self.frames.append(rgb)


def test_each_device_gets_its_own_length_and_rate():
    slow, fast = CountingOutput(), CountingOutput()
    devices = [Device("esp8266", 450, 25.0, slow), Device("esp32", 109, 60.0, fast)]
    previews = []
    engine = SimpleNamespace(features=Features.silent(64))
    renderer = Renderer(engine, devices, "scroll", on_frame=lambda f, p, fps: previews.append(p))

    renderer.start()
    time.sleep(1.0)
    renderer.stop()

    assert 20 <= len(slow.frames) <= 30, len(slow.frames)
    assert 50 <= len(fast.frames) <= 65, len(fast.frames)
    assert {len(frame) for frame in slow.frames} == {450 * 3}
    assert {len(frame) for frame in fast.frames} == {109 * 3}
    assert [len(p) for p in previews[-1]] == [450 * 3, 109 * 3]


def test_device_brightness_and_release():
    dimmed, released = CountingOutput(), CountingOutput()
    devices = [
        Device("dimmed", 10, 60.0, dimmed, brightness=0.5),
        Device("released", 10, 60.0, released, enabled=False),
    ]
    engine = SimpleNamespace(features=Features.silent(64))
    renderer = Renderer(engine, devices, "energy", gamma=1.0)
    devices[0].effect.render = lambda f, dt, palette: np.ones((10, 3), np.float32)

    renderer.start()
    time.sleep(0.3)
    renderer.stop()

    assert dimmed.frames and set(dimmed.frames[-1]) == {128}
    assert released.frames == []


def test_effects_can_differ_per_device():
    devices = [Device("a", 10, 60.0), Device("b", 10, 60.0)]
    renderer = Renderer(SimpleNamespace(features=Features.silent(64)), devices, "scroll")
    assert renderer.effect_name == "scroll"
    devices[1].set_effect("spectrum")
    assert renderer.effect_name == ""
    renderer.set_effect("energy")
    assert [d.effect_name for d in devices] == ["energy", "energy"]


def test_preview_only_keeps_frames_off_the_strips():
    """«Только на экране»: превью считается, на ленту не уходит; «Мигнуть» — всё равно уходит."""
    output = CountingOutput()
    device = Device("strip", 10, 60.0, output)
    previews = []
    engine = SimpleNamespace(features=Features.silent(64))
    renderer = Renderer(engine, [device], "scroll", on_frame=lambda f, p, fps: previews.append(p))
    renderer.preview_only = True
    renderer.start()
    time.sleep(0.3)
    assert not output.frames and previews
    device.identify_until = time.perf_counter() + 0.3
    time.sleep(0.2)
    renderer.stop()
    assert output.frames
