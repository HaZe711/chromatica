import socket
import struct

from chromatica.output.ddp import MAX_DATA, DdpOutput, build_packets


def parse(packet: bytes):
    flags, seq, dtype, dest, offset, length = struct.unpack("!BBBBIH", packet[:10])
    return flags, seq, dtype, dest, offset, length, packet[10:]


def test_single_packet_frame():
    data = bytes(range(180))  # 60 светодиодов
    (packet,) = build_packets(data, 3)
    flags, seq, dtype, dest, offset, length, payload = parse(packet)
    assert flags == 0x41 and seq == 3 and dtype == 0x0B and dest == 1
    assert offset == 0 and length == 180 and payload == data


def test_long_frame_is_split_and_pushed_once():
    data = bytes(i % 256 for i in range(1000 * 3))
    packets = [parse(p) for p in build_packets(data, 1)]
    assert [p[4] for p in packets] == [0, MAX_DATA, 2 * MAX_DATA]
    assert [p[0] & 0x01 for p in packets] == [0, 0, 1]
    assert b"".join(p[6] for p in packets) == data


def test_sends_to_udp_listener():
    receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    receiver.bind(("127.0.0.1", 0))
    receiver.settimeout(1.0)
    output = DdpOutput("127.0.0.1", receiver.getsockname()[1])
    try:
        output.send(b"\x01\x02\x03" * 10)
        output.send(b"\x04\x05\x06" * 10)
        first, second = parse(receiver.recv(2048)), parse(receiver.recv(2048))
        assert first[6] == b"\x01\x02\x03" * 10
        assert (first[1], second[1]) == (1, 2)
    finally:
        output.close()
        receiver.close()
