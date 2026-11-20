#pragma once
// Assinatura dos quadros LoRa (prova de conceito). Espelho de gateway/lora-ponte/lora_ponte/assinatura.py
// (o teste tests/test_contrato_c.py compila este .h no PC e compara os bytes com o Python).
//
// Por quê: sem assinatura, qualquer rádio LoRa que conheça o protocolo (ele está no GitHub)
// consegue mandar um STATUS se passando por um nó, ou um COMANDO que liga as saídas de um nó
// direto pelo ar, sem passar pelo gateway. Com ela, só quem tem a chave monta um quadro aceito.
//
// Formato no ar (o modem do gateway não muda: só confere NET_ID e o CRC dos 2 últimos bytes):
//
//   pacote de sempre, sem o crc | assinatura (4 bytes) | CRC-16 de tudo antes
//   assinatura = HMAC-SHA256(chave, pacote sem o crc)[0..3]
//
// As structs de protocolo.h não mudam: quadroFechar() monta o quadro do ar a partir delas e
// quadroAbrirAssinado() devolve a struct de sempre, com o crc dela já certo.
//
// Limites (prova de conceito): uma chave para a rede toda e sem proteção contra repetição
// (um quadro gravado no ar e retransmitido depois continua valendo).
//
// SHA-256 e HMAC escritos aqui mesmo (FIPS 180-4 e RFC 2104) para compilar igual no ESP32 e
// no PC do teste, sem depender do mbedTLS.

#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include "protocolo.h"

#define TAM_ASSINATURA 4
#define TAM_CHAVE      16

// Chave de demonstração: a MESMA do lora_ponte/assinatura.py (CHAVE_DEMO). Está no GitHub,
// então só serve para teste. A de verdade vai em include/chave_lora.h (fora do git).
#define CHAVE_LORA_DEMO { 'I','D','C',' ',' ','L','o','R','a',' ','d','o',' ','g','r','u' }

// ---------- SHA-256 ----------
struct Sha256 {
  uint32_t h[8];
  uint8_t  bloco[64];
  uint32_t usados;
  uint64_t total;
};

inline uint32_t sha256Rotr(uint32_t x, uint8_t n) { return (x >> n) | (x << (32 - n)); }

