# Gateway: modem LoRa + Raspberry Pi

Guia completo do gateway, da fiação até o acesso pela internet. Decisão e motivos em
[`decisoes-tecnicas.md`](decisoes-tecnicas.md#14-gateway-como-modem-lora-e-serviço-lora-ponte-no-pi-11112026).

## 0. Visão geral

```
                    (caixa do gateway)
Nós ──LoRa 916,8 MHz──> Heltec V3 "modem" ──UART 3,3 V (fios)──> Raspberry Pi 4
                        só repassa quadros   (USB na bancada,      ├─ lora-ponte (Python, systemd)
                                              Wi-Fi opcional)      │    entende os pacotes, ACK,
                                                                   │    offline, comandos
                                                                   ├─ Mosquitto (MQTT)
                                                                   ├─ db-writer ──> PostgreSQL (histórico)
                                                                   └─ Node-RED + Dashboard ──> internet (Tailscale Funnel
                                                                                              ou Cloudflare Tunnel)
```

| Peça | O que sabe | Onde está |
| --- | --- | --- |
| Heltec do gateway (modem) | Só o rádio: aceita quadros com `NET_ID` e CRC certos e repassa ao Pi com RSSI/SNR; transmite o que o Pi mandar | `firmware/no-gateway`, ambiente `gateway` |
| `lora-ponte` no Pi | Formato dos pacotes (DI, DO, AI), tabela de nós, ACK, duplicados, perdidos, offline, fila de comandos, MQTT e o servidor de firmware da OTA (porta 8070) | `gateway/lora-ponte` |
| db-writer + PostgreSQL | Histórico, cadastro de nós (com aprovação) e canais, diagnóstico; grava o que chega no MQTT | `gateway/db`, `gateway/db-writer` |
| Node-RED + FlowFuse Dashboard | Tópicos MQTT (Ao vivo, comandos, OTA) e o banco (histórico e aprovação de nós) | `cloud/node-red` |

Por que assim: é o mesmo desenho do LoRaWAN (o gateway só repassa e um "servidor de rede" entende os
dados). Um nó com sensores novos exige mudar só o `lora-ponte`, nunca regravar o gateway. E a lógica
de rede passa a ter testes automáticos no PC (`gateway/lora-ponte/tests`, rodam no CI).

O formato das linhas entre modem e Pi está em [`enlace-modem-pi.md`](enlace-modem-pi.md); o dos
pacotes LoRa em [`protocolo-lora.md`](protocolo-lora.md); os tópicos em [`topicos-mqtt.md`](topicos-mqtt.md).

## 1. Material

- Raspberry Pi 4 com fonte oficial de 5 V / 3 A e cartão com Raspberry Pi OS (Bookworm, 64 bits).
- Heltec WiFi LoRa 32 V3 **com antena** (nunca transmita sem antena).
- 3 fios (TX, RX, GND) + 1 opcional (reset) + 2 de alimentação, crimpados ou soldados. Para a caixa
  final, prefira bornes ou solda a jumpers dupont, que soltam com vibração.

## 2. Ligação Heltec ↔ Pi

Os dois trabalham em **3,3 V**, então a UART liga direto, **sem conversor de nível**. Nunca ligue
5 V num GPIO de nenhum dos dois.

| Pi (pino físico) | Sinal | Heltec V3 (serigrafia) | Observação |
| --- | --- | --- | --- |
| 8 | GPIO14 / TXD | **48** (RX do modem) | TX de um vai no RX do outro |
| 10 | GPIO15 / RXD | **47** (TX do modem) | |
| 6 | GND | GND | Obrigatório: sem terra comum a serial não funciona |
| 11 | GPIO17 | RST | Opcional: o Pi reinicia o modem se ele travar (seção 6.3) |
| 2 ou 4 | 5 V | 5V | Alimenta o Heltec pela fonte do Pi (versão final) |

Cuidados:

- **Alimentação:** com o Heltec alimentado pelo pino 5V do Pi, não ligue também a USB do PC ao mesmo
  tempo (duas fontes de 5 V em paralelo). Na bancada, use só a USB e ligue apenas TX, RX e GND.
- **Cabo curto e fixo:** Heltec e Pi ficam na mesma caixa, a poucos centímetros. Quem vai longe é o
  LoRa (até os nós) e a rede (até a internet). Fios curtos a 115200 baud não têm problema de ruído.
- **Mau contato não passa despercebido:** o `lora-ponte` acusa em 3,5 s (`gateway/enlace` com
  `"ok": false`), e cada linha tem CRC, então byte corrompido nunca vira dado.
- **Resistores de 330 Ω em série** no TX e no RX (perto de cada saída) protegem os dois GPIOs se alguém
  ligar algo errado ou um dos lados ficar sem alimentação. Opcional, mas barato.
- **Placa de acoplamento:** a proposta de 26/10 (HAT entre Pi e Heltec, com 24 V → 5 V, diodo 1N5819 no
  5 V do Heltec e reset por transistor) usa exatamente estes pinos. Com o diodo, a USB pode ficar ligada
  junto para gravar.
- **Sem a UART:** o mesmo firmware também fala pela USB. Para usar a USB, só troque `LORA_CANAIS`.

## 3. Gravar o modem

No VS Code (PlatformIO), abra `firmware/no-gateway`, escolha o ambiente e use Upload:

| Ambiente | Para quê |
| --- | --- |
| `gateway` | Modem com USB + UART. **É o padrão.** |
| `gateway_wifi` | O mesmo, com o canal Wi-Fi (UDP) a mais. Antes, copie `include/wifi_segredos_exemplo.h` para `include/wifi_segredos.h` (fora do git) e preencha SSID, senha e IP do Pi |
| `gateway_legado` | Gateway antigo, que mandava JSON pela USB. Só para comparar na bancada |

O nó **não muda**: o protocolo LoRa continua o mesmo (v2). Não é preciso regravar os nós.

Conferência rápida: abra o monitor serial (115200). A cada segundo aparece uma linha `$HB,...`, e cada
pacote de um nó aparece como `$RX,...`. Na tela do modem: `Pi: SEM ENLACE!` até o `lora-ponte` rodar;
depois, `Pi: UART` (ou `USB`, `WiFi`).

## 4. Preparar o Raspberry Pi

### 4.1 Sistema

Grave o Raspberry Pi OS com o Raspberry Pi Imager, já com usuário, Wi-Fi e SSH ativados. Depois:

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git mosquitto-clients
git clone git@github.com:victhores/projeto-idc-lora.git    # repositório privado: precisa da chave SSH do Pi no GitHub
```

### 4.2 Liberar a UART dos pinos 8/10 para o modem

Por padrão o Pi 4 usa essa UART para o console e deixa a UART "boa" (PL011) para o Bluetooth.

1. `sudo raspi-config` → *Interface Options* → *Serial Port*:
   - "login shell over serial?" → **Não** (o console mandaria texto para o modem)
   - "serial port hardware enabled?" → **Sim**
2. Passe a UART PL011 para os pinos 8/10, desligando o Bluetooth (não usamos):

   ```bash
   echo "dtoverlay=disable-bt" | sudo tee -a /boot/firmware/config.txt
   sudo systemctl disable hciuart
   sudo reboot
   ```
3. Confira: `ls -l /dev/serial0` deve apontar para `ttyAMA0`.

Teste da fiação, com o modem ligado (deve aparecer `$HB,...` a cada segundo; Ctrl+] sai):

```bash
python3 -m serial.tools.miniterm /dev/serial0 115200   # precisa de: sudo apt install python3-serial
```

Na bancada pela USB, use o nome estável da porta em vez de `/dev/ttyUSB0`:
`ls /dev/serial/by-id/` (algo como `usb-Silicon_Labs_CP2102...`).

### 4.3 Mosquitto, Node-RED, PostgreSQL e db-writer

Instale o Docker (`curl -fsSL https://get.docker.com | sh`, depois `sudo usermod -aG docker $USER` e
entre de novo). Então:

