# Guia do firmware do nó (PlatformIO)

> **Documento histórico (arquivado em 06/12/2026).** Descreve um desenho anterior do projeto e não vale para o código atual. O estado atual está em [`../arquitetura.md`](../arquitetura.md) e [`../decisoes-tecnicas.md`](../decisoes-tecnicas.md).

> **Obsoleto (10/11/2026):** este guia descreve o firmware antigo com RadioHead (`firmware/node`), que foi
> apagado. O firmware atual do nó e do gateway está em `firmware/no-gateway`; o formato das mensagens está em
> [`protocolo-lora.md`](../protocolo-lora.md). Fica aqui só como histórico do planejamento.

Passo a passo para construir o firmware do nó, do clone do repositório até a versão final.
O guia diz **o que** fazer, **com qual biblioteca** e **como saber que ficou pronto**; o código
fica com você. Os trechos de código são esqueletos para mostrar a API, não a implementação.

Base: estado do repositório em 26/10/2026, com os PRs abertos #1 (decisões técnicas),
#2 (RadioHead / `lora_link`) e #3 (esquemático rev A e pinos finais em `board_pins.h`).
O contrato com o gateway (formato das mensagens, OTA) é o mesmo do
[guia do gateway](guia-firmware-gateway.md); se mudar algo aqui, mude lá também.

---

## 0. Onde você quer chegar

Ao final, um nó com um único firmware (`pio run -e heltec_v3`) que:

| Funcionalidade | Requisito | Etapa |
| --- | --- | --- |
| Lê 4 entradas digitais isoladas (com debounce) | RF01 | 2 |
| Aciona 2 saídas a relé por comando, com ACK | RF02, RF07 | 2, 6 |
| Lê 2 entradas 0–10 V pelo ADS1115 (mV) e o monitor do 24 V | RF03 | 3 |
| Guarda endereço e período na memória (NVS), alteráveis por comando | RF15 | 4, 6 |
| Anuncia-se ao gateway ao ligar (JOIN com MAC e mapa de I/O) | RF05 | 5, 6 |
| Envia telemetria a cada 10 s (±20 %) e EVENT quando uma DI muda | RF06 | 6 |
| Mostra estado no OLED | — | 7 |
| Diagnósticos e watchdog (volta sozinho após travar) | RF17, RNF09 | 8 |
| Atualiza o firmware por Wi-Fi quando o gateway manda por LoRa (OTA) | bônus | 9 |
| Testes no PC, na placa e validação V02–V12 | — | 10 |

---

## 1. Preparar o computador

1. Instale o **VS Code** e a extensão **PlatformIO IDE** (ícone da formiga na barra lateral).
2. Instale o **git** e configure nome e e-mail (`git config --global user.name ...`).
3. Driver USB do Heltec V3: a placa usa o conversor **CP2102**. No Windows, instale o driver
   "CP210x USB to UART" da Silicon Labs. No Linux, coloque seu usuário no grupo `dialout`
   (`sudo usermod -aG dialout $USER` e faça logout).
4. Ligue a placa pela USB e confira se aparece uma porta COM / `/dev/ttyUSB0`.

> **Nunca transmita sem a antena rosqueada.** O SX1262 pode queimar o estágio de saída
> transmitindo sem carga. Antena primeiro, USB depois.

---

## 2. Pegar o código

### 2.1 Clonar

```bash
git clone https://github.com/victhores/projeto-idc-lora.git
cd projeto-idc-lora
```

### 2.2 Trazer o que ainda está em PR

O código do nó que vale hoje está nos PRs, não na `main`. O caminho mais limpo é **fazer o merge
dos PRs na ordem** pelo GitHub e depois atualizar:

1. **#1** Documenta as decisões técnicas
2. **#2** Nó passa a usar a RadioHead (já contém o commit do #1)
3. **#3** Esquemático rev A (traz o `board_pins.h` com os pinos finais: DI 4–7, DO 47/48, I²C 41/42)

```bash
git checkout main
git pull origin main
```

Se preferir não fazer merge ainda, monte o mesmo estado localmente:

```bash
git checkout -b integracao origin/feat/node-radiohead
git merge origin/claude/project-thread-rm2q05   # traz o board_pins.h do PR #3
```

