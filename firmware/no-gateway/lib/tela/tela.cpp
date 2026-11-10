#include "tela.h"
#include <stdarg.h>
#include "HT_SSD1306Wire.h"

// SDA_OLED, SCL_OLED, RST_OLED e Vext vêm do pins_arduino.h da placa heltec_wifi_lora_32_V3.
static SSD1306Wire oled(0x3c, 500000, SDA_OLED, SCL_OLED, GEOMETRY_128_64, RST_OLED);

void telaInit() {
  pinMode(Vext, OUTPUT);
  digitalWrite(Vext, LOW);   // na V3, Vext em LOW LIGA a alimentação da tela
  delay(50);                 // tempo para a tensão estabilizar antes do reset do SSD1306
  oled.init();
  oled.setFont(ArialMT_Plain_10);
  oled.setTextAlignment(TEXT_ALIGN_LEFT);
  oled.clear();
  oled.display();
}

void telaLimpar() {
  oled.clear();
}

void telaLinha(uint8_t linha, const char *fmt, ...) {
  if (linha >= TELA_LINHAS) return;
  char buf[32];              // ~21 caracteres cabem na largura; o resto é cortado com segurança
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  oled.drawString(0, linha * 12, buf);
}

void telaMostrar() {
  oled.display();            // só aqui o buffer vai pelo I2C (~20 ms)
}

bool telaHoraDeAtualizar(uint32_t periodoMs) {
  static uint32_t ultima = 0;
  if (millis() - ultima < periodoMs) return false;
  ultima = millis();
  return true;
}

const char *telaBits(uint8_t v, uint8_t n, char *buf) {
  for (uint8_t i = 0; i < n; i++) buf[i] = ((v >> i) & 1) ? '1' : '0';
  buf[n] = '\0';
  return buf;
}
