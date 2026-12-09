# OTA: atualização remota do firmware do nó

O nó é atualizado sem cabo USB: o Pi manda a ordem **pelo LoRa** e o nó baixa a imagem
**por Wi-Fi** do próprio Pi.

```
Node-RED / mosquitto_pub ──MQTT──> lora-ponte ──MSG_OTA (LoRa)──> nó
                                       │                           │ liga o Wi-Fi
                                       └── HTTP :8070 /fw/<sha256>.bin <──┘ baixa, confere o SHA-256,
                                                                            grava na outra partição e reinicia
nó ──MSG_INFO "ota_nova" (LoRa)──> lora-ponte ──ACK_INFO──> nó  (a imagem nova fica)
```

## Por que o arquivo não vai pelo LoRa

O firmware do nó tem ~1,06 MB (32 % da partição de 3,3 MB). A SF7/125 kHz cabem ~240 bytes por pacote,
com ~0,39 s de ar cada: seriam ~4.400 pacotes, **cerca de 30 min com o canal 100 % ocupado** (mais as
confirmações), com todos os nós sem conseguir falar; respeitando 1 % de ocupação, uns 2 dias. Pelo Wi-Fi leva poucos segundos. O LoRa só leva a ordem (45 bytes), então a
OTA continua sendo comandada pelo mesmo caminho de tudo o mais.

Requisito: o nó precisa de uma rede Wi-Fi com internet (caminho padrão, ver "Pela internet") ou da
rede local do Pi (reserva). O Wi-Fi só liga durante a OTA.

## Segurança e integridade

- O nó só baixa dos endereços gravados no firmware (`include/wifi_segredos.h`): o endereço público do Pi
  (`OTA_URL_BASE`) e, na reserva local, `PI_IP`.
- O nome do arquivo no servidor é o **SHA-256** da imagem, e a ordem pelo LoRa leva o SHA-256
  inteiro. O nó calcula o SHA-256 enquanto grava e **descarta** a imagem se não bater.
- O servidor de firmware (porta 8070) não é publicado inteiro na internet. Para a OTA pela internet,
  o Tailscale Funnel publica **só o caminho `/fw`** (ver "Pela internet" abaixo), que entrega apenas
  imagens já liberadas por um pedido MQTT, pelo SHA-256 (um nome de 256 bits que não dá para adivinhar).
- O servidor só entrega imagens que foram pedidas por MQTT (com usuário e senha do broker) e
  conferidas: cabeçalho de app do ESP32-S3, tamanho plausível, nome sem `/`. Se o arquivo for
  trocado na pasta depois de liberado, ele não é mais servido.
- Limite conhecido: o LoRa não é assinado (como o resto do protocolo). Alguém com um rádio na
  mesma frequência e `NET_ID` pode, no máximo, mandar o nó baixar de novo uma imagem que já foi
  aprovada no Pi; não consegue fazer o nó rodar um firmware próprio.

## Proteção contra imagem ruim

A gravação vai na partição livre (`app0`/`app1`); a imagem em uso não é tocada. Depois do boot
na imagem nova o nó manda `INFO ota_nova` até o gateway confirmar com `ACK_INFO`. **Volta sozinho**
para a imagem anterior se:

- reiniciar 3 vezes sem confirmar (travou no boot, watchdog), ou
- passar 5 minutos sem o ACK (a imagem nova não consegue falar com o gateway).

Ao voltar, manda `INFO ota_voltou`. Tudo isso fica na NVS (namespace `ota`) e não depende do
rollback do bootloader.

As saídas digitais voltam a desligadas no reinício (como em qualquer reset do nó). Atualize com o
processo em condição segura.

## Passo a passo

1. **Uma vez, no nó:** criar `firmware/no-gateway/include/wifi_segredos.h` (copiar do
   `wifi_segredos_exemplo.h`) com o Wi-Fi, o IP do Pi e `OTA_PORTA` (8070). Gravar pela USB
   (`pio run -e node -t upload`). Daí em diante, as próximas versões vão por OTA.
2. **Gerar a versão nova:** subir `FW_MAJOR/FW_MINOR/FW_PATCH` em `src/node/main.cpp` e compilar
   (`pio run -e node`). A imagem é `.pio/build/node/firmware.bin` (não o `.elf`).
3. **Copiar para o Pi** com um nome que diga a versão (ou enviar pelo painel, ver "Pelo painel"). A pasta é
   do usuário `lora-ponte`, então copie para a home e instale com `sudo`:
   ```bash
   scp .pio/build/node/firmware.bin <usuario>@<pi>:/tmp/no-1.2.0.bin
   ssh <usuario>@<pi> sudo install -o lora-ponte -m 644 /tmp/no-1.2.0.bin /var/lib/lora-ponte/firmware/
   ```
