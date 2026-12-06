# Firmware validado na bancada x o que estava planejado

> **Documento histórico (arquivado em 06/12/2026).** Descreve um desenho anterior do projeto e não vale para o código atual. O estado atual está em [`../arquitetura.md`](../arquitetura.md) e [`../decisoes-tecnicas.md`](../decisoes-tecnicas.md).

Comparação do código que está funcionando nas placas (`firmware/no-gateway/`, copiado do PC do
Victor em 10/11/2026) com o planejado em `docs/requisitos.md`, `docs/decisoes-tecnicas.md`,
`docs/guia-firmware-no.md`, `docs/guia-firmware-gateway.md`, `docs/etapa2-node-io.md` e
`docs/protocolo-lora.md`.

> **Atualização (11/11/2026):** o gateway mudou de novo. O Heltec do gateway virou um modem LoRa
> transparente e a lógica de rede foi para o serviço `gateway/lora-ponte` no Pi, que publica no MQTT.
> A seção 3 abaixo descreve o gateway de 10/11 (hoje ambiente `gateway_legado`). Ver
> [`gateway-raspberry-pi.md`](../gateway-raspberry-pi.md).

## Resumo

O código novo cobre o essencial do MVP de nó e rádio (4 DI, 2 DO com confirmação, 2 AI, ID pelo
MAC, anúncio no boot, duplicados, offline, fila de comandos com 3 tentativas, RSSI/SNR). Ele
segue um caminho diferente do planejado em três pontos grandes:

1. **Pinos trocados em relação ao esquemático rev A** (DI e DO invertidos). Precisa decidir qual vale antes de montar a PCB.
2. **Pilha de rádio e protocolo novos**: API `Radio` da Heltec em vez de RadioHead/`lora_link`, e um formato de pacote próprio, mais simples, em vez do `lora_protocol`.
3. **O LoRa32 do gateway faz a lógica de rede e fala JSON por linha na USB**, em vez de repassar pacotes em COBS para o `lora-bridge` em Python. Isso afeta a parte do Fábio (e de quem publica no MQTT).

## 1. Pinos do nó (afeta a PCB)

| Sinal | Código funcional (`lib/protocolo/pinos.h`) | Planejado (esquemático rev A, `board_pins.h`) |
| --- | --- | --- |
| DI1..DI4 | GPIO 47, 48, 33, 34 | GPIO 4, 5, 6, 7 |
| DO1, DO2 | GPIO 4, 5 | GPIO 47, 48 |
| I²C do ADS1115 | 41 / 42 (Wire1) | 41 / 42 (igual) |
| Endereço ADS1115 | 0x48 | 0x48 (igual) |
| ALERT do ADS | não usado | GPIO 2 (opcional) |

- Se a PCB já foi desenhada com o rev A, basta trocar dois vetores no `pinos.h` (DI = 4..7, DO = 47, 48).
- O `levantamento-hardware-no.md` evitava os GPIO 33–38 por causa da flash. No Heltec V3 (ESP32-S3FN8, sem PSRAM) os 33/34 estão livres, e funcionaram na bancada, mas não estão na lista de pinos recomendados da Heltec.
- O código usa `INPUT_PULLUP` nas DI. Com o pull-up de 10 kΩ da PCB isso continua funcionando (os dois ficam em paralelo).

## 2. Rádio e protocolo

