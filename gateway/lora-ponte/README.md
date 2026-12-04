# lora-ponte

Serviço do Raspberry Pi entre o **modem LoRa** (Heltec do gateway, `firmware/no-gateway`, ambiente
`gateway`) e o **MQTT**. É o "servidor de rede" do projeto: o modem só repassa quadros, e é aqui que
os pacotes de cada nó viram tópicos MQTT.

Guia completo (fiação, UART do Pi, instalação, Node-RED, acesso remoto):
[`docs/gateway-raspberry-pi.md`](../../docs/gateway-raspberry-pi.md).

## O que faz

- Lê o modem pela UART (`/dev/serial0`), USB ou UDP (Wi-Fi), um ou vários canais ao mesmo tempo.
- Decodifica os STATUS (`protocolo.py`, espelho do `protocolo.h`) e publica `idc/<gw>/node/<id>/telemetry`.
- Responde o ACK das mudanças de DI, descarta duplicados, conta perdidos, marca offline (~33 s).
- Recebe `.../cmd` e `.../cmd/do/<n>`, manda ao nó (3 tentativas) e publica `.../cmd/ack`.
- OTA dos nós: serve os `.bin` de `OTA_DIR` por HTTP (porta 8070) e manda a ordem pelo LoRa
  (`node/<id>/ota` → `node/<id>/ota/estado`). Ver [`docs/ota.md`](../../docs/ota.md).
- Vigia o enlace com o modem (heartbeat de 1 s): reabre a porta, troca de canal e publica o alarme
  `idc/<gw>/gateway/enlace`. Opcional: reinicia o modem pelo GPIO17.

## Arquivos

| Arquivo | Conteúdo |
| --- | --- |
| `lora_ponte/quadro.py` | Linhas `$TIPO,...*CRC` do enlace ([`docs/enlace-modem-pi.md`](../../docs/enlace-modem-pi.md)) |
| `lora_ponte/protocolo.py` | Pacotes LoRa v2 ([`docs/protocolo-lora.md`](../../docs/protocolo-lora.md)) |
| `lora_ponte/rede.py` | Tabela de nós, ACK, duplicados, offline, comandos (sem serial nem MQTT: fácil de testar) |
| `lora_ponte/canais.py` | Serial e UDP, cada um numa thread, com reconexão |
| `lora_ponte/ota.py` | Pasta de firmwares e servidor HTTP da OTA |
| `lora_ponte/ponte.py` | Junta tudo; heartbeat, escolha de canal, alarme, reset do modem |
| `lora_ponte/mqtt.py` | Cliente MQTT com LWT e reconexão |
| `lora_ponte/simulador.py` | Modem + nós virtuais para testar sem placas |
| `instalar.sh`, `systemd/`, `lora-ponte.env.example` | Instalação no Pi |
| `tests/` | Testes (`python -m pytest tests`), inclusive C × Python e ponta a ponta com o simulador |

## Rodar no PC

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest tests                                         # testes
python -m lora_ponte.simulador --pty /tmp/lora-sim --nos 3     # terminal 1
LORA_CANAIS=serial:/tmp/lora-sim MQTT_HOST=<broker> python -m lora_ponte   # terminal 2
```

Também aceita `--env arquivo.env` com as mesmas variáveis do `/etc/lora-ponte.env`.
