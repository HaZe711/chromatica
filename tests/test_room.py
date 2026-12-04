import numpy as np
import pytest

import chromatica.devices as devices
from chromatica.analysis.features import Features
from chromatica.devices import Device, DeviceManager
from chromatica.effects.space import RoomPulse
from chromatica.palette import PRESETS, Palette
from chromatica.renderer import place
from chromatica.room import Placement, Room, make_stage
from chromatica.settings import Settings

INFO = {"name": "Полка", "leds": {"count": 30}, "arch": "esp32", "ver": "0.15.0", "mac": "A8032AB4C3D2"}


def test_line_goes_from_start_to_end():
    p = Placement(start=(-1.0, 2.0, 0.0), end=(1.0, 2.0, 0.0)).positions(5)
    assert p[:, 0].tolist() == [-1.0, -0.5, 0.0, 0.5, 1.0] and np.all(p[:, 1] == 2.0)


@pytest.mark.parametrize("clockwise, second_x", [(True, -1), (False, 1)])
def test_frame_starts_at_corner_and_follows_direction(clockwise, second_x):
    frame = Placement(shape="frame", center=(0.0, 1.0, 0.1), width=0.6, height=0.4, corner="bottom_center", clockwise=clockwise)
    p = frame.positions(40)
    assert abs(p[0, 0]) < 0.05 and abs(p[0, 1] - 0.8) < 1e-9 and np.all(p[:, 2] == 0.1)  # середина низа
    assert np.sign(p[3, 0]) == second_x  # по часовой (вид спереди) от низа — влево
    assert np.allclose(p.min(axis=0)[:2], [-0.3, 0.8], atol=0.05) and np.allclose(p.max(axis=0)[:2], [0.3, 1.2], atol=0.05)


def test_effect_pixels_land_where_their_positions_say():
    """Эффект рисует по месту: после разворота и сдвига пиксель приходит
    на тот светодиод, чьё место ему сообщили."""
    device = Device("a", 7, 60.0, placement=Placement(start=(0.0, 0.0, 0.0), end=(6.0, 0.0, 0.0)))
    device.shift, device.reverse = 3, True
    pixels = np.repeat(device.space.positions[:, :1], 3, axis=1)  # пиксель = его x
    assert place(pixels, device, 0.0)[:, 0].tolist() == device.layout()[:, 0].tolist()


def test_placement_and_room_survive_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(devices, "probe_wled", lambda host, timeout=2.0, quiet=False: INFO)
    settings = Settings(tmp_path / "settings.json")
    m = DeviceManager(settings, "scroll")
    m.load([("10.0.0.2", None)])
    m.strips[0].placement = Placement(shape="frame", role="screen", center=(0.2, 1.0, 0.0))
    m.set_room({"right": 3.0})
    again = DeviceManager(Settings(tmp_path / "settings.json"), "scroll")
    strip = again.load()[0]
    assert strip.placement == m.strips[0].placement and again.room.right == 3.0
    assert np.allclose(strip.stage.focus, [0.2, 1.0, 0.0])  # фокус — центр ленты у экрана


def test_stage_reach_is_farthest_led():
    screen = Placement(shape="frame", role="screen", center=(0.0, 1.0, 0.0))
    high = Placement(start=(-2.0, 3.0, 0.0), end=(2.0, 3.0, 0.0))
    stage = make_stage(Room(), [(screen, screen.positions(20)), (high, high.positions(50))])
    assert abs(stage.reach - np.hypot(2.0, 2.0)) < 1e-6


def test_pulse_travels_from_screen_outward():
    near = Device("near", 10, 60.0, placement=Placement(role="screen", shape="frame", center=(0.0, 1.0, 0.0), width=0.2, height=0.2))
    far = Device("far", 10, 60.0, placement=Placement(start=(-3.0, 1.0, 3.0), end=(3.0, 1.0, 3.0)))
    stage = make_stage(Room(), [(d.placement, d.layout()) for d in (near, far)])
    for d in (near, far):
        d.stage = stage
        d.effect = RoomPulse(10)
    palette = Palette.from_colors(PRESETS["Радуга"])
    peaks = {"near": [], "far": []}
    for i in range(60):  # 120 BPM по умолчанию: полторы доли — 0.75 с
        f = Features(i / 60, np.zeros(64, np.float32), 0.5, 0.5, 0.5, 0.5, 0.5, 1.0, 1, 1)
        for d in (near, far):
            peaks[d.name].append(d.render(f, 1 / 60, palette).max())
    assert int(np.argmax(peaks["near"])) < int(np.argmax(peaks["far"]))
