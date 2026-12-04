import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from chromatica.palette import PRESETS, Palette
from chromatica.room import Space, Stage, unplaced
from chromatica.workshop.player import ShowPlayer
from chromatica.workshop.show import BeatMap, CompiledShow, instances, render_strip, to_led

RAINBOW = Palette.from_colors(PRESETS["Радуга"])
BEATS = [i * 0.5 for i in range(200)]  # 120 BPM с нуля: доля b — это b/2 секунд
MODEL = Path(__file__).resolve().parent.parent / "web" / "pages" / "workshop" / "model.js"
WHITE = [[0, ["#ffffff"]]]


def beam(**kw) -> dict:
    keys = {"pos": [[0, 0], [1, 1]], "size": [[0, {"led": 1}]], "soft": [[0, 0]], "color": WHITE, "light": [[0, 1]], **kw.pop("keys", {})}
    return {"id": "b", "at": 0, "length": 2, "sym": "none", "repeat": 1, "strength": 1, "keys": keys, **kw}


def group(*beams, start=0.0, length=None, **kw) -> dict:
    length = length if length is not None else max(b["at"] + b["length"] for b in beams)
    return {"id": "g", "type": "group", "lane": "objects", "start": start, "length": length, "beams": list(beams), "copies": None, **kw}


def lit(frame: np.ndarray) -> list[int]:
    return [int(i) for i in np.nonzero(frame.sum(axis=1) > 0.05)[0]]


def test_beat_map_interpolates_and_extrapolates():
    m = BeatMap([1.0, 1.5, 2.0])
    assert m.to_beat(1.25) == 0.5 and m.to_beat(0.5) == -1.0 and m.to_beat(3.0) == 4.0


def test_units_fraction_leds_and_from_end():
    assert to_led(0.5, "pos", 11) == 5 and to_led({"led": 1}, "pos", 11) == 0 and to_led({"led": -1}, "pos", 11) == 10
    assert to_led(0.5, "size", 10) == 5 and to_led({"led": 3}, "size", 10) == 3


def test_beam_runs_the_strip_in_its_own_time():
    clips = [group(beam())]
    assert lit(render_strip(clips, 11, 0.0, RAINBOW)) == [0]
    assert lit(render_strip(clips, 11, 1.0, RAINBOW)) == [5]  # середина жизни — середина ленты
    long = [group(beam(length=4))]
    assert lit(render_strip(long, 11, 2.0, RAINBOW)) == [5]  # вдвое длиннее — середина вдвое позже
    assert render_strip(clips, 11, 2.0, RAINBOW).max() == 0.0  # жизнь кончилась


def test_keys_with_ease_and_step():
    b = beam(keys={"pos": [[0, 0, "step"], [0.5, 1]]})
    assert lit(render_strip([group(b)], 11, 0.9, RAINBOW)) == [0]  # ступенька держит значение до следующего ключа
    assert lit(render_strip([group(b)], 11, 1.0, RAINBOW)) == [10]


def test_size_in_leds_is_exact_and_fraction_scales():
    fixed = beam(keys={"pos": [[0, 0.5]], "size": [[0, {"led": 3}]]})
    assert len(lit(render_strip([group(fixed)], 21, 0.5, RAINBOW))) == 3
    assert len(lit(render_strip([group(fixed)], 61, 0.5, RAINBOW))) == 3
    half = beam(keys={"pos": [[0, 0.5]], "size": [[0, 0.5]]})
    assert len(lit(render_strip([group(half)], 40, 0.5, RAINBOW))) in (20, 21)


def test_tail_is_behind_the_head():
    b = beam(keys={"pos": [[0, 0], [1, 1]], "tail": [[0, {"led": 5}]]})
    frame = render_strip([group(b)], 41, 1.0, RAINBOW).sum(axis=1)  # голова на 20, едет вправо
    assert frame[17] > 0.1 and frame[23] == 0.0
    back = beam(keys={"pos": [[0, 1], [1, 0]], "tail": [[0, {"led": 5}]]})
    frame = render_strip([group(back)], 41, 1.0, RAINBOW).sum(axis=1)
    assert frame[23] > 0.1 and frame[17] == 0.0


def test_symmetry():
    b = beam(keys={"pos": [[0, {"led": 2}]]})
    assert lit(render_strip([group({**b, "sym": "invert"})], 10, 0.5, RAINBOW)) == [8]
    assert lit(render_strip([group({**b, "sym": "mirror"})], 10, 0.5, RAINBOW)) == [1, 8]
    assert lit(render_strip([group({**b, "sym": "double"})], 10, 0.5, RAINBOW)) == [1, 6]
    assert lit(render_strip([group({**b, "sym": "double_mirror"})], 10, 0.5, RAINBOW)) == [1, 8]


