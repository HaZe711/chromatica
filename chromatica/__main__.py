"""Точка входа: `uv run chromatica` или `python -m chromatica`."""

from __future__ import annotations

import argparse
import logging
import sys
import webbrowser

from aiohttp import web

from chromatica.analysis.parts import DEFAULT_SENSITIVITY
from chromatica.engine import Engine, SilentSource
from chromatica.palette import PaletteManager
from chromatica.server import Hub, Services, create_app, palette_state_message
from chromatica.settings import Settings

log = logging.getLogger("chromatica")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="chromatica", description="Визуализация музыки на WebGL2")
    parser.add_argument("--fps", type=float, default=60.0, help="частота отправки кадров анализа (60)")
    parser.add_argument("--port", type=int, default=8762, help="порт веб-интерфейса (8762)")
    parser.add_argument("--no-browser", action="store_true", help="не открывать браузер")
    parser.add_argument("--silent", action="store_true", help="без захвата звука (проверка интерфейса)")
    parser.add_argument("--demo", action="store_true", help="встроенный синтетический трек вместо системного звука")
    return parser.parse_args()


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)

    settings = Settings()

    if args.silent:
        source = SilentSource()
    elif args.demo:
        from chromatica.audio.demo import DemoSource

        source = DemoSource()
    else:
        from chromatica.audio.loopback import LoopbackSource

        source = LoopbackSource()
    engine = Engine(source)
    engine.start()
    log.info("Звук: %s, %d Гц", source.device_name, source.sample_rate)

    hub = Hub()
    engine.clock.parts.sensitivity = float(settings.get("clock").get("sensitivity", DEFAULT_SENSITIVITY))

    def palette_changed(persist: bool) -> None:
        if persist:
            settings.update_palette(palettes.to_settings())
        hub.publish(palette_state_message(palettes))

    palettes = PaletteManager(settings.palette, on_change=palette_changed)
    info = {"device": source.device_name, "sample_rate": source.sample_rate}
    services = Services(engine, palettes, hub, settings, info, fps=args.fps)
    app = create_app(services)

    url = f"http://127.0.0.1:{args.port}/"
    log.info("Экран: %s", url)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        web.run_app(app, host="127.0.0.1", port=args.port, print=None)
    finally:
        engine.stop()


if __name__ == "__main__":
    main()
