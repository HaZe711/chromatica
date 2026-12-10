"""Веб-сервер визуализатора: отдаёт экран, сцены и картинки, принимает команды
и транслирует признаки звука, палитру и смену сцен по WebSocket."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from aiohttp import WSMsgType, web

from chromatica.analysis.features import Features
from chromatica.engine import Engine
from chromatica.images import add_image_routes
from chromatica.palette import DEFAULT_PRESET, Palette, PaletteManager, parse_adapt, parse_free_palette
from chromatica.settings import Settings

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
SCREEN_MODES = ("off", "timer", "section")
MIN_SCENE_TIME = 20.0  # в режиме «на смене части» сцена держится не меньше

log = logging.getLogger(__name__)
SCREEN_TIMER_KEY = web.AppKey("screen_timer", asyncio.Task)


class _Client:
    """Очередь отправки одного клиента: служебные сообщения доставляются все и
    по порядку, а для «потоковых» (кадры, палитра) хранится только последнее."""

    def __init__(self, ws: web.WebSocketResponse):
        self.ws = ws
        self.queue: deque[str] = deque()
        self.latest: dict[str, str] = {}
        self.wake = asyncio.Event()
        self.task = asyncio.ensure_future(self._run())

    def put(self, text: str, slot: str | None) -> None:
        if slot is None:
            self.queue.append(text)
        else:
            self.latest[slot] = text  # устаревшее значение просто заменяется
        self.wake.set()

    async def _run(self) -> None:
        try:
            while True:
                await self.wake.wait()
                self.wake.clear()
                while self.queue or self.latest:
                    if self.queue:
                        text = self.queue.popleft()
                    else:
                        _, text = self.latest.popitem()
                    await self.ws.send_str(text)
        except (ConnectionError, RuntimeError):
            pass  # клиент ушёл


class Hub:
    """Рассылает сообщения всем клиентам; publish можно звать из любого потока.

    slot=None — сообщение доставляется обязательно (ответы на команды, состояние);
    slot="frame" и т. п. — потоковое: медленный клиент получит только самое свежее,
    а не очередь устаревших кадров.
    """

    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: dict[web.WebSocketResponse, _Client] = {}

    def add(self, ws: web.WebSocketResponse) -> None:
        self.clients[ws] = _Client(ws)

    def remove(self, ws: web.WebSocketResponse) -> None:
        client = self.clients.pop(ws, None)
        if client is not None:
            client.task.cancel()

    def publish(self, text: str, slot: str | None = None) -> None:
        if self.loop is not None and self.clients:
            self.loop.call_soon_threadsafe(self._fan_out, text, slot)

    def send(self, message: dict, slot: str | None = None) -> None:
        self.publish(json.dumps(message, ensure_ascii=False), slot)

    def _fan_out(self, text: str, slot: str | None) -> None:
        for client in list(self.clients.values()):
            client.put(text, slot)


PARAM_RE = re.compile(
    r"^//\s*param\s*:\s*(\w+)\s*=\s*([-\d.]+)\s*\[\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]\s*(.+?)\s*$",
    re.MULTILINE,
)
AUTO_RE = re.compile(r"\s+auto=(-?)(\w+)(?::([-\d.]+)\.\.([-\d.]+))?\s*$")


def parse_scene_params(source: str) -> list[dict]:
    """Разбирает строки `// param: name = val [min, max] Подпись [auto=...]` из .glsl."""
    params: list[dict] = []
    for m in PARAM_RE.finditer(source):
        label = m.group(5)
        auto = None
        am = AUTO_RE.search(label)
        if am:
            label = label[: am.start()].strip()
            auto = {
                "source": am.group(2),
                "invert": am.group(1) == "-",
                "from": float(am.group(3)) if am.group(3) is not None else float(m.group(3)),
                "to": float(am.group(4)) if am.group(4) is not None else float(m.group(4)),
            }
        entry: dict = {
            "name": m.group(1),
            "value": float(m.group(2)),
            "min": float(m.group(3)),
            "max": float(m.group(4)),
            "label": label,
        }
        if auto is not None:
            entry["auto"] = auto
        params.append(entry)
    return params


def clamp_param_value(value: float, spec: dict | None) -> float:
    """Проверяет значение параметра сцены: только конечные числа, в пределах [min, max]."""
    if not math.isfinite(value):
        raise ValueError(f"недопустимое значение параметра: {value}")
    if spec is not None:
        value = min(max(value, spec["min"]), spec["max"])
    return value


def load_scene_params(raw: object) -> dict[str, dict]:
    """Читает сохранённые параметры сцен, отбрасывая битые записи."""
    result: dict[str, dict] = {}
    if not isinstance(raw, dict):
        return result
    for scene, entry in raw.items():
        if not isinstance(entry, dict):
            continue
        values: dict[str, float] = {}
        raw_values = entry.get("values")
        for name, value in (raw_values.items() if isinstance(raw_values, dict) else []):
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(number):
                values[str(name)] = number
        raw_auto = entry.get("auto")
        auto = {str(k): bool(v) for k, v in (raw_auto.items() if isinstance(raw_auto, dict) else [])}
        result[str(scene)] = {"values": values, "auto": auto}
    return result


SCENE_PALETTE_RE = re.compile(r"^//\s*scene-palette\s*:\s*(.+?)\s*=\s*(.+)$", re.MULTILINE)
HEX_RE = re.compile(r"#([0-9a-fA-F]{6})\b")


def parse_scene_palettes(source: str) -> dict[str, list[list[float]]]:
    """Палитры сцены: `// scene-palette: Имя = #rrggbb × 6`. Строки с другим числом цветов пропускаются."""
    result = {}
    for match in SCENE_PALETTE_RE.finditer(source):
        colors = [[int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)] for h in HEX_RE.findall(match.group(2))]
        if len(colors) == 6:
            result[match.group(1).strip()[:40]] = [[round(c, 4) for c in rgb] for rgb in colors]
    return result


def list_scenes(scenes_dir: Path = WEB_DIR / "scenes") -> list[dict]:
    """Шейдерные сцены: каждый .glsl в web/scenes.

    Название берётся из `// title: ...`, родная палитра — из `// palette: ...`,
    необязательный список подходящих палитр — из `// palettes: ...`, палитры,
    которые есть только у этой сцены, — из строк
    `// scene-palette: Имя = #rrggbb, #rrggbb, #rrggbb, #rrggbb, #rrggbb, #rrggbb`,
    сила подстройки палитры под музыку — из `// adapt: 0.6` или
    `// adapt: light=1, warmth=0, saturation=0.7`.
    """
    result = []
    for path in sorted(scenes_dir.glob("*.glsl")):
        try:
            source = path.read_text(encoding="utf-8")
        except OSError:
            continue
        title = re.search(r"^//\s*title\s*:\s*(.+)$", source, re.MULTILINE)
        palette = re.search(r"^//\s*palette\s*:\s*(.+)$", source, re.MULTILINE)
        palettes_line = re.search(r"^//\s*palettes\s*:\s*(.+)$", source, re.MULTILINE)
        params = parse_scene_params(source)
        entry: dict = {
            "name": path.stem,
            "title": title.group(1).strip() if title else path.stem,
            "palette": palette.group(1).strip() if palette else DEFAULT_PRESET,
        }
        if palettes_line:
            entry["palettes"] = [p.strip() for p in palettes_line.group(1).split(",") if p.strip()]
        own = parse_scene_palettes(source)
        if own:
            entry["own_palettes"] = own
        adapt_line = re.search(r"^//\s*adapt\s*:\s*(.+)$", source, re.MULTILINE)
        if adapt_line:
            entry["adapt"] = parse_adapt(adapt_line.group(1))
        free_line = re.search(r"^//\s*free-palette\s*:\s*(.+)$", source, re.MULTILINE)
        if free_line:
            free_spec = parse_free_palette(free_line.group(1))
            if free_spec:
                entry["free_palette"] = free_spec
        if params:
            entry["params"] = params
        result.append(entry)
    return result


def palette_message(palette: Palette) -> str:
    return json.dumps({"type": "palette", **palette.to_dict()})


def palette_state_message(palettes: PaletteManager) -> str:
    return json.dumps({"type": "palette_state", **palettes.state()}, ensure_ascii=False)


def frame_message(features: Features, fps: float) -> str:
    return json.dumps(
        {
            "type": "frame",
            "features": features.to_dict(),
            "fps": round(fps, 1),
        }
    )


class Screen:
    """Что показывают экраны визуализации и когда сцена меняется сама."""

    def __init__(self, settings: Settings):
        self.settings = settings
        saved = settings.get("screen")
        self.current: str | None = saved.get("current")
        self.mode = saved.get("mode") if saved.get("mode") in SCREEN_MODES else "off"
        self.interval = float(saved.get("interval", 120.0))
        self.changed_at = time.monotonic()
        self.section: tuple[str, int] | None = None

    def state(self) -> dict:
        return {"type": "screen", "current": self.current, "mode": self.mode, "interval": self.interval, "scenes": list_scenes()}

    def save(self) -> None:
        self.settings.set("screen", {"current": self.current, "mode": self.mode, "interval": self.interval})

    def show(self, name: str) -> bool:
        if name == self.current or name not in {s["name"] for s in list_scenes()}:
            return False
        self.current = name
        self.changed_at = time.monotonic()
        self.save()
        return True

    def step_scene(self, delta: int) -> None:
        names = [s["name"] for s in list_scenes()]
        if names:
            i = names.index(self.current) if self.current in names else -1
            self.show(names[(i + delta) % len(names)])

    def next_scene(self) -> None:
        self.step_scene(1)

    def tick(self, features: Features) -> bool:
        """Раз в секунду: пора ли сменить сцену. True — сменили."""
        elapsed = time.monotonic() - self.changed_at
        clock = features.clock
        section = (clock.source, clock.section)
        previous, self.section = self.section, section
        if self.mode == "timer" and elapsed >= self.interval:
            self.next_scene()
            return True
        if self.mode == "section" and previous is not None and section != previous and clock.section >= 0 and elapsed >= MIN_SCENE_TIME:
            self.next_scene()
            return True
        return False


class FrameLoop:
    """С постоянной частотой обновляет живую палитру и шлёт признаки звука на экран."""

    def __init__(self, engine: Engine, palettes: PaletteManager, hub: Hub, fps: float = 60.0):
        self.engine = engine
        self.palettes = palettes
        self.hub = hub
        self.fps = fps
        self.palette = Palette.from_colors(palettes.base_colors())
        self.measured_fps = 0.0
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run, name="frames", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        period = 1.0 / self.fps
        last = next_tick = window_start = time.perf_counter()
        frames_in_window = 0
        palette_sent = 0.0
        while self._running:
            now = time.perf_counter()
            dt, last = now - last, now
            frames_in_window += 1
            if now - window_start >= 0.5:
                self.measured_fps = frames_in_window / (now - window_start)
                window_start, frames_in_window = now, 0

            features = self.engine.features
            self.palette = palette = self.palettes.update(features, dt)
            if now - palette_sent >= 0.1:
                self.hub.publish(palette_message(palette), slot="palette")
                palette_sent = now
            self.hub.publish(frame_message(features, self.measured_fps), slot="frame")

            next_tick += period
            delay = next_tick - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_tick = time.perf_counter()


@dataclass
class Services:
    engine: Engine
    palettes: PaletteManager
    hub: Hub
    settings: Settings
    info: dict
    fps: float = 60.0


def create_app(services: Services) -> web.Application:
    hub, settings, palettes = services.hub, services.settings, services.palettes
    screen = Screen(settings)
    frame_loop = FrameLoop(services.engine, palettes, hub, fps=services.fps)
    remote_clients: set[web.WebSocketResponse] = set()  # пульты не считаются экранами
    scene_params = load_scene_params(settings.get("scene_params"))
    taste_undo_scene: dict[int, str] = {}  # undo_id → прошлая сцена, если 👎 переключил сцену

    def params_message(scene_name: str, reset: bool = False) -> dict:
        entry = scene_params.get(scene_name) or {"values": {}, "auto": {}}
        msg: dict = {"type": "scene_params", "scene": scene_name, "values": entry["values"], "auto": entry["auto"]}
        if reset:
            msg["reset"] = True
        return msg

    def clients_message() -> dict:
        return {"type": "clients", "count": sum(1 for ws in hub.clients if ws not in remote_clients)}

    async def visual(request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "visual.html")

    async def remote(request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "remote.html")

    async def scenes(request: web.Request) -> web.Response:
        return web.json_response(list_scenes())

    async def websocket(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=10.0, max_msg_size=1 << 20)
        await ws.prepare(request)
        await ws.send_json({"type": "hello", **services.info})
        await ws.send_str(palette_state_message(palettes))
        await ws.send_str(palette_message(frame_loop.palette))
        await ws.send_str(json.dumps(screen.state(), ensure_ascii=False))
        await ws.send_json({"type": "scene_params_all", "scenes": scene_params})
        if request.query.get("role") == "remote":
            remote_clients.add(ws)
        hub.add(ws)
        hub.send(clients_message())
        try:
            async for message in ws:
                if message.type != WSMsgType.TEXT:
                    continue
                try:
                    handle_command(json.loads(message.data))
                except (ValueError, TypeError, KeyError, AttributeError) as error:
                    log.warning("Некорректная команда %r: %s", message.data[:200], error)
        finally:
            hub.remove(ws)
            remote_clients.discard(ws)
            hub.send(clients_message())
        return ws

    def handle_command(command: dict) -> None:
        kind = str(command.get("type", ""))
        if kind.startswith("palette_") or kind == "scene_palette":
            handle_palette(kind, command)
        elif kind.startswith("taste_"):
            handle_taste(kind, command)
        elif kind.startswith("screen_"):
            handle_screen(kind, command)
        elif kind in ("scene_params", "scene_params_reset"):
            handle_scene_params(kind, command)

    def handle_scene_params(kind: str, command: dict) -> None:
        scene_name = str(command.get("scene", "")).strip()
        if not scene_name:
            return
        if kind == "scene_params_reset":
            scene_params.pop(scene_name, None)
            settings.set("scene_params", scene_params)
            hub.send(params_message(scene_name, reset=True))
            return
        # Сначала проверяем всю команду, потом применяем: без частичных изменений.
        info = next((s for s in list_scenes() if s["name"] == scene_name), None)
        declared = {p["name"]: p for p in (info or {}).get("params", [])}
        values: dict[str, float] = {}
        if isinstance(command.get("values"), dict):
            for k, v in command["values"].items():
                values[str(k)] = clamp_param_value(float(v), declared.get(str(k)))
        auto: dict[str, bool] = {}
        if isinstance(command.get("auto"), dict):
            auto = {str(k): bool(v) for k, v in command["auto"].items()}
        entry = scene_params.setdefault(scene_name, {"values": {}, "auto": {}})
        entry["values"].update(values)
        entry["auto"].update(auto)
        settings.set("scene_params", scene_params)
        hub.send(params_message(scene_name))

    def sync_scene_palette(scene_name: str, fallback_palette: str = "") -> None:
        info = next((s for s in list_scenes() if s["name"] == scene_name), None)
        if info is not None:
            palettes.set_scene_palette(
                fallback_palette or info["palette"],
                scene=scene_name,
                defaults=info.get("palettes", []),
                own=info.get("own_palettes", {}),
                adapt_weights=info.get("adapt", {}),
                free_spec=info.get("free_palette", {}),
            )
        elif fallback_palette:
            palettes.set_scene_palette(
                fallback_palette, scene=scene_name, defaults=[], own={}, adapt_weights={}, free_spec={},
            )

    def handle_palette(kind: str, command: dict) -> None:
        if kind == "palette_select":
            palettes.select(str(command["name"]))
        elif kind == "palette_color":
            palettes.set_color(int(command["index"]), [float(c) for c in command["color"]])
        elif kind == "palette_save":
            colors = [[float(v) for v in c] for c in command["colors"]] if "colors" in command else None
            if not palettes.save(str(command["name"]), colors=colors, scene_only=bool(command.get("scene_only"))):
                hub.send({"type": "palette_error", "message": "Такое имя занято встроенной палитрой или палитрой сцены, или пустое"})
        elif kind == "palette_reset":
            palettes.reset()
        elif kind == "palette_delete":
            palettes.delete(str(command["name"]))
        elif kind == "palette_adaptive":
            palettes.set_adaptive(bool(command["enabled"]))
        elif kind == "palette_colorscript":
            palettes.set_colorscript(
                enabled=bool(command["enabled"]) if "enabled" in command else None,
                sensitivity=float(command["sensitivity"]) if "sensitivity" in command else None,
                dwell=float(command["dwell"]) if "dwell" in command else None,
                contrast=float(command["contrast"]) if "contrast" in command else None,
            )
        elif kind == "palette_candidates":
            palettes.set_candidates([str(name) for name in command["names"]])
        elif kind == "palette_reset_candidates":
            palettes.reset_scene_candidates()
        elif kind == "palette_learn":
            ok, message = palettes.learn()
            hub.send({"type": "palette_error" if not ok else "palette_note", "message": message})
        elif kind == "palette_forget":
            palettes.forget(str(command["name"]))
        elif kind == "palette_regenerate":
            palettes.regenerate()
        elif kind == "scene_palette":
            scene_name = str(command.get("scene", ""))
            if scene_name:
                sync_scene_palette(scene_name, str(command.get("name", "")))
            else:
                palettes.set_scene_palette(str(command["name"]))

    def handle_taste(kind: str, command: dict) -> None:
        if kind == "taste_react":
            sign = -1 if int(command.get("sign", 1)) < 0 else 1
            scene_auto = screen.mode != "off"
            prev_scene = screen.current
            res = palettes.react(sign, scene_auto=scene_auto)
            if res["ok"] and res["switch_scene"]:
                screen.next_scene()
                if screen.current and screen.current != prev_scene:
                    taste_undo_scene.clear()
                    if prev_scene:
                        taste_undo_scene[res["undo_id"]] = prev_scene
                    sync_scene_palette(screen.current)
                    hub.send(screen.state())
            elif res["ok"]:
                taste_undo_scene.clear()
            hub.send({
                "type": "taste_feedback",
                "ok": res["ok"],
                "sign": res["sign"],
                "message": res["message"],
                "undo_id": res["undo_id"],
                "can_undo": bool(res["ok"] and res["undo_id"]),
            })
        elif kind == "taste_undo":
            undo_id = int(command.get("id", 0))
            prev_scene = (
                taste_undo_scene.pop(undo_id, None)
                if undo_id
                else (next(iter(taste_undo_scene.values()), None) if taste_undo_scene else None)
            )
            if prev_scene and screen.show(prev_scene):
                sync_scene_palette(prev_scene)
                hub.send(screen.state())
            ok, message = palettes.undo_taste(undo_id)
            taste_undo_scene.clear()
            hub.send({
                "type": "taste_feedback",
                "ok": ok,
                "sign": 0,
                "message": message,
                "undo_id": 0,
                "can_undo": False,
            })
        elif kind == "taste_clear":
            scope = "all" if command.get("scope") == "all" else "scene"
            palettes.clear_taste(scope)
            taste_undo_scene.clear()
            hub.send({
                "type": "taste_feedback",
                "ok": True,
                "sign": 0,
                "message": "Память вкуса очищена",
                "undo_id": 0,
                "can_undo": False,
            })

    def handle_screen(kind: str, command: dict) -> None:
        if kind in ("screen_scene", "screen_report"):
            name = str(command["name"])
            if not screen.show(name):
                sync_scene_palette(name)
                return
            sync_scene_palette(name)
        elif kind == "screen_next":
            screen.next_scene()
            if screen.current:
                sync_scene_palette(screen.current)
        elif kind == "screen_prev":
            screen.step_scene(-1)
            if screen.current:
                sync_scene_palette(screen.current)
        elif kind == "screen_auto":
            if command.get("mode") in SCREEN_MODES:
                screen.mode = command["mode"]
            if "interval" in command:
                screen.interval = min(max(float(command["interval"]), 10.0), 3600.0)
            screen.changed_at = time.monotonic()
            screen.save()
        hub.send(screen.state())

    async def screen_timer() -> None:
        while True:
            await asyncio.sleep(1.0)
            if screen.tick(services.engine.features):
                if screen.current:
                    sync_scene_palette(screen.current)
                hub.send(screen.state())

    async def on_startup(app: web.Application) -> None:
        hub.loop = asyncio.get_running_loop()
        frame_loop.start()
        app[SCREEN_TIMER_KEY] = asyncio.ensure_future(screen_timer())

    async def on_cleanup(app: web.Application) -> None:
        app[SCREEN_TIMER_KEY].cancel()
        frame_loop.stop()
        for ws in list(hub.clients):
            hub.remove(ws)
            await ws.close()

    app = web.Application(client_max_size=8 * 1024 * 1024)
    add_image_routes(app, settings)
    app.router.add_get("/", visual)
    app.router.add_get("/visual", visual)
    app.router.add_get("/remote", remote)
    app.router.add_get("/api/scenes", scenes)
    app.router.add_get("/ws", websocket)
    app.router.add_static("/static", WEB_DIR)

    async def revalidate(request: web.Request, response: web.StreamResponse) -> None:
        if request.path in ("/", "/visual", "/remote") or request.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-cache")

    app.on_response_prepare.append(revalidate)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app
