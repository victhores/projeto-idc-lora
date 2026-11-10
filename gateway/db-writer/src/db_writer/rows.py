"""Converte topicos e payloads MQTT em linhas das tabelas do banco (gateway/db/01-schema.sql).

Funcoes puras, sem MQTT nem banco, para serem testadas no PC.
Topicos em docs/topicos-mqtt.md; payload da telemetria em lora-bridge/src/lora_bridge/main.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

N_DI = 4
N_DO = 2
N_AI = 2


class InvalidMessage(ValueError):
    pass


@dataclass(frozen=True)
class Topic:
    gateway_id: str
    no_id: str | None  # None para idc/<gw>/gateway/status
    kind: str  # 'telemetry', 'status', 'gateway_status' ou outro


def parse_topic(topic: str) -> Topic:
    parts = topic.split("/")
    if len(parts) == 4 and parts[0] == "idc" and parts[2:] == ["gateway", "status"]:
        return Topic(parts[1], None, "gateway_status")
    if len(parts) >= 5 and parts[0] == "idc" and parts[2] == "node":
        return Topic(parts[1], parts[3], "/".join(parts[4:]))
    raise InvalidMessage(f"topico fora do padrao: {topic}")


def _pad(values: list, n: int) -> list:
    """Completa ou corta a lista de canais para o numero de colunas da tabela."""
    return (list(values) + [None] * n)[:n]


def telemetry_row(t: Topic, payload: dict) -> dict | None:
    """Linha da tabela telemetria. None se a mensagem nao for telemetria (evento, heartbeat...)."""
    if payload.get("type") != "telemetry":
        return None
    try:
        ts = datetime.fromisoformat(payload["ts"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidMessage(f"ts invalido: {payload.get('ts')!r}") from exc
    di = _pad(payload.get("di", []), N_DI)
    do = _pad(payload.get("do", []), N_DO)
    ai = _pad(payload.get("ai_mv", []), N_AI)
    return {
        "ts": ts,
        "gateway_id": t.gateway_id,
        "no_id": t.no_id,
        "seq": payload.get("seq"),
        **{f"di{i}": v for i, v in enumerate(di)},
        **{f"do{i}": v for i, v in enumerate(do)},
        **{f"ai{i}_mv": v for i, v in enumerate(ai)},
        "rssi": payload.get("rssi"),
        "snr": payload.get("snr"),
        "uptime_s": payload.get("uptime_s"),
    }


def online_value(payload: dict) -> bool:
    online = payload.get("online")
    if not isinstance(online, bool):
        raise InvalidMessage(f"status sem 'online' booleano: {payload!r}")
    return online
