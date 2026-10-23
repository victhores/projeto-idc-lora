// Testes do protocolo no PC: pio test -e native
// O vetor de teste e o mesmo de gateway/lora-bridge/tests/test_protocol.py.

#include <string.h>
#include <unity.h>

#include "lora_protocol.h"

static const uint8_t kTelemetryFrame[] = {0x42, 0x13, 0x03, 0x00, 0x32, 0x07, 0x00,
                                          0x0a, 0x05, 0x01, 0x56, 0x13, 0x78, 0x00,
                                          0x80, 0x51, 0x01, 0x00, 0xfe, 0xae};

void setUp() {}
void tearDown() {}

static void test_crc16_check_value() {
  const char* s = "123456789";
  TEST_ASSERT_EQUAL_HEX16(0x29B1, lp::crc16(reinterpret_cast<const uint8_t*>(s), 9));
}

static void test_encode_matches_python() {
  lp::Frame f;
  f.net_id = 0x42;
  f.type = lp::MsgType::Telemetry;
  f.src = 3;
  f.dst = lp::ADDR_GATEWAY;
  f.seq = 1842;
  const int16_t ai[2] = {4950, 120};
  f.len = lp::encode_telemetry(0b0101, 0b01, ai, 2, 86400, f.payload, sizeof(f.payload));

  uint8_t buf[lp::MAX_FRAME];
  const size_t n = lp::encode(f, buf, sizeof(buf));
  TEST_ASSERT_EQUAL(sizeof(kTelemetryFrame), n);
  TEST_ASSERT_EQUAL_HEX8_ARRAY(kTelemetryFrame, buf, n);
}

static void test_decode_roundtrip() {
  lp::Frame f;
  TEST_ASSERT_EQUAL(lp::Status::Ok, lp::decode(kTelemetryFrame, sizeof(kTelemetryFrame), f));
  TEST_ASSERT_EQUAL(3, f.src);
  TEST_ASSERT_EQUAL(1842, f.seq);
  TEST_ASSERT_TRUE(f.type == lp::MsgType::Telemetry);
  TEST_ASSERT_EQUAL(10, f.len);
}

static void test_decode_rejects_bad_crc() {
  uint8_t buf[sizeof(kTelemetryFrame)];
  memcpy(buf, kTelemetryFrame, sizeof(buf));
  buf[10] ^= 0xFF;
  lp::Frame f;
  TEST_ASSERT_EQUAL(lp::Status::BadCrc, lp::decode(buf, sizeof(buf), f));
}

static void test_cobs_roundtrip() {
  const uint8_t data[] = {0x00, 0x11, 0x00, 0x00, 0x22, 0x33, 0x00};
  uint8_t enc[16], dec[16];
  const size_t ne = lp::cobs_encode(data, sizeof(data), enc, sizeof(enc));
  TEST_ASSERT_TRUE(ne > 0);
  TEST_ASSERT_NULL(memchr(enc, 0, ne));
  const size_t nd = lp::cobs_decode(enc, ne, dec, sizeof(dec));
  TEST_ASSERT_EQUAL(sizeof(data), nd);
  TEST_ASSERT_EQUAL_HEX8_ARRAY(data, dec, nd);
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_crc16_check_value);
  RUN_TEST(test_encode_matches_python);
  RUN_TEST(test_decode_roundtrip);
  RUN_TEST(test_decode_rejects_bad_crc);
  RUN_TEST(test_cobs_roundtrip);
  return UNITY_END();
}
