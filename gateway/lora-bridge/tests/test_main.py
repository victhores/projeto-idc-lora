import struct

from lora_bridge import main as m
from lora_bridge import protocol as p

TELEMETRY_FRAME = bytes.fromhex("421303003207000a05015613780080510100feae")


def test_split_radio_frame_and_message():
    raw = struct.pack("<hb", -78, 38) + TELEMETRY_FRAME
    rssi, snr, packet = m.split_radio_frame(raw)
    assert (rssi, snr) == (-78, 9.5)
    msg = m.frame_to_message(p.decode(packet), rssi, snr)
    assert msg["node"] == "03"
    assert msg["di"] == [1, 0, 1, 0]
    assert msg["ai_mv"] == [4950, 120]
