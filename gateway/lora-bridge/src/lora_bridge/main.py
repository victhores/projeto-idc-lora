"""Ponto de entrada do lora-bridge.

Le quadros do radio do gateway pela serial, valida, converte para JSON e publica em MQTT.
Topicos em docs/topicos-mqtt.md. Configuracao por variaveis de ambiente (ver .env.example).

Ainda falta (ver issues): fila de comandos com retransmissao (RF10), JOIN/JOIN_ACCEPT,
cadastro persistente de nos.
"""

from __future__ import annotations

import json
import logging
import os
import struct
import threading
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
import serial

from . import protocol as p
from .network import Network

log = logging.getLogger("lora_bridge")

SERIAL_PORT = os.getenv("LORA_SERIAL_PORT", "/dev/ttyUSB0")
SERIAL_BAUD = int(os.getenv("LORA_SERIAL_BAUD", "115200"))
MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD")
GATEWAY_ID = os.getenv("GATEWAY_ID", "gw1")
NET_ID = int(os.getenv("NET_ID", "0x42"), 0)

# Mapa de hardware padrao enquanto o JOIN nao informa (4 DI, 2 DO).
DEFAULT_N_DI = 4
DEFAULT_N_DO = 2


def topic(*parts: str) -> str:
    return "/".join(("idc", GATEWAY_ID, *parts))


def node_id(addr: int) -> str:
    return f"{addr:02x}"


def split_radio_frame(raw: bytes) -> tuple[int, float, bytes]:
    """Separa o cabecalho do radio do gateway: rssi (int16), snr (int8 em 1/4 dB), pacote."""
    if len(raw) < 3:
        raise p.ProtocolError("quadro serial curto demais")
    rssi, snr_q = struct.unpack_from("<hb", raw)
    return rssi, snr_q / 4.0, raw[3:]


def frame_to_message(frame: p.Frame, rssi: int, snr: float) -> dict:
    msg: dict = {
        "node": node_id(frame.src),
        "seq": frame.seq,
        "type": frame.type.name.lower(),
        "rssi": rssi,
        "snr": snr,
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if frame.type == p.MsgType.TELEMETRY:
        t = p.decode_telemetry(frame.payload, DEFAULT_N_DI, DEFAULT_N_DO)
        msg.update(di=t.di, do=t.do, ai_mv=t.ai_mv, uptime_s=t.uptime_s)
    else:
        msg["payload_hex"] = frame.payload.hex()
    return msg


class Bridge:
    def __init__(self) -> None:
        self.net = Network()
        self.mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"lora-bridge-{GATEWAY_ID}")
        if MQTT_USER:
            self.mqttc.username_pw_set(MQTT_USER, MQTT_PASSWORD)
        self.mqttc.will_set(topic("gateway", "status"), json.dumps({"online": False}), qos=1, retain=True)
        self.ser: serial.Serial | None = None

    def publish(self, t: str, payload: dict, retain: bool = False) -> None:
        self.mqttc.publish(t, json.dumps(payload), qos=1, retain=retain)

    def handle_serial_frame(self, encoded: bytes) -> None:
        try:
            rssi, snr, packet = split_radio_frame(p.cobs_decode(encoded))
            frame = p.decode(packet)
        except p.ProtocolError as exc:
            log.warning("Quadro descartado: %s", exc)
            return
        if frame.net_id != NET_ID:
            return  # outra rede no mesmo canal
        duplicate, came_online = self.net.on_packet(frame.src, frame.seq, rssi, snr)
        if duplicate:
            return
        nid = node_id(frame.src)
        if came_online:
            self.publish(topic("node", nid, "status"), {"online": True}, retain=True)
        kind = "diag" if frame.type == p.MsgType.DIAG else "telemetry"
        self.publish(topic("node", nid, kind), frame_to_message(frame, rssi, snr))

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