| Item | Código funcional | Planejado |
| --- | --- | --- |
| Biblioteca de rádio | `heltecautomation/Heltec ESP32 Dev-Boards` (API `Radio`, `LoRaWan_APP.h`) | RadioHead `RH_SX126x` + `RHReliableDatagram` (`firmware/lib/lora_link`), RadioLib como plano B |
| Plataforma | `espressif32@8.0.0` | `espressif32@6.9.0` |
| Frequência | 916,8 MHz | 915,0 MHz |
| SF / BW / CR / potência | SF7 / 125 kHz / 4/5 / 14 dBm | igual |
| ACK no enlace | Não. Comando é confirmado quando o `dout` de qualquer STATUS do nó bate com o pedido | ACK do `RHReliableDatagram` em comandos e eventos |
| Cabeçalho | versão (1) · tipo (1) · nodeId (2) · seq (2) | net_id, versão 4 bits, flags, seq, endereços (8 bytes) |
| Rede (`net_id`) | Não existe: pacotes de outro grupo no mesmo canal só são barrados por tamanho/versão/CRC | `net_id = 0x42` |
| Endereço do nó | 16 bits baixos do MAC (`ESP.getEfuseMac() >> 32`) | 1 byte, fixo ou via JOIN, salvo na NVS |
| Mensagens | STATUS (15 bytes) e COMANDO (10 bytes) | JOIN, JOIN_ACCEPT, TELEMETRY, EVENT, CMD_WRITE, CMD_CONFIG, DIAG |
| Comando de DO | máscara + valor (várias saídas de uma vez) | canal + valor |
| CRC | CRC-16/CCITT-FALSE | igual |

Pendências que saem daqui:

- **Mudança de DI vai num STATUS sem ACK.** Se esse pacote se perder, o gateway só vê a mudança no próximo heartbeat (até ~35 s). O requisito V07/RNF01 pede ≤ 2 s até o dashboard. Opções: repetir o STATUS de mudança de DI 2 ou 3 vezes com intervalo curto, ou pedir confirmação do gateway.
- **Sem `net_id`**: na apresentação, com outros grupos em 915 MHz, um pacote estranho de 15 bytes com CRC válido é improvável, mas um byte de rede no cabeçalho resolve.
- **JOIN / mapa de I/O / versão de firmware** não existem. O BOOT cumpre o "anúncio ao ligar" do RF05, mas não leva versão nem quantidade de I/O.
- `docs/protocolo-lora.md`, `firmware/lib/lora_protocol`, `firmware/lib/lora_link` e o espelho em Python ficam desatualizados.

## 3. Gateway

| Item | Código funcional | Planejado |
| --- | --- | --- |
| Papel do LoRa32 do gateway | Faz a lógica: tabela de até 32 nós, duplicados, perdidos, online/offline, fila de comandos (1 pendente por nó, 3 tentativas, mescla comandos) | Rádio "burro": só repassa pacotes |
| Saída para o Pi | JSON, uma linha por mensagem, na USB (`Serial`) | Quadros binários em COBS |
| Entrada de comandos | `{"node":1234,"do":[1,null]}` na serial | Quadro TX em COBS vindo do `lora-bridge` |
| Eventos | `online`, `offline`, `cmd_ok`, `cmd_falhou` | `status` retido, `cmd/ack`, EVENT, DIAG no MQTT |
| MQTT | Nada ainda: ninguém lê o JSON e publica | `lora-bridge` (Python, systemd) publica em `idc/<gw>/node/<id>/...` |

- O `lora-bridge` atual (Fábio) não entende esse formato. Caminho mais curto: trocar o `serial_link.py` por uma leitura de linhas JSON e manter a publicação MQTT (tópicos, LWT, status retido) que já tem testes. A alternativa é o Node-RED ler a serial direto, mas aí perde-se o contrato MQTT (decisão 8), que vale 2 pontos.
- As decisões 4, 5, 6 e 7 do `decisoes-tecnicas.md` precisam ser reescritas para refletir esse desenho.

## 4. Comportamento do nó

