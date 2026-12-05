#pragma once
// Sem o #pragma once, dois .cpp que incluíssem este arquivo pela mesma cadeia dariam
// "redefinition of PIN_DI". Todo .h do projeto deve ter um.

#include <Arduino.h>
#include "protocolo.h"

// Evita os pinos já usados na V3: LoRa 8-14, OLED 17/18/21, Vext 36, LED 35, bateria 1/37
// e os de strapping 0, 3, 45, 46.
// Duas pinagens: a da placa-base rev A (padrão, ambiente "node") e a da montagem em protoboard
// usada antes da placa (ambiente "node_protoboard", que define PINAGEM_PROTOBOARD).
// O LoRa e a tela usam pinos internos da Heltec e não mudam entre as duas.
#ifdef PINAGEM_PROTOBOARD
// Protoboard: DIs em 47/48/33/34, DOs em 4/5 e ADS1115 em 41/42.
const uint8_t PIN_DI[N_DI] = {47, 48, 33, 34};
const uint8_t PIN_DO[N_DO] = {4, 5};
#else
// Placa-base rev A: DIs na barra J3 (de frente para os PC817) e DOs na barra J2 (lado dos reles).
const uint8_t PIN_DI[N_DI] = {4, 5, 6, 7};
const uint8_t PIN_DO[N_DO] = {47, 48};
#endif

// ---------- ADS1115 (entradas analógicas) ----------
// Barramento I2C PRÓPRIO (Wire1). O da tela (17/18) não sai nos conectores da V3.
// SDA/SCL na barra J2 (GPIO 33/34), alinhados com o soquete do ADS na placa-base.
// O ALERT do ADS não vai ao Heltec (o firmware não usa).
//
// Na PCB:
//  - Alimente o ADS1115 com 3,3 V, NÃO 5 V: os pull-ups do módulo vão para o VDD
//    dele, e 5 V em SDA/SCL danifica o ESP32-S3.
//  - SDA e SCL precisam de pull-up (4,7 kΩ para 3,3 V). Módulos prontos já trazem;
//    com o chip soldado direto na placa, coloque os resistores.
//  - Nenhuma entrada AINx pode passar de VDD + 0,3 V (≈ 3,6 V).
#ifdef PINAGEM_PROTOBOARD
const uint8_t PIN_I2C_SDA  = 41;
const uint8_t PIN_I2C_SCL  = 42;
#else
const uint8_t PIN_I2C_SDA  = 33;
const uint8_t PIN_I2C_SCL  = 34;
#endif
const uint8_t ADS_ENDERECO = 0x48;            // ADDR em GND (0x49 VDD, 0x4A SDA, 0x4B SCL)
const uint8_t ADS_CANAL[N_AI] = {0, 1};       // AI1 = AIN0, AI2 = AIN1

// Divisor de entrada da PCB em cada AI: 22 kΩ em série + 10 kΩ para GND -> (22 + 10) / 10 = 3,2.
// 10 V no borne viram 3,125 V no ADS. O nó multiplica pelo fator e manda mV do CAMPO (0..10 000).
// Para calibrar, aplique 10,000 V no borne e ajuste: fator = 10000 / (mV lido no pino).
const float AI_FATOR[N_AI] = {3.2f, 3.2f};
