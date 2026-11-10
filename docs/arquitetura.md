# Arquitetura

```
Campo ──fios──> Nó Heltec V3 (PCB) ──LoRa 916,8 MHz──> Heltec V3 do gateway ──USB (JSON por linha)──> Raspberry Pi 4
                                                                                                    ├─ Node-RED (lê a serial, publica no MQTT, dashboard)
                                                                                                    ├─ Mosquitto
                                                                                                    └─ InfluxDB / Grafana
```

## Nó

- **Hardware:** placa-base onde o Heltec V3 encaixa. Fonte 24 V → 5 V, entradas com PC817,
  saídas a relé, analógicas 0–10 V com divisor 22k/10k e ADS1115 (I²C 41/42). Ver `hardware/`.
- **Firmware:** `firmware/no-gateway`, ambiente `node`. Lê DI com debounce, AI pelo ADS1115 sem
  bloquear, aciona DO por comando e manda STATUS periódico e por exceção. Watchdog do loop ligado.

## Gateway

- **Heltec V3 do gateway** (`firmware/no-gateway`, ambiente `gateway`): valida rede, versão e CRC,
  descarta duplicados, conta perdidos, detecta nós offline, confirma mudanças de DI (ACK) e mantém a
  fila de comandos com 3 tentativas. Fala com o Pi em JSON, uma linha por mensagem.
- **Raspberry Pi 4:** o Node-RED lê a serial USB do Heltec, converte as linhas JSON para os tópicos
  MQTT (`docs/topicos-mqtt.md`) e manda os comandos de volta pela serial. Mosquitto, Node-RED,
  InfluxDB e Grafana sobem pelo `gateway/docker-compose.yml`. O contêiner do Node-RED precisa
  receber a porta serial do Heltec (`devices:` no compose).

Formato das mensagens: `docs/protocolo-lora.md`.

## Nuvem

Mosquitto do Pi com bridge para um broker gratuito (ex.: HiveMQ Cloud) e acesso remoto ao
Node-RED por túnel (Cloudflare Tunnel ou Tailscale). A definir com a equipe.

## OTA (bônus, depois)

Ideia: um comando por LoRa manda o nó ligar o Wi-Fi e baixar o `.bin` do Pi por HTTP.
Ainda não implementado.
