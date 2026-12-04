import numpy as np

import chromatica.devices as devices
from chromatica.devices import Device, DeviceManager
from chromatica.renderer import place
from chromatica.settings import Settings

INFO = {"name": "Полка", "leds": {"count": 120}, "arch": "esp32", "ver": "0.15.0", "mac": "A8032AB4C3D2"}


def manager(tmp_path, monkeypatch, online: dict[str, dict]):
    monkeypatch.setattr(devices, "probe_wled", lambda host, timeout=2.0, quiet=False: online.get(host))
    settings = Settings(tmp_path / "settings.json")
    return settings, DeviceManager(settings, "scroll", preview_leds=30)


def test_old_settings_are_migrated_and_offline_strips_kept(tmp_path, monkeypatch):
    settings, m = manager(tmp_path, monkeypatch, {"10.0.0.2": INFO})
    settings.data["devices"] = {"10.0.0.2": {"effect": "spectrum", "brightness": 0.5}, "10.0.0.3": {"effect": "drift"}}
    strips = m.load()
    assert [d.host for d in strips] == ["10.0.0.2", "10.0.0.3"]
    online, offline = strips
    assert (online.mac, online.n_leds, online.fps, online.effect_name, online.brightness) == ("a8032ab4c3d2", 120, 60.0, "spectrum", 0.5)
    assert not offline.online and offline.effect_name == "drift"  # не ответила — но не пропала
    assert "devices" not in settings.data
    assert [r["host"] for r in Settings(tmp_path / "settings.json").get("strips", [])] == ["10.0.0.2", "10.0.0.3"]


def test_preview_when_no_strips_and_add_remove(tmp_path, monkeypatch):
    settings, m = manager(tmp_path, monkeypatch, {"10.0.0.2": INFO})
    assert [d.key for d in m.load()] == ["preview"]
    ok, _ = m.add("10.0.0.2")
    assert ok and [d.key for d in m.devices] == ["a8032ab4c3d2"]
    assert m.add("10.0.0.2")[0] is False  # дважды не добавляется
    assert m.add("10.0.0.9")[0] is False  # не отвечает
    m.remove("a8032ab4c3d2")
    assert [d.key for d in m.devices] == ["preview"]


def test_strip_moves_to_new_address_by_mac(tmp_path, monkeypatch):
    settings, m = manager(tmp_path, monkeypatch, {"10.0.0.2": INFO})
    m.load([("10.0.0.2", None)])
    strip = m.strips[0]
    strip.online = False
    assert m._rehome([{**INFO, "host": "10.0.0.7"}])
    assert strip.host == "10.0.0.7" and strip.output.address[0] == "10.0.0.7" and strip.online


def test_place_reverses_shifts_and_identifies():
    device = Device("a", 4, 60.0)
    pixels = np.arange(12, dtype=np.float32).reshape(4, 3)
    assert place(pixels, device, 0.0)[:, 0].tolist() == [0, 3, 6, 9]
    device.shift = 1
    device.reverse = True
    assert place(pixels, device, 0.0)[:, 0].tolist() == [6, 3, 0, 9]
    device.identify_until = 10.0
    assert set(place(pixels, device, 9.9).ravel()) <= {0.0, 1.0}
