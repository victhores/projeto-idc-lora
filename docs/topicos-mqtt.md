# Tópicos MQTT

Prefixo `idc/<gateway>/`. Payloads em JSON, QoS 1.

| Tópico | Direção | Conteúdo |
| --- | --- | --- |
| `idc/<gw>/node/<id>/telemetry` | gateway → nuvem | Canais, RSSI, SNR, timestamp |
| `idc/<gw>/node/<id>/status` | gateway → nuvem | `{"online": true/false}` (retido) |
| `idc/<gw>/node/<id>/diag` | gateway → nuvem | Erros e contadores |
| `idc/<gw>/node/<id>/cmd` | nuvem → gateway | Escrita de saída ou configuração, com `id` |
| `idc/<gw>/node/<id>/cmd/ack` | gateway → nuvem | `ok`, `erro` ou `timeout` |
| `idc/<gw>/gateway/status` | gateway → nuvem | Saúde do gateway (LWT) |

`<id>` = `node` do JSON do gateway (16 bits do MAC) em hexadecimal com 4 dígitos (ex.: `1234`).
O Node-RED do Pi lê as linhas JSON da serial do gateway e publica nestes tópicos.

## Exemplo de telemetria

```json
{"node": "03", "seq": 1842, "type": "telemetry", "di": [1,0,1,0], "do": [1,0],
 "ai_mv": [4950, 120], "uptime_s": 86400, "rssi": -78, "snr": 9.5, "ts": "2026-10-22T03:10:00+00:00"}
```

## Exemplo de comando (proposta)

```json
{"id": 17, "canal": "do0", "valor": 1}
```
