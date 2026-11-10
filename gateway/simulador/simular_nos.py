"""Simulador de nos LoRa para testar o banco e a interface sem hardware.

Publica no MQTT as mesmas mensagens que o lora-bridge publica (ver docs/topicos-mqtt.md e
rx_to_message em lora-bridge/src/lora_bridge/main.py): telemetria, status retido e
gateway/status. De vez em quando um no "cai" por alguns periodos para gerar status offline.

Uso:
    pip install "paho-mqtt>=2.0"
    python3 simular_nos.py                  # le MQTT_* e GATEWAY_ID do ambiente
    python3 simular_nos.py --nos 03,04,05 --periodo 5
    python3 simular_nos.py --dry-run        # so imprime, sem broker
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import signal
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

OFFLINE_AFTER_PERIODS = 3  # igual ao lora-bridge (RF09)


@dataclass
class SimNode:
    nid: str
    period_s: float
    seq: int = field(default_factory=lambda: random.randint(0, 255))
    uptime_s: int = field(default_factory=lambda: random.randint(0, 3600))
    di: list[int] = field(default_factory=lambda: [0, 0, 0, 0])
    do: list[int] = field(default_factory=lambda: [0, 0])
    ai1_mv: float = 5000.0
    rssi_base: int = field(default_factory=lambda: random.randint(-95, -70))
    next_tx: float = 0.0
    last_tx: float = 0.0
    down_until: float = 0.0  # enquanto maior que agora, o no esta "desligado"
    online: bool = False

    def telemetry(self, now: float) -> dict:
        self.seq = (self.seq + 1) & 0xFF  # id da RadioHead (0-255)
        self.uptime_s += int(self.period_s)
        # Nivel do tanque: senoide lenta (periodo de 10 min) + ruido
        ai0 = 5000 + 4000 * math.sin(2 * math.pi * now / 600 + int(self.nid, 16)) + random.gauss(0, 50)
        # Segunda analogica: passeio aleatorio entre 0 e 10 V
        self.ai1_mv = min(10000.0, max(0.0, self.ai1_mv + random.gauss(0, 150)))
        for i in range(len(self.di)):
            if random.random() < 0.05:
                self.di[i] ^= 1
        if random.random() < 0.02:
            self.do[0] ^= 1
        return {
            "node": self.nid,
            "seq": self.seq,
            "type": "telemetry",
            "rssi": self.rssi_base + random.randint(-3, 3),
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "di": list(self.di),
            "do": list(self.do),
            "ai_mv": [int(ai0), int(self.ai1_mv)],
            "uptime_s": self.uptime_s,
        }


class Publisher:
    def __init__(self, gateway_id: str, dry_run: bool) -> None:
        self.gateway_id = gateway_id
        self.client = None
        if dry_run:
            return
        import paho.mqtt.client as mqtt

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"simulador-{gateway_id}")
        user = os.getenv("MQTT_USER")
        if user:
            self.client.username_pw_set(user, os.getenv("MQTT_PASSWORD"))
        self.client.will_set(self.topic("gateway", "status"), json.dumps({"online": False}), qos=1, retain=True)
        self.client.connect(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883")))
        self.client.loop_start()

    def topic(self, *parts: str) -> str:
        return "/".join(("idc", self.gateway_id, *parts))

    def publish(self, t: str, payload: dict, retain: bool = False) -> None:
        print(t, json.dumps(payload), flush=True)
        if self.client is not None:
            self.client.publish(t, json.dumps(payload), qos=1, retain=retain)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nos", default="03,04", help="enderecos dos nos em hex, separados por virgula")
    ap.add_argument("--periodo", type=float, default=10.0, help="periodo de telemetria em segundos")
    ap.add_argument("--prob-queda", type=float, default=0.01, help="chance de um no cair a cada envio")
    ap.add_argument("--dry-run", action="store_true", help="so imprime as mensagens, sem broker")
    args = ap.parse_args()

    signal.signal(signal.SIGTERM, signal.default_int_handler)  # kill encerra como Ctrl+C
    pub = Publisher(os.getenv("GATEWAY_ID", "gw1"), args.dry_run)
    pub.publish(pub.topic("gateway", "status"), {"online": True}, retain=True)
    nodes = [SimNode(nid=f"{int(n, 16):02x}", period_s=args.periodo) for n in args.nos.split(",")]
    start = time.monotonic()
    for node in nodes:
        node.next_tx = start + random.uniform(0, args.periodo)

    try:
        while True:
            now = time.monotonic()
            for node in nodes:
                if now < node.down_until:
                    # Como o lora-bridge: offline depois de 3 periodos sem mensagem
                    if node.online and now - node.last_tx > OFFLINE_AFTER_PERIODS * node.period_s:
                        node.online = False
                        pub.publish(pub.topic("node", node.nid, "status"), {"online": False}, retain=True)
                    continue
                if now < node.next_tx:
                    continue
                if node.down_until:  # voltou de uma queda: reinicia como um no real
                    node.down_until = 0.0
                    node.uptime_s = 0
                if not node.online:
                    node.online = True
                    pub.publish(pub.topic("node", node.nid, "status"), {"online": True}, retain=True)
                pub.publish(pub.topic("node", node.nid, "telemetry"), node.telemetry(time.time()))
                node.last_tx = now
                node.next_tx = now + node.period_s * random.uniform(0.8, 1.2)  # jitter de +-20 %
                if random.random() < args.prob_queda:
                    node.down_until = now + node.period_s * random.uniform(4, 8)
                    print(f"# no {node.nid} desligado por simulacao", flush=True)
            time.sleep(0.2)
    except KeyboardInterrupt:
        # Sem o simulador ninguem mais detecta a queda; marca tudo offline, como o gateway faria.
        for node in nodes:
            if node.online:
                pub.publish(pub.topic("node", node.nid, "status"), {"online": False}, retain=True)
        pub.publish(pub.topic("gateway", "status"), {"online": False}, retain=True)
        if pub.client is not None:
            pub.client.loop_stop()
            pub.client.disconnect()


if __name__ == "__main__":
    main()
