"""Isolated image API for the browser smoke check; no audio or WLED services."""
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aiohttp import web
from chromatica.images import add_image_routes
from chromatica.settings import Settings


async def main():
    app = web.Application(client_max_size=8 * 1024 * 1024)
    add_image_routes(app, Settings(Path(sys.argv[1]) / "settings.json"))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    print(site._server.sockets[0].getsockname()[1], flush=True)
    await asyncio.Event().wait()


asyncio.run(main())
