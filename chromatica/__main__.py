"""Точка входа: `uv run chromatica` или `python -m chromatica`."""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import webbrowser

from aiohttp import web

from chromatica.analysis.parts import DEFAULT_SENSITIVITY
from chromatica.engine import Engine, SilentSource
from chromatica.palette import PaletteManager
from chromatica.server import Hub, Services, create_app, palette_state_message
from chromatica.settings import Settings

log = logging.getLogger("chromatica")


def detect_lan_ip() -> str | None:
    """Определяет локальный IPv4-адрес машины в Wi-Fi/LAN без отправки пакетов."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return None


WILDCARD_HOSTS = ("0.0.0.0", "::", "")
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


def build_urls(host: str, port: int, lan_ip: str | None = None) -> dict:
    """Ссылки на экран, ТВ и пульт для адреса прослушивания host.

    Для 0.0.0.0 / :: адрес в сети определяется автоматически (или берётся lan_ip);
    IPv6-адреса берутся в квадратные скобки.
    """
    local_url = f"http://127.0.0.1:{port}/"
    lan_enabled = host not in LOOPBACK_HOSTS
    ip = None
    if lan_enabled:
        ip = (lan_ip or detect_lan_ip()) if host in WILDCARD_HOSTS else host
    if ip and ":" in ip and not ip.startswith("["):
        ip = f"[{ip}]"
    lan_base = f"http://{ip}:{port}" if ip else None
    base = lan_base or f"http://127.0.0.1:{port}"
    return {
        "lan_enabled": lan_enabled,
        "local_url": local_url,
        "lan_base": lan_base,
        "lan_url": f"{lan_base}/" if lan_base else None,
        "tv_url": f"{base}/?tv=1",
        "remote_url": f"{base}/remote",
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="chromatica", description="Визуализация музыки на WebGL2")
    parser.add_argument("--fps", type=float, default=60.0, help="частота отправки кадров анализа (60)")
    parser.add_argument("--port", type=int, default=8762, help="порт веб-интерфейса (8762)")
    parser.add_argument("--host", default=None, help="адрес прослушивания (по умолчанию 127.0.0.1, с --lan — 0.0.0.0)")
    parser.add_argument("--lan", action="store_true", help="открыть доступ по локальной сети для ТВ и телефона (0.0.0.0)")
    parser.add_argument("--no-browser", action="store_true", help="не открывать браузер")
    parser.add_argument("--silent", action="store_true", help="без захвата звука (проверка интерфейса)")
    parser.add_argument("--demo", action="store_true", help="встроенный синтетический трек вместо системного звука")
    return parser.parse_args(argv)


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
    host = args.host or ("0.0.0.0" if args.lan else "127.0.0.1")
    urls = build_urls(host, args.port)
    local_url, lan_base, lan_enabled = urls["local_url"], urls["lan_base"], urls["lan_enabled"]

    info = {
        "device": source.device_name,
        "sample_rate": source.sample_rate,
        "port": args.port,
        **{k: v for k, v in urls.items() if k != "lan_base"},
    }
    services = Services(engine, palettes, hub, settings, info, fps=args.fps)
    app = create_app(services)

    log.info("Экран: %s", local_url)
    if lan_enabled and lan_base:
        log.info("ТВ-экран (Wi-Fi): %s/?tv=1", lan_base)
        log.info("Пульт (телефон):  %s/remote", lan_base)
    if not args.no_browser:
        webbrowser.open(local_url)
    try:
        web.run_app(app, host=host, port=args.port, print=None)
    finally:
        engine.stop()


if __name__ == "__main__":
    main()
