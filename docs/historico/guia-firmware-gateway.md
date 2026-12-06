# Guia do firmware do gateway

> **Documento histórico (arquivado em 06/12/2026).** Descreve um desenho anterior do projeto e não vale para o código atual. O estado atual está em [`../arquitetura.md`](../arquitetura.md) e [`../decisoes-tecnicas.md`](../decisoes-tecnicas.md).

> **Obsoleto (11/11/2026):** este guia é do planejamento antigo (COBS, `lora-bridge`, RadioHead). A ideia
> de "rádio burro + ponte em Python" voltou, mas com outro código: o modem em `firmware/no-gateway`
> (ambiente `gateway`) e o serviço `gateway/lora-ponte`. **Use o guia novo:**
> [`gateway-raspberry-pi.md`](../gateway-raspberry-pi.md), e [`enlace-modem-pi.md`](../enlace-modem-pi.md) para o
> formato das linhas. Fica aqui só como histórico.

Passo a passo para o Fábio construir o gateway, desde clonar o repositório até a versão final.
O gateway tem duas peças de software:

1. **gateway-radio:** firmware do Heltec WiFi LoRa 32 V3 que fica no gateway (PlatformIO, C++).
   Só repassa mensagens entre o rádio LoRa e a serial do Raspberry Pi.
2. **lora-bridge:** serviço Python no Raspberry Pi 4. Converte as mensagens em JSON, publica no
   MQTT, recebe comandos do Node-RED e cuida do OTA.

```
Nó ──LoRa──> Heltec do gateway ──serial (COBS)──> lora-bridge ──MQTT──> Mosquitto ──> Node-RED
             (gateway-radio)     USB ou UART1        (Pi 4)
```

O guia é para você escrever o código. Os trechos abaixo são pontos de partida, não a versão final:
adapte, teste e abra PR em partes pequenas.

> **Contrato com o nó.** Os formatos de mensagem deste guia foram combinados com o guia do nó
> (`docs/guia-firmware-no.md`). Se mudar algum (tipo, chave de configuração, tamanho de campo),
> avise o Victor e atualize `docs/protocolo-lora.md` no mesmo PR.

---

## 0. O que já existe e o que falta

A base é o **PR #2** (`feat/node-radiohead`), que trocou o enlace LoRa pela biblioteca RadioHead.
Enquanto ele não for mergeado, comece a partir dessa branch (passo 1.2).

| Parte | Situação | Onde |
| --- | --- | --- |
| Rádio do gateway com RadioHead, endereço 0x00 | Pronto (sem teste em placa) | `firmware/gateway-radio/src/main.cpp` |
| Quadros da serial (RX, TX_RESULT, READY, TX) | Pronto, com testes | `gateway/lora-bridge/src/lora_bridge/serial_link.py` |
| Telemetria → MQTT, status online/offline, duplicados | Pronto, com testes | `main.py`, `network.py` |
| `send_to_node()` para mandar mensagem a um nó | Pronto, mas ninguém chama | `main.py` |
| Serial configurável (USB ou UART1 do HAT) | **Falta** | passo 3 |
| Comandos MQTT `cmd` → nó e `cmd/ack` (RF10) | **Falta** | passo 5 |
| EVENT e DIAG → MQTT | **Falta** | passo 6 |
| JOIN / JOIN_ACCEPT e cadastro de nós | **Falta** (opcional) | passo 7 |
| UART do Pi, reset remoto pelo GPIO17 | **Falta** | passos 8 e 9 |
| OTA do rádio pela UART1 | **Falta** (bônus) | passo 10 |
| OTA dos nós por Wi-Fi | **Falta** (bônus) | passo 11 |

Ordem sugerida: passos 1 a 6 primeiro (é o mínimo para a apresentação), depois 8 e 9 com a placa
de acoplamento, e por último os bônus (7, 10 e 11).

**Prazo que afeta você:** a placa de acoplamento (HAT) vai para fabricação junto com a do nó até
**05/11/2026**. Antes disso, teste a ligação por UART com 4 jumpers (passo 8.4). Se algo não funcionar
nesses pinos, ainda dá tempo de mudar a placa.

---

## 1. Preparar o ambiente

### 1.1 Ferramentas no PC

- VS Code com a extensão **PlatformIO IDE**.
- Python 3.10 ou mais novo.
- Git, com acesso ao repositório `victhores/projeto-idc-lora`.
- Docker Desktop (opcional, para subir o Mosquitto no PC).
- Um cliente MQTT para testes: `mosquitto_pub` / `mosquitto_sub` ou o MQTT Explorer.
- Duas placas Heltec V3: uma vira o rádio do gateway e a outra faz papel de nó.

### 1.2 Clonar e criar a branch

```bash
git clone https://github.com/victhores/projeto-idc-lora.git
cd projeto-idc-lora
git fetch origin
git checkout feat/node-radiohead      # base enquanto o PR #2 não entra na main
git checkout -b feat/gateway-cmd      # uma branch por assunto
```

