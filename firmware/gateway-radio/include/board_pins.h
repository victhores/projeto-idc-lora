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

