"""Ponto de entrada do lora-bridge.

Le quadros do radio do gateway (RadioHead) pela serial, converte para JSON e publica em MQTT.
Formato da serial em serial_link.py.
Topicos em docs/topicos-mqtt.md. Configuracao por variaveis de ambiente (ver .env.example).

Ainda falta: assinar o topico cmd e publicar cmd/ack (RF10; a retransmissao ja e feita
pela RadioHead), JOIN/JOIN_ACCEPT, cadastro persistente de nos.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
import serial

from . import protocol as p
from . import serial_link as link
from .network import Network

log = logging.getLogger("lora_bridge")

SERIAL_PORT = os.getenv("LORA_SERIAL_PORT", "/dev/ttyUSB0")
SERIAL_BAUD = int(os.getenv("LORA_SERIAL_BAUD", "115200"))
MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD")
GATEWAY_ID = os.getenv("GATEWAY_ID", "gw1")

# Mapa de hardware padrao enquanto o JOIN nao informa (4 DI, 2 DO).
DEFAULT_N_DI = 4
DEFAULT_N_DO = 2


def topic(*parts: str) -> str:
    return "/".join(("idc", GATEWAY_ID, *parts))


def node_id(addr: int) -> str:
    return f"{addr:02x}"


def rx_to_message(rx: link.RxMessage) -> dict:
    msg: dict = {
        "node": node_id(rx.src),
        "seq": rx.seq,
        "type": rx.type.name.lower(),
        "rssi": rx.rssi,
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if rx.type == p.MsgType.TELEMETRY:
        t = p.decode_telemetry(rx.body, DEFAULT_N_DI, DEFAULT_N_DO)
        msg.update(di=t.di, do=t.do, ai_mv=t.ai_mv, uptime_s=t.uptime_s)
    else:
        msg["payload_hex"] = rx.body.hex()
    return msg


class Bridge:
    def __init__(self) -> None:
        self.net = Network()
        self.mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"lora-bridge-{GATEWAY_ID}")
        if MQTT_USER:
            self.mqttc.username_pw_set(MQTT_USER, MQTT_PASSWORD)
        self.mqttc.will_set(topic("gateway", "status"), json.dumps({"online": False}), qos=1, retain=True)
        self.ser: serial.Serial | None = None
        self._tx_ref = 0

    def publish(self, t: str, payload: dict, retain: bool = False) -> None:
        self.mqttc.publish(t, json.dumps(payload), qos=1, retain=retain)

    def handle_serial_frame(self, encoded: bytes) -> None:
        try:
            item = link.parse_frame(p.cobs_decode(encoded))
        except p.ProtocolError as exc:
            log.warning("Quadro descartado: %s", exc)
            return
        if isinstance(item, link.Ready):
            log.info("Radio do gateway %s", "pronto" if item.ok else "FALHOU ao iniciar")
            return
        if isinstance(item, link.TxResult):
            log.info("Envio %d: %s", item.ref, "confirmado" if item.ok else "sem ACK")
            # TODO (RF10): publicar em idc/<gw>/node/<id>/cmd/ack
            return
        try:
            message = rx_to_message(item)
        except p.ProtocolError as exc:
            log.warning("Payload invalido do no %s: %s", node_id(item.src), exc)
            return
        duplicate, came_online = self.net.on_packet(item.src, item.seq, item.rssi, 0.0)
        if duplicate:
            return
        nid = node_id(item.src)
        if came_online:
            self.publish(topic("node", nid, "status"), {"online": True}, retain=True)
        kind = "diag" if item.type == p.MsgType.DIAG else "telemetry"
        self.publish(topic("node", nid, kind), message)

    def send_to_node(self, dst: int, msg_type: p.MsgType, body: bytes, reliable: bool = True) -> int:
        """Pede ao radio do gateway que envie uma mensagem. Retorna a referencia do envio."""
        if self.ser is None:
            raise RuntimeError("serial fechada")
        self._tx_ref = (self._tx_ref + 1) & 0xFF
        frame = link.build_tx(self._tx_ref, dst, msg_type, body, reliable)
        self.ser.write(p.cobs_encode(frame) + b"\x00")
        return self._tx_ref

    def offline_watchdog(self) -> None:
        while True:
            for node in self.net.check_offline():
                log.info("No %s offline", node_id(node.addr))
                self.publish(topic("node", node_id(node.addr), "status"), {"online": False}, retain=True)
            time.sleep(1)

    def run(self) -> None:
        self.mqttc.connect_async(MQTT_HOST, MQTT_PORT)
        self.mqttc.loop_start()
        self.publish(topic("gateway", "status"), {"online": True}, retain=True)
        threading.Thread(target=self.offline_watchdog, daemon=True).start()
        while True:
            try:
                with serial.Serial(SERIAL_PORT, SERIAL_BAUD, timeout=1) as ser:
                    self.ser = ser
                    log.info("Serial aberta em %s", SERIAL_PORT)
                    buf = bytearray()
                    while True:
                        chunk = ser.read(256)
                        for b in chunk:
                            if b == 0:
                                if buf:
                                    self.handle_serial_frame(bytes(buf))
                                buf.clear()
                            else:
                                buf.append(b)
            except serial.SerialException as exc:
                log.error("Serial indisponivel (%s); nova tentativa em 5 s", exc)
                time.sleep(5)  # RNF09: recuperacao automatica


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
    Bridge().run()


if __name__ == "__main__":
    main()
