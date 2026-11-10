# Protocolo LoRa

Implementação: `firmware/no-gateway/lib/protocolo/protocolo.h`, incluído pelo nó e pelo gateway.
Como os dois compilam o mesmo arquivo, o formato é igual dos dois lados por construção.

Rádio (`lib/protocolo/radio.h`, API `Radio` da Heltec): 916,8 MHz, SF7, 125 kHz, CR 4/5,
preâmbulo 8, 14 dBm, CRC do rádio ligado, tamanho variável. 916,8 MHz em vez de 915,0 porque
um canal de 125 kHz centrado em 915,0 sai um pouco da faixa liberada.

## Cabeçalho (6 bytes, little-endian)

| Campo | Tipo | Descrição |
| --- | --- | --- |
| `netId` | u8 | `NET_ID` (0x42). Pacote de outra rede é descartado |
| `versao` | u8 | `PROTO_VERSAO` (2) |
| `tipo` | u8 | 1 = STATUS, 2 = COMANDO, 3 = ACK |
| `nodeId` | u16 | Origem no STATUS, destino no COMANDO e no ACK. 16 bits baixos do MAC (`ESP.getEfuseMac() >> 32`) |
| `seq` | u16 | Contador do remetente. No ACK, é o `seq` do STATUS confirmado |

Todo pacote termina com CRC-16/CCITT-FALSE (polinômio 0x1021, início 0xFFFF; "123456789" → 0x29B1)
sobre todos os bytes anteriores.

## Mensagens

| Tipo | Direção | Tamanho | Corpo |
| --- | --- | --- | --- |
| STATUS | nó → gw | 16 | motivo (1) · DI bits (1) · DO bits reais (1) · AI mV u16 × 2 · CRC |
| COMANDO | gw → nó | 11 | máscara (1) · valor (1) · CRC |
| ACK | gw → nó | 9 | só o cabeçalho + CRC |

- **Motivo do STATUS:** 0 = periódico, 1 = mudança de DI, 2 = mudança de AI, 3 = resposta a comando, 4 = boot.
- **DI:** bit 0 = DI1. 1 = entrada ligada (24 V no borne).
- **AI:** mV do campo (0..10 000), já com o divisor da PCB. `0xFFFF` = sem leitura (ADS1115 não responde); o gateway publica `null`.
- **COMANDO:** só as saídas com bit 1 na máscara mudam, para o valor do mesmo bit em `valor`.

## Quando o nó transmite

| Situação | Motivo | Confirmação |
| --- | --- | --- |
| Ligou | boot | Não |
| DI mudou (debounce 30 ms) | mudança de DI | **Sim:** repete até receber ACK, esperando 1 s, 2 s, 4 s, 8 s, 10 s... (+ até 25 % aleatório). Cada repetição leva o estado atual e um `seq` novo. Vale o ACK de qualquer `seq` desde a mudança |
| Alguma AI variou ≥ 200 mV (2 % do fundo de escala) | mudança de AI | Não |
| 10 s ±1 s sem transmitir | periódico | Não |
| Recebeu COMANDO | resposta a comando | O próprio STATUS confirma o comando |

Nunca transmite com menos de 300 ms de intervalo.

## Comandos (gateway)

- Até 8 comandos na fila, no máximo 1 pendente por nó (um comando novo para o mesmo nó é mesclado ao pendente).
- Até 3 tentativas, com 1,5 s + até 0,5 s aleatório entre elas.
- O comando é dado como cumprido quando qualquer STATUS do nó mostra as DO pedidas (`cmd_ok`); senão, `cmd_falhou`.

## Gateway: duplicados, perdidos e offline

- `seq` repetido = duplicado (não é publicado, mas o ACK é enviado de novo).
- Salto de `seq` < 1000 conta como pacotes perdidos; um BOOT zera a contagem.
- Nó fica `offline` depois de 3 × 11 s ≈ 33 s sem nenhum pacote (RF09).

## Serial do gateway (USB, 115200)

Uma linha JSON por mensagem. Linhas que começam com `#` são depuração.

```json
{"node":4660,"seq":12,"motivo":"mudanca_di","di":[1,0,0,0],"do":[0,0],"ai_mv":[4950,null],"rssi":-61,"snr":9,"perdidos":0}
{"node":4660,"evento":"online"}
{"node":4660,"evento":"cmd_ok","tentativas":1}
```

Comando (enviado pelo Node-RED para a serial): `{"node":4660,"do":[1,null]}` (`null` = não mexer).
Digitar `nos` mostra a tabela de nós.
