"""Ленты: что показываем, сколько светодиодов, как часто слать кадры и как
находить их в сети.

Лента узнаётся по MAC-адресу, который WLED отдаёт в `/json/info`, поэтому
смена IP (DHCP) ей не страшна: если по старому адресу никто не отвечает,
менеджер ищет её MAC в локальной сети и сам переезжает на новый адрес.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import socket
import threading
import time
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

from chromatica.analysis.features import Features
from chromatica.effects.base import Effect
from chromatica.effects.strip import EFFECTS
from chromatica.output.ddp import DdpOutput
from chromatica.palette import Palette
from chromatica.room import Placement, Room, Space, Stage, make_stage, pixel_order, unplaced
from chromatica.settings import Settings

# Сколько кадров в секунду плата стабильно принимает по Wi-Fi.
# ESP8266 с 207 светодиодами показывает до ~43 (потолок — «FPS limit» 42 в WLED);
# с 450 светодиодами он держал лишь 25. Длинной ленте можно задать частоту вручную.
DEFAULT_FPS = {"esp8266": 40.0, "esp32": 60.0}
FALLBACK_LEDS = 60  # пока лента ни разу не ответила
PREVIEW_KEY = "preview"

log = logging.getLogger(__name__)


@dataclass
class Device:
    name: str  # имя из WLED
    n_leds: int
    fps: float
    output: DdpOutput | None = None  # None: только превью
    host: str = ""
    arch: str = ""
    brightness: float = 1.0
    enabled: bool = True  # False: кадры не шлются, лента показывает собственные эффекты WLED
    effect: Effect | None = field(default=None, repr=False)
    next_send: float = 0.0
    mac: str = ""
    label: str = ""  # имя, данное в интерфейсе
    version: str = ""
    online: bool = True
    fps_override: float | None = None
    reverse: bool = False  # лента подключена «с другого конца»
    shift: int = 0  # сдвиг картинки вдоль ленты, светодиодов
    identify_until: float = 0.0  # мигает белым до этого момента, чтобы найти её глазами
    last_probe: float = 0.0
    offline_since: float = 0.0
    placement: Placement | None = None  # место в комнате; None — не размечена
    stage: Stage = field(default_factory=Stage, repr=False)  # общая для всех лент, ставит менеджер
    _space: tuple | None = field(default=None, repr=False)  # (ключ, Space)

    @property
    def key(self) -> str:
        return self.mac or self.host or PREVIEW_KEY

    @property
    def title(self) -> str:
        return self.label or self.name or self.host

    @property
    def effect_name(self) -> str:
        return self.effect.name if self.effect else ""

    def set_effect(self, name: str) -> bool:
        if name not in EFFECTS or name == self.effect_name:
            return False
        self.effect = EFFECTS[name](self.n_leds)
        return True

    def layout(self) -> np.ndarray:
        """Места физических светодиодов по порядку, [n, 3] в метрах."""
        return self.placement.positions(self.n_leds) if self.placement else unplaced(self.n_leds)

    @property
    def space(self) -> Space:
        """Места светодиодов в порядке пикселей эффекта (до разворота и сдвига)."""
        key = (self.placement, self.n_leds, self.shift, self.reverse, id(self.stage))
        if self._space is None or self._space[0] != key:
            positions = self.layout()[pixel_order(self.n_leds, self.shift, self.reverse)]
            self._space = (key, Space(positions.astype(np.float32), self.stage, self.placement is not None,
                                        self.placement.role if self.placement else "other", self.key))
        return self._space[1]

    def render(self, f: Features, dt: float, palette: Palette) -> np.ndarray:
        self.effect.space = self.space
        return self.effect.render(f, dt, palette)

    def resize(self, n_leds: int) -> None:
        if n_leds != self.n_leds and n_leds > 0:
            self.n_leds = n_leds
            if self.effect is not None:
                self.effect = EFFECTS[self.effect.name](n_leds)

    @property
    def default_fps(self) -> float:
        return DEFAULT_FPS.get(self.arch, 30.0) if self.output is not None else 60.0

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "name": self.title,
            "wled_name": self.name,
            "label": self.label,
            "host": self.host,
            "mac": self.mac,
            "arch": self.arch,
            "version": self.version,
            "online": self.online,
            "preview": self.output is None,
            "n_leds": self.n_leds,
            "fps": self.fps,
            "fps_override": self.fps_override,
            "default_fps": self.default_fps,
            "reverse": self.reverse,
            "shift": self.shift,
            "effect": self.effect_name,
            "brightness": self.brightness,
            "enabled": self.enabled,
            "place": self.placement.to_dict() if self.placement else None,
            # Для схемы комнаты: места физических светодиодов, сантиметры.
            "layout": np.rint(self.layout() * 100).astype(int).tolist() if self.placement else None,
        }

    def to_record(self) -> dict:
        """Что сохраняется в settings.json."""
        return {
            "host": self.host,
            "mac": self.mac,
            "label": self.label,
            "name": self.name,
            "leds": self.n_leds,
            "arch": self.arch,
            "fps": self.fps_override,
            "reverse": self.reverse,
            "shift": self.shift,
            "effect": self.effect_name,
            "brightness": self.brightness,
            "enabled": self.enabled,
            "place": self.placement.to_dict() if self.placement else None,
        }

    def apply_info(self, info: dict) -> bool:
        """Обновляет ленту по ответу WLED; True, если что-то изменилось."""
        before = (self.name, self.n_leds, self.arch, self.version, self.mac, self.fps)
        self.name = str(info.get("name") or self.name or self.host)
        self.arch = str(info.get("arch", self.arch)).lower()
        self.version = str(info.get("ver", self.version))
        self.mac = str(info.get("mac") or self.mac).lower()
        self.resize(int(info.get("leds", {}).get("count", self.n_leds)))
        self.fps = self.fps_override or self.default_fps
        return before != (self.name, self.n_leds, self.arch, self.version, self.mac, self.fps)


def probe_wled(host: str, timeout: float = 2.0, quiet: bool = False) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://{host}/json/info", timeout=timeout) as response:
            info = json.load(response)
    except (OSError, ValueError) as error:
        if not quiet:
            log.warning("WLED %s не отвечает: %s", host, error)
        return None
    if not isinstance(info, dict) or "leds" not in info:
        return None
    return info


def wled_device(host: str, fps: float | None = None, info: dict | None = None) -> Device:
    """Лента по адресу WLED; если ответ WLED известен, сразу узнаёт число светодиодов и плату."""
    device = Device(name=host, n_leds=FALLBACK_LEDS, fps=30.0, output=DdpOutput(host), host=host, fps_override=fps)
    if info is not None:
        device.apply_info(info)
    else:
        device.online = False
        device.fps = fps or device.default_fps
    return device


def preview_device(n_leds: int) -> Device:
    return Device(name="Превью", n_leds=n_leds, fps=60.0)


def local_subnets(extra_hosts: list[str] = ()) -> list[ipaddress.IPv4Network]:
    """Сети /24, в которых стоит искать ленты: свои адреса ПК и адреса известных лент."""
    addresses = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addresses.add(info[4][0])
    except OSError:
        pass
    try:  # адрес интерфейса, через который идёт трафик наружу (пакеты не отправляются)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            addresses.add(s.getsockname()[0])
    except OSError:
        pass
    addresses.update(extra_hosts)
    nets = []
    for address in addresses:
        try:
            ip = ipaddress.IPv4Address(address)
        except ValueError:
            continue
        if ip.is_private and not ip.is_loopback and not ip.is_link_local:
            net = ipaddress.IPv4Network(f"{ip}/24", strict=False)
            if net not in nets:
                nets.append(net)
    return nets


def scan_network(extra_hosts: list[str] = (), timeout: float = 0.8) -> list[dict]:
    """Опрашивает все адреса локальных /24 и возвращает ответы WLED (с полем host)."""
    hosts = [str(ip) for net in local_subnets(extra_hosts) for ip in net.hosts()]
    found = []

    def probe(host: str) -> None:
        info = probe_wled(host, timeout=timeout, quiet=True)
        if info is not None:
            found.append({**info, "host": host})

    with ThreadPoolExecutor(max_workers=64) as pool:
        list(pool.map(probe, hosts))
    return sorted(found, key=lambda info: ipaddress.IPv4Address(info["host"]))


class DeviceManager:
    """Список лент: загрузка из настроек, добавление и удаление, слежение за связью.

    Список заменяется целиком (`devices`), поэтому поток отрисовки может читать
    его без блокировок. `on_change(devices)` зовётся после каждого изменения.
    """

    def __init__(self, settings: Settings, default_effect: str, preview_leds: int = 60):
        self.settings = settings
        self.default_effect = default_effect
        self.preview_leds = preview_leds
        self.devices: list[Device] = []
        self.on_change: Callable[[list[Device]], None] | None = None
        self._lock = threading.RLock()
        self._running = False
        self._last_scan = 0.0
        self._preview: Device | None = None
        self.room = Room.from_dict(settings.get("room"))

    # ---------- загрузка ----------

    def load(self, cli_hosts: list[tuple[str, float | None]] = ()) -> list[Device]:
        records = [r for r in self.settings.get("strips", []) if isinstance(r, dict) and r.get("host")]
        known = {r["host"] for r in records}
        # Старый формат: настройки лент по IP-адресу.
        for host, values in self.settings.get("devices").items():
            if host != PREVIEW_KEY and host not in known:
                records.append({"host": host, **values})
                known.add(host)
        for host, fps in cli_hosts:
            if host not in known:
                records.append({"host": host, "fps": fps})
                known.add(host)
            elif fps:
                next(r for r in records if r["host"] == host)["fps"] = fps

        with ThreadPoolExecutor(max_workers=16) as pool:
            infos = list(pool.map(lambda r: probe_wled(r["host"], timeout=1.5), records))
        devices = []
        for record, info in zip(records, infos):
            device = self._from_record(record, info)
            devices.append(device)
            state = f"{device.n_leds} светодиодов, {device.fps:g} кадров/с" if device.online else "не в сети"
            log.info("Лента %s (%s): %s", device.title, device.host, state)
        if "devices" in self.settings.data:  # перенесли в новый формат
            del self.settings.data["devices"]
        self._set(devices)
        return self.devices

    def _from_record(self, record: dict, info: dict | None) -> Device:
        fps = record.get("fps")
        device = Device(
            name=str(record.get("name") or record["host"]),
            n_leds=int(record.get("leds") or FALLBACK_LEDS),
            fps=30.0,
            output=DdpOutput(record["host"]),
            host=record["host"],
            arch=str(record.get("arch", "")),
            mac=str(record.get("mac", "")),
            label=str(record.get("label", "")),
            fps_override=float(fps) if fps else None,
            reverse=bool(record.get("reverse", False)),
            shift=int(record.get("shift", 0)),
            brightness=float(record.get("brightness", 1.0)),
            enabled=bool(record.get("enabled", True)),
            placement=Placement.from_dict(record["place"]) if isinstance(record.get("place"), dict) else None,
            online=info is not None,
            last_probe=time.monotonic(),
        )
        if info is not None:
            device.apply_info(info)
        else:
            device.fps = device.fps_override or device.default_fps
            device.offline_since = time.monotonic()
        device.set_effect(str(record.get("effect") or self.default_effect)) or device.set_effect(self.default_effect)
        return device

    def _set(self, strips: list[Device], persist: bool = True) -> None:
        """Ставит новый список; если лент нет, показывает одну ленту-превью."""
        with self._lock:
            if strips:
                self.devices = strips
            else:
                if self._preview is None:
                    self._preview = preview_device(self.preview_leds)
                    saved = self.settings.get(PREVIEW_KEY)
                    self._preview.set_effect(saved.get("effect", self.default_effect)) or self._preview.set_effect(self.default_effect)
                    self._preview.brightness = float(saved.get("brightness", 1.0))
                self.devices = [self._preview]
            self.relayout()
            if persist:
                self.save()
        if self.on_change is not None:
            self.on_change(self.devices)

    def save(self) -> None:
        if self._preview is not None:
            self.settings.data[PREVIEW_KEY] = {"effect": self._preview.effect_name, "brightness": self._preview.brightness}
        self.settings.set("strips", [d.to_record() for d in self.strips])

    def relayout(self) -> None:
        """Пересчитать общую сцену: фокус и размах комнаты зависят от всех лент."""
        stage = make_stage(self.room, [(d.placement, d.layout()) for d in self.devices if d.placement])
        for device in self.devices:
            device.stage = stage

    def set_room(self, values: dict) -> None:
        self.room = Room.from_dict({**self.room.to_dict(), **values})
        self.settings.set("room", self.room.to_dict())
        self.changed()

    def changed(self) -> None:
        """Поля ленты поменяли снаружи: сохранить и разослать."""
        self.relayout()
        self.save()
        if self.on_change is not None:
            self.on_change(self.devices)

    def find(self, key: str) -> Device | None:
        return next((d for d in self.devices if d.key == key), None)

    @property
    def strips(self) -> list[Device]:
        return [d for d in self.devices if d.output is not None]

    # ---------- изменения из интерфейса (блокирующие: звать из пула потоков) ----------

    def add(self, host: str, info: dict | None = None) -> tuple[bool, str]:
        host = host.strip()
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            try:
                host = socket.gethostbyname(host)
            except OSError:
                return False, f"Не удалось найти адрес «{host}»"
        info = info or probe_wled(host, timeout=2.0)
        if info is None:
            return False, f"По адресу {host} WLED не отвечает"
        mac = str(info.get("mac", "")).lower()
        with self._lock:
            for device in self.strips:
                if (mac and device.mac == mac) or device.host == host:
                    return False, f"Лента «{device.title}» уже добавлена"
            device = self._from_record({"host": host}, info)
            self._set([*self.strips, device])
        log.info("Добавлена лента %s (%s)", device.title, host)
        return True, f"Добавлена лента «{device.title}»"

    def remove(self, key: str) -> None:
        with self._lock:
            device = self.find(key)
            if device is None or device.output is None:
                return
            self._set([d for d in self.strips if d is not device])
        device.output.close()

    def identify(self, key: str, seconds: float = 2.5) -> None:
        device = self.find(key)
        if device is not None:
            device.identify_until = time.perf_counter() + seconds

    def scan(self) -> list[dict]:
        found = scan_network([d.host for d in self.strips])
        self._last_scan = time.monotonic()
        known = {d.mac for d in self.strips if d.mac}
        self._rehome(found)
        return [
            {
                "host": info["host"],
                "mac": str(info.get("mac", "")).lower(),
                "name": info.get("name", ""),
                "leds": info.get("leds", {}).get("count", 0),
                "arch": info.get("arch", ""),
                "known": str(info.get("mac", "")).lower() in known,
            }
            for info in found
        ]

    # ---------- слежение за связью ----------

    def start(self) -> None:
        self._running = True
        threading.Thread(target=self._monitor, name="devices", daemon=True).start()

    def stop(self) -> None:
        self._running = False

    def _monitor(self) -> None:
        while self._running:
            time.sleep(2.0)
            now = time.monotonic()
            changed = False
            for device in self.strips:
                interval = 15.0 if device.online else 5.0
                if now - device.last_probe < interval:
                    continue
                device.last_probe = now
                info = probe_wled(device.host, timeout=1.5, quiet=True)
                if info is not None and device.mac and str(info.get("mac", "")).lower() != device.mac:
                    info = None  # по этому адресу теперь другая плата
                if info is not None:
                    if not device.online:
                        log.info("Лента %s (%s) снова в сети", device.title, device.host)
                    changed |= device.apply_info(info) or not device.online
                    device.online = True
                elif device.online:
                    log.warning("Лента %s (%s) не отвечает", device.title, device.host)
                    device.online = False
                    device.offline_since = now
                    changed = True
            lost = [d for d in self.strips if not d.online and d.mac and now - d.offline_since > 20.0]
            if lost and now - self._last_scan > 90.0:
                self._last_scan = now
                changed |= self._rehome(scan_network([d.host for d in self.strips]))
            if changed:
                self.changed()

    def _rehome(self, found: list[dict]) -> bool:
        """Ленты, которые нашлись по MAC на новом адресе, переезжают на него."""
        by_mac = {str(info.get("mac", "")).lower(): info for info in found}
        moved = False
        for device in self.strips:
            info = by_mac.get(device.mac) if device.mac else None
            if info is None:
                continue
            if info["host"] != device.host:
                log.info("Лента %s переехала: %s → %s", device.title, device.host, info["host"])
                device.host = info["host"]
                device.output.address = (info["host"], device.output.address[1])
                moved = True
            if not device.online:
                device.online = True
                moved = True
            device.apply_info(info)
        if moved:
            self.save()
        return moved
