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


def test_scene_palettes_are_parsed(tmp_path):
    (tmp_path / "c.glsl").write_text(
        "// palette: Ночь\n"
        "// scene-palette: Ночь = #000000, #ff0000, #00ff00, #0000ff, #ffffff, #808080\n"
        "// scene-palette: Мало = #000000, #ffffff\n",
        encoding="utf-8",
    )
    [entry] = list_scenes(tmp_path)
    assert entry["palette"] == "Ночь"
    assert list(entry["own_palettes"]) == ["Ночь"]
    assert entry["own_palettes"]["Ночь"][1] == [1.0, 0.0, 0.0]
    assert entry["own_palettes"]["Ночь"][5] == [0.502, 0.502, 0.502]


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


def test_parse_scene_params_and_cli_lan_args():
    from chromatica.__main__ import parse_args
    from chromatica.server import parse_scene_params

    src = (
        "// param: speed = 1.0 [0, 2.5] Скорость полёта\n"
        "// param: edge = 1.0 [0, 2.0] Свечение auto=energy:0.5..1.5\n"
    )
    params = parse_scene_params(src)
    assert len(params) == 2
    assert params[0] == {"name": "speed", "value": 1.0, "min": 0.0, "max": 2.5, "label": "Скорость полёта"}
    assert params[1]["auto"] == {"source": "energy", "invert": False, "from": 0.5, "to": 1.5}

    args_local = parse_args([])
    assert args_local.lan is False and args_local.host is None
    args_lan = parse_args(["--lan", "--port", "9000"])
    assert args_lan.lan is True and args_lan.port == 9000


def test_remote_route_and_scene_params_ws_sync(tmp_path):
    import asyncio
    from aiohttp.test_utils import TestClient, TestServer
    from chromatica.engine import Engine, SilentSource
    from chromatica.palette import PaletteManager
    from chromatica.server import Hub, Services, create_app, palette_state_message

    async def scenario():
        settings = Settings(tmp_path / "settings.json")
        engine = Engine(SilentSource())
        hub = Hub()
        palettes = PaletteManager(settings.palette, on_change=lambda _p: hub.publish(palette_state_message(palettes)))
        info = {"device": "test", "sample_rate": 48000, "lan_enabled": True}
        app = create_app(Services(engine, palettes, hub, settings, info, fps=60.0))
        async with TestClient(TestServer(app)) as client:
            resp = await client.get("/remote")
            assert resp.status == 200
            body = await resp.text()
            assert "Chromatica · Пульт" in body

            ws1 = await client.ws_connect("/ws")
            ws2 = await client.ws_connect("/ws")
            # Пропускаем стартовый пакет hello/palette/screen/params/clients
            for ws in (ws1, ws2):
                for _ in range(5):
                    await ws.receive_json(timeout=2.0)

            await ws1.send_json({"type": "scene_params", "scene": "ether", "values": {"edge": 1.75}})
            got = None
            for _ in range(10):
                msg = await ws2.receive_json(timeout=2.0)
                if msg.get("type") == "scene_params":
                    got = msg
                    break
            assert got is not None and got["scene"] == "ether" and got["values"]["edge"] == 1.75
            assert settings.get("scene_params")["ether"]["values"]["edge"] == 1.75

            await ws1.send_json({"type": "scene_params_reset", "scene": "ether"})
            reset_msg = None
            for _ in range(10):
                msg = await ws2.receive_json(timeout=2.0)
                if msg.get("type") == "scene_params" and msg.get("reset"):
                    reset_msg = msg
                    break
            assert reset_msg is not None and reset_msg["values"] == {}

            await ws1.send_json({"type": "palette_colorscript", "enabled": False, "sensitivity": 0.8, "dwell": 10, "contrast": 0.9})
            cs_msg = None
            for _ in range(10):
                msg = await ws2.receive_json(timeout=2.0)
                if msg.get("type") == "palette_state" and msg.get("colorscript") is False:
                    cs_msg = msg
                    break
            assert cs_msg is not None and palettes.colorscript is False
            assert cs_msg["cs_sensitivity"] == 0.8 and cs_msg["cs_dwell"] == 10.0 and cs_msg["cs_contrast"] == 0.9

            await ws1.send_json({"type": "palette_select", "name": "__free__"})
            await ws1.send_json({"type": "palette_regenerate"})
            free_msg = None
            for _ in range(15):
                msg = await ws2.receive_json(timeout=2.0)
                if msg.get("type") == "palette_state" and msg.get("mode") == "__free__" and msg.get("free_reason") == "новая вариация":
                    free_msg = msg
                    break
            assert free_msg is not None and len(free_msg["colors"]) == 6

            await ws1.close()
            await ws2.close()

    asyncio.run(scenario())


def test_build_urls_hosts():
    from chromatica.__main__ import build_urls

    local = build_urls("127.0.0.1", 8762)
    assert local["lan_enabled"] is False and local["lan_url"] is None
    assert local["remote_url"] == "http://127.0.0.1:8762/remote"

    lan = build_urls("0.0.0.0", 8762, lan_ip="192.168.1.5")
    assert lan["lan_url"] == "http://192.168.1.5:8762/" and lan["tv_url"] == "http://192.168.1.5:8762/?tv=1"

    v6_any = build_urls("::", 8762, lan_ip="fe80::1")
    assert v6_any["lan_url"] == "http://[fe80::1]:8762/"
    v6 = build_urls("2001:db8::7", 9000)
    assert v6["remote_url"] == "http://[2001:db8::7]:9000/remote"


