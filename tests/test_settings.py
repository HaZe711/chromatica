from chromatica.settings import Settings


def test_settings_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(path)
    assert settings.device("192.168.0.101") == {}
    settings.update_device("192.168.0.101", {"effect": "spectrum", "brightness": 0.4})
    settings.update_device("192.168.0.101", {"enabled": False})

    assert Settings(path).device("192.168.0.101") == {"effect": "spectrum", "brightness": 0.4, "enabled": False}


def test_broken_file_is_ignored(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{oops", encoding="utf-8")
    assert Settings(path).devices == {}
