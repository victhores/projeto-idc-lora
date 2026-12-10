# Plataforma de aquisição e supervisão industrial via LoRa

Projeto final de Internet das Coisas (Instituto de Ciência e Tecnologia, São José dos Campos). Nós com
Heltec WiFi LoRa 32 V3 leem sinais de CLPs, sensores e máquinas (24 Vcc digitais e
0–10 V analógicos) e os enviam por LoRa ponto a ponto a um gateway (Raspberry Pi 4 +
LoRa32). O Heltec do gateway é só o modem LoRa do Pi; o serviço `lora-ponte` no Pi entende os pacotes
de cada nó e publica tudo em MQTT. O db-writer grava o histórico no PostgreSQL, e o Node-RED (FlowFuse
Dashboard) faz a supervisão, lendo o MQTT e o banco, publicado na internet com senha. Os nós também são
atualizados remotamente (OTA).

```
Campo ──fios──> Nó Heltec V3 (PCB) ──LoRa 916,8 MHz──> Heltec V3 (modem) ──UART──> lora-ponte no Pi ──MQTT──> Mosquitto ──> Node-RED (FlowFuse Dashboard)
                                                                                                                  └──> db-writer ──> PostgreSQL ──┘
```

Repositório: <https://github.com/victhores/projeto-idc-lora> (privado). A PCI é feita pela própria equipe. Arquitetura: [`docs/arquitetura.md`](docs/arquitetura.md); o porquê de
cada escolha: [`docs/decisoes-tecnicas.md`](docs/decisoes-tecnicas.md).

## Equipe

| Integrante | Parte | Pastas |
| --- | --- | --- |
| Victor ([@victhores](https://github.com/victhores)) | Hardware, PCI e firmware do nó e do gateway | `hardware/`, `firmware/` |
| Fábio ([@fmandrade-cmd](https://github.com/fmandrade-cmd)) | Gateway no Raspberry Pi | `gateway/` |
| Bruno ([@shioheii](https://github.com/shioheii)) | Nuvem e interface (Node-RED) | `cloud/node-red/`, `docs/` |
| Lucas | Banco de dados e histórico (bônus) | `gateway/db/`, `gateway/db-writer/` |

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `docs/` | Requisitos, arquitetura, [decisões técnicas](docs/decisoes-tecnicas.md), protocolo LoRa, tópicos MQTT, OTA, testes e evidências (guias antigos em `docs/historico/`) |
| `firmware/no-gateway/` | Projeto PlatformIO do nó (`-e node` para a placa, `-e node_protoboard` para a protoboard) e do modem do gateway (`-e gateway`, `-e gateway_wifi`); protocolo em `lib/protocolo` |
| `gateway/lora-ponte/` | Serviço Python do Pi: modem LoRa ↔ MQTT, com simulador e testes |
| `gateway/` | Docker Compose no Pi (Mosquitto, Node-RED, PostgreSQL, db-writer), schema do banco (`db/`) e `db-writer/` |
| `cloud/` | Flows do Node-RED (FlowFuse Dashboard): páginas Ao vivo, Firmware (OTA), Visão geral, Nó e Aprovação de nós |
| `hardware/` | KiCad da PCI, memória de cálculo, arquivos de fabricação e encapsulamento 3D |

## Como rodar

**Firmware** (VS Code + extensão PlatformIO): abrir `firmware/no-gateway` como projeto, escolher o
ambiente (`node`, `node_protoboard`, `gateway` ou `gateway_wifi`) e usar Build/Upload. Formato das mensagens: [`docs/protocolo-lora.md`](docs/protocolo-lora.md).

**Gateway** (no Raspberry Pi): guia completo em [`docs/gateway-raspberry-pi.md`](docs/gateway-raspberry-pi.md)
(fiação, UART do Pi, serviço, Node-RED e acesso pela internet). Resumo:

```bash
cd gateway
cp .env.example .env            # preencher senhas
# criar mosquitto/passwd (bridge, nodered, dbwriter): ver gateway/mosquitto/README.md
docker compose up -d            # Mosquitto, Node-RED, PostgreSQL, db-writer
cd lora-ponte && sudo ./instalar.sh   # serviço modem LoRa <-> MQTT (systemd)
```

**Atualização remota de firmware (OTA):** pelo próprio painel, página *Firmware (OTA)* — envia o `.bin`,
escolhe o nó e acompanha; o nó baixa pela internet. Guia: [`docs/ota.md`](docs/ota.md).

Dashboard em `http://<pi>:1880/dashboard` (editor em `:1880`) na rede local, e pela internet em
**https://raspberrypi.tail2cfa7b.ts.net/dashboard/** (usuário `equipe`, senha com a equipe; editor com
usuário `admin`). Como foi publicado e como trocar a senha: [guia do Pi, seção 9](docs/gateway-raspberry-pi.md#9-acesso-pela-internet). Ver o tráfego:
`mosquitto_sub -h <pi> -u <usuario> -P <senha> -t 'idc/#' -v`. Sem placas, o simulador
(`python -m lora_ponte.simulador`) faz o papel do modem e dos nós.

Banco: [`docs/banco-de-dados.md`](docs/banco-de-dados.md). Telas: [`docs/guia-dashboard.md`](docs/guia-dashboard.md).

## Como contribuir

1. Criar uma branch `feat/<parte>-<assunto>` (ex.: `feat/node-adc`).
2. Commits pequenos e com mensagem clara.
3. Abrir pull request para `main`; o dono da parte (CODEOWNERS) revisa. O CI compila os cinco ambientes do firmware e roda os testes do `lora-ponte` e do db-writer.
4. Mudanças no protocolo ou nos tópicos MQTT precisam de aprovação dos dois lados (nó e gateway, ou gateway e nuvem).
5. Fotos, prints e vídeos de testes vão para `docs/evidencias/`, com o ID do teste no nome (roteiros em
   [`docs/testes/README.md`](docs/testes/README.md)). A apresentação depende deles.

Senhas e tokens ficam fora do git (`.gitignore`): `gateway/.env`, `gateway/mosquitto/passwd`,
`firmware/no-gateway/include/wifi_segredos.h` e `cloud/node-red/flows_cred.json`. Os `.bin` compilados com
o `wifi_segredos.h` levam as senhas do Wi-Fi: não os publique.
