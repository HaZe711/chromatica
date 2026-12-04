"""Точка входа: `uv run chromatica` или `python -m chromatica`."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import webbrowser
from pathlib import Path

from aiohttp import web

from chromatica.analysis.parts import DEFAULT_SENSITIVITY
from chromatica.devices import DeviceManager
from chromatica.director.director import DIRECTOR
from chromatica.workshop.player import PLAYER
from chromatica.effects.strip import EFFECTS
from chromatica.engine import Engine, SilentSource
from chromatica.palette import PaletteManager
from chromatica.renderer import Renderer
from chromatica.server import Hub, Services, create_app, devices_message, frame_message, palette_message, palette_state_message, tracks_message
from chromatica.settings import Settings
from chromatica.tracks import TrackLibrary

log = logging.getLogger("chromatica")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="chromatica", description="Светомузыка для лент на WLED")
    parser.add_argument(
        "--wled",
        action="append",
        default=[],
        metavar="IP[@FPS]",
        help="добавить ленту WLED, если её ещё нет в списке (можно несколько раз); "
        "обычно ленты добавляются в интерфейсе, на странице «Ленты»",
    )
    parser.add_argument("--leds", type=int, default=60, help="светодиодов в превью, если лент нет (60)")
    parser.add_argument("--effect", choices=sorted(EFFECTS), default="scroll")
    parser.add_argument("--fps", type=float, default=60.0, help="частота отрисовки и превью")
    parser.add_argument("--brightness", type=float, default=None, help="общая яркость 0..1 (по умолчанию — сохранённая)")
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

    settings = Settings()
    manager = DeviceManager(settings, args.effect, preview_leds=args.leds)
    devices = manager.load([parse_wled(spec) for spec in args.wled])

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
    engine.clock.on_bar = lambda clock: hub.publish(json.dumps({"type": "clock_bar", **clock.bar_message()}))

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
        brightness=args.brightness if args.brightness is not None else float(settings.get("master").get("brightness", 1.0)),
        gamma=args.gamma,
        palettes=palettes,
        on_frame=lambda features, previews, fps: hub.publish(frame_message(features, previews, fps), slot="frame"),
        on_palette=lambda palette: hub.publish(palette_message(palette), slot="palette"),
    )

    renderer.lead = float(settings.get("master").get("lead_ms", 0.0)) / 1000.0
    DIRECTOR.configure(settings.get("director"))
    PLAYER.lead = lambda: renderer.lead

    def devices_changed(devices) -> None:
        renderer.devices = devices
        hub.send(devices_message(services))

    manager.on_change = devices_changed
    music = Path(settings.get("tracks").get("folder") or Path.home() / "Music")
    extra = [Path(p) for p in settings.get("tracks").get("extra_folders", [])]
    library = TrackLibrary(music, on_change=lambda: hub.send(tracks_message(library), slot="tracks"), extra=extra)
    library.latency = float(settings.get("tracks").get("latency", 0.0))
    info = {"device": source.device_name, "sample_rate": source.sample_rate}
    services = Services(renderer, manager, engine, hub, settings, library, info)
    app = create_app(services)

    url = f"http://127.0.0.1:{args.port}/"
    log.info("Интерфейс: %s", url)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        web.run_app(app, host="127.0.0.1", port=args.port, print=None)
    finally:
        engine.stop()
        for device in renderer.devices:
            if device.output is not None:
                device.output.close()


if __name__ == "__main__":
    main()
