# Plataforma de aquisição e supervisão industrial via LoRa

Projeto final de Internet das Coisas (Instituto de Ciência e Tecnologia, São José dos Campos). Nós com
Heltec WiFi LoRa 32 V3 leem sinais de CLPs, sensores e máquinas (24 Vcc digitais e
0–10 V analógicos) e os enviam por LoRa ponto a ponto a um gateway (Raspberry Pi 4 +
LoRa32). O gateway publica tudo em MQTT, e o Node-RED faz a supervisão.

```
Campo ──fios──> Nó LoRa32 (PCB) ──LoRa 915 MHz──> LoRa32 rádio ──USB──> lora-bridge ──MQTT──> Mosquitto ──> Node-RED
                                                                                                    └──> db-writer ──> PostgreSQL ──> Node-RED (FlowFuse Dashboard)
```

**Entrega e apresentação:** 04/12/2026. **Marco crítico:** PCI enviada para fabricação até 05/11/2026.

## Equipe

| Integrante | Parte | Pastas |
| --- | --- | --- |
| Victor ([@victhores](https://github.com/victhores)) | Hardware, PCI e firmware do nó | `hardware/`, `firmware/node/` |
| Fábio ([@fmandrade-cmd](https://github.com/fmandrade-cmd)) | Protocolo LoRa e gateway | `firmware/lib/`, `firmware/gateway-radio/`, `gateway/` |
| Bruno ([@shioheii](https://github.com/shioheii)) | Nuvem e interface (Node-RED) | `cloud/node-red/`, `docs/` |
| Lucas | Banco de dados e histórico (bônus) | `gateway/db/`, `gateway/db-writer/`, `gateway/simulador/` |

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `docs/` | Requisitos, arquitetura, [decisões técnicas](docs/decisoes-tecnicas.md), protocolo LoRa, tópicos MQTT, testes e evidências |
| `firmware/lib/lora_protocol/` | Biblioteca C++ do protocolo (pacote, CRC, COBS), usada pelo nó e pelo rádio do gateway |
| `firmware/node/` | Projeto PlatformIO do nó |
| `firmware/gateway-radio/` | Projeto PlatformIO do LoRa32 do gateway (ponte rádio ↔ serial) |
| `gateway/lora-bridge/` | Serviço Python no Pi: serial ↔ MQTT, duplicados, nós offline |
| `gateway/` | Docker Compose (Mosquitto, Node-RED, PostgreSQL), `db-writer`, schema do banco (`db/`) e serviço systemd |
| `cloud/` | Flows do Node-RED (FlowFuse Dashboard) e exemplos de telas lendo do banco |
| `hardware/` | KiCad da PCI, memória de cálculo, arquivos de fabricação e encapsulamento 3D |

## Como rodar

**Firmware** (VS Code + extensão PlatformIO): abrir `firmware/node` ou `firmware/gateway-radio`
como projeto e usar Build/Upload. Passo a passo do nó: [`docs/guia-firmware-no.md`](docs/guia-firmware-no.md). Testes do protocolo no PC: `pio test -d firmware/node -e native`.

**Gateway** (no Raspberry Pi):

```bash
cd gateway
cp .env.example .env            # preencher senhas
docker compose up -d            # Mosquitto, Node-RED, PostgreSQL, db-writer
# dashboard: http://<pi>:1880/dashboard   editor: http://<pi>:1880
cd lora-bridge
python3 -m venv .venv && .venv/bin/pip install -e .
sudo cp ../systemd/lora-bridge.service /etc/systemd/system/
sudo systemctl enable --now lora-bridge
```

Ver o tráfego: `mosquitto_sub -h <pi> -u <usuario> -P <senha> -t 'idc/#' -v`.

**Testes do gateway:** `pip install -e "gateway/lora-bridge[dev]" && pytest gateway/lora-bridge`
(o mesmo para `gateway/db-writer`).

**Sem hardware:** `gateway/simulador/simular_nos.py` publica no MQTT as mesmas mensagens do lora-bridge. Banco: [`docs/banco-de-dados.md`](docs/banco-de-dados.md); telas: [`docs/guia-dashboard.md`](docs/guia-dashboard.md).

## Como contribuir

1. Criar uma branch `feat/<parte>-<assunto>` (ex.: `feat/node-adc`).
2. Commits pequenos e com mensagem clara.
3. Abrir pull request para `main`; o dono da parte (CODEOWNERS) revisa. O CI compila os firmwares e roda os testes.
4. Mudanças no protocolo ou nos tópicos MQTT precisam de aprovação dos dois lados (nó e gateway, ou gateway e nuvem).
5. Fotos, prints e vídeos de testes vão para `docs/evidencias/` — a apresentação depende deles.

Senhas e tokens ficam em `.env` / `secrets.h`, que estão no `.gitignore`.
