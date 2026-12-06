# Arquitetura

```
Campo ──fios──> Nó Heltec V3 (placa-base) ──LoRa 916,8 MHz──> Heltec V3 "modem" ──UART 3,3 V──> Raspberry Pi 4
  24 V, 0–10 V   (STATUS de 16 B)                             (só repassa)       (USB na        ├─ lora-ponte (systemd): entende os pacotes,
                                                                                bancada;        │  ACK, offline, comandos, OTA -> MQTT
                                                                                Wi-Fi           ├─ Mosquitto ─┬─> db-writer ──> PostgreSQL
                                                                                opcional)       │             └─────────────────────┐
                                                                                                └─ Node-RED + FlowFuse Dashboard <──┘ (lê o banco e o MQTT)
                                                                                                          │
                                                                                                          └── Tailscale Funnel (HTTPS, senha) ──> navegador
```

Por que cada parte foi feita assim: [`decisoes-tecnicas.md`](decisoes-tecnicas.md). Montar e operar o
gateway: [`gateway-raspberry-pi.md`](gateway-raspberry-pi.md).

## Nó

- **Hardware** ([`hardware/pcb-node`](../hardware/pcb-node/README.md)): placa-base caseira (face simples,
  8 jumpers) onde o Heltec V3 encaixa. Fonte 24 V → 5 V chaveada com PTC, diodo de inversão e TVS; 4 entradas
  digitais isoladas por PC817 (ligam a partir de ~12 V, com certeza a 15 V); 2 saídas a relé; 2 analógicas
  0–10 V com divisor 22k/10k e ADS1115 de 16 bits. Caixa impressa em 3D para trilho DIN
  ([`hardware/enclosure`](../hardware/enclosure/README.md)).
- **Firmware** (`firmware/no-gateway`, ambiente `node` para a placa rev A e `node_protoboard` para a montagem
  em protoboard; versão 1.3.0): lê DI com debounce de 30 ms e AI pelo ADS1115 sem bloquear, aciona DO por
  comando, manda STATUS a cada 10 s ± 1 s e na hora quando uma DI muda (repetido até o ACK) ou uma AI varia
  200 mV, anuncia a versão no boot (INFO) e atualiza por OTA. Watchdog do loop de ~5 s.

## Rádio e protocolo

LoRa ponto a ponto, protocolo próprio v2 ([`protocolo-lora.md`](protocolo-lora.md)): 916,8 MHz, SF7,
125 kHz, CR 4/5, 14 dBm. Cabeçalho de 7 bytes (`netId` 0x42, versão, tipo, `nodeId` do MAC, `seq`) e
CRC-16 próprio. STATUS de 16 bytes, ~51 ms no ar, ~0,5 % de ocupação por nó.

## Gateway

O gateway tem duas camadas, como no LoRaWAN (gateway que só repassa + servidor de rede):

- **Heltec V3 do gateway = modem LoRa** (ambiente `gateway`): aceita os quadros com `NET_ID` e CRC certos e
  os repassa ao Pi com RSSI/SNR; transmite o que o Pi mandar. Não sabe o que é DI, DO, AI nem quais nós
  existem, então nunca precisa ser regravado por causa de um nó novo. Fala pela UART dos pinos 47/48 (ligada
  ao GPIO14/15 do Pi), pela USB e, no ambiente `gateway_wifi`, por UDP, tudo ao mesmo tempo, em linhas
  `$TIPO,...*CRC` com heartbeat de 1 s ([`enlace-modem-pi.md`](enlace-modem-pi.md)).
- **Raspberry Pi 4, serviço `lora-ponte`** (`gateway/lora-ponte`, Python, systemd): decodifica os pacotes,
  responde o ACK das mudanças de DI, descarta duplicados, conta perdidos, detecta nós offline (~33 s),
  mantém a fila de comandos (3 tentativas), conduz a OTA e serve os firmwares (porta 8070), e publica tudo no
  Mosquitto ([`topicos-mqtt.md`](topicos-mqtt.md)). Vigia o enlace com o modem e publica o alarme
  `gateway/enlace`. 56 testes automáticos e um simulador de modem e nós.
- **Mosquitto, Node-RED, PostgreSQL e db-writer** sobem pelo `gateway/docker-compose.yml`.

## Banco

PostgreSQL 16 com 9 tabelas e 4 views ([`banco-de-dados.md`](banco-de-dados.md)). O **db-writer** (Python,
26 testes) assina o MQTT e grava o histórico. Nó novo entra como `pendente` e nada dele é gravado até ser
aprovado no painel (aprovação de nós). O usuário do painel só lê e aprova/rejeita nós.

## Painel

Node-RED com o FlowFuse Dashboard 2.0 ([`guia-dashboard.md`](guia-dashboard.md)), cinco páginas:

| Página | Fonte | O que mostra |
| --- | --- | --- |
| Ao vivo | MQTT | sinótico de cada nó, comandos das saídas com confirmação, saúde do gateway, RSSI |
| Firmware (OTA) | MQTT + rota HTTP | versão de cada nó, atualizar um nó, enviar `.bin`, firmwares no servidor |
| Visão geral | banco | estado e diagnóstico de 24 h |
| Nó | banco | canais com nome e unidade, tendência das analógicas |
| Aprovação de nós | banco | aprovar ou rejeitar nós novos |

## Nuvem

O Node-RED roda no próprio Pi e é publicado na internet pelo **Tailscale Funnel**, com senha no editor
(`admin`) e no dashboard (`equipe`): https://raspberrypi.tail2cfa7b.ts.net/dashboard/. Só o Node-RED (e o
caminho `/fw` da OTA) passa pelo túnel; MQTT e banco ficam fechados. A rede cabeada da universidade
(Fortinet) bloqueia o Tailscale, então o Pi usa o hotspot do celular. Ver
[`gateway-raspberry-pi.md`](gateway-raspberry-pi.md#9-acesso-pela-internet).

## OTA (desafio)

O Pi manda a ordem pelo LoRa (`MSG_OTA`, com tamanho e SHA-256) e o nó baixa o `.bin` por Wi-Fi: pela internet
(`https://<pi>.ts.net/fw/<sha256>.bin`) ou, na reserva, pela rede `IDC-OTA` do próprio Pi. O nó confere o
SHA-256, grava na partição livre e reinicia; se a imagem nova não se confirmar com o gateway (3 boots ou
5 min), volta sozinho para a anterior. Pelo painel: enviar o firmware, gerenciar as versões guardadas e
atualizar um nó. Ver [`ota.md`](ota.md).