### 2.3 Criar a sua branch de trabalho

Uma branch por etapa deste guia, cada uma virando um PR pequeno (o CI compila e roda os testes):

```bash
git checkout -b feat/node-io
```

---

## 3. Abrir o projeto e entender o que já existe

No VS Code: **File → Open Folder → `firmware/node`** (a pasta do projeto, não a raiz do repositório;
o PlatformIO procura o `platformio.ini` na pasta aberta). Espere ele baixar a plataforma ESP32
na primeira vez (alguns minutos).

### 3.1 Arquivos

| Caminho | O que é |
| --- | --- |
| `firmware/node/platformio.ini` | Ambientes de compilação (ver tabela abaixo) |
| `firmware/node/src/main.cpp` | Firmware principal (RadioHead): telemetria periódica e CMD_WRITE para as DO |
| `firmware/node/src/main_radiolib.cpp` | Plano B com RadioLib + protocolo próprio. Só mexa se a RadioHead falhar |
| `firmware/node/src/bancada/ping.cpp` | Teste de bancada: duas placas trocando mensagens com ACK |
| `firmware/node/include/board_pins.h` | Todos os pinos. **Única fonte** de número de pino no firmware |
| `firmware/node/include/node_config.h` | Valores padrão (período 10 s, jitter 20 %) |
| `firmware/node/test/test_protocol/` | Testes Unity que rodam no PC (`native`) |
| `firmware/lib/lora_link/` | Sua camada de rádio sobre a RadioHead: `begin`, `send`, `sendReliable`, `poll` |
| `firmware/lib/lora_protocol/` | Tipos de mensagem (`lp::MsgType`), `encode_telemetry`, `put_u16`/`get_u16`… Compartilhada com o gateway |

### 3.2 Ambientes (`-e`)

| Ambiente | Para quê |
| --- | --- |
| `heltec_v3` | Firmware principal (RadioHead). É o padrão |
| `heltec_v3_radiolib` | Plano B (RadioLib) |
| `ping_a` / `ping_b` | Teste de bancada do rádio, endereços 1 e 2 |
| `native` | Testes no PC, sem placa |

Na barra inferior do VS Code (ou em *PlatformIO → Project Tasks*) escolha o ambiente e use
**Build** (✓), **Upload** (→) e **Monitor** (🔌). Pelo terminal:

```bash
pio run -e heltec_v3                 # compilar
pio run -e heltec_v3 -t upload       # gravar
pio device monitor -b 115200         # serial
pio test -e native                   # testes no PC
```

### 3.3 Como a pilha funciona hoje

```
main.cpp ──> LoraLink (lib/lora_link) ──> RHReliableDatagram ──> RH_SX126x ──> SX1262
               │ 1º byte do payload = tipo (lp::MsgType)
               └ resto = corpo da tabela "Tipos" de docs/protocolo-lora.md
```

A RadioHead faz endereço de origem/destino, ACK, retransmissão (3×, 400 ms), descarte de
repetidas e CRC. Você só monta o **corpo** de cada mensagem.

### 3.4 Dois detalhes do `main.cpp` atual para corrigir no caminho

