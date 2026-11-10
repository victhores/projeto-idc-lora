# Plataforma de aquisição e supervisão industrial via LoRa

Projeto final de Internet das Coisas (Instituto de Ciência e Tecnologia, São José dos Campos). Nós com
Heltec WiFi LoRa 32 V3 leem sinais de CLPs, sensores e máquinas (24 Vcc digitais e
0–10 V analógicos) e os enviam por LoRa ponto a ponto a um gateway (Raspberry Pi 4 +
LoRa32). O Heltec do gateway separa e valida as mensagens de cada nó e as manda ao Pi em JSON; o
Node-RED no Pi publica tudo em MQTT e faz a supervisão.

```
Campo ──fios──> Nó Heltec V3 (PCB) ──LoRa 916,8 MHz──> Heltec V3 do gateway ──USB (JSON)──> Node-RED no Pi ──MQTT──> Mosquitto
                                                                                                                   └──> InfluxDB / Grafana
```

**Entrega e apresentação:** 04/12/2026. A PCI é feita pela própria equipe.

## Equipe

| Integrante | Parte | Pastas |
| --- | --- | --- |
| Victor ([@victhores](https://github.com/victhores)) | Hardware, PCI e firmware do nó e do gateway | `hardware/`, `firmware/` |
| Fábio ([@fmandrade-cmd](https://github.com/fmandrade-cmd)) | Gateway no Raspberry Pi | `gateway/` |
| Bruno ([@shioheii](https://github.com/shioheii)) | Nuvem e interface (Node-RED) | `cloud/node-red/`, `docs/` |
| Lucas | Banco de dados e histórico (bônus) | serviços do banco em `gateway/docker-compose.yml`, `cloud/grafana/` |

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `docs/` | Requisitos, arquitetura, [decisões técnicas](docs/decisoes-tecnicas.md), protocolo LoRa, tópicos MQTT, testes e evidências |
| `firmware/no-gateway/` | Projeto PlatformIO do nó (`-e node`) e do Heltec do gateway (`-e gateway`); protocolo em `lib/protocolo` |
| `gateway/` | Docker Compose no Pi (Mosquitto, Node-RED, InfluxDB, Grafana) |
| `cloud/` | Flows do Node-RED, cadastro de tags e dashboards do Grafana |
| `hardware/` | KiCad da PCI, memória de cálculo, arquivos de fabricação e encapsulamento 3D |

## Como rodar

**Firmware** (VS Code + extensão PlatformIO): abrir `firmware/no-gateway` como projeto, escolher o
ambiente `node` ou `gateway` e usar Build/Upload. Formato das mensagens: [`docs/protocolo-lora.md`](docs/protocolo-lora.md).

**Gateway** (no Raspberry Pi):

```bash
cd gateway
cp .env.example .env            # preencher senhas
docker compose up -d            # Mosquitto, Node-RED, InfluxDB, Grafana
```

Ligar o Heltec do gateway na USB do Pi. O Node-RED lê as linhas JSON dessa serial e publica no MQTT.
Ver o tráfego: `mosquitto_sub -h <pi> -u <usuario> -P <senha> -t 'idc/#' -v`.

## Como contribuir

1. Criar uma branch `feat/<parte>-<assunto>` (ex.: `feat/node-adc`).
2. Commits pequenos e com mensagem clara.
3. Abrir pull request para `main`; o dono da parte (CODEOWNERS) revisa. O CI compila o firmware do nó e do gateway.
4. Mudanças no protocolo ou nos tópicos MQTT precisam de aprovação dos dois lados (nó e gateway, ou gateway e nuvem).
5. Fotos, prints e vídeos de testes vão para `docs/evidencias/` — a apresentação depende deles.

Senhas e tokens ficam em `.env` / `secrets.h`, que estão no `.gitignore`.
