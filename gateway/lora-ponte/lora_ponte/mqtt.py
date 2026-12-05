"""Cliente MQTT do serviço (paho-mqtt 2.x).

- LWT: se o serviço morrer, o broker publica ``gateway/status = {"online": false}``.
- Reconecta sozinho (o paho tenta de novo a cada 1..30 s).
- Mensagens recebidas vão para a fila da ponte; quem trata é a thread principal.
"""

from __future__ import annotations

import json
import logging
import queue

log = logging.getLogger(__name__)

QOS = 1


class ClienteMqtt:
    def __init__(self, host: str, porta: int, usuario: str, senha: str, prefixo: str,
                 fila: queue.Queue, client_id: str = "") -> None:
        import paho.mqtt.client as mqtt

        self.prefixo = prefixo
        self._fila = fila
        self._host, self._porta = host, porta
        self.conectado = False
        self._c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                              client_id=client_id or f"lora-ponte-{prefixo.strip('/')}")
        if usuario:
            self._c.username_pw_set(usuario, senha or None)
        self._c.will_set(prefixo + "gateway/status", json.dumps({"online": False}),
                         qos=QOS, retain=True)
        self._c.reconnect_delay_set(min_delay=1, max_delay=30)
        self._c.on_connect = self._ao_conectar
        self._c.on_disconnect = self._ao_desconectar
        self._c.on_message = self._ao_receber

    def iniciar(self) -> None:
        self._c.connect_async(self._host, self._porta, keepalive=30)
        self._c.loop_start()

    def parar(self) -> None:
        self.publicar("gateway/status", {"online": False}, True)
        self._c.disconnect()
        self._c.loop_stop()

    def publicar(self, subtopico: str, payload: dict, retido: bool = False) -> None:
        self._c.publish(self.prefixo + subtopico, json.dumps(payload, ensure_ascii=False),
                        qos=QOS, retain=retido)

    # -- callbacks (rodam na thread do paho)
    def _ao_conectar(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            log.error("MQTT recusou a conexão: %s", reason_code)
            return
        log.info("MQTT conectado em %s:%d", self._host, self._porta)
        self.conectado = True
        self.publicar("gateway/status", {"online": True}, True)
        for t in ("node/+/cmd", "node/+/cmd/do/+", "node/+/status", "node/+/ota",
                  "gateway/ota/enviar/+", "gateway/ota/apagar/+"):
            client.subscribe(self.prefixo + t, qos=QOS)
        self._fila.put(("mqtt_conectado",))

    def _ao_desconectar(self, client, userdata, flags, reason_code, properties=None):
        self.conectado = False
        log.warning("MQTT desconectado (%s); tentando de novo", reason_code)

    def _ao_receber(self, client, userdata, msg):
        sub = msg.topic[len(self.prefixo):] if msg.topic.startswith(self.prefixo) else msg.topic
        self._fila.put(("mqtt", sub, bytes(msg.payload), bool(msg.retain)))