inline void sha256Bloco(Sha256 &s, const uint8_t *b) {
  static const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
  uint32_t w[64];
  for (int i = 0; i < 16; i++)
    w[i] = (uint32_t)b[4 * i] << 24 | (uint32_t)b[4 * i + 1] << 16 | (uint32_t)b[4 * i + 2] << 8 | b[4 * i + 3];
  for (int i = 16; i < 64; i++) {
    uint32_t s0 = sha256Rotr(w[i - 15], 7) ^ sha256Rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
    uint32_t s1 = sha256Rotr(w[i - 2], 17) ^ sha256Rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
    w[i] = w[i - 16] + s0 + w[i - 7] + s1;
  }
  uint32_t a = s.h[0], bb = s.h[1], c = s.h[2], d = s.h[3], e = s.h[4], f = s.h[5], g = s.h[6], h = s.h[7];
  for (int i = 0; i < 64; i++) {
    uint32_t t1 = h + (sha256Rotr(e, 6) ^ sha256Rotr(e, 11) ^ sha256Rotr(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i];
    uint32_t t2 = (sha256Rotr(a, 2) ^ sha256Rotr(a, 13) ^ sha256Rotr(a, 22)) + ((a & bb) ^ (a & c) ^ (bb & c));
    h = g; g = f; f = e; e = d + t1; d = c; c = bb; bb = a; a = t1 + t2;
  }
  s.h[0] += a; s.h[1] += bb; s.h[2] += c; s.h[3] += d; s.h[4] += e; s.h[5] += f; s.h[6] += g; s.h[7] += h;
}

inline void sha256Inicio(Sha256 &s) {
  static const uint32_t H0[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
  memcpy(s.h, H0, sizeof H0);
  s.usados = 0;
  s.total = 0;
}

inline void sha256Somar(Sha256 &s, const uint8_t *d, size_t n) {
  s.total += n;
  while (n--) {
    s.bloco[s.usados++] = *d++;
    if (s.usados == 64) { sha256Bloco(s, s.bloco); s.usados = 0; }
  }
}

inline void sha256Fim(Sha256 &s, uint8_t saida[32]) {
  uint64_t bits = s.total * 8;
  uint8_t um = 0x80, zero = 0;
  sha256Somar(s, &um, 1);
  while (s.usados != 56) sha256Somar(s, &zero, 1);
  uint8_t tam[8];
  for (int i = 0; i < 8; i++) tam[i] = (uint8_t)(bits >> (56 - 8 * i));
  sha256Somar(s, tam, 8);
  for (int i = 0; i < 8; i++) {
    saida[4 * i] = s.h[i] >> 24; saida[4 * i + 1] = s.h[i] >> 16;
    saida[4 * i + 2] = s.h[i] >> 8; saida[4 * i + 3] = s.h[i];
  }
}

// ---------- HMAC-SHA256 truncado ----------
inline void assinaturaCalcular(const uint8_t chave[TAM_CHAVE], const uint8_t *d, size_t n,
                               uint8_t tag[TAM_ASSINATURA]) {
  uint8_t pad[64], interno[32], completo[32];
  Sha256 s;
  memset(pad, 0x36, sizeof pad);
  for (int i = 0; i < TAM_CHAVE; i++) pad[i] ^= chave[i];
  sha256Inicio(s); sha256Somar(s, pad, 64); sha256Somar(s, d, n); sha256Fim(s, interno);
  memset(pad, 0x5c, sizeof pad);
  for (int i = 0; i < TAM_CHAVE; i++) pad[i] ^= chave[i];
  sha256Inicio(s); sha256Somar(s, pad, 64); sha256Somar(s, interno, 32); sha256Fim(s, completo);
  memcpy(tag, completo, TAM_ASSINATURA);
}

// Comparação que não para no 1º byte diferente (não entrega pelo tempo quantos bytes acertou).
inline bool assinaturaIgual(const uint8_t *a, const uint8_t *b) {
  uint8_t dif = 0;
  for (int i = 0; i < TAM_ASSINATURA; i++) dif |= a[i] ^ b[i];
  return dif == 0;
}

// ---------- Quadro do ar <-> struct do protocolo ----------
// Tamanho no ar de um pacote T: sizeof(T) + TAM_ASSINATURA.
template <typename T>
constexpr size_t tamanhoNoAr() { return sizeof(T) + TAM_ASSINATURA; }

// struct (já selada ou não, o crc dela é ignorado) -> quadro do ar em 'saida'. Retorna o tamanho.
template <typename T>
size_t quadroFechar(const T &p, const uint8_t chave[TAM_CHAVE], uint8_t *saida) {
  const size_t corpo = sizeof(T) - 2;
  memcpy(saida, &p, corpo);
  assinaturaCalcular(chave, saida, corpo, saida + corpo);
  uint16_t crc = crc16(saida, corpo + TAM_ASSINATURA);
  saida[corpo + TAM_ASSINATURA]     = crc & 0xFF;
  saida[corpo + TAM_ASSINATURA + 1] = crc >> 8;
  return corpo + TAM_ASSINATURA + 2;
}

// Quadro do ar -> struct de sempre (crc dela já certo). false se o tamanho, o CRC ou a
// assinatura não conferem: aí 'p' não é tocado.
template <typename T>
bool quadroAbrirAssinado(const uint8_t *d, size_t tam, const uint8_t chave[TAM_CHAVE], T &p) {
  const size_t corpo = sizeof(T) - 2;
  if (tam != tamanhoNoAr<T>()) return false;
  uint16_t crc = d[tam - 2] | (uint16_t)d[tam - 1] << 8;
  if (crc != crc16(d, tam - 2)) return false;
  uint8_t tag[TAM_ASSINATURA];
  assinaturaCalcular(chave, d, corpo, tag);
  if (!assinaturaIgual(tag, d + corpo)) return false;
  memcpy(&p, d, corpo);
  selarPacote(p);
  return true;
}
