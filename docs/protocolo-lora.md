# Protocolo LoRa

> **Atualização 23/10/2026:** o nó passou a usar a biblioteca RadioHead (`firmware/lib/lora_link`).
> No ar, o pacote agora é o da RadioHead: cabeçalho de 4 bytes (destino, origem, id, flags) +
> payload. O payload começa com 1 byte de **tipo** seguido do corpo da tabela "Tipos" abaixo.
> Endereçamento, ACK, retransmissão, duplicados e CRC ficam com a RadioHead e o rádio.
> O formato próprio descrito a seguir continua valendo para a versão alternativa (`heltec_v3_radiolib`).

Implementação: `firmware/lib/lora_protocol` (C++) e `gateway/lora-bridge/src/lora_bridge/protocol.py`
(Python). Os dois têm o mesmo vetor de teste; se mudar um, mude o outro e rode os testes.

Rádio: 915 MHz, SF7, 125 kHz, CR 4/5, sync word 0x12 (`lora_radio_params.h`).

## Pacote

Campos multibyte em **little-endian**.

| Byte | Tamanho | Campo | Descrição |
| --- | --- | --- | --- |
| 0 | 1 | `net_id` | Rede do grupo (0x42); separa de outros grupos no laboratório |
| 1 | 1 | `ver` (4 bits altos) + `type` (4 bits baixos) | Versão 1 |
| 2 | 1 | `src` | 0x00 = gateway, 0x01–0xFE = nós |
| 3 | 1 | `dst` | 0xFF = broadcast |
| 4 | 2 | `seq` | Sequência (uint16), para ACK e duplicados |
| 6 | 1 | `flags` | bit0 pede ACK, bit1 retransmissão, bit2 cifrado |
| 7 | 1 | `len` | Tamanho do payload (máx. 64) |
| 8 | N | `payload` | Conforme o tipo |
| 8+N | 2 | `crc` | CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) |

## Tipos

| Tipo | Nome | Direção | Payload | ACK |
| --- | --- | --- | --- | --- |
| 0x1 | JOIN | nó → gw | MAC (6), versão fw (2), qtd. DI, DO, AI, AO (4) | JOIN_ACCEPT |
| 0x2 | JOIN_ACCEPT | gw → nó | Endereço (1), período em s (2) | — |
| 0x3 | TELEMETRY | nó → gw | Bitmap DI (1), bitmap DO (1), AI em mV int16 (2 cada), uptime s (4) | Não |
| 0x4 | EVENT | nó → gw | Canal (1), valor (1), bitmap DI (1) | Sim |
| 0x5 | CMD_WRITE | gw → nó | Id do comando (2), canal (1), valor (2) | Sim |
| 0x6 | CMD_CONFIG | gw → nó | Id do comando (2), chave (1), valor (4) | Sim |
| 0x7 | ACK | ambos | `seq` confirmado (2), resultado (1) | — |
| 0x8 | DIAG | nó → gw | Contadores (8) | Não |
| 0x9 | HEARTBEAT | nó → gw | Uptime (4), RSSI/SNR (2) | Não |

## Vetor de teste

Telemetria do nó 0x03, seq 1842, DI = 1,0,1,0, DO = 1,0, AI = 4950 mV e 120 mV, uptime 86400 s:

```
42 13 03 00 32 07 00 0a 05 01 56 13 78 00 80 51 01 00 fe ae
```

## Tráfego

- Nós alimentados em 24 V ficam sempre em recepção.
- Telemetria com atraso aleatório de ±20 %; CAD antes de transmitir.
- ACK: espera de 1 s, até 3 retransmissões.

## Enlace serial (gateway-radio ↔ Pi) — versão RadioHead

115200 baud, quadros COBS terminados em 0x00. O primeiro byte diz o tipo do quadro.
Implementação: `firmware/gateway-radio/src/main.cpp` e `gateway/lora-bridge/src/lora_bridge/serial_link.py`.

| Quadro | Direção | Conteúdo |
| --- | --- | --- |
| `0x01` RX | rádio → Pi | `rssi` (int16 LE) · origem · destino · id RadioHead · tipo da msg · corpo |
| `0x02` TX_RESULT | rádio → Pi | ref · ok (1 = destino confirmou) |
| `0x03` READY | rádio → Pi | ok (0 = rádio não iniciou) |
| `0x10` TX | Pi → rádio | ref · destino · confiável (1 = com retransmissão) · tipo da msg · corpo |

## Enlace serial (gateway-radio ↔ Pi) — versão RadioLib (plano B)

115200 baud, quadros COBS terminados em 0x00.

- Rádio → Pi: `rssi` (int16, dBm) + `snr` (int8, 1/4 dB) + pacote LoRa.
- Pi → rádio: pacote LoRa, transmitido como está.