| Item | Código funcional | Planejado | Requisito |
| --- | --- | --- | --- |
| Período | heartbeat 30 s + 0..5 s aleatório | 10 s ±20 %, configurável | RF06 (10 s) |
| Envio por exceção | DI mudou (prioridade), AI variou ≥ 66 mV, mínimo 300 ms entre envios | EVENT por DI; AI só na telemetria | ok, é uma melhoria |
| Offline no gateway | 3 × 35 s ≈ 105 s | 3 períodos (30 s) | RF09 |
| Debounce | próprio, 30 ms | Bounce2, 20 ms | ok |
| AI | mV no pino do ADS (0–3300), média de 4 amostras, `null` se o ADS sumir | mV de campo 0–10 000 (divisor 22k/10k, fator 3,2) | RF03 |
| Monitor do 24 V (AIN2) | não lido | divisor 100k/10k, fator 11 | opcional |
| Driver do ADS | próprio, não bloqueante | Adafruit_ADS1X15 | ok |
| OLED | próprio (`lib/tela`), usa a lib da Heltec | SSD1306Wire | ok |
| NVS / período por comando | não tem | `node_config` | RF15 (fase 2) |
| Watchdog | não tem | task WDT 8 s | RNF09 |
| DIAG (contadores, motivo do reset) | não tem; o gateway conta perdidos | DIAG a cada ~10 telemetrias | RF17 |
| OTA | não tem | Wi-Fi disparado por LoRa | bônus +1 |
| Testes no PC | não tem | `pio test -e native` do protocolo | decisão 4 |

Pendências que saem daqui:

- **Escala das AI:** com o divisor da PCB, 10 V no campo viram ~3125 mV no ADS. Multiplicar por 3,2 no nó (e calibrar) ou deixar o gateway/Node-RED converter, mas decidir em um lugar só.
- **Período de 10 s** é só mudar `HEARTBEAT_MS` em `protocolo.h` (o gateway recalcula o offline sozinho). Um STATUS de 15 bytes em SF7 leva ~40 ms no ar, então 10 s dá ~0,4 % de duty cycle, dentro do RNF05.
- **Watchdog** é pouco código (`esp_task_wdt`) e cobre o RNF09.

## 5. Organização do repositório

- O código foi copiado para `firmware/no-gateway/` como está (um projeto PlatformIO, bibliotecas próprias em `lib/`). O CI ganhou um job que compila os dois ambientes.
- `firmware/node/`, `firmware/gateway-radio/`, `firmware/lib/lora_link` e `firmware/lib/lora_protocol` continuam lá, mas deixaram de ser o caminho principal. Quando a equipe decidir, dá para apagá-los (o histórico do git guarda tudo) e atualizar o README, o CODEOWNERS e os guias.
- `upload_port`/`monitor_port` (`COM9`, `COM14`) são do PC do Victor; para os outros membros, melhor tirar do `platformio.ini` ou passar para um `platformio_override.ini` fora do git.

## Decisões do Victor (10/11/2026) e o que foi feito

| # | Pergunta | Decisão | Feito |
| --- | --- | --- | --- |
| 1 | Qual pinagem vale? | A do código | Esquemático (`gerar_esquematico.py`, `.kicad_sch`, PDF) e `hardware/pcb-node/README.md` atualizados: DI 47, 48, 33, 34; DO 4, 5 |
| 2 | Quem converte para MQTT? | O Node-RED no próprio Pi | Gateway continua mandando JSON por linha; `lora-bridge` apagado; `arquitetura.md` e decisões 4–8 reescritas |
| 3 | Garantia da mudança de DI | Repetir o STATUS até a confirmação | Nova mensagem ACK (gw → nó); o nó repete com espera 1, 2, 4, 8, 10 s |
| 4 | Período de 10 s | Sim | `HEARTBEAT_MS` = 10 s ±1 s; offline em ~33 s |
| 5 | Onde converter AI | No nó | `AI_FATOR` = 3,2 em `pinos.h`; AI em mV do campo; banda morta 200 mV |
| 6 | Watchdog, `net_id`, OTA | Watchdog e `net_id` sim; OTA depois | `enableLoopWDT()` no nó e no gateway; `NET_ID` 0x42 no cabeçalho (protocolo versão 2) |
| 7 | Apagar o firmware antigo | Sim | `firmware/node`, `firmware/gateway-radio`, `firmware/lib`, `gateway/lora-bridge` e `gateway/systemd` apagados; CI só compila `firmware/no-gateway` |

**Atenção:** o protocolo mudou (versão 2, `net_id`, ACK). Grave o nó e o gateway com a versão nova
juntos; um firmware antigo descarta os pacotes do novo.
