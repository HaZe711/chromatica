"""Веб-интерфейс: отдаёт страницу и транслирует признаки и кадры ленты по WebSocket."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from pathlib import Path

from aiohttp import WSMsgType, web

from chromatica.analysis.features import Features
from chromatica.effects.strip import EFFECTS
from chromatica.palette import DEFAULT_PRESET, Palette, PaletteManager
from chromatica.renderer import Renderer
from chromatica.settings import Settings

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

log = logging.getLogger(__name__)


class Hub:
    """Рассылает сообщения всем клиентам. Вызывается из потока отрисовки.

    Медленный клиент просто пропускает кадры, а не копит очередь.
    """

    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[web.WebSocketResponse] = set()
        self._busy: set[web.WebSocketResponse] = set()

    def publish(self, text: str) -> None:
        if self.loop is not None and self.clients:
            self.loop.call_soon_threadsafe(self._fan_out, text)

    def _fan_out(self, text: str) -> None:
        for ws in list(self.clients):
            if ws not in self._busy:
                self._busy.add(ws)
                asyncio.ensure_future(self._send(ws, text))

    async def _send(self, ws: web.WebSocketResponse, text: str) -> None:
        try:
            await ws.send_str(text)
        except ConnectionError:
            pass
        finally:
            self._busy.discard(ws)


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
        hub.clients.add(ws)
        try:
            async for message in ws:
                if message.type != WSMsgType.TEXT:
                    continue
                try:
                    handle_command(json.loads(message.data))
                except (ValueError, TypeError, KeyError, AttributeError) as error:
                    log.warning("Некорректная команда %r: %s", message.data[:200], error)
        finally:
            hub.clients.discard(ws)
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
        elif kind == "scene_palette":
            palettes.set_scene_palette(str(command["name"]))

    async def on_startup(app: web.Application) -> None:
        hub.loop = asyncio.get_running_loop()
        renderer.start()

    async def on_cleanup(app: web.Application) -> None:
        renderer.stop()
        for ws in list(hub.clients):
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
