from chromatica.analysis.clock import ClockState
from chromatica.analysis.features import Features
from chromatica.server import WEB_DIR, Screen, list_scenes
from chromatica.settings import Settings


def test_screen_changes_on_timer_and_on_new_section(tmp_path):
    screen = Screen(Settings(tmp_path / "settings.json"))
    screen.show("nebula")
    features = Features.silent(64)
    screen.mode = "timer"
    screen.interval = 0.0
    assert screen.tick(features) and screen.current != "nebula"
    screen.mode = "section"
    screen.tick(features.with_clock(ClockState(section=0)))
    screen.changed_at -= 100.0
    before = screen.current
    assert screen.tick(features.with_clock(ClockState(section=1))) and screen.current != before


def test_bundled_scenes_have_titles():
    scenes = {scene["name"]: scene["title"] for scene in list_scenes()}
    assert scenes["nebula"] == "Туманность"
    assert scenes["paint"] == "Краски"


def test_scene_without_title_uses_file_name(tmp_path):
    (tmp_path / "b.glsl").write_text("vec3 render(vec2 uv) { return vec3(0.0); }", encoding="utf-8")
    (tmp_path / "a.glsl").write_text("// title: Альфа\n// palette: Лава\n// palettes: Лава, Закат\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("не сцена", encoding="utf-8")
    assert list_scenes(tmp_path) == [
        {"name": "a", "title": "Альфа", "palette": "Лава", "palettes": ["Лава", "Закат"]},
        {"name": "b", "title": "b", "palette": "Радуга"},
    ]


def test_scene_files_define_render():
    for path in (WEB_DIR / "scenes").glob("*.glsl"):
        assert "vec3 render(vec2 uv)" in path.read_text(encoding="utf-8"), path.name


def test_hub_delivers_every_command_reply_under_frame_flood():
    import asyncio

    from chromatica.server import Hub

    class SlowSocket:
        def __init__(self):
            self.sent = []

        async def send_str(self, text):
            await asyncio.sleep(0.002)  # медленный клиент
            self.sent.append(text)

    async def scenario():
        hub = Hub()
        hub.loop = asyncio.get_running_loop()
        ws = SlowSocket()
        hub.add(ws)
        for i in range(200):
            hub.publish(f"frame {i}", slot="frame")
            if i % 20 == 0:
                hub.publish(f"reply {i}")
            await asyncio.sleep(0)
        await asyncio.sleep(0.3)
        hub.remove(ws)
        return ws.sent

    sent = asyncio.run(scenario())
    replies = [m for m in sent if m.startswith("reply")]
    frames = [m for m in sent if m.startswith("frame")]
    assert replies == [f"reply {i}" for i in range(0, 200, 20)]  # все и по порядку
    assert 0 < len(frames) < 200 and frames[-1] == "frame 199"   # кадры прорежены, последний дошёл
