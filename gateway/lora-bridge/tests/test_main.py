import struct

from lora_bridge import main as m
from lora_bridge import protocol as p
from lora_bridge import serial_link as link

TELEMETRY_BODY = p.encode_telemetry(p.Telemetry(di=[1, 0, 1, 0], do=[1, 0], ai_mv=[4950, 120], uptime_s=86400))


def rx_frame(src=3, seq=7, msg_type=p.MsgType.TELEMETRY, body=TELEMETRY_BODY, rssi=-78):
    return bytes([link.SER_RX]) + struct.pack("<hBBBB", rssi, src, 0, seq, msg_type) + body


def test_rx_frame_becomes_json_message():
    rx = link.parse_frame(rx_frame())
    msg = m.rx_to_message(rx)
    assert msg["node"] == "03"
    assert msg["seq"] == 7
    assert msg["rssi"] == -78
    assert msg["di"] == [1, 0, 1, 0]
    assert msg["ai_mv"] == [4950, 120]


class FakeBridge(m.Bridge):
    def __init__(self):
        super().__init__()
        self.published = []

    def publish(self, t, payload, retain=False):
        self.published.append((t, payload))


def test_bridge_publishes_status_and_telemetry_once():
    b = FakeBridge()
    encoded = p.cobs_encode(rx_frame())
    b.handle_serial_frame(encoded)
    b.handle_serial_frame(encoded)  # repetida: descartada
    topics = [t for t, _ in b.published]
    assert topics == ["idc/gw1/node/03/status", "idc/gw1/node/03/telemetry"]


def test_bridge_ignores_garbage():
    b = FakeBridge()
    b.handle_serial_frame(p.cobs_encode(b"\x99\x01"))
    assert b.published == []
