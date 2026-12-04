import numpy as np

from chromatica.server import Screen
from chromatica.settings import Settings
from chromatica.analysis.features import Features
from chromatica.analysis.clock import ClockState
from chromatica.tracks import TrackPlayback, _label_segments, _segments, parse_name


def test_parse_name():
    assert parse_name("Teddy_Swims_-_Bad_Dreams_79149343") == ("Teddy Swims", "Bad Dreams")
    assert parse_name("Просто трек") == ("", "Просто трек")


def test_segments_and_labels_find_repeats():
    rng = np.random.default_rng(1)
    a, b = rng.standard_normal((2, 20, 1))  # две «части»: такты внутри части похожи между собой
    blocks = [np.repeat(part, 8, axis=1) for part in (a, b, a, b)]
    features = np.concatenate(blocks, axis=1) + rng.standard_normal((20, 32)) * 0.3
    features /= np.linalg.norm(features, axis=0, keepdims=True)
    segments = _segments(features)
    assert [s for s, _ in segments] == [0, 8, 16, 24]
    assert _label_segments(features, segments) == [0, 1, 0, 1]


def test_playback_clock_follows_beat_grid():
    beats = list(np.arange(0.0, 20.0, 0.5))  # 120 BPM
    analysis = {
        "beats": beats, "downbeats": beats[1::4], "downbeat_offset": 1, "tempo": 120.0,
        "sections": [{"start": 0.0, "label": 0}, {"start": 8.5, "label": 1}],
    }
    playback = TrackPlayback("t", analysis)
    assert playback.clock_state() is None  # не играет
    playback.update(9.75, True)
    state = playback.clock_state()
    assert state.source == "track" and abs(state.bpm - 120.0) < 0.5
    assert state.beat == 19 and abs(state.phase - 0.5) < 0.05
    assert state.bar_beat == (19 - 1) % 4 and state.section == 1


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


def test_library_reads_several_folders_and_keeps_ids(tmp_path):
    import hashlib

    from chromatica.tracks import TrackLibrary

    main, extra = tmp_path / "Music", tmp_path / "Other"
    (main / "NEW").mkdir(parents=True)
    extra.mkdir()
    (main / "NEW" / "A_-_One.mp3").write_bytes(b"x")
    (extra / "B_-_Two.flac").write_bytes(b"x")
    (extra / "cover.jpg").write_bytes(b"x")
    library = TrackLibrary(main, cache_dir=tmp_path / "cache")
    library.scan()
    old_id = hashlib.sha1("NEW/A_-_One.mp3".encode("utf-8")).hexdigest()[:12]
    assert list(library.tracks) == [old_id]  # у основной папки id как раньше: разметка и сцены не теряются
    assert library.add_folder(extra) and not library.add_folder(extra)
    by_title = {t["title"]: t for t in library.listing()}
    assert set(by_title) == {"One", "Two"} and by_title["Two"]["root"] == "Other" and by_title["One"]["folder"] == "NEW"
    library.remove_folder(extra)
    assert [t["title"] for t in library.listing()] == ["One"]


def test_folder_browser_and_upload(tmp_path):
    import asyncio

    from aiohttp import FormData
    from aiohttp.test_utils import TestClient, TestServer

    from chromatica.server import create_app, list_folders
    from chromatica.tracks import TrackLibrary

    (tmp_path / "Music" / "Sub").mkdir(parents=True)
    (tmp_path / "Music" / "Sub" / "x.mp3").write_bytes(b"x")
    listing = list_folders(str(tmp_path / "Music"))
    assert listing["dirs"] == [{"name": "Sub", "path": str(tmp_path / "Music" / "Sub"), "audio": 1}]
    assert listing["parent"] == str(tmp_path)

    library = TrackLibrary(tmp_path / "Music", cache_dir=tmp_path / "cache")
    library.scan()
    library.request = lambda track_id: None  # разбор настоящего файла здесь не нужен

    class Services:
        renderer = hub = engine = devices = None

    Services.library, Services.settings = library, Settings(tmp_path / "settings.json")

    async def scenario():
        app = create_app(Services)
        app.on_startup.clear()  # рендер, ленты и таймеры здесь не нужны
        app.on_cleanup.clear()
        client = TestClient(TestServer(app))
        await client.start_server()
        form = FormData()
        form.add_field("file", b"audio", filename="New_-_Song.mp3")
        form.add_field("file", b"text", filename="notes.txt")
        response = await client.post("/api/tracks/upload", data=form)
        result = await response.json()
        await client.close()
        return result

    result = asyncio.run(scenario())
    assert result["skipped"] == ["notes.txt"] and len(result["added"]) == 1
    assert (tmp_path / "Music" / "Добавленные" / "New_-_Song.mp3").read_bytes() == b"audio"
