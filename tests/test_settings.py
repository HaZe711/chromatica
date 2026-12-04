from chromatica.settings import Settings


def test_settings_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(path)
    assert settings.get("master") == {}
    settings.update("master", {"brightness": 0.4})
    settings.update("master", {"other": 1})
    settings.set("strips", [{"host": "192.168.0.101"}])

    again = Settings(path)
    assert again.get("master") == {"brightness": 0.4, "other": 1}
    assert again.get("strips", []) == [{"host": "192.168.0.101"}]


def test_broken_file_is_ignored(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{oops", encoding="utf-8")
    assert Settings(path).data == {}
