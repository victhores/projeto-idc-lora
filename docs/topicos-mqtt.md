# Tópicos MQTT

Quem publica e assina estes tópicos no Pi é o serviço `lora-ponte` (`gateway/lora-ponte`). O
Node-RED, o db-writer (que grava no banco) e qualquer outro cliente só precisam do MQTT. Guia: [`gateway-raspberry-pi.md`](gateway-raspberry-pi.md).

- Prefixo: `idc/<gw>/`, com `<gw>` = `GATEWAY_ID` (padrão `gw1`).
- `<id>` = `nodeId` do nó (16 bits do MAC) em **hexadecimal maiúsculo com 4 dígitos**, igual à tela
  do nó. Ex.: `1A2B`.
- Payloads em JSON (UTF-8), QoS 1, com duas exceções: `gateway/ota/enviar/<arquivo>` leva os bytes do
  `.bin`, e `cmd/do/<n>` aceita texto puro. `ts` = horário do Pi no recebimento (ISO 8601).

| Tópico | Direção | Retido | Conteúdo |
| --- | --- | --- | --- |
| `idc/<gw>/node/<id>/telemetry` | Pi → clientes | sim | Último STATUS do nó |
| `idc/<gw>/node/<id>/status` | Pi → clientes | sim | `{"online": true/false, "fw": "1.1.0", "ts": ...}` (`fw` depois do 1º INFO do nó) |
| `idc/<gw>/node/<id>/diag` | Pi → clientes | sim | Contadores do nó, a cada 60 s |
| `idc/<gw>/node/<id>/cmd` | clientes → Pi | não | Comando de DO em JSON |
| `idc/<gw>/node/<id>/cmd/do/<n>` | clientes → Pi | não | Uma saída só (`n` = 1, 2): payload `1`/`0`, `true`/`false`, `on`/`off`, `liga`/`desliga` ou `{"valor": 1, "id": ...}` |
| `idc/<gw>/node/<id>/cmd/ack` | Pi → clientes | não | Resultado do comando |
| `idc/<gw>/node/<id>/info` | Pi → clientes | sim | Versão do firmware do nó e último evento de OTA ([ota.md](ota.md)) |
| `idc/<gw>/node/<id>/ota` | clientes → Pi | não | Pede a OTA: `{"arquivo": "no-1.2.0.bin", "id": ...}` |
| `idc/<gw>/node/<id>/ota/estado` | Pi → clientes | sim (menos `recusada`) | Andamento da OTA |
| `idc/<gw>/gateway/ota/firmwares` | Pi → clientes | sim | Arquivos `.bin` disponíveis em `OTA_DIR` |
| `idc/<gw>/gateway/ota/enviar/<arquivo>` | painel → Pi | não | O próprio `firmware.bin` (bytes); o Pi confere e grava em `OTA_DIR` |
| `idc/<gw>/gateway/ota/apagar/<arquivo>` | painel → Pi | não | Apaga o `.bin` de `OTA_DIR` (recusa se estiver numa OTA em andamento) |
| `idc/<gw>/gateway/ota/apagado` | Pi → clientes | não | Resultado: `{"arquivo", "ok", "erro"?, "ts"}` |
| `idc/<gw>/gateway/ota/recebido` | Pi → clientes | não | Resultado do envio: `{"arquivo", "ok", "tamanho", "sha256"?, "erro"?, "ts"}` |
| `idc/<gw>/gateway/status` | Pi → clientes | sim | `{"online": true/false}` do serviço (LWT) |
| `idc/<gw>/gateway/enlace` | Pi → clientes | sim | Saúde do enlace com o modem LoRa. `"ok": false` = **alarme** |

## telemetry

```json
{"node": "1A2B", "seq": 12, "motivo": "mudanca_di", "di": [1, 0, 0, 0], "do": [0, 0],
 "ai_mv": [4950, null], "rssi": -61, "snr": 9, "perdidos": 0, "ts": "2026-11-11T10:15:02-03:00"}
```

- `motivo`: `periodico`, `mudanca_di`, `mudanca_ai`, `resposta_cmd`, `boot`.
- `di`/`do`: índice 0 = DI1/DO1. `do` é o estado **real** das saídas, lido no nó.
- `ai_mv`: mV no borne (0..10 000); `null` = sensor sem leitura (ADS1115 não responde).
- `perdidos`: pacotes deste nó perdidos desde o anterior (pelo salto de `seq`).

## cmd

```json
{"do": [1, null], "id": 17}
```

`null` = não mexer nessa saída. `id` é opcional e volta no `cmd/ack`. Comandos seguidos para o mesmo nó
são mesclados (o mais recente vence, bit a bit).

## cmd/ack

```json
{"id": 17, "resultado": "ok", "tentativas": 1, "ts": "..."}
```

- `ok`: algum STATUS do nó mostrou as DO pedidas.
- `falhou`: 3 tentativas (1,5 a 2 s entre elas) sem confirmação.
- `invalido`: payload ou saída inexistente (vem com `"erro"`).

## diag

```json
{"online": true, "recebidos": 360, "perdidos": 2, "duplicados": 5, "rssi": -61, "snr": 9,
 "visto_ha_s": 3.2, "ts": "..."}
```

## gateway/enlace

Publicado na hora quando muda, e a cada 10 s.

```json
{"ok": true, "canal_ativo": "serial:/dev/serial0",
 "canais": [{"nome": "serial:/dev/serial0", "aberto": true, "modem_ok": true, "hb_ha_s": 0.4,
             "linhas_invalidas": 0}],
 "modem": {"uptime_s": 3600, "rx_ok": 1200, "rx_descartados": 3, "tx_ok": 80, "tx_erro": 0,
           "fila_tx": 0, "linhas_invalidas": 0,
           "boot": {"versao_enlace": "1", "fw": "modem-1.0", "net_id": "42", "motivo_reset": "1"}},
 "tx_sem_canal": 0, "ts": "..."}
```

- `canal_ativo`: por onde o Pi está transmitindo (o 1º canal ok de `LORA_CANAIS`).
- `modem`: contadores do último `$HB` do modem (`rx_descartados` = quadros de outra rede, com CRC
  errado, maiores que 255 bytes ou com a fila do modem cheia; `motivo_reset` 6 = watchdog).
- `tx_sem_canal`: quadros (ACK/comando) que não saíram porque não havia enlace.
