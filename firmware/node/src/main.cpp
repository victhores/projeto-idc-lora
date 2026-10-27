// Firmware do no - versao principal, com a biblioteca RadioHead (lib lora_link).
// Envia telemetria periodica sem ACK e recebe comandos do gateway com ACK automatico.
// Proximos modulos (ver docs/arquitetura.md): io, analog, config, diag, display, ota.

#include <Arduino.h>

#include "board_pins.h"
#include "lora_link.h"
#include "lora_protocol.h"
#include "node_config.h"

#ifndef NODE_ADDRESS
#define NODE_ADDRESS 0x01  // TODO: atribuido pelo gateway no JOIN e salvo na NVS
#endif

static LoraLink::Config radioCfg{PIN_LORA_NSS, PIN_LORA_DIO1, PIN_LORA_BUSY, PIN_LORA_RST};
static LoraLink radio(radioCfg, NODE_ADDRESS);

static uint8_t doBits = 0;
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

static void writeDigitalOutputs() {
  for (size_t i = 0; i < sizeof(PIN_DO) / sizeof(PIN_DO[0]); ++i) {
    digitalWrite(PIN_DO[i], (doBits >> i) & 1);
  }
}

static void sendTelemetry() {
  const int16_t ai_mv[2] = {0, 0};  // TODO: modulo analog (ADS1115)
  uint8_t body[16];
  const size_t n = lp::encode_telemetry(readDigitalInputs(), doBits, ai_mv, 2, millis() / 1000,
                                        body, sizeof(body));
  const bool ok = radio.send(lp::ADDR_GATEWAY, lp::MsgType::Telemetry, body, n);
  Serial.printf("TX telemetria %s\n", ok ? "ok" : "falhou");
}

// CMD_WRITE: id do comando (2), canal (1), valor (2). O ACK de enlace ja foi enviado
// pela RadioHead; aqui so aplicamos o comando.
static void handleCommand(const LoraLink::Message& msg) {
  if (msg.type != lp::MsgType::CmdWrite || msg.len < 5) return;
  const uint8_t channel = msg.body[2];
  const uint16_t value = lp::get_u16(&msg.body[3]);
  if (channel < sizeof(PIN_DO) / sizeof(PIN_DO[0])) {
    doBits = value ? (doBits | (1 << channel)) : (doBits & ~(1 << channel));
    writeDigitalOutputs();
    Serial.printf("CMD DO%u = %u (de 0x%02x, RSSI %d)\n", channel, value, msg.from, msg.rssi);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  for (int pin : PIN_DI) pinMode(pin, INPUT);
  for (int pin : PIN_DO) pinMode(pin, OUTPUT);
  writeDigitalOutputs();
  randomSeed(esp_random());

  if (!radio.begin()) {
    Serial.println("Falha ao iniciar o radio (RadioHead)");
    while (true) {
      digitalWrite(PIN_LED, !digitalRead(PIN_LED));
      delay(200);
    }
  }
  Serial.printf("No 0x%02x pronto\n", NODE_ADDRESS);
  nextTxMs = millis() + 1000;
}

void loop() {
  LoraLink::Message msg;
  if (radio.poll(msg)) handleCommand(msg);

  if ((int32_t)(millis() - nextTxMs) >= 0) {
    digitalWrite(PIN_LED, HIGH);
    sendTelemetry();
    digitalWrite(PIN_LED, LOW);
    nextTxMs = millis() + nextPeriodMs();
  }
}
