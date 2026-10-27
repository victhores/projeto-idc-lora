// Firmware do no - versao ALTERNATIVA com RadioLib e protocolo proprio (lora_protocol).
// Mantida como plano B caso a RadioHead nao funcione no Heltec V3.
// Compilar com: pio run -e heltec_v3_radiolib

#include <Arduino.h>
#include <RadioLib.h>
#include <SPI.h>

#include "board_pins.h"
#include "lora_protocol.h"
#include "lora_radio_params.h"
#include "node_config.h"

static SPIClass loraSpi(FSPI);
static SX1262 radio = new Module(PIN_LORA_NSS, PIN_LORA_DIO1, PIN_LORA_RST, PIN_LORA_BUSY, loraSpi);

static uint8_t nodeAddr = 0x01;  // TODO: atribuido pelo gateway no JOIN e salvo na NVS
static uint16_t txSeq = 0;
static uint32_t nextTxMs = 0;

static uint32_t nextPeriodMs() {
  const int32_t jitter = TELEMETRY_PERIOD_MS * TELEMETRY_JITTER_PCT / 100;
  return TELEMETRY_PERIOD_MS + random(-jitter, jitter + 1);
}

static uint8_t readDigitalInputs() {
  uint8_t bits = 0;
  for (size_t i = 0; i < sizeof(PIN_DI) / sizeof(PIN_DI[0]); ++i) {
    if (digitalRead(PIN_DI[i])) bits |= (1 << i);
  }
  return bits;
}

static void sendTelemetry() {
  lp::Frame f;
  f.net_id = NET_ID;
  f.type = lp::MsgType::Telemetry;
  f.src = nodeAddr;
  f.dst = lp::ADDR_GATEWAY;
  f.seq = txSeq++;

  const int16_t ai_mv[2] = {0, 0};  // TODO: modulo analog (ADS1115)
  f.len = lp::encode_telemetry(readDigitalInputs(), 0, ai_mv, 2, millis() / 1000, f.payload,
                               sizeof(f.payload));

  uint8_t buf[lp::MAX_FRAME];
  const size_t n = lp::encode(f, buf, sizeof(buf));
  const int state = radio.transmit(buf, n);
  Serial.printf("TX seq=%u len=%u state=%d\n", f.seq, (unsigned)n, state);
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  for (int pin : PIN_DI) pinMode(pin, INPUT);
  randomSeed(esp_random());

  loraSpi.begin(PIN_LORA_SCK, PIN_LORA_MISO, PIN_LORA_MOSI, PIN_LORA_NSS);
  const int state = radio.begin(LORA_FREQ_MHZ, LORA_BW_KHZ, LORA_SF, LORA_CR, LORA_SYNC_WORD,
                                LORA_TX_DBM, LORA_PREAMBLE, LORA_TCXO_V);
  if (state != RADIOLIB_ERR_NONE) {
    Serial.printf("Falha ao iniciar o radio: %d\n", state);
    while (true) {
      digitalWrite(PIN_LED, !digitalRead(PIN_LED));
      delay(200);
    }
  }
  Serial.println("No pronto");
  nextTxMs = millis() + 1000;
}

void loop() {
  if ((int32_t)(millis() - nextTxMs) >= 0) {
    digitalWrite(PIN_LED, HIGH);
    sendTelemetry();
    digitalWrite(PIN_LED, LOW);
    nextTxMs = millis() + nextPeriodMs();
  }
  // TODO: receber comandos do gateway (CMD_WRITE / CMD_CONFIG) e responder com ACK
}