Depois que o PR #2 for mergeado, recrie as branches a partir da `main` (`git rebase origin/main`).

### 1.3 Conferir que tudo compila e os testes passam

```bash
pio run -d firmware/gateway-radio                  # compila o rádio do gateway
pio run -d firmware/node                           # compila o nó (para o teste de bancada)

cd gateway/lora-bridge
python3 -m venv .venv
source .venv/bin/activate                          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest                                             # testes do protocolo, da serial e da ponte
```

Se algo falhar aqui, resolva antes de seguir. O CI roda esses mesmos comandos em todo PR.

### 1.4 Abrir o projeto no VS Code

No PlatformIO, use **Pick a folder** e abra `firmware/gateway-radio` (não a raiz do repositório).
Os botões **Build**, **Upload** e **Monitor** ficam na barra de baixo. A biblioteca
`firmware/lib/lora_link` entra por `symlink://`, então uma mudança nela vale para o nó e para o
gateway ao mesmo tempo.

---

## 2. Primeiro teste de bancada: nó → rádio → PC

Objetivo: ver uma telemetria de um nó chegar no MQTT, ainda com tudo ligado no PC por USB.

1. **Nó:** grave a outra placa com o firmware do nó.
   ```bash
   pio run -d firmware/node -e heltec_v3 -t upload
   ```
   Ele usa o endereço fixo 0x01 e manda telemetria a cada 10 s.
2. **Rádio do gateway:** grave e abra o monitor.
   ```bash
   pio run -d firmware/gateway-radio -e heltec_v3 -t upload
   ```
   O monitor serial vai mostrar lixo binário, porque a saída é COBS. Isso é esperado. O LED pisca
   rápido se o rádio não iniciou.
3. **Mosquitto no PC:** `docker run -it --rm -p 1883:1883 eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf`
4. **lora-bridge no PC** (feche o monitor do PlatformIO antes, porque só um programa abre a serial):
   ```bash
   cd gateway/lora-bridge
   LORA_SERIAL_PORT=/dev/ttyUSB0 MQTT_HOST=localhost LOG_LEVEL=DEBUG lora-bridge
   # Windows (PowerShell): $env:LORA_SERIAL_PORT="COM5"; lora-bridge
   ```
   Você deve ver `Radio do gateway pronto` no log.
5. **Assinar os tópicos:** `mosquitto_sub -h localhost -t 'idc/#' -v`. A cada 10 s chega
   `idc/gw1/node/01/telemetry`.

Se o rádio não iniciar com a RadioHead, rode antes o teste `ping_a` / `ping_b` do nó
(`docs/decisoes-tecnicas.md`, seção 13). Se a RadioHead não funcionar no Heltec V3, a equipe volta
para o plano B (`heltec_v3_radiolib`) e este guia muda. Fale com o Victor antes de seguir.

Guarde um print desse teste em `docs/evidencias/`.

---

## 3. gateway-radio: escolher a serial (USB ou placa de acoplamento)

Hoje o firmware usa `Serial`, que é a UART0 ligada ao chip USB (CP2102) da Heltec. Na placa de
acoplamento, o Pi fala com a **UART1** pelos pinos da barra J2:

| Sinal | Raspberry Pi 4 | Heltec V3 |
| --- | --- | --- |
| Pi transmite | GPIO14 / TXD (pino 8) | GPIO48 = RX1 (J2-14) |
| Pi recebe | GPIO15 / RXD (pino 10) | GPIO47 = TX1 (J2-13) |
| Reset do rádio | GPIO17 (pino 11) → transistor | RST (J2-7) |

O GPIO43/44 não serve, porque é a mesma UART0 do chip USB.

### 3.1 Uma macro para a serial do enlace

Troque todos os `Serial.` do enlace por `LINK.` e defina `LINK` por build flag. Assim o mesmo
código serve para o cabo USB e para a placa.

`firmware/gateway-radio/include/board_pins.h`:

```cpp
// Serial do enlace com o Pi
#define PIN_LINK_RX 48  // UART1, vem do GPIO14 (TXD) do Pi
#define PIN_LINK_TX 47  // UART1, vai para o GPIO15 (RXD) do Pi
#define LINK_BAUD 115200
```

`firmware/gateway-radio/src/main.cpp`:

```cpp
#ifdef LINK_UART1
#define LINK Serial1   // placa de acoplamento: UART1 nos pinos 47/48
#else
#define LINK Serial    // cabo USB (UART0 + CP2102)
#endif

void setup() {
#ifdef LINK_UART1
  Serial.begin(115200);                                   // USB fica livre para log de depuração
  LINK.begin(LINK_BAUD, SERIAL_8N1, PIN_LINK_RX, PIN_LINK_TX);
#else
  LINK.begin(LINK_BAUD);
#endif
  // ...
}
```