```bash
cd projeto-idc-lora/gateway
cp .env.example .env                       # troque as senhas
cd mosquitto
docker run --rm -v "$PWD":/m eclipse-mosquitto:2 mosquitto_passwd -c -b /m/passwd bridge <senha-bridge>
docker run --rm -v "$PWD":/m eclipse-mosquitto:2 mosquitto_passwd -b /m/passwd nodered <senha-nodered>
docker run --rm -v "$PWD":/m eclipse-mosquitto:2 mosquitto_passwd -b /m/passwd dbwriter <senha-dbwriter>
cd .. && docker compose up -d
```

O Node-RED **não** precisa mais da porta serial no contêiner: ele conversa com o Mosquitto e lê o
PostgreSQL. Dashboard em `http://<pi>:1880/dashboard`. Banco: [`banco-de-dados.md`](banco-de-dados.md).

- **Senhas antes da primeira subida.** O Postgres só lê `POSTGRES_PASSWORD` e `DASHBOARD_DB_PASSWORD`
  com o volume vazio; trocar no `.env` depois não muda o banco.
- **Aprovar os nós.** Cada nó novo aparece em *Aprovação de nós* no dashboard e só tem os dados
  gravados depois de aprovado ([por quê](banco-de-dados.md#aprovação-de-nós)).
- **Banco criado antes de 19/11** (sem aprovação de nós)? Depois do `git pull`, aplique a migração e
  recrie os serviços:
  ```bash
  docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    < db/migracoes/001-aprovacao-de-nos.sql
  docker compose up -d --build
  ```

## 5. Instalar o lora-ponte

```bash
cd ~/projeto-idc-lora/gateway/lora-ponte
sudo ./instalar.sh
sudo nano /etc/lora-ponte.env          # MQTT_PASSWORD = a senha do usuário bridge
sudo systemctl restart lora-ponte
journalctl -u lora-ponte -f            # log ao vivo
```

O `instalar.sh` cria o usuário de serviço `lora-ponte` (grupos `dialout` e `gpio`), copia o código para
`/opt/lora-ponte` com um ambiente virtual Python, instala `/etc/lora-ponte.env` (só na primeira vez) e
ativa o serviço systemd, que sobe no boot e volta sozinho em 3 s se cair. Também cria a pasta dos
firmwares da OTA (`/var/lib/lora-ponte/firmware`). O serviço roda dessa cópia em `/opt`: **depois de um
`git pull`, rode o `instalar.sh` de novo** (a configuração é mantida), senão o Pi continua no código antigo.

Log esperado:

```
INFO lora_ponte: lora-ponte 1.0.0 | gateway gw1 | canais serial:/dev/serial0 | MQTT localhost:1883
INFO lora_ponte.ota: OTA: servidor de firmware em http://0.0.0.0:8070/fw/
INFO lora_ponte.canais: serial:/dev/serial0 aberto
INFO lora_ponte.mqtt: MQTT conectado em localhost:1883
INFO lora_ponte.ponte: enlace com o modem ok via serial:/dev/serial0
INFO lora_ponte.rede: node 1A2B online
```

### 5.1 Configuração (`/etc/lora-ponte.env`)

| Variável | Padrão | O que é |
| --- | --- | --- |
| `GATEWAY_ID` | `gw1` | Vai no tópico: `idc/<GATEWAY_ID>/...` |
| `LORA_CANAIS` | `serial:/dev/serial0` | Canais até o modem, separados por vírgula, em ordem de preferência |
| `LORA_BAUD` | `115200` | |
| `MQTT_HOST` / `MQTT_PORT` | `localhost` / `1883` | |
| `MQTT_USER` / `MQTT_PASSWORD` | vazio | Usuário `bridge` do Mosquitto |
| `MODEM_RESET_CMD` | vazio (desligado) | Comando que reinicia o modem (seção 6.3) |
| `MODEM_RESET_APOS_S` | `20` | Segundos sem enlace antes do reset |
| `OTA_DIR` | `/var/lib/lora-ponte/firmware` | Pasta dos `.bin` para a OTA dos nós |
| `OTA_HTTP_PORTA` | `8070` | Porta do servidor de firmware (`0` desliga a OTA) |
| `LOG_LEVEL` | `INFO` | `DEBUG` mostra cada linha do enlace |

Exemplos de `LORA_CANAIS`:

```bash
LORA_CANAIS=serial:/dev/serial0                                   # versão final (fios)
LORA_CANAIS=serial:/dev/serial/by-id/usb-Silicon_Labs_CP2102...    # bancada (USB)
LORA_CANAIS=serial:/dev/serial0,udp:0.0.0.0:1700                  # fios + Wi-Fi redundante
```

## 6. Robustez: o que acontece quando algo falha

### 6.1 Heartbeat nos dois sentidos

O modem manda `$HB` a cada 1 s; o Pi também. Sem `$HB` do modem por 3,5 s, o `lora-ponte`:

- loga `ALARME: sem enlace com o modem LoRa`;
- publica `idc/gw1/gateway/enlace` (retido) com `"ok": false`. **É esse tópico que o Node-RED usa
  para mostrar o alarme**;
- se a porta deu erro (USB arrancada), tenta reabri-la (1, 2, 4, 5, 5... s); um fio da UART solto não
  fecha a porta, então aí só o alarme dispara. Quando o `$HB` volta, publica `"ok": true`.

Nenhum dado se perde em silêncio: a mudança de DI é repetida pelo nó até o ACK, e um nó sem notícia
por ~33 s aparece como offline.

### 6.2 Dois canais ao mesmo tempo (redundância)

Com o firmware `gateway_wifi` e `LORA_CANAIS=serial:/dev/serial0,udp:0.0.0.0:1700`, cada recepção chega
pelos dois caminhos (a cópia é descartada pelo número `n` do `$RX`). Se a UART cair, os ACKs e comandos
passam a sair pelo Wi-Fi na hora, e `canal_ativo` muda em `gateway/enlace`. Para o modem achar o Pi,
fixe o IP do Pi no roteador (reserva DHCP) e coloque-o em `PI_IP`.

### 6.3 Reinício do modem pelo Pi (opcional)

O firmware já tem watchdog: se o `loop()` travar, a placa reinicia em ~5 s. Como camada extra, ligue o
GPIO17 do Pi (pino 11) ao RST do Heltec e ative no `/etc/lora-ponte.env`:

```bash
MODEM_RESET_CMD=pinctrl set 17 op dl; sleep 0.3; pinctrl set 17 ip
MODEM_RESET_APOS_S=20
```

Com o GPIO17 ligado **direto** ao RST, o comando segura o RST em 0 por 0,3 s e depois solta o pino
(entrada), sem brigar com o pull-up da placa. Se o reset passar por um **transistor** (BC337 com o
coletor no RST, como na placa de acoplamento), a lógica inverte: nível alto liga o transistor e reinicia.

```bash
MODEM_RESET_CMD=pinctrl set 17 op dh; sleep 0.3; pinctrl set 17 op dl     # versão com transistor
```

O comando roda no máximo uma vez a cada 3 × `MODEM_RESET_APOS_S` (60 s com o padrão de 20 s). (`pinctrl` vem no Raspberry Pi OS Bookworm; no Bullseye,
use `raspi-gpio set 17 op dl; sleep 0.3; raspi-gpio set 17 ip`.)

### 6.4 Serviço e MQTT

- `Restart=always` no systemd: se o `lora-ponte` morrer, volta em 3 s.
- LWT no MQTT: se o serviço sair sem avisar, o broker publica `gateway/status = {"online": false}`.
- O cliente MQTT reconecta sozinho (1 a 30 s).
- Ao reiniciar, o serviço lê os `status` retidos e marca como offline, em ~33 s, os nós que não falarem.

## 7. Testar pelo terminal

```bash
# tudo que passa no broker
mosquitto_sub -h localhost -u nodered -P <senha> -t 'idc/#' -v

# ligar a DO1 do nó 1A2B (null = não mexer na DO2)
mosquitto_pub -h localhost -u nodered -P <senha> -t idc/gw1/node/1A2B/cmd -m '{"do":[1,null],"id":"teste1"}'

# o mesmo, só com a DO2, no formato "uma saída por tópico"
mosquitto_pub -h localhost -u nodered -P <senha> -t idc/gw1/node/1A2B/cmd/do/2 -m 1
```

A resposta chega em `idc/gw1/node/1A2B/cmd/ack` com `"resultado": "ok"` (ou `"falhou"` após 3 tentativas).

## 8. Node-RED só com MQTT

Configure um nó `mqtt-broker` com servidor `mosquitto` (nome do serviço no Docker), porta 1883,
usuário `nodered`. Depois:

| Para | Use |
| --- | --- |
| Valores de um nó | `mqtt in` em `idc/gw1/node/+/telemetry` (saída: objeto JSON). O id do nó está em `msg.payload.node` |
| Online/offline | `mqtt in` em `idc/gw1/node/+/status` → `msg.payload.online` |
| Botão/switch de DO | `mqtt out` em `idc/gw1/node/<id>/cmd/do/1` com payload `true`/`false` (o switch do dashboard já manda isso) |
| Confirmação do comando | `mqtt in` em `idc/gw1/node/+/cmd/ack` |
| Alarme do gateway | `mqtt in` em `idc/gw1/gateway/enlace`; alarme quando `msg.payload.ok == false` |
| Serviço do Pi vivo | `mqtt in` em `idc/gw1/gateway/status` |

Para a interface modular: como o `+` do tópico pega todos os nós, um único fluxo atende qualquer
quantidade de nós; o nome de cada nó e de cada canal vem das tabelas `no` e `canal` do banco (editáveis
só por SQL; nó novo entra pendente até ser aprovado no painel), que também guardam o histórico. Telas lendo o banco: [`guia-dashboard.md`](guia-dashboard.md).

## 9. Acesso pela internet

O professor aceita o Node-RED no Pi como "nuvem", desde que dê para acessar de qualquer lugar. Antes de
expor, **ligue a senha do Node-RED** (seção 9.3).

**Como está hoje (01/12/2026):** publicado pelo Tailscale Funnel, com senha.

| O quê | Endereço | Usuário | Senha |
| --- | --- | --- | --- |
| Dashboard | https://raspberrypi.tail2cfa7b.ts.net/dashboard/ | `equipe` | com a equipe (não fica no git) |
| Editor de flows | https://raspberrypi.tail2cfa7b.ts.net/ | `admin` | com a equipe (não fica no git) |

Funciona em qualquer navegador, inclusive no celular, sem instalar nada. Só a porta 1880 (Node-RED)
passa pelo túnel (mais o caminho `/fw` da OTA pela internet, ver `docs/ota.md`); MQTT (1883),
PostgreSQL (5432) e o resto do servidor de firmware da OTA (8070) continuam
fechados para a internet.

### 9.1 Tailscale Funnel (recomendado: grátis e sem domínio)

O Pi precisa de **internet que deixe o Tailscale passar**. Rede com login em página do navegador (Wi-Fi de
visitante) não serve, porque o Pi não tem tela para fazer o login, e a **rede cabeada da universidade
(firewall Fortinet) bloqueia o Tailscale** (o `tailscale up` fica parado). Use o hotspot do celular, sem o
cabo; se a IDC-OTA estiver ligada, ela prende o Wi-Fi, então desligue-a antes:

```bash
sudo nmcli connection down Hotspot                  # IDC-OTA (reserva da OTA, ver docs/ota.md)
sudo nmcli dev wifi connect "<rede>" password "<senha>"
```

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up                     # mostra um link: abra no PC ou celular e entre na conta Tailscale
sudo tailscale funnel --bg 1880       # na 1ª vez mostra outro link para habilitar o Funnel: abra e aprove
sudo tailscale funnel --bg --set-path /fw http://127.0.0.1:8070/fw   # firmware da OTA pela internet
tailscale funnel status               # https://<nome-do-pi>.<sua-rede>.ts.net: / -> 1880 e /fw -> 8070/fw
```

- O endereço fica fixo e **continua valendo depois de reiniciar o Pi** (`--bg` deixa a configuração salva).
- Logo depois de ligar o Funnel pela primeira vez, o endereço leva **alguns minutos** para funcionar
  (DNS e certificado HTTPS). Se o navegador guardou o erro, tente numa aba anônima.
- A rede da faculdade pode bloquear endereços `.ts.net`: para testar, use o celular no 4G, com o
  Wi-Fi desligado. Na mesma rede do Pi também dá para abrir direto: `http://<ip-do-pi>:1880/dashboard/`
  (o IP sai com `hostname -I`).
- Desligar: `sudo tailscale funnel --https=443 off`. Religar: os dois comandos `funnel --bg` acima (sem o
  `/fw`, a OTA pela internet dá `erro` `http`).

Para acesso só da equipe (sem ficar público), use `tailscale serve --bg 1880` e instale o app do
Tailscale nos celulares/PCs da equipe.

### 9.2 Cloudflare Tunnel (alternativa, precisa de um domínio na Cloudflare)

```bash
# instale o cloudflared (pacote .deb arm64 da Cloudflare), depois:
cloudflared tunnel login
cloudflared tunnel create idc
cloudflared tunnel route dns idc nodered.<seu-dominio>
cloudflared tunnel run --url http://localhost:1880 idc     # teste; depois: sudo cloudflared service install
```

Sem domínio, `cloudflared tunnel --url http://localhost:1880` gera um endereço `trycloudflare.com`
temporário (muda a cada reinício), bom só para demonstração.

### 9.3 Senha no Node-RED

São dois logins: **editor** (`admin`, só a equipe) e **dashboard** (`equipe`, pode ser passado ao
professor). A senha fica só como hash, no `settings.js` do volume do Node-RED (`/data/settings.js`),
nunca no git.

No Pi, dentro de `gateway/`, troque as senhas nas duas primeiras linhas e cole o bloco inteiro:

```bash
SENHA_ADMIN='troque-aqui'      # editor de flows, usuário: admin
SENHA_DASH='troque-aqui'       # dashboard, usuário: equipe
hash() { docker compose exec -T -e S="$1" node-red sh -c 'cd /usr/src/node-red && node -e "console.log(require(\"bcryptjs\").hashSync(process.env.S, 8))"' | tr -d '\r'; }
HA=$(hash "$SENHA_ADMIN"); HD=$(hash "$SENHA_DASH")
docker compose exec -T node-red cp /data/settings.js /data/settings.js.bak
docker compose exec -T -e HA="$HA" -e HD="$HD" node-red sh -c 'grep -q "^    adminAuth: {" /data/settings.js || sed -i "s#^module.exports = {#module.exports = {\n    adminAuth: { type: \"credentials\", users: [{ username: \"admin\", password: \"$HA\", permissions: \"*\" }] },\n    httpNodeAuth: { user: \"equipe\", pass: \"$HD\" },#" /data/settings.js'
docker compose restart node-red
```

O bloco guarda uma cópia (`settings.js.bak`) antes de mexer e não aplica duas vezes. Testado com senhas
com espaço e símbolos: sem senha, `/dashboard` e `/flows` respondem 401; com a senha certa, 200.

- **Esqueceu a senha / quer trocar:** volte a cópia e rode o bloco de novo com as senhas novas:
  `docker compose exec node-red cp /data/settings.js.bak /data/settings.js`.
- **O volume do Node-RED foi apagado** (`docker compose down -v`, `docker volume rm`): a senha some
  junto e o Node-RED volta a ficar aberto. Rode o bloco de novo.
- Conferir de fora: `curl -s -o /dev/null -w '%{http_code}\n' https://<endereço>/flows` deve dar `401`.

Não exponha a porta 1883 (MQTT), a 5432 (PostgreSQL) nem a 8070 inteira (firmware da OTA) na internet;
pelo túnel passam só o Node-RED e o caminho `/fw` da OTA pela internet (`docs/ota.md`).

## 10. Desenvolver sem placas (simulador)

O `lora-ponte` traz um simulador do modem com nós virtuais que seguem as regras do firmware (BOOT,
heartbeat de 10 s, mudança de DI repetida até o ACK, resposta a comando). Serve para o Bruno montar os
fluxos e o Lucas testar o banco sem nenhuma placa.

```bash
cd gateway/lora-ponte
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt

# terminal 1: modem falso numa serial virtual, com 3 nós
python -m lora_ponte.simulador --pty /tmp/lora-sim --nos 3

# terminal 2: o serviço, apontando para ela e para o Mosquitto
LORA_CANAIS=serial:/tmp/lora-sim MQTT_HOST=localhost MQTT_USER=bridge MQTT_PASSWORD=<senha> python -m lora_ponte
```

Opções: `--perda 0.2` (20 % dos pacotes perdidos no ar), `--periodo-di 5` (DI muda a cada ~5 s),
`--udp 127.0.0.1:1700` (simula o modem com Wi-Fi). Os nós virtuais têm ids `1111`, `1222`, `1333`...

Testes automáticos (também rodam no CI): `python -m pytest gateway/lora-ponte/tests`.

## 11. Problemas comuns

| Sintoma | Causa provável |
| --- | --- |
| `serial:/dev/serial0: não abriu` (com `LOG_LEVEL=DEBUG`) | UART não liberada (seção 4.2) ou usuário fora do grupo `dialout` |
| Porta abre, mas `ok: false` e nenhum `$HB` | TX/RX invertidos, falta o GND, ou baud diferente de 115200 |
| `linhas_invalidas` subindo | Mau contato, fio longo demais, ou o console do Linux ainda ligado na UART |
| `enlace ok` mas nenhum nó online | Rádio: antena, frequência, nó com protocolo v1 (regrave com o mesmo `protocolo.h`) |
| Modem reinicia ao abrir a USB | DTR/RTS do CP2102; o serviço já abre com os dois desligados. Use a UART na versão final |
| `cmd/ack` sempre `falhou` | Nó fora de alcance, ou id do tópico errado (4 dígitos hex, como na tela do nó) |
| Node-RED não recebe nada | Usuário/senha do `mqtt-broker`, ou servidor `localhost` dentro do contêiner (use `mosquitto`) |
| Dashboard vazio, mas o MQTT recebe | Nó ainda não aprovado (página *Aprovação de nós*), ou db-writer sem gravar (`docker compose logs db-writer`) |
| `failed to bind host port 0.0.0.0:5432: address already in use` | PostgreSQL instalado direto no Pi ocupando a porta: `sudo systemctl disable --now postgresql` |
| db-writer: `failed to resolve host None` | O psycopg mostra `None`, mas o nome que não resolve é `postgres`: contêiner do banco fora da rede (veja a linha acima); `docker compose down && docker compose up -d` |
| db-writer: `password authentication failed` | Senha do `.env` trocada depois da primeira subida; `ALTER USER idc PASSWORD '...'` ou recriar o volume |
| `git pull`: `Could not resolve hostname github.com` (+ "make sure you have the correct access rights") | O Pi está **sem internet ou sem DNS**; não é permissão. `ping -c3 8.8.8.8` e `ping -c3 github.com`. Sem internet: hotspot do celular. Só DNS: `sudo nmcli con mod "<conexão>" ipv4.dns "8.8.8.8 1.1.1.1" ipv4.ignore-auto-dns yes && sudo nmcli con up "<conexão>"` |
| `git pull`: `Permission denied (publickey)` | O repositório é privado: a chave do Pi (`~/.ssh/id_ed25519.pub`) precisa estar no GitHub (deploy key só leitura, cadastrada pelo dono do repositório). Não rode `git` com `sudo`: o root não tem a chave |
| Endereço do Funnel não abre | Esperar alguns minutos depois de ligar; testar no 4G (a rede da faculdade pode bloquear `.ts.net`); conferir `tailscale funnel status` e `docker compose ps` |
| Página *Ao vivo* sem dados | Senha do broker no Node-RED: no editor, broker *Mosquitto do gateway*, usuário `nodered` + senha do `passwd`, *Deploy* |
| Mudei de branch (ou dei `git pull`) e nada mudou | O Node-RED só lê o `flows.json` ao iniciar, o db-writer roda da imagem e o lora-ponte de `/opt`: `docker compose up -d --build && docker compose restart node-red` e `cd lora-ponte && sudo ./instalar.sh` |
