#pragma once
// Camada fina sobre a API "Radio" da Heltec (a mesma dos exemplos LoRaSender/LoRaReceiver).
// Nó e gateway incluem este arquivo, então os parâmetros abaixo são IGUAIS nos dois por construção.

#include "LoRaWan_APP.h"

// ---------- Parâmetros de rádio ----------
// 916,8 MHz em vez de 915,0: no Brasil a faixa liberada começa em 915 MHz, e um canal de
// 125 kHz centrado exatamente em 915,0 ocupa um pedaço abaixo dela.
#define RF_FREQUENCY                916800000  // Hz
#define TX_OUTPUT_POWER             14         // dBm
#define LORA_BANDWIDTH              0          // 0: 125 kHz, 1: 250 kHz, 2: 500 kHz
#define LORA_SPREADING_FACTOR       7          // SF7..SF12 (maior = mais alcance, mais lento)
#define LORA_CODINGRATE             1          // 1: 4/5, 2: 4/6, 3: 4/7, 4: 4/8
#define LORA_PREAMBLE_LENGTH        8          // igual em TX e RX
#define LORA_SYMBOL_TIMEOUT         0
#define LORA_FIX_LENGTH_PAYLOAD_ON  false      // tamanho variável: dá para distinguir status/comando
#define LORA_IQ_INVERSION_ON        false
#define TX_TIMEOUT_MS               3000

// Assinatura do callback que nó/gateway fornecem para tratar um pacote recebido.
typedef void (*CallbackRx)(const uint8_t *dados, uint16_t tamanho, int16_t rssi, int8_t snr);
// Opcional: avisa o fim de cada transmissão (ok = false em timeout). O modem do gateway usa
// para confirmar ao Raspberry Pi que o quadro saiu; o nó não precisa.
typedef void (*CallbackTx)(bool ok);

void radioInit(CallbackRx aoReceber);           // inicializa a placa e o rádio e já entra em RX
void radioProcessar();                          // chamar SEMPRE no loop()
bool radioOcupado();                            // true enquanto uma transmissão está em andamento
bool radioEnviar(const void *dados, uint8_t tamanho);  // false se o rádio estiver ocupado
void radioAoTerminarTx(CallbackTx aoTerminar);  // registra o aviso de fim de TX (opcional)
void radioPausar();                             // põe o SX1262 para dormir (ex.: durante a OTA)
void radioRetomar();                            // acorda e volta a escutar