Na versão HAT, o `Serial` (USB) fica livre. Use-o para mensagens de depuração legíveis
(`Serial.printf(...)`), o que ajuda muito nos testes. Na versão USB, **nada de print**, porque ele
misturaria texto com os quadros COBS.

### 3.2 Novo ambiente no `platformio.ini`

```ini
; Placa de acoplamento (HAT): enlace pela UART1 (GPIO47/48)
[env:heltec_v3_hat]
extends = env:heltec_v3
build_flags = -DLINK_UART1
```

Adicione o ambiente no CI (`.github/workflows/ci.yml`) para ele ser compilado em todo PR.

### 3.3 Buffers da serial

O quadro RX tem 7 bytes de cabeçalho mais o corpo, e o COBS acrescenta 1 byte a cada 254. Os
buffers atuais (`2 * RH_SX126x_MAX_MESSAGE_LEN`) sobram. Se você criar quadros novos maiores
(OTA, passo 10), confira `serialBuf` e `frame[]` em `handleSerialFrame()`.

### 3.4 Teste

- `pio run -d firmware/gateway-radio -e heltec_v3` e `-e heltec_v3_hat` compilam.
- O teste do passo 2 continua funcionando com `heltec_v3`.
- A versão HAT é testada no passo 8.4.

---

## 4. gateway-radio: o que mais pode entrar (opcional)

O rádio deve continuar burro: nada de lógica de rede. Duas ideias pequenas que ajudam:

- **Quadro de vida (`0x04 ALIVE`)**: a cada 30 s, o rádio manda `[0x04][rx_count u16][tx_fail u16]`.
  O lora-bridge usa isso para saber que o rádio não travou, mesmo sem nó transmitindo (passo 9.3).
  Se fizer, acrescente o tipo em `serial_link.py` e em `docs/protocolo-lora.md`.
- **OLED:** mostrar "GW pronto", número de mensagens recebidas e o último RSSI. Lembre de ligar o
  `PIN_VEXT` (LOW) antes de iniciar o display. A lib `heltec-esp32` ou `U8g2` resolvem.

---

## 5. lora-bridge: comandos MQTT → nó (`cmd` e `cmd/ack`)

Este é o RF10 e falta para a apresentação. O caminho completo:

```
Node-RED ──publica──> idc/gw1/node/03/cmd  {"id": 17, "canal": "do0", "valor": 1}
lora-bridge ──TX──> rádio ──CMD_WRITE (com ACK da RadioHead)──> nó 0x03
rádio ──TX_RESULT [ref][ok]──> lora-bridge ──publica──> idc/gw1/node/03/cmd/ack  {"id": 17, "resultado": "ok"}
```

### 5.1 Formato dos comandos

Atualize `docs/topicos-mqtt.md` (a seção "Exemplo de comando" ainda diz "proposta") com:

| JSON no tópico `cmd` | Mensagem LoRa | Corpo |
| --- | --- | --- |
| `{"id": 17, "canal": "do0", "valor": 1}` | CMD_WRITE (0x5) | id u16 · canal u8 · valor u16 |
| `{"id": 18, "config": "periodo_s", "valor": 30}` | CMD_CONFIG (0x6) | id u16 · chave 0x01 · valor u32 |
| `{"id": 19, "config": "ota", "valor": 3}` | CMD_CONFIG (0x6) | id u16 · chave 0x10 · versão u32 |

Resposta em `cmd/ack`: `{"id": 17, "resultado": "ok" | "erro" | "timeout", "detalhe": "..."}`.

- `ok`: o nó confirmou (ACK da RadioHead).
- `erro`: o JSON era inválido, ou o rádio esgotou as 3 retransmissões sem ACK.
- `timeout`: o rádio não respondeu com TX_RESULT em 5 s (rádio travado ou desligado).

O nó aceita canais 0 e 1. Ele ignora canal fora da faixa, mas a RadioHead confirma do mesmo jeito.
Por isso **valide o canal no lora-bridge** e responda `erro` sem nem mandar pelo rádio.

### 5.2 Converter o JSON em mensagem

Crie `gateway/lora-bridge/src/lora_bridge/commands.py`, sem MQTT nem serial, para testar fácil:

```python
"""Converte comandos JSON do MQTT em mensagens LoRa (CMD_WRITE / CMD_CONFIG)."""

from __future__ import annotations

import json
import struct

from .protocol import MsgType

CANAIS_DO = {"do0": 0, "do1": 1}
CHAVES_CONFIG = {"periodo_s": 0x01, "ota": 0x10}


class CommandError(ValueError):
    pass


def parse_command(payload: bytes) -> tuple[int, MsgType, bytes]:
    """Retorna (id do comando, tipo da mensagem, corpo)."""
    try:
        data = json.loads(payload)
        cmd_id = int(data["id"]) & 0xFFFF
        valor = int(data["valor"])
    except (ValueError, KeyError, TypeError) as exc:
        raise CommandError(f"comando invalido: {exc}") from exc
    if "canal" in data:
        if data["canal"] not in CANAIS_DO:
            raise CommandError(f"canal desconhecido: {data['canal']}")
        return cmd_id, MsgType.CMD_WRITE, struct.pack("<HBH", cmd_id, CANAIS_DO[data["canal"]], valor)
    if "config" in data:
        if data["config"] not in CHAVES_CONFIG:
            raise CommandError(f"config desconhecida: {data['config']}")
        return cmd_id, MsgType.CMD_CONFIG, struct.pack("<HBI", cmd_id, CHAVES_CONFIG[data["config"]], valor)
    raise CommandError("comando sem 'canal' nem 'config'")
```