def test_copies_every_beat_with_accel_and_ramp():
    g = group(beam(length=1), length=8, copies={"rule": "every", "every": 1, "ramp": [0.5, 1]})
    assert [i["at"] for i in instances(g)] == list(range(8))
    assert instances(g)[0]["strength"] == 0.5 and instances(g)[-1]["strength"] == 1
    fast = group(beam(length=1), length=8, copies={"rule": "every", "every": 1, "accel": 0.75})
    steps = np.diff([i["at"] for i in instances(fast)])
    assert len(steps) > 8 and steps[-1] < steps[0]
    hits = group(beam(length=1), start=4, length=8, copies={"rule": "kick", "times": [3, 5, 6.5, 13]})
    assert [i["at"] for i in instances(hits)] == [1, 2.5]


def test_grade_dims():
    g = group(beam(keys={"pos": [[0, 0.5]], "size": [[0, 1.0]]}), length=4)
    grade = {"type": "grade", "start": 0, "length": 4, "keys": {"bright": [[0, 0.5]]}}
    assert render_strip([g, grade], 10, 1, RAINBOW).max() == pytest.approx(0.5)


def test_show_renders_strip_by_key_and_player_roundtrip(tmp_path):
    data = {"version": 2, "strips": {"a": {"n": 11, "clips": [group(beam())]}}}
    show = CompiledShow(data, BEATS)
    space = Space(unplaced(11).astype(np.float32), Stage(), False, "other", "a")
    assert lit(show.render(0.5, space, RAINBOW)) == [5]  # 0.5 с — доля 1
    other = Space(unplaced(11).astype(np.float32), Stage(), False, "other", "b")
    assert show.render(0.5, other, RAINBOW).max() == 0.0
    player = ShowPlayer(tmp_path)
    player.save("abcdef12", data, BEATS)
    assert player.load("abcdef12")["strips"]["a"]["clips"][0]["id"] == "g"
    assert player.has_show("abcdef12")
    (tmp_path / "abcdef13.json").write_text(json.dumps({"version": 1, "clips": []}), encoding="utf-8")
    assert player.load("abcdef13") is None  # старые сцены не читаются


@pytest.mark.skipif(shutil.which("node") is None, reason="нужен Node, чтобы сверить с браузером")
def test_browser_model_draws_the_same_frames():
    """Шкала и редактор рисуют сцену в браузере (model.js) — кадры должны совпадать с лентами."""
    comet = beam(length=3, keys={"pos": [[0, 0.1, "out"], [0.6, {"led": -3}, "in"], [1, 0.2]], "size": [[0, {"led": 2}], [1, 0.2]],
                                 "soft": [[0, 0], [1, {"led": 3}]], "tail": [[0, 0.3]], "color": [[0, [0, "#ffffff"]], [1, [0.4, 0.6, "#ff0000"]]],
                                 "light": [[0, 0], [0.1, 1, "inout"], [1, 0.2]]})
    clips = [
        group(comet, beam(id="m", at=0.5, length=2, sym="mirror", repeat=2, keys={"pos": [[0, 0.5], [1, 1]], "size": [[0, 0.1]], "soft": [[0, 0.05]], "color": [[0, [0.3]]]})),
        group(beam(length=1, sym="double", keys={"size": [[0, {"led": 2}]], "tail": [[0, {"led": 4}]], "color": [[0, [0.7]]]}), start=1, length=6,
              copies={"rule": "every", "every": 1, "accel": 0.5, "hue": 0.1, "ramp": [0.4, 1], "alternate": True, "shift": {"led": 1}}),
        {"type": "grade", "start": 2, "length": 3, "keys": {"bright": [[0, 1], [1, 0.4]], "sat": [[0, 0.6]], "warm": [[0, 0.5]]}},
    ]
    n, beats = 37, [0.0, 0.3, 0.9, 1.45, 2.2, 3.1, 4.6, 6.2]
    script = (
        f"import({json.dumps(MODEL.as_uri())}).then((m) => {{"
        f" const clips = {json.dumps(clips)}, lut = {json.dumps(RAINBOW.lut.tolist())};"
        f" console.log(JSON.stringify({json.dumps(beats)}.map((b) => Array.from(m.renderFrame(clips, {n}, b, lut)))));"
        f"}});"
    )
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    frames = json.loads(out)
    for b, frame in zip(beats, frames):
        expected = render_strip(clips, n, b, RAINBOW)
        assert np.abs(np.array(frame).reshape(n, 3) - expected).max() < 1e-4, f"доля {b}"
