import pytest

from lora_bridge import protocol as p
from lora_bridge import serial_link as link


def test_parse_rx():
    frame = bytes([0x01, 0xB2, 0xFF, 0x03, 0x00, 0x2A, 0x03]) + b"\x05\x01"
    rx = link.parse_frame(frame)
    assert isinstance(rx, link.RxMessage)
    assert (rx.rssi, rx.src, rx.dst, rx.seq) == (-78, 3, 0, 42)
    assert rx.type == p.MsgType.TELEMETRY
    assert rx.body == b"\x05\x01"


def test_parse_tx_result_and_ready():
    assert link.parse_frame(b"\x02\x07\x01") == link.TxResult(ref=7, ok=True)
    assert link.parse_frame(b"\x03\x00") == link.Ready(ok=False)


def test_build_tx():
    frame = link.build_tx(5, 3, p.MsgType.CMD_WRITE, b"\x11\x00\x01\x01\x00")
    assert frame == bytes([0x10, 5, 3, 1, 0x05, 0x11, 0x00, 0x01, 0x01, 0x00])


@pytest.mark.parametrize("bad", [b"", b"\x01\x00", b"\x02\x01", b"\x7f", bytes([0x01, 0, 0, 3, 0, 1, 0x0F])])
def test_parse_rejects_bad_frames(bad):
    with pytest.raises(p.ProtocolError):
        link.parse_frame(bad)
