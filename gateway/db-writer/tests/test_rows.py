from datetime import datetime, timezone

import pytest

from db_writer import rows
from db_writer.rows import InvalidMessage, Topic

# Mesmo formato publicado pelo lora-bridge (rx_to_message) e pelo simulador
TELEMETRY = {
    "node": "03", "seq": 202, "type": "telemetry", "rssi": -86, "ts": "2026-11-03T23:19:49+00:00",
    "di": [0, 0, 0, 1], "do": [1, 0], "ai_mv": [6036, 5003], "uptime_s": 1453,
}


def test_parse_topic_node():
    assert rows.parse_topic("idc/gw1/node/03/telemetry") == Topic("gw1", "03", "telemetry")
    assert rows.parse_topic("idc/gw1/node/03/cmd/ack") == Topic("gw1", "03", "cmd/ack")


def test_parse_topic_gateway():
    assert rows.parse_topic("idc/gw1/gateway/status") == Topic("gw1", None, "gateway_status")


@pytest.mark.parametrize("topic", ["idc/gw1", "outro/gw1/node/03/telemetry", "idc/gw1/gateway/x"])
def test_parse_topic_invalido(topic):
    with pytest.raises(InvalidMessage):
        rows.parse_topic(topic)


def test_telemetry_row():
    row = rows.telemetry_row(Topic("gw1", "03", "telemetry"), TELEMETRY)
    assert row == {
        "ts": datetime(2026, 11, 3, 23, 19, 49, tzinfo=timezone.utc),
        "gateway_id": "gw1", "no_id": "03", "seq": 202,
        "di0": 0, "di1": 0, "di2": 0, "di3": 1, "do0": 1, "do1": 0,
        "ai0_mv": 6036, "ai1_mv": 5003, "rssi": -86, "snr": None, "uptime_s": 1453,
    }


def test_telemetry_row_canais_faltando():
    payload = {**TELEMETRY, "di": [1], "ai_mv": []}
    row = rows.telemetry_row(Topic("gw1", "03", "telemetry"), payload)
    assert (row["di0"], row["di1"], row["di3"]) == (1, None, None)
    assert row["ai0_mv"] is None


def test_telemetry_row_ignora_outros_tipos():
    evento = {"node": "03", "seq": 5, "type": "event", "rssi": -80, "ts": "2026-11-03T23:19:49+00:00",
              "payload_hex": "000101"}
    assert rows.telemetry_row(Topic("gw1", "03", "telemetry"), evento) is None


def test_telemetry_row_ts_invalido():
    with pytest.raises(InvalidMessage):
        rows.telemetry_row(Topic("gw1", "03", "telemetry"), {**TELEMETRY, "ts": "ontem"})


def test_online_value():
    assert rows.online_value({"online": False}) is False
    with pytest.raises(InvalidMessage):
        rows.online_value({"online": "sim"})
