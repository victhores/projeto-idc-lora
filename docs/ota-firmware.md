# Atualização remota do firmware (OTA): nós e modem do gateway

Ponto extra do projeto: trocar o firmware de um nó sem tirar a placa do lugar e sem cabo USB.
O modem LoRa do gateway também pode ser atualizado do mesmo jeito (seção 6).
O pedido sai do painel (MQTT), atravessa o gateway por LoRa e o nó baixa o arquivo novo pelo Wi-Fi.

```
Node-RED / mosquitto_pub                   Raspberry Pi                         Nó (Heltec V3)
        │  idc/gw1/node/1A2B/ota                                                     │
        │  {"versao":"1.0.1"}                                                        │
        └────────────MQTT────────────> lora-ponte ──$TX──> modem ──LoRa OTA_ATUALIZAR──>│
                                            │                                        │ INFO "iniciando"
                                            │ <───────────── LoRa ───────────────────┤
                                            │                                        │ liga o Wi-Fi
                                            │ servidor HTTP :8070 <── GET node-1.0.1.bin
                                            │                                        │ grava em app1, reinicia
                                            │ <──── LoRa BOOT + INFO "novo boot" ────┤ (versão em teste)
                                            │ ───── LoRa OTA_CONFIRMAR ─────────────>│ marca como definitiva
        <──── idc/gw1/node/1A2B/ota/estado {"resultado":"ok"} ───                     │
```

**Por que assim:** o LoRa a SF7 leva uns 5 kbit/s e tem limite de ocupação do canal. Mandar
~1 MB de firmware por ele levaria vários minutos e muito código de fragmentação. O LoRa só
dispara e confirma; o arquivo vem pelo Wi-Fi, que o ESP32-S3 do Heltec já tem, usando bibliotecas
prontas do core Arduino (`HTTPUpdate`, `Update`, `Preferences`, `esp_ota_ops`).

**O que precisa existir:** Wi-Fi alcançando o nó (só durante a atualização) e o Raspberry Pi na
mesma rede (ou qualquer servidor HTTP que o nó alcance).

## 1. Como funciona

### 1.1 Duas partições e rollback

A flash do Heltec V3 (8 MB) usa a tabela `default_8MB.csv`, que tem duas partições de programa,
`app0` e `app1`. O nó roda de uma e grava a versão nova na outra. Só no fim, com o arquivo inteiro
gravado e verificado (MD5 do servidor e o hash que o próprio `.bin` carrega), o ESP32 troca a
partição de boot e reinicia.

A versão nova sobe **em teste** (`ESP_OTA_IMG_PENDING_VERIFY`). Ela só vira definitiva quando o
gateway responde `OTA_CONFIRMAR`, o que prova que o rádio, o protocolo e o caminho até o Pi
funcionam. Se isso não acontecer, o nó volta sozinho para a versão anterior:

| O que acontece com a versão nova | Resultado |
| --- | --- |
| Trava, reinicia ou é resetada antes de ser confirmada | O bootloader volta para a anterior no boot seguinte |
| Sobe mas não recebe `OTA_CONFIRMAR` em 3 min (`OTA_PRAZO_CONFIRMAR_MS`) | O próprio firmware chama `esp_ota_mark_app_invalid_rollback_and_reboot()` |
| É confirmada | `esp_ota_mark_app_valid_cancel_rollback()`; dali em diante é a versão normal |

Por padrão o core Arduino confirma qualquer versão nova antes do `setup()`. A `lib/ota_update`
define `verifyRollbackLater()` retornando `true` para que a decisão fique com o firmware do nó.

A versão anterior descobre que houve rollback porque, antes de baixar, o nó grava na NVS
(namespace `ota`, chave `alvo`) qual versão pediu. No boot, se existe pedido e a versão rodando é
outra, ela avisa `OTA_ROLLBACK` ao gateway.

### 1.2 Pacotes LoRa

