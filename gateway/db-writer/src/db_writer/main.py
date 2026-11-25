"""Ponto de entrada do db-writer.

Assina os topicos publicados pelo lora-ponte e grava no PostgreSQL (schema em
gateway/db/01-schema.sql). Configuracao por variaveis de ambiente: MQTT_HOST,
MQTT_PORT, MQTT_USER, MQTT_PASSWORD e as do libpq (PGHOST, PGUSER, PGPASSWORD,
PGDATABASE).

Sessao MQTT persistente (clean_session=False, QoS 1): se o db-writer cair, o broker
guarda as mensagens e entrega quando ele voltar.

Aprovacao de nos: um no novo (primeira telemetria) e cadastrado como 'pendente' e nada
dele e gravado ate alguem aprovar pelo dashboard (no.situacao = 'aprovado').
"""

from __future__ import annotations

import json
import logging
import os
import time

import paho.mqtt.client as mqtt
import psycopg

from . import rows
from .rows import InvalidMessage, Topic

log = logging.getLogger("db_writer")

MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD")

SUBSCRIPTIONS = [
    "idc/+/node/+/telemetry",
    "idc/+/node/+/status",
    "idc/+/node/+/diag",
    "idc/+/node/+/cmd/ack",
    "idc/+/gateway/status",
    "idc/+/gateway/enlace",
]

SQL_GATEWAY = "INSERT INTO gateway (id) VALUES (%s) ON CONFLICT DO NOTHING"
# No novo entra como 'pendente' (padrao da coluna): os dados dele so sao gravados depois de
# aprovado no dashboard. So a telemetria cadastra no novo: e a prova de que o no existe no
# radio (um cmd/ack, por exemplo, pode vir de um comando mandado para um id inventado).
SQL_NO_NOVO = "INSERT INTO no (gateway_id, id) VALUES (%(gw)s, %(no)s) ON CONFLICT DO NOTHING"
SQL_NO_VISTO = """
    UPDATE no SET visto_em = now(), ultimo_rssi = coalesce(%(rssi)s, ultimo_rssi)
    WHERE gateway_id = %(gw)s AND id = %(no)s
    RETURNING situacao
"""
SQL_NO_SITUACAO = "SELECT situacao FROM no WHERE gateway_id = %(gw)s AND id = %(no)s"
APROVADO = "aprovado"
# telemetry e diag sao retidos: a mesma mensagem volta a cada reconexao e a chave descarta.
SQL_TELEMETRIA = """
    INSERT INTO telemetria (ts, gateway_id, no_id, seq, motivo, di1, di2, di3, di4, do1, do2,
                            ai1_mv, ai2_mv, rssi, snr, perdidos)
    VALUES (%(ts)s, %(gateway_id)s, %(no_id)s, %(seq)s, %(motivo)s, %(di1)s, %(di2)s, %(di3)s,
            %(di4)s, %(do1)s, %(do2)s, %(ai1_mv)s, %(ai2_mv)s, %(rssi)s, %(snr)s, %(perdidos)s)
    ON CONFLICT DO NOTHING
"""
SQL_DIAG = """
    INSERT INTO diag_no (ts, gateway_id, no_id, recebidos, perdidos, duplicados, rssi, snr)
    VALUES (%(ts)s, %(gateway_id)s, %(no_id)s, %(recebidos)s, %(perdidos)s, %(duplicados)s,
            %(rssi)s, %(snr)s)
    ON CONFLICT DO NOTHING
"""
SQL_CMD_ACK = """
    INSERT INTO comando_ack (ts, gateway_id, no_id, cmd_id, resultado, tentativas, erro)
    VALUES (%(ts)s, %(gateway_id)s, %(no_id)s, %(cmd_id)s, %(resultado)s, %(tentativas)s, %(erro)s)
"""
# Estados so sao gravados quando mudam: os topicos sao retidos e voltam a cada reconexao.
SQL_STATUS_NO = """
    INSERT INTO status_no (ts, gateway_id, no_id, online)
    SELECT %(ts)s, %(gw)s, %(no)s, %(valor)s
    WHERE (SELECT online FROM status_no WHERE gateway_id = %(gw)s AND no_id = %(no)s
           ORDER BY ts DESC LIMIT 1) IS DISTINCT FROM %(valor)s
"""
SQL_STATUS_GATEWAY = """
    INSERT INTO status_gateway (ts, gateway_id, online)
    SELECT %(ts)s, %(gw)s, %(valor)s
    WHERE (SELECT online FROM status_gateway WHERE gateway_id = %(gw)s
           ORDER BY ts DESC LIMIT 1) IS DISTINCT FROM %(valor)s
"""
SQL_ENLACE = """
    INSERT INTO status_enlace (ts, gateway_id, ok, canal_ativo)
    SELECT %(ts)s, %(gw)s, %(valor)s, %(canal)s
    WHERE (SELECT ok FROM status_enlace WHERE gateway_id = %(gw)s
           ORDER BY ts DESC LIMIT 1) IS DISTINCT FROM %(valor)s
"""


