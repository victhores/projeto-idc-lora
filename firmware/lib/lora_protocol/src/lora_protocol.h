// Protocolo LoRa do projeto. Mesmo formato de gateway/lora-bridge/src/lora_bridge/protocol.py.
// Ver docs/protocolo-lora.md. Campos multibyte em little-endian.
#pragma once

#include <stddef.h>
#include <stdint.h>

namespace lp {

constexpr uint8_t PROTOCOL_VERSION = 1;
constexpr uint8_t ADDR_GATEWAY = 0x00;
constexpr uint8_t ADDR_BROADCAST = 0xFF;
constexpr size_t HEADER_SIZE = 8;
constexpr size_t CRC_SIZE = 2;
constexpr size_t MAX_PAYLOAD = 64;
constexpr size_t MAX_FRAME = HEADER_SIZE + MAX_PAYLOAD + CRC_SIZE;

enum class MsgType : uint8_t {
  Join = 0x1,
  JoinAccept = 0x2,
  Telemetry = 0x3,
  Event = 0x4,
  CmdWrite = 0x5,
  CmdConfig = 0x6,
  Ack = 0x7,
  Diag = 0x8,
  Heartbeat = 0x9,
};

enum Flags : uint8_t {
  FLAG_NONE = 0x00,
  FLAG_ACK_REQ = 0x01,
  FLAG_RETX = 0x02,
  FLAG_ENCRYPTED = 0x04,
};

struct Frame {
  uint8_t net_id = 0;
  uint8_t version = PROTOCOL_VERSION;
  MsgType type = MsgType::Heartbeat;
  uint8_t src = 0;
  uint8_t dst = 0;
  uint16_t seq = 0;
  uint8_t flags = FLAG_NONE;
  uint8_t len = 0;
  uint8_t payload[MAX_PAYLOAD] = {};
};

enum class Status {
  Ok,
  TooShort,
  BadLength,
  BadCrc,
  BadVersion,
  BadType,
};

// CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF).
uint16_t crc16(const uint8_t* data, size_t len);

// Monta o pacote em `out`. Retorna o numero de bytes escritos, ou 0 se nao couber.
size_t encode(const Frame& f, uint8_t* out, size_t out_size);

// Le e valida um pacote recebido.
Status decode(const uint8_t* in, size_t len, Frame& f);

// Telemetria: bitmap DI, bitmap DO, n entradas analogicas em mV (int16), uptime em s.
// Retorna o tamanho do payload escrito em `payload` (precisa de 6 + 2*n_ai bytes).
size_t encode_telemetry(uint8_t di_bits, uint8_t do_bits, const int16_t* ai_mv, size_t n_ai,
                        uint32_t uptime_s, uint8_t* payload, size_t payload_size);

// COBS para o enlace serial gateway-radio <-> Raspberry Pi (delimitador 0x00).
// Retornam o tamanho escrito, ou 0 em erro.
size_t cobs_encode(const uint8_t* in, size_t len, uint8_t* out, size_t out_size);
size_t cobs_decode(const uint8_t* in, size_t len, uint8_t* out, size_t out_size);

inline void put_u16(uint8_t* p, uint16_t v) {
  p[0] = static_cast<uint8_t>(v);
  p[1] = static_cast<uint8_t>(v >> 8);
}
inline uint16_t get_u16(const uint8_t* p) {
  return static_cast<uint16_t>(p[0] | (p[1] << 8));
}
inline void put_u32(uint8_t* p, uint32_t v) {
  for (int i = 0; i < 4; ++i) p[i] = static_cast<uint8_t>(v >> (8 * i));
}
inline uint32_t get_u32(const uint8_t* p) {
  return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
         (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
}

}  // namespace lp
