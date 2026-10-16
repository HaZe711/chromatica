from chromatica.server import WEB_DIR, list_scenes


def test_bundled_scenes_have_titles():
    scenes = {scene["name"]: scene["title"] for scene in list_scenes()}
    assert scenes["nebula"] == "Туманность"
    assert scenes["plasma"] == "Плазма"


def test_scene_without_title_uses_file_name(tmp_path):
    (tmp_path / "b.glsl").write_text("vec3 render(vec2 uv) { return vec3(0.0); }", encoding="utf-8")
    (tmp_path / "a.glsl").write_text("// title: Альфа\n// palette: Лава\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("не сцена", encoding="utf-8")
    assert list_scenes(tmp_path) == [
        {"name": "a", "title": "Альфа", "palette": "Лава"},
        {"name": "b", "title": "b", "palette": "Радуга"},
    ]


def test_scene_files_define_render():
    for path in (WEB_DIR / "scenes").glob("*.glsl"):
        assert "vec3 render(vec2 uv)" in path.read_text(encoding="utf-8"), path.name
