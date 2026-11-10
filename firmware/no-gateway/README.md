# Firmware do nó e do gateway (versão validada na bancada)

Um só projeto PlatformIO com dois ambientes, ambos para o Heltec WiFi LoRa 32 V3:

| Ambiente | Código | O que faz |
| --- | --- | --- |
| `node` | `src/node/` | Lê 4 DI (debounce) e 2 AI (ADS1115), aciona 2 DO, manda STATUS por LoRa |
| `gateway` | `src/gateway/` | Recebe STATUS, mantém a tabela de nós, emite JSON por linha na serial e envia comandos de DO |

Bibliotecas próprias em `lib/`:

| Biblioteca | Conteúdo |
| --- | --- |
| `protocolo` | Formato dos pacotes (`protocolo.h`), pinos do nó (`pinos.h`) e camada de rádio sobre a API `Radio` da Heltec (`radio.h/.cpp`) |
| `ads1115` | Driver não bloqueante do ADS1115 |
| `tela` | OLED da placa para depuração |

Compilar: `pio run -e node` ou `pio run -e gateway`. As portas `COM9`/`COM14` do `platformio.ini`
são as do PC do Victor; troque pela sua ou apague as linhas `upload_port`/`monitor_port`.

Comparação com o que estava planejado: [`docs/comparacao-firmware-funcional.md`](../../docs/comparacao-firmware-funcional.md).
