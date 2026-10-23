#include "lora_protocol.h"

#include <string.h>

namespace lp {

uint16_t crc16(const uint8_t* data, size_t len) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < len; ++i) {
    crc ^= static_cast<uint16_t>(data[i]) << 8;
    for (int b = 0; b < 8; ++b) {
      crc = (crc & 0x8000) ? static_cast<uint16_t>((crc << 1) ^ 0x1021)
                           : static_cast<uint16_t>(crc << 1);
    }
  }
  return crc;
}

size_t encode(const Frame& f, uint8_t* out, size_t out_size) {
  if (f.len > MAX_PAYLOAD) return 0;
  const size_t total = HEADER_SIZE + f.len + CRC_SIZE;
  if (out_size < total) return 0;
  out[0] = f.net_id;
  out[1] = static_cast<uint8_t>(((f.version & 0x0F) << 4) | (static_cast<uint8_t>(f.type) & 0x0F));
  out[2] = f.src;
  out[3] = f.dst;
  put_u16(&out[4], f.seq);
  out[6] = f.flags;
  out[7] = f.len;
  memcpy(&out[HEADER_SIZE], f.payload, f.len);
  put_u16(&out[HEADER_SIZE + f.len], crc16(out, HEADER_SIZE + f.len));
  return total;
}

Status decode(const uint8_t* in, size_t len, Frame& f) {
  if (len < HEADER_SIZE + CRC_SIZE) return Status::TooShort;
  const uint8_t plen = in[7];
  if (plen > MAX_PAYLOAD || len != HEADER_SIZE + plen + CRC_SIZE) return Status::BadLength;
  if (get_u16(&in[HEADER_SIZE + plen]) != crc16(in, HEADER_SIZE + plen)) return Status::BadCrc;
  const uint8_t version = in[1] >> 4;
  if (version != PROTOCOL_VERSION) return Status::BadVersion;
  const uint8_t type = in[1] & 0x0F;
  if (type < static_cast<uint8_t>(MsgType::Join) || type > static_cast<uint8_t>(MsgType::Heartbeat))
    return Status::BadType;
  f.net_id = in[0];
  f.version = version;
  f.type = static_cast<MsgType>(type);
  f.src = in[2];
  f.dst = in[3];
  f.seq = get_u16(&in[4]);
  f.flags = in[6];
  f.len = plen;
  memcpy(f.payload, &in[HEADER_SIZE], plen);
  return Status::Ok;
}

size_t encode_telemetry(uint8_t di_bits, uint8_t do_bits, const int16_t* ai_mv, size_t n_ai,
                        uint32_t uptime_s, uint8_t* payload, size_t payload_size) {
  const size_t total = 2 + 2 * n_ai + 4;
  if (payload_size < total) return 0;
  payload[0] = di_bits;
  payload[1] = do_bits;
  for (size_t i = 0; i < n_ai; ++i) put_u16(&payload[2 + 2 * i], static_cast<uint16_t>(ai_mv[i]));
  put_u32(&payload[2 + 2 * n_ai], uptime_s);
  return total;
}

size_t cobs_encode(const uint8_t* in, size_t len, uint8_t* out, size_t out_size) {
  if (out_size == 0) return 0;
  size_t code_idx = 0;
  size_t o = 1;
  uint8_t code = 1;
  for (size_t i = 0; i < len; ++i) {
    if (in[i] == 0) {
      out[code_idx] = code;
      code = 1;
      code_idx = o++;
      if (o > out_size) return 0;
    } else {
      if (o >= out_size) return 0;
      out[o++] = in[i];
      if (++code == 0xFF) {
        out[code_idx] = code;
        code = 1;
        code_idx = o++;
        if (o > out_size) return 0;
      }
    }
  }
  out[code_idx] = code;
  return o;
}

size_t cobs_decode(const uint8_t* in, size_t len, uint8_t* out, size_t out_size) {
  size_t i = 0;
  size_t o = 0;
  while (i < len) {
    const uint8_t code = in[i];
    if (code == 0 || i + code > len) return 0;
    for (uint8_t k = 1; k < code; ++k) {
      if (o >= out_size) return 0;
      out[o++] = in[i + k];
    }
    i += code;
    if (code < 0xFF && i < len) {
      if (o >= out_size) return 0;
      out[o++] = 0;
    }
  }
  return o;
}

}  // namespace lp
