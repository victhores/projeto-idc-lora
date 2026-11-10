"""Ponto de entrada do db-writer.

Assina os topicos do gateway no MQTT e grava telemetria e status no PostgreSQL
(schema em gateway/db/01-schema.sql). Configuracao por variaveis de ambiente:
MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASSWORD e as do libpq (PGHOST, PGUSER,
PGPASSWORD, PGDATABASE).

Sessao MQTT persistente (clean_session=False, QoS 1): se o db-writer cair, o broker
guarda as mensagens e entrega quando ele voltar.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
import psycopg

from . import rows
from .rows import InvalidMessage, Topic

log = logging.getLogger("db_writer")

MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD")

SUBSCRIPTIONS = ["idc/+/node/+/telemetry", "idc/+/node/+/status", "idc/+/gateway/status"]

SQL_GATEWAY = "INSERT INTO gateway (id) VALUES (%s) ON CONFLICT DO NOTHING"
SQL_NO = "INSERT INTO no (gateway_id, id) VALUES (%s, %s) ON CONFLICT DO NOTHING"
SQL_TELEMETRIA = """
    INSERT INTO telemetria (ts, gateway_id, no_id, seq, di0, di1, di2, di3, do0, do1,
                            ai0_mv, ai1_mv, rssi, snr, uptime_s)
    VALUES (%(ts)s, %(gateway_id)s, %(no_id)s, %(seq)s, %(di0)s, %(di1)s, %(di2)s, %(di3)s,
            %(do0)s, %(do1)s, %(ai0_mv)s, %(ai1_mv)s, %(rssi)s, %(snr)s, %(uptime_s)s)
    ON CONFLICT DO NOTHING
"""
# Status so e gravado quando muda: o status retido chega de novo a cada reconexao.
SQL_STATUS_NO = """
    INSERT INTO status_no (ts, gateway_id, no_id, online)
    SELECT %(ts)s, %(gw)s, %(no)s, %(online)s
    WHERE (SELECT online FROM status_no WHERE gateway_id = %(gw)s AND no_id = %(no)s
           ORDER BY ts DESC LIMIT 1) IS DISTINCT FROM %(online)s
"""
SQL_STATUS_GATEWAY = """
    INSERT INTO status_gateway (ts, gateway_id, online)
    SELECT %(ts)s, %(gw)s, %(online)s
    WHERE (SELECT online FROM status_gateway WHERE gateway_id = %(gw)s
           ORDER BY ts DESC LIMIT 1) IS DISTINCT FROM %(online)s
"""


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
        if t.kind == "telemetry":
            row = rows.telemetry_row(t, payload)
            if row is None:
                return
            statements = [(SQL_TELEMETRIA, row)]
        elif t.kind == "status":
            online = rows.online_value(payload)
            now = datetime.now(timezone.utc)
            statements = [(SQL_STATUS_NO, {"ts": now, "gw": t.gateway_id, "no": t.no_id, "online": online})]
        elif t.kind == "gateway_status":
            online = rows.online_value(payload)
            now = datetime.now(timezone.utc)
            statements = [(SQL_STATUS_GATEWAY, {"ts": now, "gw": t.gateway_id, "online": online})]
        else:
            return

        # Cadastra gateway e no antes, para a chave estrangeira aceitar no novo (RNF11).
        prefix = [(SQL_GATEWAY, (t.gateway_id,))]
        if t.no_id is not None:
            prefix.append((SQL_NO, (t.gateway_id, t.no_id)))

        for attempt in (1, 2):
            if self.conn is None or self.conn.closed:
                self.conn = self.connect_db()
            try:
                with self.conn.transaction():
                    for sql, params in prefix + statements:
                        self.conn.execute(sql, params)
                return
            except psycopg.OperationalError as exc:
                log.warning("Falha ao gravar (tentativa %d): %s", attempt, exc)
                self.conn = None
        log.error("Mensagem perdida apos 2 tentativas: %s %s", t, payload)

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