- `readDigitalInputs()` lê o pino cru. Com o PC817, **24 V na entrada = GPIO em nível baixo**
  (`DI_ACTIVE_LEVEL LOW` no `board_pins.h` do PR #3). O bit precisa ser invertido.
- As DIs usam `INPUT` porque a PCB tem pull-up de 10 kΩ. Na bancada sem PCB, use `INPUT_PULLUP`
  (seção 5).

---

## 4. Etapa 1 — Validar o rádio (ping) — **faça primeiro**

Isso decide se o projeto segue com a RadioHead ou volta para a RadioLib. O driver `RH_SX126x`
não foi testado pelo autor no Heltec V3 (ver `docs/decisoes-tecnicas.md`, item 13).

1. Duas placas, as duas com antena.
2. Placa A: ambiente `ping_a` → Upload. Placa B: `ping_b` → Upload.
3. Monitor serial nas duas (115200). Se só tiver um PC, abra dois terminais com
   `pio device monitor -p <porta>`.

**Esperado na A:** `ping N: ACK ok | entregues N/N` com RSSI na B.

| Sintoma | O que tentar |
| --- | --- |
| `FALHA: radio nao iniciou` | Em `LoraLink::Config`, `tcxoVolts = 1.6`, depois `0` |
| Inicia mas nunca chega ACK | Conferir as duas na mesma frequência; afastar as placas 1–2 m (perto demais satura) |
| Nada resolve em ~2 h | Seguir com `heltec_v3_radiolib` e avisar o Fábio (o gateway também troca) |

**Pronto quando:** 100 pings com ≥ 95 entregues. Grave um vídeo curto do monitor serial e salve
em `docs/evidencias/` (vai para a apresentação).

---

## 5. Montar a bancada sem a PCB

A PCB só chega depois de 05/11. Até lá, simule cada bloco com o Heltec numa protoboard:

| Bloco da PCB | Na protoboard | Por que funciona |
| --- | --- | --- |
| DI (PC817, ativo em baixo) | Botão entre GPIO 4–7 e GND, `INPUT_PULLUP` | Mesma lógica: apertado = nível baixo = entrada "ligada" |
| DO (relé) | LED + resistor 330 Ω nos GPIO 47/48 | Nível alto liga, igual ao BC337 |
| AI 0–10 V | Módulo ADS1115 em 3,3 V; potenciômetro 10 kΩ entre 3,3 V e GND no A0/A1 | O divisor 22k/10k da PCB entrega no máx. 3,125 V ao ADS |
| Monitor 24 V | Pode deixar A2 em GND | Só mostra 0 V |

Para trocar entre bancada e PCB sem editar código, use uma flag no `platformio.ini`:

```ini
[env:bancada]
extends = env:heltec_v3
build_flags = ${esp32.build_flags} -DBANCADA=1 -DNODE_ADDRESS=0x01
```

E no código: `pinMode(pin, BANCADA ? INPUT_PULLUP : INPUT);` (com `#ifndef BANCADA #define BANCADA 0`).

---

## 6. Organização do código em bibliotecas

Regra: **o que é do nó fica em `firmware/node/lib/`** (o PlatformIO encontra sozinho, sem
`lib_deps`); **o que é compartilhado com o gateway fica em `firmware/lib/`** (já existe).
O `main.cpp` vira só a "cola" entre as bibliotecas.

```
firmware/
├── lib/                          compartilhado (dono: Fábio, revisão dos dois)
│   ├── lora_link/                rádio RadioHead (já existe)
│   └── lora_protocol/            tipos + encode/decode dos corpos (ampliar na etapa 5)
└── node/
    ├── lib/                      só do nó (você)
    │   ├── node_io/              DI com debounce, DO
    │   ├── node_analog/          ADS1115 → mV de campo
    │   ├── node_config/          NVS (Preferences): endereço, período, calibração
    │   ├── node_display/         OLED
    │   ├── node_diag/            contadores, motivo do reset, watchdog
    │   └── node_ota/             Wi-Fi + HTTPUpdate
    ├── include/                  board_pins.h, node_config.h, secrets.h (fora do git)
    ├── src/main.cpp              cola: setup(), loop(), tratamento das mensagens
    └── test/                     testes Unity
```

Cada biblioteca tem esta forma:

```
node_io/
├── library.json
└── src/
    ├── node_io.h
    └── node_io.cpp
```

```json
{
  "name": "node_io",
  "version": "0.1.0",
  "frameworks": "arduino",
  "platforms": "espressif32"
}
```

O `"platforms": "espressif32"` faz o ambiente `native` ignorar a biblioteca, então os testes no
PC continuam compilando. Lógica pura (conversões, validação de parâmetros) que você queira
testar no PC deve ficar sem `#include <Arduino.h>` (ver etapa 10).

Bibliotecas externas: acrescente no `[env:heltec_v3]` do `platformio.ini`, **sempre com versão fixa**:

```ini
lib_deps =
    ${env.lib_deps}
    symlink://../lib/lora_link
    https://www.airspayce.com/mikem/arduino/RadioHead/RadioHead-1.147.zip
    thomasfredericks/Bounce2@^2.71
    adafruit/Adafruit ADS1X15@^2.5.0
    thingpulse/ESP8266 and ESP32 OLED driver for SSD1306 displays@^4.6.1
```

`Preferences`, `WiFi`, `HTTPUpdate` e `esp_task_wdt` já vêm no core Arduino do ESP32.

---

## 7. Etapa 2 — `node_io`: entradas e saídas digitais

**Branch:** `feat/node-io`. **Biblioteca externa:** Bounce2 (debounce).

Interface sugerida:

```cpp
class NodeIO {
 public:
  void begin(bool internalPullup);
  // Chamar a cada loop. Retorna true se alguma DI mudou desde a última chamada.
  bool update();
  uint8_t diBits() const;          // bit i = 1 quando a entrada de campo i está em 24 V
  uint8_t changedMask() const;     // quais DIs mudaram no último update()
  void setDo(uint8_t ch, bool on);
  uint8_t doBits() const;
  static constexpr uint8_t kNumDi = 4, kNumDo = 2;
};
```

Pontos de atenção:

- Um `Bounce` por entrada, intervalo de ~20 ms (`b.attach(pin, mode); b.interval(20);`).
- Inversão: `bool ativo = (b.read() == DI_ACTIVE_LEVEL);`.
- Saídas: sempre começar **desligadas** no `begin()` (segurança: um reset nunca liga um relé).
- Use `PIN_DI[]` / `PIN_DO[]` do `board_pins.h`; nada de número de pino dentro da lib
  (passe os arrays no construtor ou inclua o header).

**Teste:** um `main` temporário que imprime `diBits()` quando muda e espelha DI0→DO0.
**Pronto quando:** apertar e soltar o botão gera exatamente uma mudança, sem repique.

---

## 8. Etapa 3 — `node_analog`: ADS1115

**Branch:** `feat/node-adc`. **Biblioteca:** Adafruit ADS1X15.

O ADS fica num I²C próprio (`Wire1`, GPIO 33 = SDA, 34 = SCL). O OLED da placa usa outro barramento (etapa 7).

```cpp
#include <Adafruit_ADS1X15.h>
Adafruit_ADS1115 ads;

Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
if (!ads.begin(0x48, &Wire)) { /* ADC ausente: contar erro no diag */ }
ads.setGain(GAIN_ONE);              // faixa ±4,096 V; o máximo no pino é 3,125 V
ads.setDataRate(RATE_ADS1115_128SPS);

int16_t raw = ads.readADC_SingleEnded(ADS_CH_AI1);
float v_pino = ads.computeVolts(raw);
int16_t mv_campo = lroundf(v_pino * AI_DIVIDER * 1000);   // 0..10000 mV
```

Interface sugerida: `begin()`, `update()` (chamar a cada ~200 ms; lê um canal por vez e faz média
móvel de 4–8 amostras), `aiMv(i)`, `vmonMv()`, `ok()`.

Pontos de atenção:

- `readADC_SingleEnded` bloqueia ~8 ms por canal. Lendo um canal por chamada, o loop nunca trava.
- Valores negativos pequenos perto de 0 V: limite em 0.
- **Calibração (RNF08, erro ≤ 1 %):** os resistores de 1 % já somam erro. Meça 0 V e 10 V com
  multímetro na PCB e guarde ganho/offset por canal na NVS (etapa 4). Na bancada, deixe ganho 1
  e offset 0.
- Monitor do 24 V: `vmonMv = v_pino(A2) * VMON_DIVIDER * 1000`. Mostre no OLED; se a equipe
  quiser no dashboard, vira o 3º valor da telemetria (o gateway calcula o número de AIs pelo
  tamanho do corpo, então não quebra nada, mas avise o Fábio).

**Pronto quando:** girando o potenciômetro, o valor acompanha o multímetro (× 3,2) com erro < 1 %.

---

## 9. Etapa 4 — `node_config`: parâmetros na NVS

**Branch:** `feat/node-config`. **Biblioteca:** `Preferences` (core do ESP32).

| Chave NVS | Tipo | Padrão | Alterado por |
| --- | --- | --- | --- |
| `addr` | u8 | `NODE_ADDRESS` (build flag) ou `0xFE` = sem endereço | JOIN_ACCEPT |
| `period_s` | u16 | 10 | JOIN_ACCEPT ou CMD_CONFIG chave `0x01` |
| `ai_gain0`, `ai_off0`, `ai_gain1`, `ai_off1` | float | 1, 0 | (F2) CMD_CONFIG |

```cpp
Preferences prefs;
prefs.begin("node", false);              // namespace "node", leitura e escrita
uint16_t period = prefs.getUShort("period_s", 10);
prefs.putUShort("period_s", novo);
```

Pontos de atenção:

- Valide antes de gravar: período entre 2 e 3600 s, endereço entre 0x01 e 0xFD. Essa validação é
  lógica pura: deixe numa função sem Arduino e teste no `native`.
- Só grave quando o valor mudar (a flash tem ciclos de escrita limitados).
- Um jeito de apagar tudo para testes: segurar o botão PRG (GPIO 0) no boot → `prefs.clear()`.

**Pronto quando:** mudar o período, reiniciar a placa e ver o valor novo mantido.

---

## 10. Etapa 5 — Mensagens: ampliar a `lora_protocol`

**Branch:** `feat/protocol-mensagens`. **Revisão do Fábio obrigatória** (pasta dele e contrato
dos dois lados).

Hoje só existe `encode_telemetry`. Acrescente encoders/decoders para os corpos abaixo. Todos sem
o byte de tipo (a `lora_link` coloca) e em little-endian.

| Tipo | Direção | Corpo | Função |
| --- | --- | --- | --- |
| JOIN `0x1` | nó → gw | MAC (6) · fw (2: major, minor) · qtd DI, DO, AI, AO (4) | `encode_join` |
| JOIN_ACCEPT `0x2` | gw → nó | endereço (1) · período s (2) · MAC (6) | `decode_join_accept` |
| TELEMETRY `0x3` | nó → gw | DI (1) · DO (1) · AI mV int16 (2 cada) · uptime s (4) | já existe |
| EVENT `0x4` | nó → gw | canal (1) · valor (1) · bitmap DI (1) | `encode_event` |
| CMD_WRITE `0x5` | gw → nó | id (2) · canal (1) · valor (2) | `decode_cmd_write` |
| CMD_CONFIG `0x6` | gw → nó | id (2) · chave (1) · valor (4) | `decode_cmd_config` |
| DIAG `0x8` | nó → gw | tx_ok (2) · tx_falha (2) · rx (2) · erros_adc (1) · motivo_reset (1) | `encode_diag` |

Chaves do CMD_CONFIG combinadas com o gateway:

| Chave | Significado | Valor (u32) |
| --- | --- | --- |
| `0x01` | Período da telemetria | segundos |
| `0x10` | Iniciar OTA | versão nova (`major << 8 \| minor`) |

Canais do CMD_WRITE: `0`, `1` = DO1, DO2 (valor 0/1). Reserve `0x10` para a AO da fase 2 (valor em mV).

Exemplo de assinatura, no mesmo estilo do que já existe:

```cpp
struct CmdWrite { uint16_t id; uint8_t channel; uint16_t value; };
bool decode_cmd_write(const uint8_t* body, size_t len, CmdWrite& out);   // false se len < 5
size_t encode_event(uint8_t channel, uint8_t value, uint8_t di_bits, uint8_t* out, size_t out_size);
```

**Testes (no PC):** em `firmware/node/test/test_protocol/test_main.cpp`, um teste por função com
bytes escritos à mão. Combine com o Fábio o mesmo vetor no `protocol.py` / `test_protocol.py`.
**Pronto quando:** `pio test -e native` passa e o PR tem o "ok" do Fábio.

---

## 11. Etapa 6 — Juntar tudo no `main.cpp`

**Branch:** `feat/node-app`. Aqui o nó passa a conversar com o gateway de verdade.

### 11.1 Máquina de estados do nó

```
BOOT ──> SEM_ENDERECO (addr = 0xFE) ──JOIN a cada 5–30 s──> JOIN_ACCEPT com o MAC certo ──┐
  │                                                                                         │
  └──(NVS já tem endereço)──> manda JOIN uma vez (anúncio, RF05) ──> OPERANDO <─────────────┘
```

- **Sem endereço:** `radio.setAddress(0xFE)`, `sendReliable(0x00, Join, ...)`, depois `poll()` por
  até 3 s esperando JOIN_ACCEPT. Confira se o MAC no fim do corpo é o seu (dois nós novos podem
  estar usando 0xFE). Se for, grave endereço e período na NVS e chame `radio.setAddress(addr)`.
  Se não vier, espere um tempo aleatório crescente (5, 10, 20, 30 s) e repita.
- **Com endereço:** mande o JOIN uma vez (o gateway registra o mapa de I/O e a versão) e siga.
- MAC: `esp_efuse_mac_get_default(mac)` ou `WiFi.macAddress(mac)`.

### 11.2 Loop

```cpp
void loop() {
  esp_task_wdt_reset();
  io.update();            // debounce
  analog.update();        // 1 canal por chamada

  if (io.diChanged())   enviarEvento();        // sendReliable, EVENT
  LoraLink::Message m;
  if (radio.poll(m))    tratarMensagem(m);     // CMD_WRITE, CMD_CONFIG, JOIN_ACCEPT
  if (horaDaTelemetria) enviarTelemetria();    // send (sem retransmissão)
  if (horaDoDiag)       enviarDiag();          // a cada ~10 telemetrias
  display.update();                            // a cada 500 ms
}
```

Pontos de atenção:

- **Telemetria:** `radio.send(...)` (sem retransmissão, já é assim no código atual). Mantenha o
  jitter de ±20 %. Use o período da NVS em vez da constante.
- **EVENT:** `radio.sendReliable(...)`. Uma mudança por mensagem: se duas DIs mudarem juntas,
  mande dois eventos (canal = índice da DI). Quando um EVENT é enviado, adie a próxima telemetria
  em um período cheio (o gateway já tem o estado novo).
- **CMD_WRITE:** o ACK de enlace a RadioHead já mandou ao receber. Valide `channel < kNumDo` e
  aplique. Canal inválido é ignorado (o gateway só vê o ACK; a validação de faixa fica também
  no Node-RED). Logo depois de aplicar, **mande uma telemetria** para o dashboard ver o estado novo
  da DO em < 2 s (RNF02).
- **CMD_CONFIG `0x01`:** validar, gravar na NVS, usar no próximo ciclo.
- **CMD_CONFIG `0x10`:** ver etapa 9.
- `sendReliable` bloqueia até ~1,6 s (4 tentativas × 400 ms) quando o gateway não responde.
  Tudo bem para este projeto; só não coloque nada que precise de tempo real no loop.

**Teste sem gateway pronto:** use a segunda placa com um sketch temporário em `src/bancada/`
fazendo papel de gateway (endereço 0x00, responde JOIN_ACCEPT, manda um CMD_WRITE a cada 10 s).
Com o gateway pronto: `mosquitto_sub -t 'idc/#' -v` no Pi.

**Pronto quando:** o nó aparece no MQTT com DI/DO/AI certos, apertar um botão chega como evento
em < 2 s e um comando pelo MQTT acende o LED da DO.

---

## 12. Etapa 7 — `node_display`: OLED

**Branch:** `feat/node-display`. **Biblioteca:** ThingPulse SSD1306.

O OLED do Heltec V3 fica no **segundo barramento I²C** (GPIO 17/18), tem reset no GPIO 21 e é
alimentado pelo `Vext` (GPIO 36 em nível **baixo** liga):

```cpp
#include <SSD1306Wire.h>
SSD1306Wire oled(0x3c, PIN_OLED_SDA, PIN_OLED_SCL, GEOMETRY_128_64, I2C_TWO);

pinMode(PIN_VEXT, OUTPUT);  digitalWrite(PIN_VEXT, LOW);  delay(50);
pinMode(PIN_OLED_RST, OUTPUT);
digitalWrite(PIN_OLED_RST, LOW); delay(20); digitalWrite(PIN_OLED_RST, HIGH);
oled.init();
oled.flipScreenVertically();
```

Tela sugerida (128×64, fonte 10): linha 1 `No 03  fw 0.3  RSSI -78`; linha 2 `DI 1010  DO 10`;
linha 3 `AI1 4,95 V  AI2 0,12 V`; linha 4 `24V 23,8  TX 152/3 ok`.

Pontos de atenção:

- `I2C_TWO` é essencial: no `I2C_ONE` o OLED disputaria o barramento com o ADS1115.
- Atualize no máximo a cada 500 ms; `oled.display()` demora alguns ms.
- Sem o OLED funcionando o nó tem que seguir normal (é só visualização).

---

## 13. Etapa 8 — `node_diag`: diagnóstico e watchdog

**Branch:** `feat/node-diag`.

- **Contadores:** TX ok, TX com falha (sem ACK), RX, erros do ADC. Mande no DIAG a cada ~10
  telemetrias.
- **Motivo do último reset:** `esp_reset_reason()` (1 byte no DIAG). Um `ESP_RST_TASK_WDT` no
  dashboard mostra que o watchdog salvou o nó.
- **Watchdog (RNF09):**

  ```cpp
  #include <esp_task_wdt.h>
  esp_task_wdt_init(8, true);   // 8 s, reinicia ao estourar (assinatura do core 2.x)
  esp_task_wdt_add(NULL);       // vigia a tarefa do loop
  // no loop: esp_task_wdt_reset();
  ```

  8 s cobre o pior caso de `sendReliable`. Durante o OTA (etapa 9), alimente o watchdog no
  callback de progresso.
- **LED:** pisca curto a cada TX; pisca rápido contínuo = rádio não iniciou (já existe).

**Teste:** coloque um `while(true);` acionado por um comando de teste e veja o nó reiniciar
sozinho em 8 s e voltar a aparecer no MQTT (V09/V10).

---

## 14. Etapa 9 — `node_ota`: atualização por Wi-Fi disparada por LoRa (bônus)

**Branch:** `feat/node-ota`. **Bibliotecas:** `WiFi` e `HTTPUpdate` (core do ESP32).

Fluxo combinado com o gateway:

1. O dashboard pede OTA; o gateway manda `CMD_CONFIG` chave `0x10`, valor = versão nova.
2. O nó compara com a sua versão (`FW_VERSION_MAJOR << 8 | FW_VERSION_MINOR`). Se for igual, ignora.
3. Desliga as saídas (estado seguro), liga o Wi-Fi no AP do Pi (`idc-gw-ota`), baixa
   `http://192.168.4.1:8080/node.bin?node=<id>` e reinicia.
4. Na volta, o JOIN e a telemetria já levam a versão nova (V12: "versão nova no status").

```cpp
#include <WiFi.h>
#include <HTTPUpdate.h>
#include "secrets.h"            // OTA_WIFI_SSID, OTA_WIFI_PASS — fora do git

WiFi.mode(WIFI_STA);
WiFi.begin(OTA_WIFI_SSID, OTA_WIFI_PASS);
// esperar WL_CONNECTED por até 15 s, alimentando o watchdog
WiFiClient client;
httpUpdate.onProgress([](int, int) { esp_task_wdt_reset(); });
t_httpUpdate_return r = httpUpdate.update(client, url);   // reinicia sozinho se der certo
// se voltar daqui, falhou: httpUpdate.getLastErrorString(); desligar Wi-Fi e seguir no LoRa
```

Pontos de atenção:

- Crie `include/secrets.example.h` (vai para o git, com valores falsos) e `include/secrets.h`
  (fica fora, já está no `.gitignore`).
- Confira a tabela de partições: na saída do build deve aparecer uma partição `app1`/`ota_1`.
  A placa `heltec_wifi_lora_32_V3` tem 8 MB e a tabela padrão dela já tem duas partições de app.
- A versão vem dos `build_flags` (`-DFW_VERSION_MINOR=1`). **Suba a versão a cada release**, senão
  o nó ignora o OTA.
- O arquivo a publicar é `.pio/build/heltec_v3/firmware.bin`; o Fábio copia para o Pi como `node.bin`.
- Se o download falhar, o nó continua com o firmware antigo (o ESP32 só troca de partição depois
  de gravar e conferir a imagem nova).

**Pronto quando:** mudar a versão para 0.2, gravar o `.bin` no Pi, mandar o comando e ver
`fw 0.2` no OLED e no MQTT sem encostar no nó. Grave em vídeo, vale +1 ponto.

---

## 15. Etapa 10 — Testes

### 15.1 Testes no PC (`pio test -e native`)

Rodam no CI a cada PR. Teste tudo que é lógica pura:

- encoders/decoders da etapa 5 (bytes exatos);
- conversão raw → mV com ganho e offset;
- validação de parâmetros (período, endereço);
- lógica do JOIN (aceitar só o JOIN_ACCEPT com o próprio MAC).

Para isso funcionar, essas funções não podem incluir `Arduino.h`. Um jeito simples é uma lib
`firmware/node/lib/node_core/` com `"platforms": "*"` no `library.json` e uma pasta de teste
por assunto (`test/test_core/test_main.cpp`).

### 15.2 Testes na placa (opcional)

`pio test -e heltec_v3 -f test_hw_adc` grava e roda testes Unity no próprio Heltec. Útil para o
ADS1115 e a NVS.

### 15.3 Validação com a PCB (docs/requisitos.md)

| Teste | Como | Evidência |
| --- | --- | --- |
| V02 | 0 V e 24 V em cada DI; multímetro sem continuidade campo–lógica | Foto + print do MQTT |
| V03 | Comando liga/desliga cada relé com carga ou entrada do CLP | Vídeo |
| V04 | Fonte ajustável em 0; 2,5; 5; 7,5; 10 V em cada AI | Tabela com erro % |
| V07 | Mudar DI e cronometrar até o dashboard | Vídeo com cronômetro |
| V08 | Escrever DO pelo dashboard, ACK ≤ 3 s | Vídeo |
| V09 | Desligar o nó, ver offline e voltar | Print do status |
| V12 | OTA | Vídeo + print com a versão |

Resultados em `docs/testes/` e mídia em `docs/evidencias/`.

### 15.4 CI

Acrescente os ambientes novos no `.github/workflows/ci.yml` (linha do `pio run -d firmware/node`)
para o CI compilar tudo que você criar, por exemplo `-e bancada`.

---

## 16. Cronograma sugerido

A PCB concorre com o firmware até 05/11; o firmware pesado fica para depois.

| Semana | Firmware | Em paralelo |
| --- | --- | --- |
| 27/10 – 02/11 | Etapa 1 (ping), bancada, etapas 2 e 3 | Layout da PCB |
| 03/11 – 09/11 | Etapas 4 e 5 (com o Fábio) | **PCB para fabricação até 05/11**; comprar os componentes |
| 10/11 – 16/11 | Etapa 6 (nó ↔ gateway de ponta a ponta), etapa 7 | Espera da PCB e dos componentes |
| 17/11 – 23/11 | Etapas 8 e 9 | Montagem e teste da PCB (V01–V04) |
| 24/11 – 03/12 | Integração com o dashboard, V07–V12, evidências | Apresentação |

---

## 17. Problemas comuns

| Problema | Causa provável |
| --- | --- |
| Upload não encontra a porta | Driver CP210x, cabo só de carga, ou monitor serial aberto em outra janela |
| `Brownout detector was triggered` | USB fraca alimentando rádio + Wi-Fi; usar outra porta/cabo ou a fonte da PCB |
| DI sempre 1 ou sempre 0 | Faltou inverter (`DI_ACTIVE_LEVEL`) ou faltou pull-up na bancada |
| OLED apagado | `Vext` (GPIO 36) não foi para LOW ou faltou o pulso de reset no GPIO 21 |
| ADS1115 não responde | Barramento errado (`Wire1` em 33/34), endereço (ADDR em GND = 0x48), módulo sem 3,3 V |
| Telemetria some, comandos chegam | Duas placas com o mesmo endereço; conferir NVS |
| Erro de compilação em biblioteca da RadioHead | Apagar `.pio/` e compilar de novo (o zip é baixado uma vez e fica em cache) |
| `native` deixa de compilar | Alguma lib nova sem `"platforms": "espressif32"` no `library.json` |
