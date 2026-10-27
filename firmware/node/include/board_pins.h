// Pinos do Heltec WiFi LoRa 32 V3 (ESP32-S3 + SX1262).
// Conferir com o pinout oficial da Heltec antes de desenhar a PCB.
#pragma once

// Radio SX1262 (SPI interno da placa)
#define PIN_LORA_NSS 8
#define PIN_LORA_SCK 9
#define PIN_LORA_MOSI 10
#define PIN_LORA_MISO 11
#define PIN_LORA_RST 12
#define PIN_LORA_BUSY 13
#define PIN_LORA_DIO1 14

// Perifericos da placa
#define PIN_LED 35
#define PIN_VEXT 36  // LOW liga a alimentacao do OLED
#define PIN_OLED_SDA 17
#define PIN_OLED_SCL 18
#define PIN_OLED_RST 21

// PCB do no (hardware/pcb-node, rev A). Fonte: esquematico no-idc.kicad_sch.
// Pinos escolhidos entre os que a Heltec recomenda para uso externo
// (1, 2, 4-7, 19, 20, 47, 48) e o I2C padrao da placa (41/42).
#define PIN_I2C_SDA 41  // ADS1115 (0x48) / MCP4725 (0x60, fase 2)
#define PIN_I2C_SCL 42
#define PIN_ADS_ALERT 2  // ALERT/RDY do ADS1115 (opcional)

// Entradas digitais isoladas (PC817 com pull-up de 10k para 3V3).
// Logica invertida: entrada de campo em 24 V -> GPIO em nivel baixo.
static const int PIN_DI[] = {4, 5, 6, 7};
#define DI_ACTIVE_LEVEL LOW

// Saidas a rele (BC337). Nivel alto liga o rele. 10k de pull-down na placa.
static const int PIN_DO[] = {47, 48};

// ADS1115: canais usados
#define ADS_CH_AI1 0      // AI1 0-10 V, divisor 22k/10k (fator 3,2)
#define ADS_CH_AI2 1      // AI2 0-10 V, divisor 22k/10k (fator 3,2)
#define ADS_CH_VMON 2     // monitor do 24 V, divisor 100k/10k (fator 11)
#define AI_DIVIDER 3.2f
#define VMON_DIVIDER 11.0f

// RS-485 / Modbus RTU (fase 2, componentes nao montados na rev A)
#define PIN_RS485_TX 19   // DI do MAX3485
#define PIN_RS485_RX 20   // RO do MAX3485
#define PIN_RS485_DE 40   // DE e /RE juntos