def test_clamp_and_load_scene_params():
    import pytest
    from chromatica.server import clamp_param_value, load_scene_params

    spec = {"min": 0.0, "max": 2.0}
    assert clamp_param_value(5.0, spec) == 2.0
    assert clamp_param_value(-1.0, spec) == 0.0
    assert clamp_param_value(7.0, None) == 7.0
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            clamp_param_value(bad, spec)

    loaded = load_scene_params({
        "a": {"values": {"x": 1, "y": "nan", "z": "oops", "w": None}, "auto": {"x": 1}},
        "b": "garbage",
    })
    assert loaded == {"a": {"values": {"x": 1.0}, "auto": {"x": True}}}
    assert load_scene_params(None) == {}


def test_scene_params_validation_and_screen_count(tmp_path):
    import asyncio
    import json
    from aiohttp.test_utils import TestClient, TestServer
    from chromatica.engine import Engine, SilentSource
    from chromatica.palette import PaletteManager
    from chromatica.server import Hub, Services, create_app, list_scenes

    scene = next(s for s in list_scenes() if s.get("params"))
    param = scene["params"][0]

    async def next_of(ws, kind):
        for _ in range(20):
            msg = await ws.receive_json(timeout=2.0)
            if msg.get("type") == kind:
                return msg
        raise AssertionError(kind)

    async def scenario():
        settings = Settings(tmp_path / "settings.json")
        hub = Hub()
        app = create_app(Services(Engine(SilentSource()), PaletteManager(settings.palette), hub, settings, {}, fps=60.0))
        async with TestClient(TestServer(app)) as client:
            screen_ws = await client.ws_connect("/ws")
            assert (await next_of(screen_ws, "clients"))["count"] == 1
            remote_ws = await client.ws_connect("/ws?role=remote")
            assert (await next_of(remote_ws, "clients"))["count"] == 1  # пульт — не экран

            # Значение за пределами диапазона прижимается к max
            await remote_ws.send_json({"type": "scene_params", "scene": scene["name"],
                                       "values": {param["name"]: param["max"] + 100}})
            msg = await next_of(screen_ws, "scene_params")
            assert msg["values"][param["name"]] == param["max"]

            # NaN отвергается целиком: ни одно значение команды не применяется
            await remote_ws.send_str(json.dumps({"type": "scene_params", "scene": scene["name"],
                                                 "values": {"other": 1.0, param["name"]: float("nan")}}))
            await remote_ws.send_json({"type": "scene_params", "scene": scene["name"], "values": {}})
            msg = await next_of(screen_ws, "scene_params")
            assert "other" not in msg["values"] and msg["values"][param["name"]] == param["max"]
            assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))  # валидный JSON

            await remote_ws.close()
            await screen_ws.close()

    asyncio.run(scenario())


def test_ws_taste_react_dislike_option_b_and_undo(tmp_path):
    """WebSocket: ♡/👎 меняют палитру при выключенной автосмене, сцену при включённой, и откатываются через taste_undo."""
    import asyncio
    from aiohttp.test_utils import TestClient, TestServer
    from chromatica.analysis.features import Features
    from chromatica.engine import Engine, SilentSource
    from chromatica.palette import FREE, PaletteManager
    from chromatica.server import Hub, Services, create_app, list_scenes

    async def next_of(ws, kind):
        for _ in range(30):
            msg = await ws.receive_json(timeout=2.0)
            if msg.get("type") == kind:
                return msg
        raise AssertionError(kind)

    async def scenario():
        settings = Settings(tmp_path / "settings.json")
        hub = Hub()
        palettes = PaletteManager(settings.palette)
        app = create_app(Services(Engine(SilentSource()), palettes, hub, settings, {}, fps=60.0))
        scenes = list_scenes()
        first_scene = scenes[0]["name"]

        async with TestClient(TestServer(app)) as client:
            ws = await client.ws_connect("/ws")
            await next_of(ws, "screen")
            await ws.send_json({"type": "screen_scene", "name": first_scene})
            await next_of(ws, "screen")
            await ws.send_json({"type": "palette_select", "name": FREE})

            # Прогреваем 3 секунды звука в менеджере, чтобы taste_react имел историю.
            f = Features.silent(64)
            f.level = 0.6
            f.energy = 0.4
            f.brightness = 0.5
            for _ in range(90):
                palettes.update(f, 1 / 30)

            # 1. Автосмена выключена: 👎 меняет палитру, оставляя сцену; undo откатывает.
            before_cols = palettes.base_colors().copy()
            await ws.send_json({"type": "taste_react", "sign": -1})
            fb = await next_of(ws, "taste_feedback")
            assert fb["ok"] and fb["can_undo"] and fb["sign"] == -1
            assert not (palettes.base_colors() == before_cols).all()

            await ws.send_json({"type": "taste_undo", "id": fb["undo_id"]})
            fb_undo = await next_of(ws, "taste_feedback")
            assert fb_undo["ok"] and not fb_undo["can_undo"]
            assert palettes.taste_examples == []

            # 2. Автосмена включена (Вариант Б): 👎 сразу переключает сцену, а undo возвращает прошлую сцену!
            await ws.send_json({"type": "screen_auto", "mode": "timer"})
            await next_of(ws, "screen")
            await ws.send_json({"type": "taste_react", "sign": -1})
            scr_next = await next_of(ws, "screen")
            fb_scene = await next_of(ws, "taste_feedback")
            assert fb_scene["ok"] and fb_scene["can_undo"]
            assert scr_next["current"] != first_scene
            assert palettes.taste_examples[-1]["scene_auto"] is True

            await ws.send_json({"type": "taste_undo", "id": fb_scene["undo_id"]})
            scr_back = await next_of(ws, "screen")
            assert scr_back["current"] == first_scene
            assert palettes.taste_examples == []

            await ws.close()

    asyncio.run(scenario())

