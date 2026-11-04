"""Веб-интерфейс: отдаёт страницу и транслирует признаки и кадры ленты по WebSocket."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from collections import deque
from pathlib import Path

from aiohttp import WSMsgType, web

from chromatica.analysis.features import Features
from chromatica.effects.strip import EFFECTS
from chromatica.palette import DEFAULT_PRESET, Palette, PaletteManager
from chromatica.renderer import Renderer
from chromatica.settings import Settings

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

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


def create_app(renderer: Renderer, hub: Hub, settings: Settings, info: dict) -> web.Application:
    async def index(request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "index.html")

    async def visual(request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "visual.html")

    async def scenes(request: web.Request) -> web.Response:
        return web.json_response(list_scenes())

    async def websocket(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=10.0)
        await ws.prepare(request)
        await ws.send_json(
            {
                "type": "hello",
                **info,
                "devices": [device.to_dict() for device in renderer.devices],
                "effect": renderer.effect_name,
                "effects": [{"name": name, "title": cls.title, "background": cls.background} for name, cls in EFFECTS.items()],
            }
        )
        await ws.send_str(palette_state_message(renderer.palettes))
        await ws.send_str(palette_message(renderer.palette))
        hub.add(ws)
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
        return ws

    def handle_command(command: dict) -> None:
        kind = str(command.get("type", ""))
        if kind.startswith("palette_") or kind == "scene_palette":
            handle_palette(kind, command)
            return
        if kind == "set_effect":
            renderer.set_effect(command.get("name", ""))
            for device in renderer.devices:
                settings.update_device(device.key, {"effect": device.effect_name})
        elif kind == "set_device":
            index = command.get("index")
            if not isinstance(index, int) or not 0 <= index < len(renderer.devices):
                return
            device = renderer.devices[index]
            if "effect" in command:
                device.set_effect(str(command["effect"]))
            if "brightness" in command:
                device.brightness = min(max(float(command["brightness"]), 0.0), 1.0)
            if "enabled" in command:
                device.enabled = bool(command["enabled"])
            settings.update_device(
                device.key,
                {"effect": device.effect_name, "brightness": device.brightness, "enabled": device.enabled},
            )
        else:
            return
        hub.publish(
            json.dumps(
                {
                    "type": "devices",
                    "effect": renderer.effect_name,
                    "devices": [device.to_dict() for device in renderer.devices],
                }
            )
        )

    def handle_palette(kind: str, command: dict) -> None:
        palettes = renderer.palettes
        if kind == "palette_select":
            palettes.select(str(command["name"]))
        elif kind == "palette_color":
            palettes.set_color(int(command["index"]), [float(c) for c in command["color"]])
        elif kind == "palette_save":
            if not palettes.save(str(command["name"])):
                hub.publish(json.dumps({"type": "palette_error", "message": "Такое имя занято встроенным пресетом"}, ensure_ascii=False))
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
            hub.publish(json.dumps({"type": "palette_error" if not ok else "palette_note", "message": message}, ensure_ascii=False))
        elif kind == "palette_forget":
            palettes.forget(str(command["name"]))
        elif kind == "scene_palette":
            palettes.set_scene_palette(str(command["name"]))

    async def on_startup(app: web.Application) -> None:
        hub.loop = asyncio.get_running_loop()
        renderer.start()

    async def on_cleanup(app: web.Application) -> None:
        renderer.stop()
        for ws in list(hub.clients):
            hub.remove(ws)
            await ws.close()

    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/visual", visual)
    app.router.add_get("/api/scenes", scenes)
    app.router.add_get("/ws", websocket)
    app.router.add_static("/static", WEB_DIR)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app
