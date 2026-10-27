// Radio do gateway - versao principal, com a biblioteca RadioHead (lib lora_link).
// Faz a ponte entre o LoRa e a serial USB do Raspberry Pi. A RadioHead ja confirma (ACK)
// as mensagens dos nos e descarta repetidas; o lora-bridge no Pi cuida do resto.
//
// Serial: 115200 baud, quadros COBS terminados em 0x00. O 1o byte diz o tipo do quadro:
//   radio -> Pi
//     0x01 RX        [rssi int16 LE][origem][destino][id][tipo da msg][corpo...]
//     0x02 TX_RESULT [ref][ok]          resultado de um envio pedido pelo Pi
//     0x03 READY     [ok]               enviado ao ligar (ok = 0 se o radio falhou)
//   Pi -> radio
//     0x10 TX        [ref][destino][confiavel][tipo da msg][corpo...]
// Detalhes em docs/protocolo-lora.md.

#include <Arduino.h>

#include "board_pins.h"
#include "lora_link.h"
#include "lora_protocol.h"

enum SerialKind : uint8_t {
  SER_RX = 0x01,
  SER_TX_RESULT = 0x02,
  SER_READY = 0x03,
  SER_TX = 0x10,
};

static LoraLink::Config radioCfg(PIN_LORA_NSS, PIN_LORA_DIO1, PIN_LORA_BUSY, PIN_LORA_RST);
static LoraLink radio(radioCfg, lp::ADDR_GATEWAY);

static uint8_t serialBuf[2 * RH_SX126x_MAX_MESSAGE_LEN];
static size_t serialLen = 0;

static void writeCobs(const uint8_t* data, size_t len) {
  uint8_t enc[2 * RH_SX126x_MAX_MESSAGE_LEN];
  const size_t n = lp::cobs_encode(data, len, enc, sizeof(enc));
  if (n == 0) return;
  Serial.write(enc, n);
  Serial.write((uint8_t)0x00);
}

static void forwardToPi(const LoraLink::Message& msg) {
  uint8_t out[7 + sizeof(msg.body)];
  out[0] = SER_RX;
  lp::put_u16(&out[1], static_cast<uint16_t>(msg.rssi));
  out[3] = msg.from;
  out[4] = msg.to;
  out[5] = msg.id;
  out[6] = static_cast<uint8_t>(msg.type);
  memcpy(&out[7], msg.body, msg.len);
  writeCobs(out, 7 + msg.len);
}

static void handleSerialFrame() {
  uint8_t frame[RH_SX126x_MAX_MESSAGE_LEN + 8];
  const size_t n = lp::cobs_decode(serialBuf, serialLen, frame, sizeof(frame));
  if (n < 5 || frame[0] != SER_TX) return;
  const uint8_t ref = frame[1];
  const uint8_t to = frame[2];
  const bool reliable = frame[3] != 0;
  const auto type = static_cast<lp::MsgType>(frame[4]);
  const uint8_t bodyLen = static_cast<uint8_t>(n - 5);

  digitalWrite(PIN_LED, HIGH);
  const bool ok = reliable ? radio.sendReliable(to, type, &frame[5], bodyLen)
                           : radio.send(to, type, &frame[5], bodyLen);
  digitalWrite(PIN_LED, LOW);

  const uint8_t result[3] = {SER_TX_RESULT, ref, static_cast<uint8_t>(ok)};
  writeCobs(result, sizeof(result));
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  const bool ok = radio.begin();
  const uint8_t ready[2] = {SER_READY, static_cast<uint8_t>(ok)};
  writeCobs(ready, sizeof(ready));
  if (!ok) {
    while (true) {
      digitalWrite(PIN_LED, !digitalRead(PIN_LED));
      delay(200);
    }
  }
}

void loop() {
  LoraLink::Message msg;
  if (radio.poll(msg)) forwardToPi(msg);

  while (Serial.available()) {
    const uint8_t b = Serial.read();
    if (b == 0x00) {
      if (serialLen > 0) handleSerialFrame();
      serialLen = 0;
    } else if (serialLen < sizeof(serialBuf)) {
      serialBuf[serialLen++] = b;
    } else {
      serialLen = 0;  // quadro grande demais: descarta
    }
  }
}
