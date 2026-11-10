# Arquitetura

Quatro camadas: nó (Heltec V3 sobre a PCB), rádio do gateway (Heltec V3 ligado ao Pi por USB),
serviços no Raspberry Pi 4 (lora-bridge, Mosquitto, Node-RED, PostgreSQL) e acesso pela nuvem.
O MQTT é o contrato central: tudo que o Node-RED sabe vem de tópicos MQTT.

## Nó

- **Hardware:** placa-base com bornes 5,08 mm onde o Heltec V3 encaixa. Fonte 24 V → buck 5 V
  com PTC, proteção de polaridade e TVS; entradas com optoacoplador; saídas com opto + MOSFET;
  analógicas com divisor, buffer e ADS1115 (I²C). Ver `hardware/`.
- **Firmware:** PlatformIO + Arduino, módulos `io`, `analog`, `radio`, `protocol`
  (`firmware/lib/lora_protocol`), `config` (NVS), `diag`, `display` (OLED), `ota`.

## Gateway

- **gateway-radio:** só repassa pacotes entre o LoRa e a serial (COBS). Nada de lógica.
- **lora-bridge (Python, systemd):** valida CRC, descarta duplicados, publica JSON em MQTT,
  detecta nós offline, encaminha comandos (fila e retransmissão).
- **Docker Compose:** Mosquitto, Node-RED, PostgreSQL, db-writer (MQTT → banco).
- **Interface:** Node-RED com o FlowFuse Dashboard 2.0 (`@flowfuse/node-red-dashboard`), lendo o estado
  ao vivo do MQTT e o histórico do PostgreSQL.

## Nuvem

Mosquitto do Pi com bridge para um broker gratuito (ex.: HiveMQ Cloud) e acesso remoto ao
Node-RED por túnel (Cloudflare Tunnel ou Tailscale). A definir com a equipe.

## OTA (bônus)

Comando por LoRa (`CMD_CONFIG`) manda o nó ligar o Wi-Fi e baixar o `.bin` do Pi por HTTP.
OTA só por LoRa seria lento demais.
