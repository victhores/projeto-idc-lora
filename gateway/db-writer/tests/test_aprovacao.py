"""Aprovacao de nos: no novo entra como pendente e so tem dados gravados depois de aprovado.

Usa uma conexao falsa que imita o que o banco responderia, sem precisar de PostgreSQL.
"""

from contextlib import contextmanager

from db_writer import main
from db_writer.rows import Topic

TELEMETRY = {"seq": 1, "motivo": "boot", "di": [0, 0, 0, 0], "do": [0, 0], "ai_mv": [0, 0],
             "rssi": -70, "snr": 8, "perdidos": 0, "ts": "2026-11-19T10:00:00-03:00"}
STATUS = {"online": True, "ts": "2026-11-19T10:00:00-03:00"}
GW_STATUS = {"online": True}


class FakeCursor:
    def __init__(self, rowcount=0, row=None):
        self.rowcount = rowcount
        self._row = row

    def fetchone(self):
        return self._row


class FakeConn:
    """Guarda os SQL executados. `nos` = {no_id: situacao} ja cadastrados no banco."""

    closed = False

    def __init__(self, nos=None):
        self.nos = dict(nos or {})
        self.executados = []

    @contextmanager
    def transaction(self):
        yield

    def execute(self, sql, params=None):
        self.executados.append(sql)
        no = params.get("no") if isinstance(params, dict) else None
        if sql is main.SQL_NO_NOVO:
            if no in self.nos:
                return FakeCursor(rowcount=0)
            self.nos[no] = "pendente"
            return FakeCursor(rowcount=1)
        if sql in (main.SQL_NO_VISTO, main.SQL_NO_SITUACAO):
            return FakeCursor(row=(self.nos[no],) if no in self.nos else None)
        return FakeCursor(rowcount=1)


def gravar(conn, topic, payload):
    w = main.Writer()
    w.conn = conn
    w.write(topic, payload)
    return conn


def test_no_novo_fica_pendente_e_nao_grava_telemetria():
    conn = gravar(FakeConn(), Topic("gw1", "F0D0", "telemetry"), TELEMETRY)
    assert conn.nos == {"F0D0": "pendente"}
    assert main.SQL_TELEMETRIA not in conn.executados


def test_no_pendente_continua_sem_gravar():
    conn = gravar(FakeConn({"F0D0": "pendente"}), Topic("gw1", "F0D0", "telemetry"), TELEMETRY)
    assert main.SQL_NO_VISTO in conn.executados          # aparece como visto na tela de aprovacao
    assert main.SQL_TELEMETRIA not in conn.executados


def test_no_aprovado_grava_telemetria():
    conn = gravar(FakeConn({"F0D0": "aprovado"}), Topic("gw1", "F0D0", "telemetry"), TELEMETRY)
    assert main.SQL_TELEMETRIA in conn.executados


def test_no_rejeitado_nao_grava_e_nao_volta_a_pendente():
    conn = gravar(FakeConn({"F0D0": "rejeitado"}), Topic("gw1", "F0D0", "telemetry"), TELEMETRY)
    assert conn.nos == {"F0D0": "rejeitado"}
    assert main.SQL_TELEMETRIA not in conn.executados


def test_status_de_no_desconhecido_nao_cadastra():
    # So telemetria cadastra no novo; status, diag e cmd/ack de id desconhecido sao ignorados
    conn = gravar(FakeConn(), Topic("gw1", "BEEF", "status"), STATUS)
    assert conn.nos == {}
    assert main.SQL_NO_NOVO not in conn.executados
    assert main.SQL_STATUS_NO not in conn.executados


def test_status_de_no_aprovado_grava():
    conn = gravar(FakeConn({"F0D0": "aprovado"}), Topic("gw1", "F0D0", "status"), STATUS)
    assert main.SQL_STATUS_NO in conn.executados


def test_topico_do_gateway_nao_depende_de_aprovacao():
    conn = gravar(FakeConn(), Topic("gw1", None, "gateway/status"), GW_STATUS)
    assert main.SQL_STATUS_GATEWAY in conn.executados
