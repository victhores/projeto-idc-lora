"""Configuração por variáveis de ambiente (no Pi vêm de /etc/lora-ponte.env, ver systemd/).

| Variável            | Padrão              | O que é |
| ------------------- | ------------------- | ------- |
| GATEWAY_ID          | gw1                 | Vai no tópico: idc/<GATEWAY_ID>/... |
| LORA_CANAIS         | serial:/dev/serial0 | Canais até o modem, separados por vírgula, em ordem de preferência |
| LORA_BAUD           | 115200              | Velocidade das seriais |
| MQTT_HOST           | localhost           | |
| MQTT_PORT           | 1883                | |
| MQTT_USER           | (vazio)             | |
| MQTT_PASSWORD       | (vazio)             | |
| MODEM_RESET_CMD     | (vazio)             | Comando que reinicia o modem (ex.: pulso no EN pelo GPIO). Vazio = desligado |
| MODEM_RESET_APOS_S  | 20                  | Segundos sem enlace antes de rodar o MODEM_RESET_CMD |
| OTA_PORTA           | 8070                | Porta do servidor de firmware do nó (0 = desligado) |
| OTA_PASTA           | /var/lib/lora-ponte/firmware | Pasta com os node-x.y.z.bin |
| LORA_CHAVE          | (chave de demonstração) | Chave da assinatura dos quadros LoRa: 32 dígitos hex, a mesma do include/chave_lora.h dos nós |
| LOG_LEVEL           | INFO                | DEBUG mostra cada linha do enlace |
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Mapping, Optional


@dataclass
class Config:
    gateway_id: str = "gw1"
    canais: List[str] = field(default_factory=lambda: ["serial:/dev/serial0"])
    baud: int = 115200
    mqtt_host: str = "localhost"
    mqtt_porta: int = 1883
    mqtt_usuario: str = ""
    mqtt_senha: str = ""
    reset_cmd: str = ""
    reset_apos_s: float = 20.0
    ota_porta: int = 8070
    ota_pasta: str = "/var/lib/lora-ponte/firmware"
    log_level: str = "INFO"
    chave: str = ""            # vazio = CHAVE_DEMO (avisa no log)

    @property
    def prefixo(self) -> str:
        return f"idc/{self.gateway_id}/"

    @classmethod
    def do_ambiente(cls, env: Optional[Mapping[str, str]] = None) -> "Config":
        e = os.environ if env is None else env
        canais = [c.strip() for c in e.get("LORA_CANAIS", "serial:/dev/serial0").split(",")
                  if c.strip()]
        return cls(
            gateway_id=e.get("GATEWAY_ID", "gw1"),
            canais=canais,
            baud=int(e.get("LORA_BAUD", "115200")),
            mqtt_host=e.get("MQTT_HOST", "localhost"),
            mqtt_porta=int(e.get("MQTT_PORT", "1883")),
            mqtt_usuario=e.get("MQTT_USER", ""),
            mqtt_senha=e.get("MQTT_PASSWORD", ""),
            reset_cmd=e.get("MODEM_RESET_CMD", ""),
            reset_apos_s=float(e.get("MODEM_RESET_APOS_S", "20")),
            ota_porta=int(e.get("OTA_PORTA", "8070")),
            ota_pasta=e.get("OTA_PASTA", "/var/lib/lora-ponte/firmware"),
            log_level=e.get("LOG_LEVEL", "INFO").upper(),
            chave=e.get("LORA_CHAVE", ""),
        )


def ler_arquivo_env(caminho: str) -> dict:
    """Lê um arquivo KEY=valor (o mesmo formato do EnvironmentFile do systemd)."""
    valores = {}
    with open(caminho, encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            k, _, v = linha.partition("=")
            valores[k.strip()] = v.strip().strip('"').strip("'")
    return valores