def statements_for(t: Topic, payload: dict) -> list[tuple[str, object]]:
    """Comandos SQL para gravar uma mensagem (vazio se o topico nao e gravado)."""
    if t.kind == "telemetry":
        return [(SQL_TELEMETRIA, rows.telemetry_row(t, payload))]
    if t.kind == "diag":
        return [(SQL_DIAG, rows.diag_row(t, payload))]
    if t.kind == "cmd/ack":
        return [(SQL_CMD_ACK, rows.cmd_ack_row(t, payload))]
    if t.kind == "status":
        params = {"ts": rows.parse_ts(payload, required=False), "gw": t.gateway_id, "no": t.no_id,
                  "valor": rows.bool_field(payload, "online")}
        return [(SQL_STATUS_NO, params)]
    if t.kind == "gateway/status":
        params = {"ts": rows.parse_ts(payload, required=False), "gw": t.gateway_id,
                  "valor": rows.bool_field(payload, "online")}
        return [(SQL_STATUS_GATEWAY, params)]
    if t.kind == "gateway/enlace":
        params = {"ts": rows.parse_ts(payload, required=False), "gw": t.gateway_id,
                  "valor": rows.bool_field(payload, "ok"), "canal": payload.get("canal_ativo")}
        return [(SQL_ENLACE, params)]
    return []


class Writer:
    def __init__(self) -> None:
        self.conn: psycopg.Connection | None = None
        self.mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="db-writer", clean_session=False)
        if MQTT_USER:
            self.mqttc.username_pw_set(MQTT_USER, MQTT_PASSWORD)
        self.mqttc.on_connect = self.on_connect
        self.mqttc.on_message = self.on_message

    def connect_db(self) -> psycopg.Connection:
        while True:
            try:
                conn = psycopg.connect(autocommit=True)  # parametros vem das variaveis PG*
                log.info("Conectado ao PostgreSQL")
                return conn
            except psycopg.OperationalError as exc:
                log.error("PostgreSQL indisponivel (%s); nova tentativa em 5 s", exc)
                time.sleep(5)

    def write(self, t: Topic, payload: dict) -> None:
        statements = statements_for(t, payload)
        if not statements:
            return

        for attempt in (1, 2):
            if self.conn is None or self.conn.closed:
                self.conn = self.connect_db()
            try:
                with self.conn.transaction():
                    self.conn.execute(SQL_GATEWAY, (t.gateway_id,))
                    if t.no_id is not None and not self.no_aprovado(t, payload):
                        return
                    for sql, params in statements:
                        self.conn.execute(sql, params)
                return
            except psycopg.OperationalError as exc:
                log.warning("Falha ao gravar (tentativa %d): %s", attempt, exc)
                self.conn = None
        log.error("Mensagem perdida apos 2 tentativas: %s %s", t, payload)

    def no_aprovado(self, t: Topic, payload: dict) -> bool:
        """Cadastra o no se for novo (como pendente) e diz se os dados dele podem ser gravados."""
        ids = {"gw": t.gateway_id, "no": t.no_id}
        if t.kind == "telemetry":
            novo = self.conn.execute(SQL_NO_NOVO, ids).rowcount == 1
            row = self.conn.execute(SQL_NO_VISTO, {**ids, "rssi": payload.get("rssi")}).fetchone()
            if novo:
                log.warning("No novo %s/%s detectado: aguardando aprovacao no dashboard",
                            t.gateway_id, t.no_id)
        else:
            row = self.conn.execute(SQL_NO_SITUACAO, ids).fetchone()
        situacao = row[0] if row else None
        if situacao != APROVADO:
            log.debug("Ignorado (%s, no %s/%s %s)", t.kind, t.gateway_id, t.no_id,
                      situacao or "desconhecido")
            return False
        return True

    def on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.error("MQTT recusou a conexao: %s", reason_code)
            return
        log.info("Conectado ao MQTT em %s:%d", MQTT_HOST, MQTT_PORT)
        for topic in SUBSCRIPTIONS:
            client.subscribe(topic, qos=1)

    def on_message(self, client, userdata, msg: mqtt.MQTTMessage) -> None:
        try:
            t = rows.parse_topic(msg.topic)
            payload = json.loads(msg.payload)
            if not isinstance(payload, dict):
                raise InvalidMessage("payload nao e um objeto JSON")
            self.write(t, payload)
        except (InvalidMessage, json.JSONDecodeError) as exc:
            log.warning("Mensagem ignorada em %s: %s", msg.topic, exc)
        except psycopg.Error as exc:
            log.error("Erro do banco em %s: %s", msg.topic, exc)

    def run(self) -> None:
        self.conn = self.connect_db()
        self.mqttc.connect_async(MQTT_HOST, MQTT_PORT)
        self.mqttc.loop_forever(retry_first_connection=True)


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
    Writer().run()


if __name__ == "__main__":
    main()