Dois tipos novos em `lib/protocolo/protocolo.h`, espelhados em `lora_ponte/protocolo.py`. Como têm
tamanhos próprios, o `PROTO_VERSAO` continua 2 e nada do que já existia mudou (STATUS, COMANDO e
ACK são os mesmos. Para atualizar só os **nós**, o modem do gateway não precisa ser regravado,
porque ele repassa qualquer tipo de pacote.

| Tipo | Direção | Tamanho | Corpo (depois do cabeçalho de 7 bytes) |
| --- | --- | --- | --- |
| `MSG_OTA` (4) | gw → nó | 14 | ação (1) · versão maior/menor/correção (3) · flags (1) · CRC |
| `MSG_INFO` (5) | nó → gw | 15 | evento (1) · versão rodando (3) · erro i16 · CRC |

- **Ações:** 1 = `OTA_ATUALIZAR` (baixe a versão), 2 = `OTA_CONFIRMAR` (a versão nova é boa).
- **Flags:** bit 0 = `OTA_FLAG_FORCAR` (reinstala mesmo que já seja a versão atual).
- **Eventos do INFO:**

| Valor | Evento | Quando |
| --- | --- | --- |
| 0 | `periodico` | A cada 1 min, só para informar a versão |
| 1 | `boot` | Logo depois do STATUS de boot |
| 2 | `ota_iniciando` | Recebeu `OTA_ATUALIZAR` e vai para o Wi-Fi |
| 3 | `ota_ignorado` | Já está na versão pedida |
| 4 | `ota_falhou` | Não instalou e continua na versão atual (`erro` diz o motivo) |
| 5 | `ota_novo_boot` | 1º boot da versão nova. Repete em 2, 4, 8... até 30 s, até chegar `OTA_CONFIRMAR` |
| 6 | `ota_rollback` | A versão nova falhou e o nó voltou para esta |

- O INFO tem um `seq` próprio, para não aparecer como "pacote perdido" na contagem dos STATUS.

### 1.3 Códigos de erro (`ota_falhou`)

| Código | Significado | O que fazer |
| --- | --- | --- |
| 1 | Firmware compilado sem `include/wifi_segredos.h` | Crie o arquivo (seção 2.1) e grave pelo USB |
| 2 | Não conectou no Wi-Fi em 15 s | Confira SSID/senha e o sinal onde o nó está |
| 3 | A versão atual ainda está em teste | Espere a confirmação (ou o rollback) e peça de novo |
| 4 | Sem partição OTA | Confira `board_build.partitions` no `platformio.ini` |
| 404 / -102 | Arquivo não existe no servidor | Copie o `node-x.y.z.bin` para a pasta (seção 2.4) |
| -1 / -11 | Não conectou no servidor / parou de responder | O `lora-ponte` está rodando? `PI_IP` e `OTA_PORTA` certos? Firewall? |
| -100 | Firmware maior que a partição | |
| -105 | MD5 não confere | Arquivo corrompido na cópia: copie de novo |
| -106 | Não é um firmware de ESP32 | Copiou o arquivo errado (precisa ser o `firmware.bin`) |

O `lora-ponte` já publica o texto do erro em `erro_texto`.

## 2. Passo a passo

### 2.1 Uma vez: configurar o Wi-Fi no firmware

Em `firmware/no-gateway/include/`, copie `wifi_segredos_exemplo.h` para `wifi_segredos.h` (fica fora
do git) e preencha:

```c
#define WIFI_SSID  "nome-da-rede"
#define WIFI_SENHA "senha-da-rede"
#define PI_IP      "192.168.0.10"   // IP fixo do Raspberry Pi (reserva DHCP no roteador)
```

O nó baixa de `http://<PI_IP>:8070/node-<versão>.bin`. Para outra porta, defina `OTA_PORTA`; para
outro servidor, `OTA_URL_BASE` (ver o exemplo). É o mesmo arquivo que o modem usa no ambiente
`gateway_wifi`.

### 2.2 Uma vez: gravar pelo USB a 1ª versão com OTA

No `platformio.ini`, o `env:node` tem a versão:

```ini
custom_fw_versao = 1.0.0
```

Grave normalmente (**Upload** do ambiente `node`). No monitor serial aparece
`[ota] firmware 1.0.0 na particao app0, estado do boot: 0` e, na tela, `NO 1A2B v1.0.0 RX`.

> Se a placa já tinha um firmware com outra tabela de partições, use **Erase Flash** antes
> (PlatformIO: *Platform → Erase Flash*) ou `pio run -e node -t erase`.

### 2.3 Uma vez: o servidor no Pi

O servidor de firmware faz parte do `lora-ponte` (thread HTTP na porta 8070). Basta reinstalar o
serviço com o código novo:

```bash
cd ~/projeto-idc-lora && git pull
cd gateway/lora-ponte && sudo ./instalar.sh
```

O instalador cria `/var/lib/lora-ponte/firmware` e põe o seu usuário no grupo `lora-ponte` (saia e
entre de novo no SSH para valer). Configuração em `/etc/lora-ponte.env`:

```ini
OTA_PORTA=8070                         # 0 desliga o servidor
OTA_PASTA=/var/lib/lora-ponte/firmware
```

Se o `/etc/lora-ponte.env` já existia, ele é mantido: os valores acima já são o padrão, não precisa
acrescentar nada. Teste no navegador: `http://<ip-do-pi>:8070/` lista as versões disponíveis.

### 2.4 A cada atualização

1. **Mude o código** e **suba a versão** em `custom_fw_versao` (ex.: `1.0.1`). O nó usa a versão
   para decidir se já está atualizado, e o arquivo leva o número no nome.
2. **Compile** (**Build** do ambiente `node`). O script `scripts/ota_copiar.py` copia o resultado para
   `firmware/no-gateway/ota/node-1.0.1.bin`.
3. **Mande para o Pi:**

   ```bash
   scp firmware/no-gateway/ota/node-1.0.1.bin <usuario>@<ip-do-pi>:/var/lib/lora-ponte/firmware/
   ```

   (No Windows, o `scp` já vem no PowerShell; o WinSCP também serve.)
4. **Dispare** pelo MQTT (troque `1A2B` pelo id do nó, que aparece na tela dele):

   ```bash
   mosquitto_pub -h <ip-do-pi> -u <usuario> -P <senha> \
     -t idc/gw1/node/1A2B/ota -m '{"versao": "1.0.1", "id": 1}'
   ```

   No Node-RED: um nó **inject** (ou um botão do dashboard) ligado a um **mqtt out** com o tópico
   `idc/gw1/node/<id>/ota` e o payload JSON acima. **Não marque "retain"**: o `lora-ponte` ignora
   pedido retido, porque senão ele se repetiria a cada reconexão.
5. **Acompanhe:**

   ```bash
   mosquitto_sub -h <ip-do-pi> -u <usuario> -P <senha> -v \
     -t 'idc/gw1/node/1A2B/ota/estado' -t 'idc/gw1/node/1A2B/info'
   ```

   A sequência normal é `pedido` → `baixando` → `ok`, em uns 20 a 40 s. A tela do nó mostra
   `ATUALIZANDO` com a porcentagem, e o LED branco da placa acende enquanto grava.

Enquanto baixa, o nó para de mandar STATUS e o painel pode mostrá-lo **offline** por alguns
segundos (o limite é ~33 s). Ele volta sozinho com um STATUS de boot. As saídas digitais ficam
desligadas durante o download e no reinício (é o mesmo estado do boot normal); se a atualização
falhar, elas voltam ao que eram.

### 2.5 Testes para a apresentação

| Teste | Como | Esperado em `ota/estado` |
| --- | --- | --- |
| Atualização normal | 1.0.0 → 1.0.1 como acima | `ok`, `fw: "1.0.1"`, tela com `v1.0.1` |
| Mesma versão | Peça `1.0.1` de novo | `ignorado` (com `"forcar": true` reinstala) |
| Arquivo inexistente | Peça `1.0.7` sem copiar o `.bin` | `falhou`, `erro: 404` (ou -102) |
| Wi-Fi errado | Grave pelo USB com a senha errada e peça uma versão | `falhou`, `erro: 2` |
| **Rollback** | Compile o ambiente `node_teste_rollback` (versão 9.9.9), copie `ota/node-9.9.9.bin` para o Pi e peça `9.9.9` | `baixando` e, alguns segundos depois do download, `rollback` com `fw` na versão antiga |
| Nó desligado | Peça para um nó fora do ar | `sem_resposta` depois de 3 tentativas (~9 s) |

O firmware `node_teste_rollback` é igual ao normal, mas quando sobe pela OTA (em teste) ele trava
de propósito antes de confirmar. O bootloader detecta e volta para a versão anterior, que avisa
`ota_rollback`. Gravado pelo USB ele roda normal.

Sem placas, o simulador também faz a OTA (responde, "baixa" por 8 s e volta com a versão nova):

```bash
python -m lora_ponte.simulador --pty /tmp/lora-sim --nos 2
```

## 3. MQTT

| Tópico | Direção | Retido | Conteúdo |
| --- | --- | --- | --- |
| `idc/<gw>/node/<id>/ota` | clientes → Pi | **não** | Pedido: `{"versao": "1.0.1", "forcar": false, "id": 1}` (ou só `1.0.1`) |
| `idc/<gw>/node/<id>/ota/estado` | Pi → clientes | sim | Andamento e resultado do último pedido |
| `idc/<gw>/node/<id>/info` | Pi → clientes | sim | Versão rodando e último evento do nó |

```json
{"id": 1, "versao": "1.0.1", "resultado": "ok", "fw": "1.0.1", "ts": "2026-11-20T10:15:02-03:00"}
{"node": "1A2B", "fw": "1.0.1", "evento": "ota_novo_boot", "rssi": -61, "snr": 9, "ts": "..."}
```

Valores de `resultado`:

| Resultado | Final? | Significado |
| --- | --- | --- |
| `pedido` | não | Pedido enviado por LoRa (`tentativas` = quantas vezes) |
| `baixando` | não | O nó respondeu e foi para o Wi-Fi |
| `ok` | sim | A versão nova subiu e foi confirmada |
| `ignorado` | sim | O nó já estava na versão pedida |
| `falhou` | sim | Não instalou (`erro`, `erro_texto`); o nó continua na versão antiga |
| `rollback` | sim | Instalou, mas a versão nova não se confirmou e o nó voltou para a anterior |
| `sem_resposta` | sim | 3 pedidos (3 s entre eles) sem resposta do nó |
| `tempo_esgotado` | sim | O nó foi baixar e não voltou em 4 min |
| `ocupado` | sim | Já havia uma atualização em andamento para esse nó |
| `invalido` | sim | Pedido mal formado (`erro_texto`) |

## 4. Onde está cada coisa

| Arquivo | O que faz |
| --- | --- |
| `firmware/no-gateway/lib/ota_update/` | Wi-Fi + `HTTPUpdate`, pedido na NVS, confirmação e rollback. Não sabe nada de LoRa |
| `firmware/no-gateway/src/node/main.cpp` | Recebe `MSG_OTA`, manda `MSG_INFO`, pausa o rádio e o watchdog durante o download, repete o `ota_novo_boot` |
| `firmware/no-gateway/lib/protocolo/` | Pacotes `PacoteOta`/`PacoteInfo`; `radioPausar()`/`radioRetomar()` |
| `firmware/no-gateway/platformio.ini` | `custom_fw_versao`, tabela de partições, `node_teste_rollback` |
| `firmware/no-gateway/scripts/ota_copiar.py` | Copia o `.bin` para `ota/node-<versão>.bin` depois do build |
| `firmware/no-gateway/src/gateway/main.cpp` | OTA do modem: `$OTA`/`$OTAOK`/`$INFO` no enlace (seção 6) |
| `gateway/lora-ponte/lora_ponte/ponte.py` | OTA do modem pelo enlace (`gateway/ota`) |
| `gateway/lora-ponte/lora_ponte/rede.py` | Pedido, repetição, confirmação e resultados (`Rede.ota`) |
| `gateway/lora-ponte/lora_ponte/ota_servidor.py` | Servidor HTTP dos firmwares, com `x-MD5` |
| `gateway/lora-ponte/tests/test_ota.py` | Testes da parte do Pi (pacotes, fluxo, MQTT, simulador, servidor) |

## 5. Segurança e limites

- **Quem pode disparar:** quem publica no MQTT (usuário e senha do Mosquitto) ou quem transmite
  pacotes LoRa com o nosso `NET_ID`. O nó só baixa do servidor configurado no próprio firmware, então
  um pacote falso consegue no máximo fazê-lo baixar uma versão que **já está** no Pi.
- **Integridade:** o MD5 do servidor e o hash interno da imagem são conferidos antes da troca;
  arquivo truncado ou corrompido não é instalado.
- **Sem criptografia:** o download é HTTP na rede local e o pacote LoRa não é assinado. Para um
  produto, o próximo passo seria HTTPS com certificado fixo e firmware assinado (*Secure Boot*), que
  ficam fora do escopo do projeto.
- O nó precisa de Wi-Fi só durante a atualização; no resto do tempo o Wi-Fi fica desligado.
- A versão é `maior.menor.correção`, cada número de 0 a 255.

## 6. Atualização remota do modem do gateway

O Heltec do gateway fica ligado ao Pi pela UART/USB, então o pedido não passa pelo LoRa: vai pelo
próprio enlace serial. O resto é igual ao nó (mesma `lib/ota_update`, mesmo servidor, mesmo rollback).

```
mosquitto_pub ... -t idc/gw1/gateway/ota -m '{"versao":"1.2.0"}'
  lora-ponte ──$OTA,1.2.0,0──> modem ──$INFO,2,1.1.0,0 (iniciando)──> lora-ponte
  modem liga o Wi-Fi, baixa http://<PI_IP>:8070/gateway-1.2.0.bin e reinicia
  modem ──$BOOT,1,1.2.0,...  $INFO,5,1.2.0,0 (novo boot)──> lora-ponte ──$OTAOK,1.2.0──> modem
```

- **Versão:** `custom_fw_versao` do `env:gateway` (começa em 1.1.0). Vai no `$BOOT` e no
  `gateway/enlace` (`modem.fw`).
- **Arquivo:** o build gera `firmware/no-gateway/ota/gateway-<versão>.bin`; copie para a mesma pasta
  do Pi (`/var/lib/lora-ponte/firmware`).
- **Confirmação:** a versão nova só fica se o Pi responder `$OTAOK` em 3 min, ou seja, se o enlace
  com o Pi funcionar. Senão, ou se ela travar, o modem volta para a anterior e manda
  `$INFO,6` (rollback).
- **Durante o download** (uns 20 s) o modem não manda `$HB`, então o Pi publica o alarme de enlace
  (`gateway/enlace` com `"ok": false`) até ele voltar. Os pacotes dos nós desse intervalo se perdem
  (a mudança de DI é repetida pelo nó até o ACK, então essa não se perde).
- **`gateway_wifi`:** se a atualização falhar, o modem reinicia para refazer o canal Wi-Fi do enlace.
- **1ª vez:** grave pelo USB uma vez o firmware `gateway` desta versão (o antigo não entende `$OTA`).
  O `include/wifi_segredos.h` precisa existir também no build do gateway.
- **Teste de rollback:** ambiente `gateway_teste_rollback` (versão 9.9.9).

| Tópico | Direção | Retido | Conteúdo |
| --- | --- | --- | --- |
| `idc/<gw>/gateway/ota` | clientes → Pi | **não** | `{"versao": "1.2.0", "forcar": false, "id": 1}` (ou só `1.2.0`) |
| `idc/<gw>/gateway/ota/estado` | Pi → clientes | sim | Mesmos `resultado` da tabela da seção 3 |

Linhas novas do enlace (detalhes em [`enlace-modem-pi.md`](enlace-modem-pi.md)): `$OTA,<versao>,<flags>`
e `$OTAOK,<versao>` (Pi → modem), `$INFO,<evento>,<fw>,<erro>` (modem → Pi, mesmos eventos e
códigos de erro do nó).
