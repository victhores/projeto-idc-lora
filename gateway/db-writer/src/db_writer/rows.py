"""Converte topicos e payloads MQTT do lora-ponte em linhas do banco (gateway/db/01-schema.sql).

Funcoes puras, sem MQTT nem banco, para serem testadas no PC.
Topicos e payloads em docs/topicos-mqtt.md (publicados por gateway/lora-ponte).
Os canais sao numerados a partir de 1, como na tela do no e no topico cmd/do/<n>:
di[0] -> di1, do[0] -> do1, ai_mv[0] -> ai1_mv.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

N_DI = 4
N_DO = 2
N_AI = 2


class InvalidMessage(ValueError):
    pass


@dataclass(frozen=True)
class Topic:
    gateway_id: str
    no_id: str | None  # None para idc/<gw>/gateway/...
    kind: str  # 'telemetry', 'status', 'diag', 'cmd/ack', 'gateway/status', 'gateway/enlace' ou outro


def parse_topic(topic: str) -> Topic:
    parts = topic.split("/")
    if len(parts) == 4 and parts[0] == "idc" and parts[2] == "gateway":
        return Topic(parts[1], None, "gateway/" + parts[3])
    if len(parts) >= 5 and parts[0] == "idc" and parts[2] == "node":
        return Topic(parts[1], parts[3].upper(), "/".join(parts[4:]))
    raise InvalidMessage(f"topico fora do padrao: {topic}")


def parse_ts(payload: dict, required: bool = True) -> datetime:
    """Horario do Pi no recebimento (campo ts, ISO 8601). Sem ts, usa o horario atual."""
    ts = payload.get("ts")
    if ts is None and not required:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError) as exc:
        raise InvalidMessage(f"ts invalido: {ts!r}") from exc


def _pad(values, n: int) -> list:
    """Completa ou corta a lista de canais para o numero de colunas da tabela."""
    return (list(values or []) + [None] * n)[:n]


def telemetry_row(t: Topic, payload: dict) -> dict:
    """Linha da tabela telemetria (um STATUS do no)."""
    di = _pad(payload.get("di"), N_DI)
    do = _pad(payload.get("do"), N_DO)
    ai = _pad(payload.get("ai_mv"), N_AI)
    return {
        "ts": parse_ts(payload),
        "gateway_id": t.gateway_id,
        "no_id": t.no_id,
        "seq": payload.get("seq"),
        "motivo": payload.get("motivo"),
        **{f"di{i + 1}": v for i, v in enumerate(di)},
        **{f"do{i + 1}": v for i, v in enumerate(do)},
        **{f"ai{i + 1}_mv": v for i, v in enumerate(ai)},
        "rssi": payload.get("rssi"),
        "snr": payload.get("snr"),
        "perdidos": payload.get("perdidos"),
    }


def diag_row(t: Topic, payload: dict) -> dict:
    """Linha da tabela diag_no (contadores que o lora-ponte publica a cada 60 s)."""
    return {
        "ts": parse_ts(payload),
        "gateway_id": t.gateway_id,
        "no_id": t.no_id,
        "recebidos": payload.get("recebidos"),
        "perdidos": payload.get("perdidos"),
        "duplicados": payload.get("duplicados"),
        "rssi": payload.get("rssi"),
        "snr": payload.get("snr"),
    }


def cmd_ack_row(t: Topic, payload: dict) -> dict:
    """Linha da tabela comando_ack (resultado de um comando de DO)."""
    resultado = payload.get("resultado")
    if resultado not in ("ok", "falhou", "invalido"):
        raise InvalidMessage(f"cmd/ack com resultado desconhecido: {resultado!r}")
    return {
        "ts": parse_ts(payload, required=False),
        "gateway_id": t.gateway_id,
        "no_id": t.no_id,
        "cmd_id": payload.get("id"),
        "resultado": resultado,
        "tentativas": payload.get("tentativas"),
        "erro": payload.get("erro"),
    }


def bool_field(payload: dict, key: str) -> bool:
    value = payload.get(key)
    if not isinstance(value, bool):
        raise InvalidMessage(f"'{key}' booleano ausente: {payload!r}")
    return value
