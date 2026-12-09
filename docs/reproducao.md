# Como reproduzir o projeto do zero

Roteiro em ordem para montar o sistema inteiro a partir deste repositório: nós, gateway, banco, painel,
acesso pela internet e OTA. Cada passo aponta para o guia com os detalhes. Quem seguir até o fim tem o
mesmo sistema que a equipe apresentou.

```
Campo ──fios──> Nó (Heltec V3 + placa-base) ──LoRa 916,8 MHz──> Heltec V3 (modem) ──UART──> Raspberry Pi 4
                                                                       lora-ponte ──MQTT──> Mosquitto ──> db-writer ──> PostgreSQL
                                                                                                  └──> Node-RED (painel) ──> internet (Tailscale)
```

## 1. O que é preciso

**Hardware**

| Item | Qtd | Observação |
| --- | --- | --- |
| Heltec WiFi LoRa 32 V3 (ESP32-S3 + SX1262), com antena | 1 por nó + 1 para o gateway | Nunca transmita sem antena |
| Raspberry Pi 4 + fonte 5 V / 3 A + cartão microSD | 1 | Raspberry Pi OS Bookworm 64 bits |
| Placa-base do nó (rev A) **ou** protoboard | 1 por nó | Lista de materiais em [`hardware/pcb-node/README.md`](../hardware/pcb-node/README.md#lista-de-materiais-resumo-1-placa) |
| Fonte 24 Vcc | 1 por nó | Alimenta a placa-base (a protoboard pode usar a USB) |
| Fios para a UART entre Heltec e Pi | 3 (+2 de alimentação) | TX, RX e GND |
| Celular com hotspot (internet) | 1 | O Pi usa para o acesso remoto e a OTA pela internet |
| Impressora 3D (opcional) | — | Caixa do nó para trilho DIN ([`hardware/enclosure/README.md`](../hardware/enclosure/README.md)) |

**Software (versões usadas)**

| Onde | Programa | Versão |
| --- | --- | --- |
| PC | VS Code + extensão PlatformIO | plataforma `espressif32@8.0.0`, biblioteca Heltec ESP32 Dev-Boards ^2.1.7 |
| PC (hardware) | KiCad | projeto no formato 7, conferido no 9 |
| PC (caixa) | PrusaSlicer / CadQuery (Python) | PrusaSlicer 2.7 |
| Pi | Docker + Docker Compose | imagens `eclipse-mosquitto:2`, `postgres:16`, `nodered/node-red:4.0`, `python:3.12-slim` |
| Pi | Node-RED (no contêiner) | `@flowfuse/node-red-dashboard@1.36.1`, `node-red-contrib-postgresql@0.16.2` |
| Pi | Python do sistema (lora-ponte) | 3.11 (Bookworm), `pyserial>=3.5`, `paho-mqtt 2.x` |
| Pi | Tailscale | conta gratuita, recurso Funnel |

## 2. Código e segredos

O código completo está no arquivo `.zip` da entrega (ou no GitHub, repositório privado
`victhores/projeto-idc-lora`, para quem tem acesso). Nenhuma senha está no repositório: cada uma fica num
arquivo que você cria a partir de um exemplo.

| Arquivo a criar (fora do git) | Copiar de | O que leva |
| --- | --- | --- |
| `gateway/.env` | `gateway/.env.example` | Senhas do PostgreSQL, do usuário `dashboard` do banco e do db-writer no MQTT |
| `gateway/mosquitto/passwd` | criado com `mosquitto_passwd` ([`gateway/mosquitto/README.md`](../gateway/mosquitto/README.md)) | Usuários `bridge`, `nodered` e `dbwriter` do MQTT |
| `/etc/lora-ponte.env` (no Pi) | criado pelo `instalar.sh` a partir de `lora-ponte.env.example` | Senha do usuário `bridge` e configuração do serviço |
| `firmware/no-gateway/include/wifi_segredos.h` | `wifi_segredos_exemplo.h` | Wi-Fi da OTA do nó, endereço público do Pi e rede de reserva |
| `/data/settings.js` (volume do Node-RED) | bloco da [seção 9.3 do guia do Pi](gateway-raspberry-pi.md#93-senha-no-node-red) | Hash das senhas do editor (`admin`) e do painel (`equipe`) |
| `cloud/node-red/flows_cred.json` | gerado pelo Node-RED ao digitar a senha do broker | Senha do usuário `nodered` no MQTT |

Os `.bin` compilados com o `wifi_segredos.h` levam a senha do Wi-Fi: não publique esses arquivos.

## 3. Hardware do nó

Escolha uma das duas montagens. O firmware é o mesmo; muda só o ambiente de compilação.

| Montagem | Ambiente | DI1–DI4 | DO1–DO2 | ADS1115 (SDA, SCL) |
| --- | --- | --- | --- | --- |
| Placa-base rev A | `node` | GPIO 4, 5, 6, 7 | GPIO 47, 48 | GPIO 33, 34 |
| Protoboard | `node_protoboard` | GPIO 47, 48, 33, 34 | GPIO 4, 5 | GPIO 41, 42 |

- **Placa-base rev A:** cálculos em [`hardware/calculos/README.md`](../hardware/calculos/README.md); esquemático,
  layout, jumpers e lista de materiais em [`hardware/pcb-node/README.md`](../hardware/pcb-node/README.md);
  PDFs para a transferência térmica e a furação em `hardware/fabricacao/rev-a/`. Antes de soldar, confira
  continuidade e curtos (24 V, 5 V, GND) e teste por blocos: alimentação, DIs, relés, AIs.
- **Caixa:** STL e G-codes prontos em `hardware/enclosure/` ([guia](../hardware/enclosure/README.md)).
- **Alimente o ADS1115 com 3,3 V**, nunca 5 V: os pull-ups do módulo vão ao VDD e 5 V em SDA/SCL danifica o ESP32-S3.

## 4. Firmware

No VS Code com o PlatformIO, abra a pasta `firmware/no-gateway` ([README](../firmware/no-gateway/README.md)).
As portas `COM9`/`COM14` do `platformio.ini` são as do PC da equipe: troque pela sua ou apague as linhas
`upload_port`/`monitor_port`.

1. **Segredos:** copie `include/wifi_segredos_exemplo.h` para `include/wifi_segredos.h` e preencha o Wi-Fi
   com internet (o hotspot do celular), `OTA_URL_BASE` com o endereço público do **seu** Pi (passo 8) e a
   rede de reserva `IDC-OTA` (passo 9). Sem o arquivo o build não falha, mas a OTA não conecta.
2. **Modem do gateway:** ambiente `gateway`, *Upload*. No monitor serial (115200) aparece `$HB,...` a cada
   segundo. Detalhes: [guia do Pi, seção 3](gateway-raspberry-pi.md#3-gravar-o-modem).
3. **Cada nó:** ambiente `node` (placa) ou `node_protoboard` (protoboard), *Upload*. A tela do nó mostra o
   seu id (4 dígitos hexadecimais, dos 2 últimos bytes do MAC). Não há configuração por placa.

Formato dos pacotes: [`protocolo-lora.md`](protocolo-lora.md). Linhas entre modem e Pi: [`enlace-modem-pi.md`](enlace-modem-pi.md).

## 5. Raspberry Pi

Siga o [guia do gateway](gateway-raspberry-pi.md) nesta ordem:

1. **Sistema** (seção 4.1): Raspberry Pi OS pelo Raspberry Pi Imager, com usuário, Wi-Fi e SSH. Copie o
   código para o Pi (descompacte o `.zip` ou use `git clone`).
2. **Fiação Heltec ↔ Pi** (seção 2): pino 8 (TXD) no 48 do Heltec, pino 10 (RXD) no 47, pino 6 no GND.
   Os dois são 3,3 V: ligação direta, sem conversor.
3. **UART** (seção 4.2): `raspi-config` sem console na serial, `dtoverlay=disable-bt`, reiniciar e conferir
   `$HB` com `python3 -m serial.tools.miniterm /dev/serial0 115200`.
4. **Serviços em Docker** (seção 4.3): instalar o Docker, criar `gateway/.env` e `gateway/mosquitto/passwd`
   **antes** da primeira subida e rodar `docker compose up -d` em `gateway/`. As senhas do banco só valem com o
   volume vazio.
5. **lora-ponte** (seção 5): `cd gateway/lora-ponte && sudo ./instalar.sh`, pôr a senha do `bridge` em
   `/etc/lora-ponte.env` e `sudo systemctl restart lora-ponte`. O log (`journalctl -u lora-ponte -f`) deve
   mostrar `enlace com o modem ok` e `node <id> online`.

## 6. Painel (Node-RED)

1. **Senhas do editor e do painel:** bloco da [seção 9.3](gateway-raspberry-pi.md#93-senha-no-node-red).
   Usuários `admin` (editor) e `equipe` (painel).
2. **Senha do MQTT no Node-RED (uma vez):** em `http://<pi>:1880`, abra o broker *Mosquitto do gateway* em
   qualquer nó `mqtt`, preencha o usuário `nodered` e a senha do `passwd` e faça *Deploy*. Sem isso as páginas
   *Ao vivo* e *Firmware (OTA)* ficam vazias.
3. Painel em `http://<pi>:1880/dashboard`. Páginas e consultas: [`guia-dashboard.md`](guia-dashboard.md).

## 7. Aprovar os nós

Cada nó novo entra como **pendente** e nada dele é gravado até ser aprovado. Na página *Aprovação de nós*,
aprove os ids que aparecem na tela de cada nó. A partir daí, *Visão geral* e *Nó* mostram o histórico.
Motivo e regras: [`banco-de-dados.md`](banco-de-dados.md#aprovação-de-nós).

## 8. Acesso pela internet

Pelo Tailscale Funnel ([seção 9.1 do guia do Pi](gateway-raspberry-pi.md#91-tailscale-funnel-recomendado-grátis-e-sem-domínio)),
com a **sua** conta do Tailscale. O endereço sai no formato `https://<nome-do-pi>.<sua-rede>.ts.net` e é
diferente do da equipe: use o seu no `OTA_URL_BASE` do passo 4.

- O Pi precisa de uma rede que deixe o Tailscale passar. A rede cabeada da universidade (firewall Fortinet)
  bloqueia; use o hotspot do celular.
- Publique o painel (`/` → porta 1880) e o firmware da OTA (`/fw` → porta 8070). Nada mais vai para a
  internet: MQTT, banco e o resto da porta 8070 ficam fechados.

## 9. Atualização remota (OTA)

Guia completo: [`ota.md`](ota.md). Resumo:

1. **Rede de reserva `IDC-OTA` (opcional):** é um hotspot criado no próprio Pi pelo NetworkManager, com o Pi
   em `10.42.0.1`. Criar uma vez e deixar desligada:
   ```bash
   sudo nmcli dev wifi hotspot ifname wlan0 con-name Hotspot ssid IDC-OTA password "<senha>"
   sudo nmcli connection modify Hotspot connection.autoconnect no
   sudo nmcli connection down Hotspot
   ```
   Ela ocupa o Wi-Fi do Pi: com ela ligada, o Pi sai do hotspot do celular e o acesso remoto cai.
2. **Primeira gravação** de cada nó pela USB (passo 4), já com o `wifi_segredos.h` preenchido.
3. **Versões seguintes:** suba `FW_MAJOR/FW_MINOR/FW_PATCH` em `src/node/main.cpp`, compile e, na página
   *Firmware (OTA)*, envie o `.pio/build/<ambiente>/firmware.bin` com um nome como `no-1.4.0-placa.bin`.
   Escolha o nó e clique em *Atualizar firmware*. O andamento vai de `enviando` a `baixando` e `concluida`.

## 10. Sem placas: simulador

Para testar o Pi, o banco e o painel sem nenhuma placa, o `lora-ponte` tem um modem falso com nós virtuais
(`1111`, `1222`, `1333`): [guia do Pi, seção 10](gateway-raspberry-pi.md#10-desenvolver-sem-placas-simulador)
e [`guia-dashboard.md`](guia-dashboard.md#como-rodar).

## 11. Conferir que funcionou

**Testes automáticos** (os mesmos do CI), de dentro da pasta do projeto:

```bash
cd gateway/lora-ponte && python -m pip install -r requirements-dev.txt && python -m pytest    # 56 testes
cd ../db-writer && python -m pip install -e ".[dev]" && python -m pytest                      # 26 testes
```

**Pontos de controle:**

| Depois do passo | Deve acontecer |
| --- | --- |
| 4 | Monitor serial do modem com `$HB,...` a cada segundo; tela do nó com id e versão |
| 5 | `journalctl -u lora-ponte` com `enlace com o modem ok` e `node <id> online`; `mosquitto_sub -t 'idc/#' -v` mostra a telemetria |
| 6 | Página *Ao vivo* com DIs, DOs e AIs mudando; acionar uma DO liga o relé e volta `cmd/ack` `ok` |
| 7 | *Visão geral* e *Nó* com histórico e gráfico |
| 8 | Painel abre de fora (celular no 4G) e pede senha |
| 9 | Versão nova na tela do nó e no painel |

**Validação dos requisitos:** roteiros V01–V13 em [`testes/README.md`](testes/README.md), ligados aos
requisitos de [`requisitos.md`](requisitos.md). Problemas comuns e soluções:
[guia do Pi, seção 11](gateway-raspberry-pi.md#11-problemas-comuns) e [`ota.md`](ota.md#problemas-comuns).