Testes em `tests/test_commands.py`: um comando de cada tipo (confira os bytes), canal inválido,
JSON quebrado e `id` faltando.

### 5.3 Fila de envio e espera do resultado

Dois cuidados importantes:

1. **Um comando por vez.** O rádio fica preso no `sendtoWait()` até receber o ACK ou esgotar as
   tentativas (até ~1,6 s). Nesse tempo ele não lê outras mensagens, e uma telemetria de outro nó
   pode se perder. Mande o próximo comando só depois do TX_RESULT do anterior.
2. **Threads.** O callback do paho roda na thread do MQTT, e a leitura da serial roda no `run()`.
   Não escreva na serial direto do callback. Use uma `queue.Queue` e esvazie a fila no laço da
   serial.

Esqueleto para `main.py`:

```python
import queue
from dataclasses import dataclass

CMD_TIMEOUT_S = 5.0

@dataclass
class Pending:
    node: int
    cmd_id: int
    sent_at: float

class Bridge:
    def __init__(self) -> None:
        # ... o que já existe ...
        self.cmd_queue: queue.Queue[tuple[int, int, p.MsgType, bytes]] = queue.Queue()
        self.pending: dict[int, Pending] = {}          # ref do TX -> comando aguardando
        self.mqttc.on_connect = self.on_connect
        self.mqttc.on_message = self.on_message

    def on_connect(self, client, userdata, flags, reason_code, properties):
        client.subscribe(topic("node", "+", "cmd"), qos=1)   # assinar de novo a cada reconexão

    def on_message(self, client, userdata, msg):
        nid = msg.topic.split("/")[3]                         # idc/gw1/node/<id>/cmd
        node = int(nid, 16)
        try:
            cmd_id, msg_type, body = commands.parse_command(msg.payload)
        except commands.CommandError as exc:
            self.publish(topic("node", nid, "cmd", "ack"), {"id": None, "resultado": "erro", "detalhe": str(exc)})
            return
        self.cmd_queue.put((node, cmd_id, msg_type, body))

    def pump_commands(self) -> None:
        """Chamado no laço da serial: manda o próximo comando se nada estiver pendente."""
        now = time.monotonic()
        for ref, pend in list(self.pending.items()):
            if now - pend.sent_at > CMD_TIMEOUT_S:
                del self.pending[ref]
                self.ack(pend, "timeout")
        if self.pending or self.cmd_queue.empty():
            return
        node, cmd_id, msg_type, body = self.cmd_queue.get_nowait()
        ref = self.send_to_node(node, msg_type, body, reliable=True)
        self.pending[ref] = Pending(node, cmd_id, now)

    def ack(self, pend: Pending, resultado: str) -> None:
        self.publish(topic("node", node_id(pend.node), "cmd", "ack"), {"id": pend.cmd_id, "resultado": resultado})
```

No `handle_serial_frame()`, troque o `TODO (RF10)`:

```python
if isinstance(item, link.TxResult):
    pend = self.pending.pop(item.ref, None)
    if pend:
        self.ack(pend, "ok" if item.ok else "erro")
    return
```

E no laço da serial em `run()`, chame `self.pump_commands()` a cada volta (o `ser.read(256)` com
`timeout=1` já faz o laço girar pelo menos uma vez por segundo; diminua para `timeout=0.1` para o
comando sair mais rápido).

### 5.4 Testes

- Unitário: com a `FakeBridge` dos testes atuais, chame `on_message` com um comando, rode
  `pump_commands()` com uma serial falsa (objeto com `write()` que guarda os bytes), depois entregue
  um `TxResult` e confira o `cmd/ack` publicado. Faça o mesmo para o timeout (passe o tempo com
  `monkeypatch` em `time.monotonic`).
- Bancada: `mosquitto_pub -t idc/gw1/node/01/cmd -m '{"id":1,"canal":"do0","valor":1}'`. O LED/relé
  da DO0 do nó liga e chega `{"id": 1, "resultado": "ok"}` em `cmd/ack`. Desligue o nó e repita:
  deve chegar `erro`.

Grave um vídeo curto desse teste para `docs/evidencias/`. É a demonstração mais visual do projeto.

---

## 6. lora-bridge: EVENT e DIAG

O nó manda dois tipos além da telemetria (combinado no guia do nó):

