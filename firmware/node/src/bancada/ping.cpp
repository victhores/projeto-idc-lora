// Teste de bancada da RadioHead no Heltec V3: duas placas trocando mensagens com ACK.
//
// Placa A: pio run -e ping_a -t upload   (endereco 1, envia a cada 2 s)
// Placa B: pio run -e ping_b -t upload   (endereco 2, so responde)
// Abrir o monitor serial (115200) nas duas. Esperado na placa A: "ACK ok" com RSSI.

#include <Arduino.h>

#include "board_pins.h"
#include "lora_link.h"

#ifndef PING_ADDRESS
#define PING_ADDRESS 1
#endif

static LoraLink::Config cfg{PIN_LORA_NSS, PIN_LORA_DIO1, PIN_LORA_BUSY, PIN_LORA_RST};
static LoraLink radio(cfg, PING_ADDRESS);
static uint32_t sent = 0, acked = 0, lastMs = 0;

void setup() {
  Serial.begin(115200);
  delay(1000);
  pinMode(PIN_LED, OUTPUT);
  if (!radio.begin()) {
    Serial.println("FALHA: radio nao iniciou. Testar tcxoVolts = 1.6 ou 0 em LoraLink::Config.");
    while (true) delay(1000);
  }
  Serial.printf("Radio ok, endereco %d, erros do radio 0x%04x (0 = nenhum)\n", PING_ADDRESS,
                radio.deviceErrors());
}

void loop() {
  LoraLink::Message msg;
  if (radio.poll(msg)) {
    Serial.printf("RX de %d: %u bytes, RSSI %d dBm\n", msg.from, msg.len, msg.rssi);
  }
  if (PING_ADDRESS == 1 && millis() - lastMs > 2000) {
    lastMs = millis();
    const uint8_t body[4] = {'p', 'i', 'n', 'g'};
    digitalWrite(PIN_LED, HIGH);
    const bool ok = radio.sendReliable(2, lp::MsgType::Heartbeat, body, sizeof(body));
    digitalWrite(PIN_LED, LOW);
    ++sent;
    if (ok) ++acked;
    Serial.printf("ping %lu: %s | entregues %lu/%lu | retransmissoes %lu\n", (unsigned long)sent,
                  ok ? "ACK ok" : "sem ACK", (unsigned long)acked, (unsigned long)sent,
                  (unsigned long)radio.retransmissions());
  }
}
