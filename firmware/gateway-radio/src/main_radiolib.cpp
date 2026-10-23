// Radio do gateway - versao ALTERNATIVA com RadioLib e protocolo proprio (lora_protocol).
// Plano B caso a RadioHead nao funcione no Heltec V3. Compilar com: pio run -e heltec_v3_radiolib
//
// Serial (115200), quadros COBS terminados em 0x00:
//   radio -> Pi: [rssi int16 LE, dBm][snr int8, em 1/4 dB][pacote LoRa]
//   Pi -> radio: [pacote LoRa] (transmitido como esta)
// O radio nao valida o conteudo; CRC, duplicados e filas ficam no lora-bridge.

#include <Arduino.h>
#include <RadioLib.h>
#include <SPI.h>

#include "board_pins.h"
#include "lora_protocol.h"
#include "lora_radio_params.h"

static SPIClass loraSpi(FSPI);
static SX1262 radio = new Module(PIN_LORA_NSS, PIN_LORA_DIO1, PIN_LORA_RST, PIN_LORA_BUSY, loraSpi);

static volatile bool packetReceived = false;
static void IRAM_ATTR onPacket() { packetReceived = true; }

static uint8_t serialBuf[2 * lp::MAX_FRAME];
static size_t serialLen = 0;

static void writeCobs(const uint8_t* data, size_t len) {
  uint8_t enc[2 * lp::MAX_FRAME];
  const size_t n = lp::cobs_encode(data, len, enc, sizeof(enc));
  if (n == 0) return;
  Serial.write(enc, n);
  Serial.write((uint8_t)0x00);
}

static void forwardRadioPacket() {
  uint8_t out[3 + lp::MAX_FRAME];
  const size_t len = radio.getPacketLength();
  if (len == 0 || len > lp::MAX_FRAME) {
    radio.startReceive();
    return;
  }
  const int state = radio.readData(&out[3], len);
  if (state == RADIOLIB_ERR_NONE) {
    lp::put_u16(out, static_cast<uint16_t>(static_cast<int16_t>(radio.getRSSI())));
    out[2] = static_cast<uint8_t>(static_cast<int8_t>(radio.getSNR() * 4));
    writeCobs(out, 3 + len);
  }
  radio.startReceive();
}

static void handleSerialFrame() {
  uint8_t pkt[lp::MAX_FRAME];
  const size_t n = lp::cobs_decode(serialBuf, serialLen, pkt, sizeof(pkt));
  if (n > 0) {
    digitalWrite(PIN_LED, HIGH);
    radio.transmit(pkt, n);
    digitalWrite(PIN_LED, LOW);
  }
  radio.startReceive();
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  loraSpi.begin(PIN_LORA_SCK, PIN_LORA_MISO, PIN_LORA_MOSI, PIN_LORA_NSS);
  const int state = radio.begin(LORA_FREQ_MHZ, LORA_BW_KHZ, LORA_SF, LORA_CR, LORA_SYNC_WORD,
                                LORA_TX_DBM, LORA_PREAMBLE, LORA_TCXO_V);
  if (state != RADIOLIB_ERR_NONE) {
    while (true) {
      digitalWrite(PIN_LED, !digitalRead(PIN_LED));
      delay(200);
    }
  }
  radio.setPacketReceivedAction(onPacket);
  radio.startReceive();
}

void loop() {
  if (packetReceived) {
    packetReceived = false;
    forwardRadioPacket();
  }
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
