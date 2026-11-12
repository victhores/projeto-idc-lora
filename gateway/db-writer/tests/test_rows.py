from datetime import datetime, timedelta, timezone

import pytest

from db_writer import main, rows
from db_writer.rows import InvalidMessage, Topic

# Exemplos de docs/topicos-mqtt.md (publicados pelo lora-ponte)
TELEMETRY = {"node": "1A2B", "seq": 12, "motivo": "mudanca_di", "di": [1, 0, 0, 0], "do": [0, 0],
             "ai_mv": [4950, None], "rssi": -61, "snr": 9, "perdidos": 0, "ts": "2026-11-11T10:15:02-03:00"}
DIAG = {"online": True, "recebidos": 360, "perdidos": 2, "duplicados": 5, "rssi": -61, "snr": 9,
        "visto_ha_s": 3.2, "ts": "2026-11-11T10:16:00-03:00"}
CMD_ACK = {"id": 17, "resultado": "ok", "tentativas": 1, "ts": "2026-11-11T10:15:04-03:00"}
BRT = timezone(timedelta(hours=-3))
T_NODE = Topic("gw1", "1A2B", "telemetry")


def test_parse_topic_node():
    assert rows.parse_topic("idc/gw1/node/1A2B/telemetry") == T_NODE
    assert rows.parse_topic("idc/gw1/node/1a2b/cmd/ack") == Topic("gw1", "1A2B", "cmd/ack")


def test_parse_topic_gateway():
    assert rows.parse_topic("idc/gw1/gateway/status") == Topic("gw1", None, "gateway/status")
    assert rows.parse_topic("idc/gw1/gateway/enlace") == Topic("gw1", None, "gateway/enlace")


@pytest.mark.parametrize("topic", ["idc/gw1", "outro/gw1/node/1A2B/telemetry", "idc/gw1/x/1A2B/telemetry"])
def test_parse_topic_invalido(topic):
    with pytest.raises(InvalidMessage):
        rows.parse_topic(topic)


def test_telemetry_row():
    assert rows.telemetry_row(T_NODE, TELEMETRY) == {
        "ts": datetime(2026, 11, 11, 10, 15, 2, tzinfo=BRT),
        "gateway_id": "gw1", "no_id": "1A2B", "seq": 12, "motivo": "mudanca_di",
        "di1": 1, "di2": 0, "di3": 0, "di4": 0, "do1": 0, "do2": 0,
        "ai1_mv": 4950, "ai2_mv": None, "rssi": -61, "snr": 9, "perdidos": 0,
    }


def test_telemetry_row_canais_faltando():
    row = rows.telemetry_row(T_NODE, {**TELEMETRY, "di": [1], "ai_mv": None})
    assert (row["di1"], row["di2"], row["di4"]) == (1, None, None)
    assert row["ai1_mv"] is None


def test_telemetry_row_ts_invalido():
    with pytest.raises(InvalidMessage):
        rows.telemetry_row(T_NODE, {**TELEMETRY, "ts": "ontem"})


def test_diag_row():
    row = rows.diag_row(Topic("gw1", "1A2B", "diag"), DIAG)
    assert (row["recebidos"], row["perdidos"], row["duplicados"]) == (360, 2, 5)
    assert row["ts"] == datetime(2026, 11, 11, 10, 16, tzinfo=BRT)


def test_cmd_ack_row():
    row = rows.cmd_ack_row(Topic("gw1", "1A2B", "cmd/ack"), CMD_ACK)
    assert (row["cmd_id"], row["resultado"], row["tentativas"], row["erro"]) == (17, "ok", 1, None)
    with pytest.raises(InvalidMessage):
        rows.cmd_ack_row(Topic("gw1", "1A2B", "cmd/ack"), {**CMD_ACK, "resultado": "talvez"})


def test_bool_field():
    assert rows.bool_field({"online": False}, "online") is False
    with pytest.raises(InvalidMessage):
        rows.bool_field({"online": "sim"}, "online")


def test_status_sem_ts_usa_agora():
    (sql, params), = main.statements_for(Topic("gw1", "1A2B", "status"), {"online": True})
    assert sql == main.SQL_STATUS_NO
    assert params["valor"] is True
    assert datetime.now(timezone.utc) - params["ts"] < timedelta(seconds=5)


@pytest.mark.parametrize("kind, payload, sql", [
    ("telemetry", TELEMETRY, main.SQL_TELEMETRIA),
    ("diag", DIAG, main.SQL_DIAG),
    ("cmd/ack", CMD_ACK, main.SQL_CMD_ACK),
    ("status", {"online": False, "ts": "2026-11-11T10:15:02-03:00"}, main.SQL_STATUS_NO),
])
def test_statements_for_no(kind, payload, sql):
    assert [s for s, _ in main.statements_for(Topic("gw1", "1A2B", kind), payload)] == [sql]


def test_statements_for_gateway():
    enlace = {"ok": False, "canal_ativo": "serial:/dev/serial0", "ts": "2026-11-11T10:15:02-03:00"}
    (sql, params), = main.statements_for(Topic("gw1", None, "gateway/enlace"), enlace)
    assert sql == main.SQL_ENLACE and params["valor"] is False and params["canal"] == "serial:/dev/serial0"
    assert main.statements_for(Topic("gw1", None, "gateway/status"), {"online": True})[0][0] == main.SQL_STATUS_GATEWAY


def test_topicos_nao_gravados():
    assert main.statements_for(Topic("gw1", "1A2B", "cmd"), {"do": [1, None]}) == []
