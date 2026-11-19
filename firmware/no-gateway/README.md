# Firmware do nó e do gateway (versão validada na bancada)

Um só projeto PlatformIO com dois ambientes, ambos para o Heltec WiFi LoRa 32 V3:

| Ambiente | Código | O que faz |
| --- | --- | --- |
| `node` | `src/node/` | Lê 4 DI (debounce) e 2 AI (ADS1115), aciona 2 DO, manda STATUS por LoRa, atualização remota (OTA) |
| `node_teste_rollback` | `src/node/` | Igual ao `node`, mas quebra de propósito quando chega por OTA (testa o rollback) |
| `gateway` | `src/gateway/` | Modem LoRa do Raspberry Pi: repassa quadros (USB + UART 47/48) e transmite o que o Pi mandar. Ver `docs/enlace-modem-pi.md` |
| `gateway_teste_rollback` | `src/gateway/` | Modem que quebra de propósito quando chega por OTA (testa o rollback) |
| `gateway_wifi` | `src/gateway/` | O mesmo modem com canal Wi-Fi (UDP). Precisa de `include/wifi_segredos.h` |
| `gateway_legado` | `src/gateway_legado/` | Gateway antigo (tabela de nós + JSON na serial), só para comparação |

Bibliotecas próprias em `lib/`:

| Biblioteca | Conteúdo |
| --- | --- |
| `protocolo` | Formato dos pacotes (`protocolo.h`), pinos do nó (`pinos.h`) e camada de rádio sobre a API `Radio` da Heltec (`radio.h/.cpp`) |
| `ads1115` | Driver não bloqueante do ADS1115 |
| `tela` | OLED da placa para depuração |
| `enlace` | Linhas `$TIPO,...*CRC` entre modem e Pi (`quadro.h`, sem Arduino) e canais USB/UART/Wi-Fi |
| `ota_update` | Atualização remota: Wi-Fi + `HTTPUpdate`, confirmação da versão nova e rollback |

**Atualização remota do nó (OTA):** a versão fica em `custom_fw_versao` no `platformio.ini`; o build
copia o binário para `ota/node-<versão>.bin`, que vai para o Pi. Passo a passo:
[`docs/ota-firmware.md`](../../docs/ota-firmware.md).

Compilar: `pio run -e node` ou `pio run -e gateway`. O lado do Pi é o `gateway/lora-ponte`
([guia](../../docs/gateway-raspberry-pi.md)). As portas `COM9`/`COM14` do `platformio.ini`
são as do PC do Victor; troque pela sua ou apague as linhas `upload_port`/`monitor_port`.

Comparação com o que estava planejado: [`docs/comparacao-firmware-funcional.md`](../../docs/comparacao-firmware-funcional.md).
