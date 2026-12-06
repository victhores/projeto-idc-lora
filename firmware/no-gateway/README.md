# Firmware do nó e do modem do gateway

Um só projeto PlatformIO com cinco ambientes, todos para o Heltec WiFi LoRa 32 V3 (ESP32-S3 + SX1262).
Versão atual do firmware do nó: `FW_MAJOR/FW_MINOR/FW_PATCH` em `src/node/main.cpp` (1.3.0).

| Ambiente | Código | O que faz |
| --- | --- | --- |
| `node` | `src/node/` | Nó na **placa-base rev A** (DI 4/5/6/7, DO 47/48, ADS1115 em I²C 33/34). Lê 4 DI (debounce) e 2 AI (ADS1115), aciona 2 DO, manda STATUS por LoRa e atualiza por OTA |
| `node_protoboard` | `src/node/` | O mesmo nó com a pinagem da **montagem em protoboard** (DI 47/48/33/34, DO 4/5, ADS1115 em 41/42) |
| `gateway` | `src/gateway/` | Modem LoRa do Raspberry Pi: repassa quadros (USB + UART 47/48) e transmite o que o Pi mandar. Ver [`docs/enlace-modem-pi.md`](../../docs/enlace-modem-pi.md) |
| `gateway_wifi` | `src/gateway/` | O mesmo modem com canal Wi-Fi (UDP) a mais, usando `include/wifi_segredos.h` |
| `gateway_legado` | `src/gateway_legado/` | Gateway antigo (tabela de nós + JSON na serial), só para comparação |

Rádio (`lib/protocolo/radio.h`): 916,8 MHz, SF7, 125 kHz, CR 4/5, 14 dBm. Formato dos pacotes:
[`docs/protocolo-lora.md`](../../docs/protocolo-lora.md).

Bibliotecas próprias em `lib/`:

| Biblioteca | Conteúdo |
| --- | --- |
| `protocolo` | Formato dos pacotes (`protocolo.h`), pinos do nó (`pinos.h`, as duas pinagens) e camada de rádio sobre a API `Radio` da Heltec (`radio.h/.cpp`) |
| `ads1115` | Driver não bloqueante do ADS1115 |
| `tela` | OLED da placa (versão, estado e progresso da OTA) |
| `ota` | OTA do nó: download por Wi-Fi (internet ou rede local) com SHA-256, confirmação e volta à imagem anterior ([`docs/ota.md`](../../docs/ota.md)) |
| `enlace` | Linhas `$TIPO,...*CRC` entre modem e Pi (`quadro.h`, sem Arduino) e canais USB/UART/Wi-Fi |

Compilar: `pio run -e node` (ou `node_protoboard`, `gateway`). O lado do Pi é o `gateway/lora-ponte`
([guia](../../docs/gateway-raspberry-pi.md)). As portas `COM9`/`COM14` do `platformio.ini` são as do PC do
Victor; troque pela sua ou apague as linhas `upload_port`/`monitor_port`.

`include/wifi_segredos.h` (fora do git; copie de `wifi_segredos_exemplo.h`) guarda o Wi-Fi da OTA do nó e do
canal Wi-Fi do modem. Sem ele o build não falha: usa os valores de exemplo e avisa com um `#warning`, mas a
OTA e o canal Wi-Fi não conectam. Os `.bin` compilados com ele levam as senhas: não os publique.

Histórico do firmware planejado: [`docs/historico/`](../../docs/historico/).