4. **Pedir a OTA** do nó `1A2B` (id da tela do nó):
   ```bash
   mosquitto_pub -h <pi> -u <usuario> -P <senha> -t idc/gw1/node/1A2B/ota \
     -m '{"arquivo": "no-1.2.0.bin", "id": "ota-1"}'
   ```
5. **Acompanhar:**
   ```bash
   mosquitto_sub -h <pi> -u <usuario> -P <senha> -v -t 'idc/gw1/node/1A2B/ota/estado' -t 'idc/gw1/node/1A2B/info'
   ```
   `enviando` → `baixando` → `concluida` (com `"fw": "1.2.0"`). O nó fica sem STATUS durante o
   download e o reinício (pode aparecer *offline* por alguns segundos). A tela do nó mostra o
   progresso em %.

## Pela internet (sem a rede IDC-OTA)

Com `OTA_URL_BASE` no `include/wifi_segredos.h`, o nó baixa pela internet: entra no `WIFI_SSID`
(uma rede com internet, ex.: hotspot do celular) e busca `<OTA_URL_BASE>/fw/<sha256>.bin`, o endereço
público do Pi. Se falhar, tenta a reserva local `OTA_LOCAL_SSID` (ex.: `IDC-OTA`) em
`http://PI_IP:OTA_PORTA`. O HTTPS não confere o certificado: quem garante a imagem é o SHA-256 que veio
pelo LoRa. Assim o Wi-Fi do Pi fica livre para ele mesmo usar a internet do celular (e o Tailscale).

```c
#define WIFI_SSID       "<hotspot do celular>"
#define WIFI_SENHA      "<senha>"
#define OTA_URL_BASE    "https://raspberrypi.tail2cfa7b.ts.net"
#define OTA_LOCAL_SSID  "IDC-OTA"            // reserva (hotspot do Pi)
#define OTA_LOCAL_SENHA "<senha da IDC-OTA>"
#define PI_IP           "10.42.0.1"
```

No Pi, publicar o `/fw` do lora-ponte no mesmo endereço do painel (uma vez; fica salvo):

```bash
sudo tailscale funnel --bg --set-path /fw http://127.0.0.1:8070/fw
tailscale funnel status        # / -> 1880 (Node-RED) e /fw -> 8070/fw (firmware)
```

A primeira imagem com `OTA_URL_BASE` entra pelo caminho antigo (a OTA local pela `IDC-OTA`, ou USB);
daí em diante o nó atualiza de qualquer Wi-Fi com internet.

## Pelo painel (Node-RED)

Página **Firmware (OTA)** do dashboard (`/dashboard/ota`), sem SSH nem `scp`:

1. **Compilar no PC:** subir `FW_MAJOR/FW_MINOR/FW_PATCH` e `pio run -e node` (placa rev A) ou
   `pio run -e node_protoboard` (montagem em protoboard). O arquivo é `.pio/build/<ambiente>/firmware.bin`.
2. **Enviar nova versão para o Pi:** escolher o `firmware.bin`, dar um nome com a versão
   (ex.: `no-1.2.0.bin`) e clicar em *Enviar para o Pi*. O quadro manda o arquivo para a rota
   `POST /ota/enviar` do Node-RED (mesmo login do dashboard), que publica
   `gateway/ota/enviar/<nome>`; o lora-ponte confere de novo, grava em `OTA_DIR` e avisa em
   `gateway/ota/recebido`. Funciona também pelo endereço público.
3. **Firmwares no servidor:** lista os `.bin` guardados no Pi (com a pinagem, pelo nome: `-placa` ou
   `-protoboard`) e apaga o escolhido com *Apagar do servidor*.
4. **Atualizar firmware de um nó:** escolher o nó e o arquivo e clicar em *Atualizar firmware*
   (publica o mesmo `node/<id>/ota` do passo 4). O andamento aparece na tabela e num aviso.

O envio usa a rota HTTP do Node-RED (limite de 5 MB) porque o componente de arquivo do dashboard
para em 1 MB, e o firmware tem ~1,06 MB. As páginas que leem o MQTT usam o broker do *Ao vivo*
(usuário e senha digitados uma vez no editor). Um arquivo copiado à mão para a pasta entra na lista do
painel na próxima vez que o lora-ponte a publicar (ao reconectar no MQTT, ou depois de qualquer pedido de
OTA, envio ou apagar); para forçar, `sudo systemctl restart lora-ponte`. O pedido de OTA lê a pasta
direto, então o arquivo já funciona antes de aparecer na lista.

## Rede do Pi para a OTA pela internet

