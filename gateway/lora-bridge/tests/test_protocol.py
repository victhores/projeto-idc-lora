import os

import pytest

from lora_bridge import protocol as p

# Mesmo vetor de firmware/node/test/test_protocol/test_main.cpp
TELEMETRY_FRAME = bytes.fromhex("421303003207000a05015613780080510100feae")


def test_crc16_check_value():
    assert p.crc16(b"123456789") == 0x29B1


def test_encode_matches_firmware():
    payload = p.encode_telemetry(p.Telemetry(di=[1, 0, 1, 0], do=[1, 0], ai_mv=[4950, 120], uptime_s=86400))
    frame = p.Frame(net_id=0x42, type=p.MsgType.TELEMETRY, src=3, dst=0, seq=1842, payload=payload)
    assert p.encode(frame) == TELEMETRY_FRAME


def test_decode_telemetry():
    frame = p.decode(TELEMETRY_FRAME)
    assert frame.src == 3 and frame.seq == 1842 and frame.type == p.MsgType.TELEMETRY
    t = p.decode_telemetry(frame.payload, 4, 2)
    assert t.di == [1, 0, 1, 0]
    assert t.do == [1, 0]
    assert t.ai_mv == [4950, 120]
    assert t.uptime_s == 86400


def test_decode_rejects_bad_crc():
    bad = bytearray(TELEMETRY_FRAME)
    bad[10] ^= 0xFF
    with pytest.raises(p.ProtocolError):
        p.decode(bytes(bad))


@pytest.mark.parametrize(
    "data",
    [b"", b"\x00", b"\x11\x00\x22", bytes([1] * 253), bytes([1] * 254), bytes(i % 256 for i in range(600)), os.urandom(300)],
)
def test_cobs_roundtrip(data):
    enc = p.cobs_encode(data)
    assert 0 not in enc
    assert p.cobs_decode(enc) == data
