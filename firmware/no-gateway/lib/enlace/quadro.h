#pragma once
// ============================================================================
//  Formato das linhas trocadas entre o modem LoRa (Heltec do gateway) e o Raspberry Pi.
//  Especificação completa: docs/enlace-modem-pi.md
//
//      $TIPO,campo1,campo2,...*CRC\n
//
//  - Começa com '$' e termina com '*' + 4 dígitos hex + '\n' (o '\r' antes do '\n' é aceito).
//  - CRC = CRC-16/CCITT-FALSE (o mesmo do protocolo LoRa) sobre os caracteres ENTRE '$' e '*'.
//  - Qualquer linha que não comece com '$' é ignorada. Assim, as mensagens do bootloader do
//    ESP32, o "# debug" e o ruído de um mau contato nunca viram dado.
//
//  Este arquivo não depende do Arduino: o teste do PC (gateway/lora-ponte/tests) compila
//  ele com g++ e confere que o C++ e o Python montam as mesmas linhas.
// ============================================================================
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>

#define QUADRO_MAX_LINHA  600   // cabe um quadro LoRa de 255 bytes em hex (510) com folga
#define QUADRO_MAX_CAMPOS 8

// CRC-16/CCITT-FALSE (polinômio 0x1021, início 0xFFFF). "123456789" -> 0x29B1.
inline uint16_t quadroCrc16(const uint8_t *dados, size_t n) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < n; i++) {
    crc ^= (uint16_t)dados[i] << 8;
    for (uint8_t b = 0; b < 8; b++)
      crc = (crc & 0x8000) ? (crc << 1) ^ 0x1021 : (crc << 1);
  }
  return crc;
}

// Monta "$<corpo>*CRC\n" em 'saida'. Retorna o tamanho, ou 0 se não couber.
inline size_t quadroMontar(char *saida, size_t max, const char *corpo) {
  size_t n = strlen(corpo);
  if (n + 8 > max) return 0;               // '$' + corpo + '*' + 4 hex + '\n' + '\0'
  uint16_t crc = quadroCrc16((const uint8_t *)corpo, n);
  saida[0] = '$';
  memcpy(saida + 1, corpo, n);
  snprintf(saida + 1 + n, 7, "*%04X\n", crc);
  return n + 7;
}

// Confere uma linha SEM o '\n' final e a separa em campos, no próprio buffer.
// campos[0] é o tipo ("RX", "TX", "HB"...). Retorna o número de campos, ou 0 se a linha
// não é um quadro válido (não começa com '$', CRC errado, campos demais...).
inline uint8_t quadroAbrir(char *linha, char *campos[QUADRO_MAX_CAMPOS]) {
  size_t n = strlen(linha);
  if (n > 0 && linha[n - 1] == '\r') linha[--n] = '\0';
  if (n < 7 || linha[0] != '$' || linha[n - 5] != '*') return 0;

  unsigned crcLido = 0;
  for (size_t i = n - 4; i < n; i++) {
    char c = linha[i];
    unsigned v;
    if (c >= '0' && c <= '9') v = c - '0';
    else if (c >= 'A' && c <= 'F') v = c - 'A' + 10;
    else if (c >= 'a' && c <= 'f') v = c - 'a' + 10;
    else return 0;
    crcLido = (crcLido << 4) | v;
  }
  char *corpo = linha + 1;
  size_t tamCorpo = n - 6;
  if (quadroCrc16((const uint8_t *)corpo, tamCorpo) != crcLido) return 0;

  corpo[tamCorpo] = '\0';                  // corta o "*CRC"
  uint8_t nc = 0;
  char *p = corpo;
  while (true) {
    if (nc == QUADRO_MAX_CAMPOS) return 0;
    campos[nc++] = p;
    char *virgula = strchr(p, ',');
    if (!virgula) break;
    *virgula = '\0';
    p = virgula + 1;
  }
  return nc;
}

// Bytes -> hex maiúsculo. 'saida' precisa de 2*n + 1 posições.
inline void quadroParaHex(const uint8_t *dados, size_t n, char *saida) {
  static const char dig[] = "0123456789ABCDEF";
  for (size_t i = 0; i < n; i++) {
    saida[2 * i]     = dig[dados[i] >> 4];
    saida[2 * i + 1] = dig[dados[i] & 0x0F];
  }
  saida[2 * n] = '\0';
}

// Hex -> bytes. Retorna quantos bytes, ou -1 se o texto não é hex válido ou não cabe.
inline int quadroDeHex(const char *hex, uint8_t *saida, size_t max) {
  size_t n = strlen(hex);
  if (n % 2 || n / 2 > max) return -1;
  for (size_t i = 0; i < n; i += 2) {
    uint8_t b = 0;
    for (size_t k = 0; k < 2; k++) {
      char c = hex[i + k];
      uint8_t v;
      if (c >= '0' && c <= '9') v = c - '0';
      else if (c >= 'A' && c <= 'F') v = c - 'A' + 10;
      else if (c >= 'a' && c <= 'f') v = c - 'a' + 10;
      else return -1;
      b = (b << 4) | v;
    }
    saida[i / 2] = b;
  }
  return (int)(n / 2);
}
