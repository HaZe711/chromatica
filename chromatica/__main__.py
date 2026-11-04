"""Точка входа: `uv run chromatica` или `python -m chromatica`."""

from __future__ import annotations

import argparse
import logging
import sys
import webbrowser

from aiohttp import web

from chromatica.devices import preview_device, wled_device
from chromatica.effects.strip import EFFECTS
from chromatica.engine import Engine, SilentSource
from chromatica.renderer import Renderer
from chromatica.palette import PaletteManager
from chromatica.server import Hub, create_app, frame_message, palette_message, palette_state_message
from chromatica.settings import Settings

log = logging.getLogger("chromatica")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="chromatica", description="Светомузыка для лент на WLED")
    parser.add_argument(
        "--wled",
        action="append",
        default=[],
        metavar="IP[@FPS]",
        help="адрес ленты WLED, можно несколько раз; число светодиодов узнаётся у WLED, "
        "кадры/с по умолчанию: 25 для ESP8266, 60 для ESP32",
    )
    parser.add_argument("--leds", type=int, default=60, help="светодиодов в превью, если лент нет (60)")
    parser.add_argument("--effect", choices=sorted(EFFECTS), default="scroll")
    parser.add_argument("--fps", type=float, default=60.0, help="частота отрисовки и превью")
    parser.add_argument("--brightness", type=float, default=1.0, help="0..1")
    parser.add_argument("--gamma", type=float, default=2.2, help="гамма-коррекция для ленты")
    parser.add_argument("--port", type=int, default=8762, help="порт веб-интерфейса")
    parser.add_argument("--no-browser", action="store_true", help="не открывать браузер")
    parser.add_argument("--silent", action="store_true", help="без захвата звука (проверка интерфейса)")
    parser.add_argument("--demo", action="store_true", help="встроенный синтетический трек вместо системного звука")
    return parser.parse_args()


def parse_wled(spec: str) -> tuple[str, float | None]:
    host, _, fps = spec.partition("@")
    return host, float(fps) if fps else None


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)

    devices = [device for spec in args.wled if (device := wled_device(*parse_wled(spec)))]
    if not devices:
        devices = [preview_device(args.leds)]
    settings = Settings()
    for device in devices:
        saved = settings.device(device.key)
        device.set_effect(saved.get("effect", args.effect))
        device.brightness = float(saved.get("brightness", 1.0))
        device.enabled = bool(saved.get("enabled", True))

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

    def palette_changed(persist: bool) -> None:
        if persist:
            settings.update_palette(palettes.to_settings())
        hub.publish(palette_state_message(palettes))

    palettes = PaletteManager(settings.palette, on_change=palette_changed)
    renderer = Renderer(
        engine,
        devices,
        effect=args.effect,
        fps=args.fps,
        brightness=args.brightness,
        gamma=args.gamma,
        palettes=palettes,
        on_frame=lambda features, previews, fps: hub.publish(frame_message(features, previews, fps), slot="frame"),
        on_palette=lambda palette: hub.publish(palette_message(palette), slot="palette"),
    )
    info = {"device": source.device_name, "sample_rate": source.sample_rate}
    app = create_app(renderer, hub, settings, info)

    url = f"http://127.0.0.1:{args.port}/"
    log.info("Интерфейс: %s", url)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        web.run_app(app, host="127.0.0.1", port=args.port, print=None)
    finally:
        engine.stop()
        for device in devices:
            if device.output is not None:
                device.output.close()


if __name__ == "__main__":
    main()
