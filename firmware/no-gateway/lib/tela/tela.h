#pragma once
// Tela OLED da Heltec V3 (SSD1306 128x64) para depuração.
// Uso típico no loop():
//   if (telaHoraDeAtualizar(250)) { telaLimpar(); telaLinha(0, "..."); ...; telaMostrar(); }

#include <Arduino.h>

#define TELA_LINHAS 5   // 5 linhas de 12 px na fonte de 10 px (sem cortar g, p, q)

void telaInit();
void telaLimpar();
void telaLinha(uint8_t linha, const char *fmt, ...);   // igual ao printf
void telaMostrar();
bool telaHoraDeAtualizar(uint32_t periodoMs);           // true no máximo a cada periodoMs

// Converte os n bits baixos de 'v' em texto, bit 0 à esquerda: (0b0101, 4) -> "1010".
// Assim "DI 1010" lê na ordem DI1 DI2 DI3 DI4, igual à placa.
const char *telaBits(uint8_t v, uint8_t n, char *buf);
