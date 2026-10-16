"""Веб-интерфейс: отдаёт страницу и транслирует признаки и кадры ленты по WebSocket."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from pathlib import Path

from aiohttp import WSMsgType, web

from chromatica.analysis.features import Features
from chromatica.effects.strip import EFFECTS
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

    async def websocket(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=10.0)
        await ws.prepare(request)
        await ws.send_json(
            {
                "type": "hello",
                **info,
                "devices": [device.to_dict() for device in renderer.devices],
                "effect": renderer.effect_name,
                "effects": [{"name": name, "title": cls.title} for name, cls in EFFECTS.items()],
            }
        )
        hub.clients.add(ws)
        try:
            async for message in ws:
                if message.type == WSMsgType.TEXT:
                    handle_command(json.loads(message.data))
        finally:
            hub.clients.discard(ws)
        return ws

    def handle_command(command: dict) -> None:
        kind = command.get("type")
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

    async def on_startup(app: web.Application) -> None:
        hub.loop = asyncio.get_running_loop()
        renderer.start()

    async def on_cleanup(app: web.Application) -> None:
        renderer.stop()
        for ws in list(hub.clients):
            await ws.close()

    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/ws", websocket)
    app.router.add_static("/static", WEB_DIR)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app
