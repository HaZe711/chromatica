"""Веб-интерфейс: отдаёт страницы, принимает команды и транслирует признаки,
кадры лент, палитру, музыкальные часы и состояние треков по WebSocket."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from aiohttp import WSMsgType, web

from chromatica.analysis.features import Features
from chromatica.analysis.parts import SENSITIVITY_RANGE
from chromatica.devices import DeviceManager
from chromatica.director.director import DIRECTOR
from chromatica.effects.strip import EFFECTS
from chromatica.engine import Engine
from chromatica.images import add_image_routes
from chromatica.palette import DEFAULT_PRESET, Palette, PaletteManager
from chromatica.renderer import Renderer
from chromatica.room import Placement
from chromatica.settings import Settings
from chromatica.tracks import AUDIO_EXTENSIONS, TrackLibrary, TrackPlayback, audio_count
from chromatica.workshop.player import PLAYER

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
SCREEN_MODES = ("off", "timer", "section")
MIN_SCENE_TIME = 20.0  # в режиме «на смене части» сцена держится не меньше

log = logging.getLogger(__name__)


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


def list_scenes(scenes_dir: Path = WEB_DIR / "scenes") -> list[dict]:
    """Шейдерные сцены: каждый .glsl в web/scenes.

    Название берётся из строки `// title: ...`, родная палитра — из `// palette: ...`.
    """
    result = []
    for path in sorted(scenes_dir.glob("*.glsl")):
        try:
            source = path.read_text(encoding="utf-8")
        except OSError:
            continue
        title = re.search(r"^//\s*title\s*:\s*(.+)$", source, re.MULTILINE)
        palette = re.search(r"^//\s*palette\s*:\s*(.+)$", source, re.MULTILINE)
        result.append(
            {
                "name": path.stem,
                "title": title.group(1).strip() if title else path.stem,
                "palette": palette.group(1).strip() if palette else DEFAULT_PRESET,
            }
        )
    return result


def palette_message(palette: Palette) -> str:
    return json.dumps({"type": "palette", **palette.to_dict()})


def palette_state_message(palettes: PaletteManager) -> str:
    return json.dumps({"type": "palette_state", **palettes.state()}, ensure_ascii=False)


def frame_message(features: Features, previews: list[bytes], fps: float) -> str:
    return json.dumps(
        {
            "type": "frame",
            "features": features.to_dict(),
            "strips": [base64.b64encode(preview).decode("ascii") for preview in previews],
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

    def next_scene(self) -> None:
        names = [s["name"] for s in list_scenes()]
        if names:
            i = names.index(self.current) if self.current in names else -1
            self.show(names[(i + 1) % len(names)])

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


@dataclass
class Services:
    renderer: Renderer
    devices: DeviceManager
    engine: Engine
    hub: Hub
    settings: Settings
    library: TrackLibrary
    info: dict


LEAD_RANGE_MS = (-100.0, 400.0)


def devices_message(services: Services) -> dict:
    renderer = services.renderer
    return {
        "type": "devices",
        "effect": renderer.effect_name,
        "devices": [device.to_dict() for device in renderer.devices],
        "room": services.devices.room.to_dict(),
        "master": {"brightness": renderer.brightness, "blackout": renderer.blackout, "lead_ms": round(renderer.lead * 1000),
                   "preview_only": renderer.preview_only},
    }


def tracks_message(library: TrackLibrary) -> dict:
    return {"type": "tracks", "folder": str(library.folder), "folders": [str(f) for f in library.folders],
            "latency": library.latency, "tracks": library.listing()}


UPLOAD_FOLDER = "Добавленные"  # сюда, в основную папку с музыкой, ложатся перетащенные в окно файлы


def list_folders(path: str) -> dict:
    """Обзор папок для выбора папки с музыкой: подпапки и сколько в них треков.
    Пустой путь — диски (Windows) и домашние папки."""
    import os
    import string

    home = Path.home()
    shortcuts = [p for p in (home / "Music", home / "Downloads", home / "Desktop", home) if p.is_dir()]
    if not path:
        roots = [Path(f"{d}:\\") for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")] if os.name == "nt" else [Path("/")]
        dirs = [*shortcuts, *roots]
        return {"path": "", "parent": None, "dirs": [{"name": str(d), "path": str(d), "audio": audio_count(d)} for d in dirs]}
    folder = Path(path).expanduser()
    try:
        children = sorted((p for p in folder.iterdir() if p.is_dir() and not p.name.startswith((".", "$"))), key=lambda p: p.name.lower())
    except OSError:
        children = []
    parent = str(folder.parent) if folder.parent != folder else ""
    return {"path": str(folder), "parent": parent, "audio": audio_count(folder),
            "dirs": [{"name": p.name, "path": str(p), "audio": audio_count(p)} for p in children[:500]]}


def create_app(services: Services) -> web.Application:
    renderer, hub, settings, library = services.renderer, services.hub, services.settings, services.library
    screen = Screen(settings)
    playback: dict[str, TrackPlayback | None] = {"current": None}

    async def page(request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "index.html")

    async def visual(request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "visual.html")

    async def scenes(request: web.Request) -> web.Response:
        return web.json_response(list_scenes())

    async def track_audio(request: web.Request) -> web.StreamResponse:
        path = library.path(request.match_info["id"])
        if path is None:
            raise web.HTTPNotFound()
        return web.FileResponse(path)

    async def folders(request: web.Request) -> web.Response:
        result = await blocking(list_folders, request.query.get("path", ""))
        return web.json_response(result)

    async def upload(request: web.Request) -> web.Response:
        """Файлы, перетащенные в окно: в основную папку с музыкой, подпапка «Добавленные»."""
        target = library.folder / UPLOAD_FOLDER
        target.mkdir(parents=True, exist_ok=True)
        saved, skipped = [], []
        reader = await request.multipart()
        while (part := await reader.next()) is not None:
            name = Path(part.filename or "").name
            if Path(name).suffix.lower() not in AUDIO_EXTENSIONS:
                skipped.append(name)
                continue
            path = target / name
            n = 2
            while path.exists():
                path = target / f"{Path(name).stem} ({n}){Path(name).suffix}"
                n += 1
            with path.open("wb") as file:
                while chunk := await part.read_chunk(1 << 20):
                    file.write(chunk)
            saved.append(path)
        await blocking(library.scan)
        added = [t["id"] for t in library.listing() if library.path(t["id"]) in saved]
        for track_id in added:
            library.request(track_id)  # сразу разобрать
        return web.json_response({"added": added, "skipped": skipped, "folder": str(target)})

    async def track_analysis(request: web.Request) -> web.Response:
        analysis = library.analysis(request.match_info["id"])
        if analysis is None:
            raise web.HTTPNotFound()
        return web.json_response(analysis)

    async def websocket(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=10.0, max_msg_size=1 << 20)
        await ws.prepare(request)
        await ws.send_json(
            {
                "type": "hello",
                **services.info,
                "effects": [{"name": name, "title": cls.title, "background": cls.background} for name, cls in EFFECTS.items() if not cls.service],
            }
        )
        await ws.send_str(json.dumps(devices_message(services), ensure_ascii=False))
        await ws.send_str(palette_state_message(renderer.palettes))
        await ws.send_str(palette_message(renderer.palette))
        await ws.send_str(json.dumps(screen.state(), ensure_ascii=False))
        await ws.send_str(json.dumps(tracks_message(library), ensure_ascii=False))
        await ws.send_str(json.dumps({"type": "parts_sensitivity", "value": services.engine.clock.parts.sensitivity}))
        await ws.send_str(json.dumps(DIRECTOR.status(), ensure_ascii=False))
        hub.add(ws)
        try:
            async for message in ws:
                if message.type != WSMsgType.TEXT:
                    continue
                try:
                    await handle_command(json.loads(message.data), ws)
                except (ValueError, TypeError, KeyError, AttributeError) as error:
                    log.warning("Некорректная команда %r: %s", message.data[:200], error)
        finally:
            hub.remove(ws)
        return ws

    def notify(text: str, error: bool = False) -> None:
        hub.send({"type": "notice", "message": text, "error": error})

    async def blocking(function, *args):
        return await asyncio.get_running_loop().run_in_executor(None, function, *args)

    async def handle_command(command: dict, ws: web.WebSocketResponse) -> None:
        kind = str(command.get("type", ""))
        if kind.startswith("palette_") or kind == "scene_palette":
            handle_palette(kind, command)
        elif kind in ("set_effect", "set_device", "master", "room"):
            handle_device(kind, command)
        elif kind == "strip_add":
            ok, text = await blocking(services.devices.add, str(command["host"]))
            notify(text, error=not ok)
        elif kind == "strip_remove":
            services.devices.remove(str(command["key"]))
        elif kind == "strip_identify":
            services.devices.identify(str(command["key"]))
        elif kind == "strips_scan":
            found = await blocking(services.devices.scan)
            hub.send({"type": "strips_found", "found": found})
        elif kind == "director":
            if "pinned" in command:
                DIRECTOR.pin(bool(command["pinned"]))
            if "vote" in command:
                DIRECTOR.vote(1 if int(command["vote"]) > 0 else -1)
            DIRECTOR.configure({k: command[k] for k in ("character", "strobes") if k in command})
            settings.set("director", DIRECTOR.settings())
            hub.send(DIRECTOR.status())
        elif kind.startswith("screen_"):
            handle_screen(kind, command)
        elif kind == "clock_snapshot":
            snapshot = await blocking(services.engine.clock.snapshot)
            await ws.send_str(json.dumps({"type": "clock_snapshot", **snapshot}))
        elif kind == "clock_reset":
            services.engine.clock.reset_metrics()
        elif kind == "parts_sensitivity":
            low, high = SENSITIVITY_RANGE
            value = min(max(float(command["value"]), low), high)
            services.engine.clock.parts.sensitivity = value
            settings.update("clock", {"sensitivity": value})
            hub.send({"type": "parts_sensitivity", "value": value})
        elif kind == "clock_clear":
            clock = services.engine.clock
            clock.reset_memory()
            hub.send({"type": "clock_snapshot", "cleared": True, **clock.snapshot()})  # очистится у всех открытых пультов
        elif kind.startswith("track"):
            await handle_track(kind, command)
        elif kind.startswith("show_"):
            await handle_show(kind, command, ws)

    def handle_device(kind: str, command: dict) -> None:
        if kind == "set_effect":
            renderer.set_effect(str(command.get("name", "")))
        elif kind == "master":
            if "brightness" in command:
                renderer.brightness = min(max(float(command["brightness"]), 0.0), 1.0)
                settings.update("master", {"brightness": renderer.brightness})
            if "blackout" in command:
                renderer.blackout = bool(command["blackout"])
            if "preview_only" in command:  # не сохраняется: после перезапуска ленты снова получают кадры
                renderer.preview_only = bool(command["preview_only"])
            if "lead_ms" in command:
                renderer.lead = min(max(float(command["lead_ms"]), LEAD_RANGE_MS[0]), LEAD_RANGE_MS[1]) / 1000.0
                settings.update("master", {"lead_ms": round(renderer.lead * 1000)})
        elif kind == "room":
            services.devices.set_room({k: command[k] for k in ("left", "right", "depth", "height") if k in command})
            return  # set_room сам сохранит и разошлёт
        elif kind == "set_device":
            device = services.devices.find(str(command.get("key", "")))
            if device is None:
                return
            if "effect" in command:
                device.set_effect(str(command["effect"]))
            if "brightness" in command:
                device.brightness = min(max(float(command["brightness"]), 0.0), 1.0)
            if "enabled" in command:
                device.enabled = bool(command["enabled"])
            if "label" in command:
                device.label = str(command["label"]).strip()[:60]
            if "reverse" in command:
                device.reverse = bool(command["reverse"])
            if "shift" in command:
                device.shift = int(command["shift"]) % max(device.n_leds, 1)
            if "place" in command:
                place = command["place"]
                device.placement = Placement.from_dict(place) if isinstance(place, dict) else None
                services.devices.relayout()
            if "fps" in command:
                fps = command["fps"]
                device.fps_override = min(max(float(fps), 1.0), 120.0) if fps else None
                device.fps = device.fps_override or device.default_fps
        services.devices.save()
        hub.send(devices_message(services))

    def handle_palette(kind: str, command: dict) -> None:
        palettes = renderer.palettes
        if kind == "palette_select":
            palettes.select(str(command["name"]))
        elif kind == "palette_color":
            palettes.set_color(int(command["index"]), [float(c) for c in command["color"]])
        elif kind == "palette_save":
            if not palettes.save(str(command["name"])):
                hub.send({"type": "palette_error", "message": "Такое имя занято встроенным пресетом"})
        elif kind == "palette_reset":
            palettes.reset()
        elif kind == "palette_delete":
            palettes.delete(str(command["name"]))
        elif kind == "palette_adaptive":
            palettes.set_adaptive(bool(command["enabled"]))
        elif kind == "palette_candidates":
            palettes.set_candidates([str(name) for name in command["names"]])
        elif kind == "palette_learn":
            ok, message = palettes.learn()
            hub.send({"type": "palette_error" if not ok else "palette_note", "message": message})
        elif kind == "palette_forget":
            palettes.forget(str(command["name"]))
        elif kind == "scene_palette":
            palettes.set_scene_palette(str(command["name"]))

    def handle_screen(kind: str, command: dict) -> None:
        if kind in ("screen_scene", "screen_report"):
            # screen_scene — выбор на пульте, screen_report — экран сам переключил сцену.
            if not screen.show(str(command["name"])):
                return
        elif kind == "screen_next":
            screen.next_scene()
        elif kind == "screen_auto":
            if command.get("mode") in SCREEN_MODES:
                screen.mode = command["mode"]
            if "interval" in command:
                screen.interval = min(max(float(command["interval"]), 10.0), 3600.0)
            screen.changed_at = time.monotonic()
            screen.save()
        hub.send(screen.state())

    async def handle_track(kind: str, command: dict) -> None:
        if kind == "tracks_folder":
            folder = Path(str(command["path"])).expanduser()
            if not folder.is_dir():
                notify(f"Папка не найдена: {folder}", error=True)
                return
            await blocking(library.set_folder, folder)
            settings.update("tracks", {"folder": str(folder), "extra_folders": [str(f) for f in library.extra]})
        elif kind == "tracks_rescan":
            await blocking(library.scan)
        elif kind in ("tracks_add_folder", "tracks_remove_folder"):
            folder = Path(str(command["path"])).expanduser()
            if kind == "tracks_add_folder":
                if not folder.is_dir():
                    notify(f"Папка не найдена: {folder}", error=True)
                    return
                if not await blocking(library.add_folder, folder):
                    notify("Эта папка уже в библиотеке")
                    return
            else:
                await blocking(library.remove_folder, folder)
            settings.update("tracks", {"extra_folders": [str(f) for f in library.extra]})
        elif kind == "track_analyze":
            library.request(str(command["id"]))
        elif kind == "track_position":
            track_id = str(command["id"])
            current = playback["current"]
            if current is None or current.track_id != track_id:
                analysis = await blocking(library.analysis, track_id)
                if analysis is None:
                    services.engine.reference = playback["current"] = None
                    return
                current = TrackPlayback(track_id, analysis)
                current.latency = library.latency
                await blocking(PLAYER.prepare, track_id, analysis["beats"])
                playback["current"] = current
            current.update(float(command["position"]), bool(command["playing"]))
            services.engine.reference = PLAYER.playback = current
        elif kind == "track_stop":
            services.engine.reference = PLAYER.playback = playback["current"] = None
        elif kind == "track_latency":
            latency = min(max(float(command["latency"]), -0.5), 0.5)
            settings.update("tracks", {"latency": latency})
            library.latency = latency
            if playback["current"] is not None:
                playback["current"].latency = latency
            hub.send({"type": "track_latency", "latency": latency})

    beats_of: dict[str, list[float]] = {}  # доли треков, открытых в Мастерской

    async def handle_show(kind: str, command: dict, ws: web.WebSocketResponse) -> None:
        track_id = str(command.get("id", ""))
        if kind == "show_open":
            analysis = await blocking(library.analysis, track_id)
            if analysis is None:
                notify("Трек ещё не разобран: разбор запущен, откройте его, когда закончится", error=True)
                library.request(track_id)
                return

            def progress(value: float) -> None:
                hub.send({"type": "show_hits_progress", "id": track_id, "progress": round(value, 2)})

            hits = await blocking(library.hits, track_id, progress)
            beats_of[track_id] = analysis["beats"]
            show = await blocking(PLAYER.load, track_id)
            await blocking(PLAYER.prepare, track_id, analysis["beats"])
            await ws.send_str(json.dumps({"type": "show", "id": track_id, "show": show,
                                          "hits": hits or {}, "library": PLAYER.library()}, ensure_ascii=False))
        elif kind == "show_save":
            beats = beats_of.get(track_id)
            if beats is None:
                analysis = await blocking(library.analysis, track_id)
                if analysis is None:
                    return
                beats = beats_of[track_id] = analysis["beats"]
            await blocking(PLAYER.save, track_id, command["show"], beats)
        elif kind == "show_library":
            await blocking(PLAYER.save_library, list(command["items"]))

    async def screen_timer() -> None:
        while True:
            await asyncio.sleep(1.0)
            if screen.tick(services.engine.features):
                hub.send(screen.state())

    async def director_timer() -> None:
        # Что режиссёр решил и почему — вкладке «Режиссёр», пару раз в секунду.
        while True:
            await asyncio.sleep(0.5)
            if hub.clients:
                hub.send(DIRECTOR.status(), slot="director")

    async def on_startup(app: web.Application) -> None:
        hub.loop = asyncio.get_running_loop()
        renderer.start()
        services.devices.start()
        app["screen_timer"] = asyncio.ensure_future(screen_timer())
        app["director_timer"] = asyncio.ensure_future(director_timer())
        asyncio.get_running_loop().run_in_executor(None, library.scan)

    async def on_cleanup(app: web.Application) -> None:
        app["screen_timer"].cancel()
        app["director_timer"].cancel()
        services.devices.stop()
        renderer.stop()
        for ws in list(hub.clients):
            hub.remove(ws)
            await ws.close()

    app = web.Application(client_max_size=1 << 30)  # треки перетаскивают в окно: до гигабайта за раз
    add_image_routes(app, settings)
    app.router.add_get("/", page)
    app.router.add_get("/visual", visual)
    app.router.add_get("/api/scenes", scenes)
    app.router.add_get("/api/tracks/{id}/audio", track_audio)
    app.router.add_get("/api/tracks/{id}/analysis", track_analysis)
    app.router.add_get("/api/folders", folders)
    app.router.add_post("/api/tracks/upload", upload)
    app.router.add_get("/ws", websocket)
    app.router.add_static("/static", WEB_DIR)

    async def revalidate(request: web.Request, response: web.StreamResponse) -> None:
        # Страницы — модули, импортирующие друг друга: если браузер возьмёт часть
        # из кэша, а часть свежими, после обновления они не сойдутся и интерфейс
        # не загрузится. Пусть каждый раз сверяется (по ETag это почти бесплатно).
        if request.path == "/" or request.path == "/visual" or request.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-cache")

    app.on_response_prepare.append(revalidate)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app