| Tipo | Quando | Corpo | Tópico |
| --- | --- | --- | --- |
| EVENT (0x4) | Uma DI mudou (com ACK) | canal u8 · valor u8 · bitmap DI u8 | `idc/gw1/node/<id>/telemetry` com `"type": "event"` |
| DIAG (0x8) | Periódico | tx_ok u16 · tx_falha u16 · rx u16 · erros_adc u8 · motivo_reset u8 | `idc/gw1/node/<id>/diag` |

Crie `decode_event()` e `decode_diag()` em `protocol.py` (com testes) e use em `rx_to_message()`.
Para o EVENT, devolva `"canal"`, `"valor"` e `"di"` (lista de bits, como na telemetria), para o
Node-RED atualizar o painel na hora sem esperar a próxima telemetria. Combine com o Bruno se o
EVENT vai no tópico `telemetry` ou num tópico `event` próprio, e registre em `docs/topicos-mqtt.md`.

---

## 7. lora-bridge: JOIN e cadastro de nós (opcional)

Enquanto o JOIN não existir, cada nó tem endereço fixo por build flag (`-DNODE_ADDRESS=0x03`) e o
bridge assume 4 DI e 2 DO. Isso basta para a apresentação. Se sobrar tempo:

**Fluxo combinado com o nó:**

1. Nó sem endereço usa o endereço **0xFE** e manda JOIN ao 0x00 (com ACK):
   MAC (6) · versão fw u16 · qtd. DI, DO, AI, AO (1 cada).
2. O bridge procura o MAC no cadastro. Se não existir, dá o próximo endereço livre (0x01–0xFD).
3. O bridge responde JOIN_ACCEPT **para 0xFE** com: endereço u8 · período s u16 · **MAC (6)**.
   O MAC no fim é um acréscimo ao `docs/protocolo-lora.md`: serve para o nó conferir que a resposta
   é dele, caso dois nós sem endereço liguem juntos. Atualize a tabela de tipos no mesmo PR.
4. O nó grava o endereço na NVS e passa a usá-lo.

**No bridge:**

- Cadastro em JSON, por exemplo `/var/lib/lora-bridge/nodes.json`:
  `{"a4:cf:12:..": {"addr": 3, "n_di": 4, "n_do": 2, "n_ai": 2, "fw": 2}}`. Grave em arquivo temporário
  e renomeie, para não corromper se faltar energia.
- Guarde `n_di`, `n_do`, `n_ai` e `fw` em `NodeState` e use no `decode_telemetry()` no lugar do
  `DEFAULT_N_DI` / `DEFAULT_N_DO`.
- Publique a versão do firmware no `status` do nó. É assim que o OTA (passo 11) confirma que deu certo.
- Use `send_to_node(0xFE, MsgType.JOIN_ACCEPT, corpo, reliable=True)`.

---

## 8. Raspberry Pi: sistema e porta serial da placa de acoplamento

### 8.1 Sistema

- Raspberry Pi OS Lite 64 bits (Bookworm), com SSH ativado no Raspberry Pi Imager.
- Internet pelo **cabo de rede**. O Wi-Fi do Pi fica livre para virar ponto de acesso do OTA dos nós
  (passo 11).
- Docker: `curl -fsSL https://get.docker.com | sh` e `sudo usermod -aG docker $USER`.
- Pacotes: `sudo apt install git python3-venv python3-gpiozero python3-lgpio mosquitto-clients`.

### 8.2 Liberar a UART para o Heltec

No Pi 4, a UART boa (PL011, `ttyAMA0`) fica com o Bluetooth por padrão, e o console de login usa a
serial. Os dois atrapalham.

1. `sudo raspi-config` → *Interface Options* → *Serial Port*:
   "login shell over serial?" **Não**; "serial port hardware enabled?" **Sim**.
2. Em `/boot/firmware/config.txt`, no fim:
   ```
   enable_uart=1
   dtoverlay=disable-bt
   ```
3. `sudo systemctl disable hciuart` e `sudo reboot`.
4. Conferir: `ls -l /dev/serial0` deve apontar para `ttyAMA0`.
5. Seu usuário precisa estar no grupo `dialout`: `sudo usermod -aG dialout $USER`.

### 8.3 Configurar o lora-bridge para a UART

No `gateway/.env` do Pi:

```
LORA_SERIAL_PORT=/dev/serial0     # placa de acoplamento (UART)
# LORA_SERIAL_PORT=/dev/ttyUSB0   # cabo USB, para bancada
RADIO_RESET_GPIO=17               # vazio desliga o reset remoto (PC, cabo USB)
```

Atualize também o `.env.example` com essas variáveis comentadas.

### 8.4 Teste com jumpers, antes da placa (até 05/11)

Ligue o Pi ao Heltec com 4 fios, **com o Pi e o Heltec desligados**:

| Pi 4 | Heltec V3 |
| --- | --- |
| Pino 6 (GND) | J2-1 (GND) |
| Pino 8 (GPIO14 / TXD) | J2-14 (GPIO48) |
| Pino 10 (GPIO15 / RXD) | J2-13 (GPIO47) |
| Alimentação | Heltec pelo USB-C (ainda sem o 5 V da placa) |

1. Grave o Heltec com `-e heltec_v3_hat`.
2. No Pi, rode o lora-bridge com `LORA_SERIAL_PORT=/dev/serial0 LOG_LEVEL=DEBUG`.
3. Aperte o botão RST do Heltec: deve aparecer `Radio do gateway pronto`.
4. Com um nó ligado, a telemetria chega no MQTT, e um comando `cmd` chega no nó.

Se funcionar, avise o Victor que os pinos 47/48 estão validados para a placa. Se não, avise logo:
a placa ainda pode mudar até 05/11.

---

## 9. lora-bridge: reset remoto do rádio (GPIO17)

Na placa de acoplamento, o GPIO17 do Pi aciona um transistor BC337 que puxa o RST do Heltec para o
GND. **GPIO17 em nível alto = rádio em reset.** No boot do Pi o pino fica em entrada, com pull-down,
então o rádio não reinicia sozinho.

### 9.1 Módulo `radio_reset.py`

```python
"""Reset do Heltec do gateway pelo GPIO17 do Pi (placa de acoplamento)."""

from __future__ import annotations

import logging
import os
import time

log = logging.getLogger("lora_bridge")


class RadioReset:
    def __init__(self, gpio: str | None = os.getenv("RADIO_RESET_GPIO")) -> None:
        self._dev = None
        if gpio:
            from gpiozero import OutputDevice  # importa só no Pi
            self._dev = OutputDevice(int(gpio), active_high=True, initial_value=False)

    def pulse(self, seconds: float = 0.1) -> None:
        if self._dev is None:
            log.warning("Reset remoto desligado (RADIO_RESET_GPIO vazio)")
            return
        log.info("Reiniciando o radio do gateway")
        self._dev.on()
        time.sleep(seconds)
        self._dev.off()
```

O `gpiozero` vem do `apt` (passo 8.1). Para o venv enxergar, crie-o com
`python3 -m venv --system-site-packages .venv` no Pi. No PC, deixe `RADIO_RESET_GPIO` vazio e nada
muda.

### 9.2 Quando reiniciar

- Ao iniciar o lora-bridge: um pulso e espera o READY. Assim o rádio sempre começa num estado
  conhecido.
- Quando chega `READY` com `ok = 0` (rádio não iniciou): espera 5 s e tenta de novo, no máximo
  3 vezes seguidas. Depois disso, publica o erro em `idc/gw1/gateway/status` e para de tentar.
- Quando um comando dá `timeout` (passo 5): o rádio não respondeu ao TX, então provavelmente travou.

### 9.3 Detectar rádio travado

Sem o quadro ALIVE (passo 4), o bridge não diferencia "rádio travado" de "nenhum nó transmitindo".
Se fizer o ALIVE, reinicie o rádio quando ficar 90 s sem nenhum quadro.

Publique a saúde do rádio em `idc/gw1/gateway/status`, por exemplo
`{"online": true, "radio": "ok", "resets": 2}`, para o Bruno mostrar no painel.

### 9.4 Comando de linha

Um atalho ajuda nos testes por SSH. Em `pyproject.toml`:

```toml
[project.scripts]
lora-bridge = "lora_bridge.main:main"
lora-radio-reset = "lora_bridge.radio_reset:main"
lora-radio-ota = "lora_bridge.ota_radio:main"
```

---

## 10. OTA do rádio do gateway pela UART1 (bônus)

O Pi manda o `.bin` novo pela mesma UART do enlace, e o Heltec grava com a biblioteca `Update` do
ESP32. Não precisa de Wi-Fi no Heltec.

### 10.1 Pré-requisito: duas partições de app

O `Update` grava na partição livre (app0 ou app1) e só troca no fim, se o MD5 bater. Confira se a
tabela da placa tem `app0` e `app1`: veja o campo `partitions` em
`~/.platformio/platforms/espressif32/boards/heltec_wifi_lora_32_V3.json`. Se não tiver, use
`board_build.partitions = default_8MB.csv` no `platformio.ini`.

### 10.2 Quadros novos na serial

Acrescente em `main.cpp`, em `serial_link.py` e em `docs/protocolo-lora.md`:

| Quadro | Direção | Conteúdo |
| --- | --- | --- |
| `0x20` OTA_BEGIN | Pi → rádio | tamanho u32 · MD5 em texto (32 caracteres hex) |
| `0x21` OTA_DATA | Pi → rádio | offset u32 · até 200 bytes do `.bin` |
| `0x22` OTA_END | Pi → rádio | (vazio) |
| `0x05` OTA_STATUS | rádio → Pi | etapa u8 (0x20/0x21/0x22) · ok u8 · offset u32 |