Na rede da universidade (cabo), um firewall **Fortinet bloqueia o Tailscale** (o `tailscale up` fica parado
e o Tailscale avisa "Network equipment from Fortinet may be blocking Tailscale traffic"). Por isso, para o
painel e a OTA pela internet, o Pi fica no **hotspot do celular**, pelo Wi-Fi, e sem o cabo:

```bash
sudo nmcli connection down Hotspot                                # desliga a IDC-OTA (se estiver ligada)
sudo nmcli connection modify Hotspot connection.autoconnect no    # e não religa no boot
sudo nmcli dev wifi connect "<hotspot do celular>" password "<senha>"
sudo systemctl restart tailscaled
sudo tailscale funnel --bg 1880                                   # painel (se ainda não estiver)
sudo tailscale funnel --bg --set-path /fw http://127.0.0.1:8070/fw
tailscale funnel status                                           # / -> 1880 e /fw -> 8070/fw
```

A **IDC-OTA** é um hotspot criado no próprio Pi (NetworkManager, conexão `Hotspot`, Pi em `10.42.0.1`).
Ela prende o Wi-Fi do Pi, então não dá para ter a IDC-OTA e o hotspot do celular ao mesmo tempo no mesmo
Wi-Fi. Fica como reserva: `sudo nmcli connection up Hotspot` liga, `down` desliga. Para criá-la (uma vez):

```bash
sudo nmcli dev wifi hotspot ifname wlan0 con-name Hotspot ssid IDC-OTA password "<senha>"
sudo nmcli connection modify Hotspot connection.autoconnect no    # não liga sozinha no boot
sudo nmcli connection down Hotspot
```

A senha é a `OTA_LOCAL_SENHA` do `wifi_segredos.h`. Use quando o nó
ainda tem um firmware que só conhece a IDC-OTA, ou quando a internet falhar.

## Atualizar o Pi depois de um `git pull`

O serviço `lora-ponte` roda de uma cópia em `/opt/lora-ponte`: o `git pull` sozinho **não** o atualiza.

```bash
cd ~/projeto-idc-lora && git pull
cd gateway/lora-ponte && sudo ./instalar.sh          # atualiza o serviço (precisa de internet)
cd ~/projeto-idc-lora/gateway && docker compose restart node-red   # o Node-RED lê o flows.json ao iniciar
```

Sem internet no Pi: `sudo cp -r ~/projeto-idc-lora/gateway/lora-ponte/lora_ponte /opt/lora-ponte/ && sudo systemctl restart lora-ponte`.
Sinal de serviço desatualizado: o painel mostra "Pedido … enviado", mas não chega o aviso de volta
("gravado no Pi" / "apagado do servidor").

## Nomes e versões

- **A versão na tela do nó não diz a pinagem.** Ponha a pinagem no nome do arquivo:
  `no-1.2.0-placa.bin` (ambiente `node`) ou `no-1.1.0-protoboard.bin` (ambiente `node_protoboard`).
  O quadro *Firmwares no servidor* lê a pinagem pelo nome.
- **A rede usada numa OTA é a da versão que está rodando no nó**, não a da versão que vai ser instalada.
  Um firmware sem `OTA_URL_BASE` só conhece a rede local; depois de instalado, a próxima OTA precisa dela.
- O Pi recusa um nome que já existe com outro conteúdo: suba a versão para gerar um arquivo novo.
- Quem compila precisa do `include/wifi_segredos.h` (fora do git). Os `.bin` levam as senhas do Wi-Fi:
  não versione nem compartilhe os `.bin` publicamente.

## Problemas comuns

| Andamento / sintoma | Causa provável | O que fazer |
| --- | --- | --- |
| `erro` `wifi` | O nó não entrou em nenhuma rede (celular longe ou desligado; IDC-OTA desligada) | Aproxime o nó do celular; confira o hotspot |
| `erro` `http` | O `/fw` não está publicado (o Funnel manda `/fw` para o Node-RED, que responde 401) | `sudo tailscale funnel --bg --set-path /fw http://127.0.0.1:8070/fw` |
| `enviando` → `sem_resposta` | O nó não ouviu a ordem pelo LoRa, ou está num firmware sem OTA | Veja se está online; aperte o RST |
| `recusada` | O arquivo não está na pasta do Pi | Envie de novo pelo painel |
| `voltou` | A imagem nova não se confirmou (travou no boot ou não falou com o gateway) | O nó voltou sozinho para a anterior; confira a imagem |
| Status sem `"fw"` / `INFO descartado: tamanho …` no log | Nó e lora-ponte com implementações de OTA diferentes | Os dois precisam do código da mesma versão (rode o `instalar.sh`) |

