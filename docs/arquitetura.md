# Arquitetura

```
Campo ──fios──> Nó Heltec V3 (PCB) ──LoRa 916,8 MHz──> Heltec V3 "modem" ──UART 3,3 V──> Raspberry Pi 4
                                                       (só repassa)          (USB na      ├─ lora-ponte: entende os pacotes,
                                                                              bancada,    │  ACK, offline, comandos -> MQTT
                                                                              Wi-Fi       ├─ Mosquitto
                                                                              opcional)   ├─ db-writer ──> PostgreSQL (histórico)
                                                                                          └─ Node-RED + FlowFuse Dashboard ──> internet
```

Guia passo a passo do gateway: [`gateway-raspberry-pi.md`](gateway-raspberry-pi.md).

## Nó

- **Hardware:** placa-base onde o Heltec V3 encaixa. Fonte 24 V → 5 V, entradas com PC817,
  saídas a relé, analógicas 0–10 V com divisor 22k/10k e ADS1115 (I²C 41/42). Ver `hardware/`.
- **Firmware:** `firmware/no-gateway`, ambiente `node`. Lê DI com debounce, AI pelo ADS1115 sem
  bloquear, aciona DO por comando e manda STATUS periódico e por exceção. Watchdog do loop ligado.

## Gateway

O gateway tem duas camadas, como no LoRaWAN (gateway que só repassa + servidor de rede):

- **Heltec V3 do gateway = modem LoRa** (`firmware/no-gateway`, ambiente `gateway`): aceita os quadros
  com `NET_ID` e CRC certos e os repassa ao Pi com RSSI/SNR; transmite o que o Pi mandar. Não sabe o que
  é DI, DO, AI nem quais nós existem, então nunca precisa ser regravado por causa de um nó novo. Fala
  pela UART dos pinos 47/48 (ligada ao GPIO14/15 do Pi), pela USB e, no ambiente `gateway_wifi`, por
  UDP, tudo ao mesmo tempo. Heartbeat a cada 1 s. Formato: [`enlace-modem-pi.md`](enlace-modem-pi.md).
- **Raspberry Pi 4, serviço `lora-ponte`** (`gateway/lora-ponte`, Python, systemd): decodifica os
  STATUS, responde o ACK das mudanças de DI, descarta duplicados, conta perdidos, detecta nós offline
  (~33 s), mantém a fila de comandos (3 tentativas) e publica tudo no Mosquitto
  ([`topicos-mqtt.md`](topicos-mqtt.md)). Também vigia o enlace com o modem: reabre a porta, troca de
  canal se houver mais de um e publica o alarme `gateway/enlace`.
- **Mosquitto, Node-RED, PostgreSQL e db-writer** sobem pelo `gateway/docker-compose.yml`. O db-writer
  assina o MQTT e grava o histórico no PostgreSQL ([`banco-de-dados.md`](banco-de-dados.md)).
- **Interface:** Node-RED com o FlowFuse Dashboard 2.0 (`@flowfuse/node-red-dashboard`). Usa o MQTT para
  o que é ao vivo e para comandos, e lê o PostgreSQL para histórico, cadastro e diagnóstico
  ([`guia-dashboard.md`](guia-dashboard.md)).

Formato dos pacotes LoRa: [`protocolo-lora.md`](protocolo-lora.md).

## Nuvem

O Node-RED roda no próprio Pi e é acessado pela internet por túnel (Tailscale Funnel, recomendado, ou
Cloudflare Tunnel), com senha. Em uso desde 01/12/2026: https://raspberrypi.tail2cfa7b.ts.net/dashboard/
(usuário `equipe`; senha com a equipe). Opcional: bridge do Mosquitto para um broker gratuito (trecho comentado
em `gateway/mosquitto/mosquitto.conf`). Ver [`gateway-raspberry-pi.md`](gateway-raspberry-pi.md#9-acesso-pela-internet).

## OTA (bônus)

Um comando por LoRa (`MSG_OTA`) manda o nó ligar o Wi-Fi e baixar o `.bin` do Pi por HTTP (porta
8070, servida pelo `lora-ponte`), conferindo o SHA-256. A imagem nova precisa ser confirmada pelo
gateway; se não for, o nó volta sozinho para a anterior. A versão aparece em `node/<id>/status` e
`node/<id>/info`. Ver [`ota.md`](ota.md).