O Pi manda um bloco e espera o OTA_STATUS antes do próximo (pare e espere). É simples e não perde
bytes. A 115200 baud, 1 MB leva uns 2 minutos.

### 10.3 Lado do Heltec

```cpp
#include <Update.h>

static bool otaActive = false;
static uint32_t otaSize = 0, otaWritten = 0;

static void otaStatus(uint8_t stage, bool ok) {
  uint8_t out[7] = {0x05, stage, static_cast<uint8_t>(ok)};
  lp::put_u32(&out[3], otaWritten);
  writeCobs(out, sizeof(out));
}

// Dentro de handleSerialFrame(), conforme frame[0]:
case 0x20: {  // OTA_BEGIN
  otaSize = lp::get_u32(&frame[1]);
  char md5[33] = {0};
  memcpy(md5, &frame[5], 32);
  otaWritten = 0;
  otaActive = Update.begin(otaSize) && Update.setMD5(md5);
  otaStatus(0x20, otaActive);
  break;
}
case 0x21: {  // OTA_DATA
  const uint32_t offset = lp::get_u32(&frame[1]);
  const size_t len = n - 5;
  bool ok = otaActive && offset == otaWritten && Update.write(&frame[5], len) == len;
  if (ok) otaWritten += len;
  otaStatus(0x21, ok);
  break;
}
case 0x22: {  // OTA_END
  const bool ok = otaActive && Update.end(true);   // confere o MD5 e marca a nova partição
  otaStatus(0x22, ok);
  if (ok) { delay(100); ESP.restart(); }
  otaActive = false;
  break;
}
```

Cuidados:

- Durante o OTA, **pare de repassar mensagens do rádio** (não chame `radio.poll()` se `otaActive`).
  Assim a serial fica só para o OTA.
- Se um `OTA_DATA` chegar com offset diferente de `otaWritten`, responda `ok = 0` com o offset
  esperado. O Pi reenvia a partir dali.
- Se nada chegar por 10 s com o OTA ativo, chame `Update.abort()` e volte ao normal.
- Se o novo firmware travar na inicialização, o ESP32 não volta sozinho para o antigo. A
  recuperação é pelo USB (passo 10.5). Por isso, teste toda versão na bancada antes do OTA.

### 10.4 Lado do Pi: `ota_radio.py`

Passos do script:

1. Parar o serviço: `sudo systemctl stop lora-bridge` (o script e o bridge não podem abrir a serial
   ao mesmo tempo).
2. Ler o `.bin`, calcular o MD5 (`hashlib.md5(data).hexdigest()`).
3. Mandar OTA_BEGIN e esperar OTA_STATUS ok.
4. Mandar blocos de 200 bytes com o offset, esperando cada OTA_STATUS. Até 3 tentativas por bloco,
   com timeout de 1 s.
5. Mandar OTA_END. Esperar o OTA_STATUS ok e depois o READY do firmware novo (até 10 s).
6. Se não vier READY, dar um pulso no reset (passo 9) e esperar de novo. Se mesmo assim nada vier,
   avisar que precisa de recuperação por USB.
7. Religar o serviço: `sudo systemctl start lora-bridge`.

Uso:

```bash
# No PC: compilar
pio run -d firmware/gateway-radio -e heltec_v3_hat
scp firmware/gateway-radio/.pio/build/heltec_v3_hat/firmware.bin pi@<pi>:~/
# No Pi
lora-radio-ota ~/firmware.bin
```

Reaproveite `cobs_encode` / `cobs_decode` de `protocol.py` e escreva testes para a montagem dos
quadros OTA, como os de `test_serial_link.py`.

### 10.5 Recuperação pelo USB

Deixe um cabo USB-C curto ligado do Heltec ao Pi, só para emergência. Pelo SSH:

```bash
pip install esptool
esptool.py --chip esp32s3 --port /dev/ttyUSB0 write_flash 0x10000 ~/firmware.bin
```

O `esptool` coloca o ESP32 em modo de gravação sozinho pelo chip USB, sem apertar botão. Para gravar
o firmware completo (bootloader e partições), use os quatro arquivos de `.pio/build/heltec_v3_hat/`
e os endereços que o `pio run -t upload -v` mostra no log.

---

## 11. OTA dos nós por Wi-Fi (bônus)

Pelo LoRa não dá: 1 MB levaria mais de meia hora no ar. O caminho combinado:

```
Node-RED ──cmd {"config":"ota","valor":3}──> lora-bridge ──CMD_CONFIG chave 0x10──> nó
nó liga o Wi-Fi ──> AP do Pi "idc-gw-ota" ──HTTP GET http://192.168.4.1:8080/node.bin──> grava e reinicia
nó volta ──JOIN ou telemetria com fw 3──> lora-bridge publica a versão nova no status
```

A parte do nó (Wi-Fi + `HTTPUpdate`) está no guia do nó. Do lado do gateway, você faz:

### 11.1 Pi como ponto de acesso Wi-Fi

No Bookworm, com o NetworkManager:

```bash
sudo nmcli con add type wifi ifname wlan0 con-name idc-ota autoconnect yes ssid idc-gw-ota \
  802-11-wireless.mode ap 802-11-wireless.band bg \
  ipv4.method shared ipv4.addresses 192.168.4.1/24 \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "<senha>"
sudo nmcli con up idc-ota
```

A senha vai no `secrets.h` do nó e no `.env` do gateway, nunca no Git. O ESP32 só fala 2,4 GHz,
por isso a banda `bg`. Se preferir, deixe o AP desligado e ligue só durante o OTA
(`nmcli con up/down idc-ota`).

### 11.2 Servidor HTTP do firmware

O mais simples é um container no `gateway/docker-compose.yml`:

```yaml
  ota-http:
    image: nginx:alpine
    restart: unless-stopped
    ports:
      - "8080:80"
    volumes:
      - ./ota:/usr/share/nginx/html:ro
```

Coloque o `.bin` do nó em `gateway/ota/node.bin` (crie a pasta e ponha `gateway/ota/*.bin` no
`.gitignore`). Teste do PC ligado no AP: `curl -I http://192.168.4.1:8080/node.bin`.

### 11.3 Disparar o OTA

- O comando já sai pelo passo 5: `{"id": 19, "config": "ota", "valor": 3}` vira CMD_CONFIG com chave
  0x10 e valor = versão nova.
- O `cmd/ack` com `ok` só quer dizer que o nó recebeu o pedido. A confirmação de verdade é o nó
  voltar com a versão nova (JOIN do passo 7, ou o campo de versão na telemetria). Publique em
  `idc/gw1/node/<id>/status` algo como `{"online": true, "fw": 3}`.
- Durante o OTA o nó some do LoRa por 1 a 2 minutos. Ele pode cair como offline: isso é normal.
- Atualize um nó por vez.

---

## 12. Instalar no Raspberry Pi (versão final)

```bash
git clone https://github.com/victhores/projeto-idc-lora.git ~/projeto-idc-lora
cd ~/projeto-idc-lora/gateway
cp .env.example .env && nano .env              # senhas, porta serial, GPIO do reset
docker compose up -d                           # Mosquitto, Node-RED, PostgreSQL, db-writer, ota-http
cd lora-bridge
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e .
sudo cp ../systemd/lora-bridge.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now lora-bridge
journalctl -u lora-bridge -f                   # acompanhar o log
```

Confira o `User=` e os caminhos em `lora-bridge.service`: eles assumem o usuário `pi` e o repositório
em `/home/pi/projeto-idc-lora`. Ajuste se o seu usuário for outro. Para o reset pelo GPIO funcionar no
serviço, o usuário precisa estar no grupo `gpio` (`sudo usermod -aG gpio,dialout <usuário>`).

Para atualizar depois: `git pull`, `.venv/bin/pip install -e .` e `sudo systemctl restart lora-bridge`.

---

## 13. Checklist de pronto

Cada item com um print, log ou vídeo em `docs/evidencias/`:

- [ ] Telemetria de um nó chega em `idc/gw1/node/<id>/telemetry` (cabo USB e depois UART).
- [ ] Nó desligado aparece como `{"online": false}` em até 3 períodos (RF09).
- [ ] Comando `cmd` liga e desliga a DO do nó, com `cmd/ack` = `ok` (RF10).
- [ ] Comando para nó desligado responde `erro`; canal inválido responde `erro` sem ir ao rádio.
- [ ] EVENT de mudança de DI chega na hora; DIAG chega em `diag`.
- [ ] Puxar o cabo serial ou reiniciar o rádio: o bridge volta sozinho (RNF09).
- [ ] `lora-radio-reset` reinicia o rádio e o bridge vê o READY.
- [ ] (Bônus) OTA do rádio pela UART1, com o rádio voltando na versão nova.
- [ ] (Bônus) OTA de um nó pelo Wi-Fi do Pi, com a versão nova no `status`.
- [ ] `pytest` e o CI verdes; `docs/protocolo-lora.md` e `docs/topicos-mqtt.md` atualizados.

## 14. Sugestão de PRs

Um assunto por PR, nesta ordem. Cada um com testes e revisão do dono da outra ponta:

1. `feat/gateway-hat`: serial configurável e ambiente `heltec_v3_hat` (passo 3). **Até 05/11**, junto
   com o teste de jumpers.
2. `feat/gateway-cmd`: comandos e `cmd/ack` (passo 5). Revisão do Bruno (tópicos MQTT).
3. `feat/gateway-event-diag`: EVENT e DIAG (passo 6). Revisão do Victor (formato do nó).
4. `feat/gateway-reset`: UART do Pi e reset remoto (passos 8 e 9).
5. `feat/gateway-ota`: OTA do rádio e servidor do OTA dos nós (passos 10 e 11).
6. `feat/gateway-join`: JOIN e cadastro (passo 7), se der tempo. Revisão do Victor.
