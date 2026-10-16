"""Отправка кадров по протоколу DDP (Distributed Display Protocol), который понимает WLED.

Пакет: 10 байт заголовка + до 1440 байт RGB. Кадр длиннее режется на
несколько пакетов; флаг PUSH на последнем говорит устройству показать кадр.
"""

from __future__ import annotations

import logging
import socket
import struct

DDP_PORT = 4048
MAX_DATA = 1440  # 480 RGB-пикселей, влезает в один Ethernet-кадр
FLAG_VER1 = 0x40
FLAG_PUSH = 0x01
TYPE_RGB24 = 0x0B
DEST_DISPLAY = 0x01

log = logging.getLogger(__name__)


def build_packets(data: bytes, sequence: int) -> list[bytes]:
    packets = []
    for offset in range(0, len(data), MAX_DATA):
        chunk = data[offset : offset + MAX_DATA]
        flags = FLAG_VER1 | (FLAG_PUSH if offset + len(chunk) >= len(data) else 0)
        header = struct.pack("!BBBBIH", flags, sequence, TYPE_RGB24, DEST_DISPLAY, offset, len(chunk))
        packets.append(header + chunk)
    return packets


class DdpOutput:
    def __init__(self, host: str, port: int = DDP_PORT):
        self.address = (host, port)
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sequence = 0
        self._failing = False

    def send(self, rgb: bytes) -> None:
        self._sequence = self._sequence % 15 + 1  # 1..15; 0 означает «без номера»
        try:
            for packet in build_packets(rgb, self._sequence):
                self._socket.sendto(packet, self.address)
        except OSError as error:
            if not self._failing:
                log.warning("DDP %s:%d недоступен: %s", *self.address, error)
            self._failing = True
        else:
            if self._failing:
                log.info("DDP %s:%d снова доступен", *self.address)
            self._failing = False

    def close(self) -> None:
        self._socket.close()
