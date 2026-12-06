# Protocolo LoRa

Implementação: `firmware/no-gateway/lib/protocolo/protocolo.h` no nó e
`gateway/lora-ponte/lora_ponte/protocolo.py` no Pi, que é quem decodifica (o modem do gateway só usa
o `NET_ID` e o CRC). Os dois lados são mantidos iguais pelo teste `tests/test_contrato_c.py`, que
compila o `.h` e compara os bytes com o Python.

Rádio (`lib/protocolo/radio.h`, API `Radio` da Heltec): 916,8 MHz, SF7, 125 kHz, CR 4/5,
preâmbulo 8, 14 dBm, CRC do rádio ligado, tamanho variável. 916,8 MHz em vez de 915,0 porque
um canal de 125 kHz centrado em 915,0 sai um pouco da faixa liberada.

## Cabeçalho (7 bytes, little-endian)

| Campo | Tipo | Descrição |
| --- | --- | --- |
| `netId` | u8 | `NET_ID` (0x42). Pacote de outra rede é descartado |
| `versao` | u8 | `PROTO_VERSAO` (2) |
| `tipo` | u8 | 1 = STATUS, 2 = COMANDO, 3 = ACK, 4 = OTA, 5 = INFO, 6 = ACK_INFO |
| `nodeId` | u16 | Origem no STATUS e no INFO, destino no COMANDO, ACK, OTA e ACK_INFO. Os 2 últimos bytes do MAC (`ESP.getEfuseMac() >> 32`), o mesmo número de 4 dígitos hex da tela do nó |
| `seq` | u16 | Contador do remetente. No ACK, é o `seq` do STATUS confirmado |

Todo pacote termina com CRC-16/CCITT-FALSE (polinômio 0x1021, início 0xFFFF; "123456789" → 0x29B1)
sobre todos os bytes anteriores.

## Mensagens

| Tipo | Direção | Tamanho | Corpo |
| --- | --- | --- | --- |
| STATUS | nó → gw | 16 | motivo (1) · DI bits (1) · DO bits reais (1) · AI mV u16 × 2 · CRC |
| COMANDO | gw → nó | 11 | máscara (1) · valor (1) · CRC |
| ACK | gw → nó | 9 | só o cabeçalho + CRC |
| OTA (4) | gw → nó | 45 | tamanho do .bin u32 · SHA-256 (32) · CRC |
| INFO (5) | nó → gw | 18 | evento (1) · erro (1) · versão fw (3) · início do SHA-256 da OTA (4) · CRC |
| ACK_INFO (6) | gw → nó | 9 | como o ACK; `seq` = seq do INFO |

OTA, INFO e ACK_INFO são da atualização remota do firmware: ver [`ota.md`](ota.md). O INFO tem
contador `seq` próprio (não abre buracos no seq do STATUS) e é repetido até o ACK_INFO.

- **Motivo do STATUS:** 0 = periódico, 1 = mudança de DI, 2 = mudança de AI, 3 = resposta a comando, 4 = boot.
- **DI:** bit 0 = DI1. 1 = entrada ligada (24 V no borne).
- **AI:** mV do campo (0..10 000), já com o divisor da PCB. `0xFFFF` = sem leitura (ADS1115 não responde); o gateway publica `null`.
- **COMANDO:** só as saídas com bit 1 na máscara mudam, para o valor do mesmo bit em `valor`.

## Quando o nó transmite

| Situação | Motivo | Confirmação |
| --- | --- | --- |
| Ligou | boot | Não |
| Ligou (INFO, não é STATUS) | versão do firmware e resultado da OTA | **Sim:** repete até o ACK_INFO; desiste após 6 tentativas, exceto o INFO de imagem nova da OTA, que insiste até ser confirmado ([`ota.md`](ota.md)) |
| DI mudou (debounce 30 ms) | mudança de DI | **Sim:** repete até receber ACK, esperando 1 s, 2 s, 4 s, 8 s, 10 s... (+ até 25 % aleatório). Cada repetição leva o estado atual e um `seq` novo. Vale o ACK de qualquer `seq` desde a mudança |
| Alguma AI variou ≥ 200 mV (2 % do fundo de escala) | mudança de AI | Não |
| 10 s ±1 s sem transmitir | periódico | Não |
| Recebeu COMANDO | resposta a comando | O próprio STATUS confirma o comando |

STATUS periódico e por mudança nunca saem com menos de 300 ms de intervalo. A resposta a um COMANDO
e o aceite de uma OTA saem na hora, sem esperar esse intervalo.

## Comandos (serviço `lora-ponte` no Pi)

- No máximo 1 comando pendente por nó (um comando novo para o mesmo nó é mesclado ao pendente).
- Até 3 tentativas, com 1,5 s + até 0,5 s aleatório entre elas.
- O comando é dado como cumprido quando qualquer STATUS do nó mostra as DO pedidas (`cmd/ack` com
  `ok`); senão, `falhou`.

## Duplicados, perdidos, offline e ACK (serviço `lora-ponte` no Pi)

- `seq` repetido = duplicado (não é publicado, mas o ACK é enviado de novo).
- Salto de `seq` < 1000 conta como pacotes perdidos; um BOOT zera a contagem.
- Nó fica offline depois de 3 × 11 s ≈ 33 s sem nenhum pacote (RF09).
- O ACK da mudança de DI é montado no Pi e volta pelo modem em dezenas de milissegundos, bem antes da
  1ª repetição do nó (1 s).

Implementação: `gateway/lora-ponte/lora_ponte/rede.py` (testes em `tests/test_rede.py`).

## Do rádio ao Pi

O Heltec do gateway é só um modem: ele confere o `netId` e o CRC (1º byte e 2 últimos, iguais para
todos os tipos) e repassa o quadro inteiro ao Pi em hex, com RSSI e SNR. Formato das linhas:
[`enlace-modem-pi.md`](enlace-modem-pi.md). Tópicos MQTT publicados pelo Pi: [`topicos-mqtt.md`](topicos-mqtt.md).

Se o protocolo mudar (`protocolo.h`), atualize também `gateway/lora-ponte/lora_ponte/protocolo.py`.
O teste `tests/test_contrato_c.py` compila o `.h` e acusa qualquer diferença. O modem só precisa ser
regravado se mudar o `NET_ID`.