Limite conhecido: quando os dois caminhos falham, o nó informa o erro do **último** (ex.: `wifi` da
reserva local), que pode esconder o do primeiro (ex.: `http` pela internet). Na dúvida, teste o `/fw`
de fora, com um GET (o servidor não responde HEAD, então `curl -I` dá 501):
`curl -s -o /dev/null -D - https://<endereço>/fw/<sha256>.bin` deve responder `200` com
`Server: lora-ponte-ota` logo depois de pedir a OTA.

## Tópicos MQTT

| Tópico | Sentido | Payload |
| --- | --- | --- |
| `node/<id>/ota` | → Pi | `{"arquivo": "no-1.2.0.bin", "id": <qualquer>}` ou só o nome em texto |
| `node/<id>/ota/estado` (retido, menos `recusada`) | Pi → | `{"id", "estado", "arquivo", "sha256", "tamanho", "tentativas", "fw"?, "erro"?, "ts"}` |
| `node/<id>/status` (retido) | Pi → | `{"online", "fw", "ts"}`: a versão entra aqui também (teste V12 dos requisitos) |
| `node/<id>/info` (retido) | Pi → | `{"node", "fw": "1.1.0", "evento", "erro", "ota_sha", "rssi", "snr", "ts"}` (a cada boot do nó) |
| `gateway/ota/firmwares` (retido) | Pi → | `{"arquivos": [{"arquivo", "tamanho"}], "ts"}` (para montar uma lista no painel) |
| `gateway/ota/enviar/<arquivo>` | → Pi | os bytes do `firmware.bin`. O Pi confere nome, tamanho e cabeçalho e grava em `OTA_DIR`; não troca um arquivo que já existe com outro conteúdo |
| `gateway/ota/apagar/<arquivo>` | → Pi | apaga o `.bin` de `OTA_DIR` (recusa se estiver numa OTA em andamento) |
| `gateway/ota/apagado` | Pi → | `{"arquivo", "ok", "erro"?, "ts"}` (resultado do apagar) |
| `gateway/ota/recebido` | Pi → | `{"arquivo", "ok", "tamanho", "sha256"?, "erro"?, "ts"}` (resultado do envio) |

Estados de `ota/estado`:

| Estado | Significado |
| --- | --- |
| `recusada` | O Pi não aceitou o pedido (arquivo inexistente, não é imagem do ESP32-S3, outra OTA em andamento...). `erro` diz o porquê |
| `enviando` | Ordem indo pelo LoRa (até 4 vezes, a cada 4 s) |
| `baixando` | O nó aceitou e está baixando |
| `concluida` | O nó reiniciou na imagem nova e falou com o gateway. `fw` = versão nova |
| `erro` | O nó não conseguiu (`erro`: `wifi`, `http`, `tamanho`, `espaco`, `gravacao`, `sha256`, `ocupado`, `tempo`) e segue na versão antiga |
| `voltou` | A imagem nova não se confirmou e o nó voltou para a anterior |
| `sem_resposta` / `sem_confirmacao` | Passaram 6 min sem o nó responder / sem a imagem nova aparecer |

## Sem placas

O simulador faz a OTA dos nós virtuais, baixando de verdade do servidor do lora-ponte:

```bash
mkdir -p /tmp/fw && cp <algum firmware.bin> /tmp/fw/no-1.2.0.bin
python -m lora_ponte.simulador --pty /tmp/lora-sim --nos 2 --ota-url http://127.0.0.1:8070
LORA_CANAIS=serial:/tmp/lora-sim OTA_DIR=/tmp/fw MQTT_HOST=<broker> python -m lora_ponte
```

Testes: `gateway/lora-ponte/tests/test_ota.py` (inclui ponta a ponta com o simulador e o
contrato de bytes C × Python dos pacotes novos em `test_contrato_c.py`).

## Arquivos

| Onde | O quê |
| --- | --- |
| `firmware/no-gateway/lib/protocolo/protocolo.h` | `PacoteOta`, `PacoteInfo`, eventos e erros |
| `firmware/no-gateway/lib/ota/` | Download, SHA-256, NVS, confirmação e volta |
| `firmware/no-gateway/src/node/main.cpp` | Versão do firmware, MSG_INFO, recepção do MSG_OTA |
| `gateway/lora-ponte/lora_ponte/ota.py` | Pasta de firmwares e servidor HTTP |
| `gateway/lora-ponte/lora_ponte/rede.py` | Andamento da OTA (envio, repetição, prazos, estados) |
| `gateway/lora-ponte/lora_ponte/ponte.py` | Pedidos MQTT: OTA de um nó, envio e apagar de firmware |
| `cloud/node-red/flows.json` | Página Firmware (OTA): versões, atualizar, enviar, Firmwares no servidor |
