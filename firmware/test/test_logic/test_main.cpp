#include <initializer_list>
#include <string.h>
#include <unity.h>
#include "protocol.h"
#include "ring_log.h"
using namespace protocol;

void setUp() {}
void tearDown() {}

static Command b(std::initializer_list<uint8_t> d, uint8_t port = PORT_COMMAND) { return parseCommand(port, d.begin(), d.size()); }

void test_commands() {
  TEST_ASSERT_EQUAL(DISCONNECT, b({1}).type);
  TEST_ASSERT_EQUAL(CONNECT, b({2}).type);
  TEST_ASSERT_EQUAL(QUERY, b({4}).type);
  TEST_ASSERT_EQUAL(SET_INTERVAL, b({3, 0, 60}).type);
  TEST_ASSERT_EQUAL(60, b({3, 0, 60}).value);
  TEST_ASSERT_EQUAL(1440, b({3, 0x05, 0xA0}).value);
}
void test_commands_invalid() {
  TEST_ASSERT_EQUAL(NONE, b({}).type);
  TEST_ASSERT_EQUAL(NONE, b({2}, 1).type);          // wrong port
  TEST_ASSERT_EQUAL(NONE, b({2, 0}).type);          // wrong length
  TEST_ASSERT_EQUAL(NONE, b({3, 0, 0}).type);       // interval 0
  TEST_ASSERT_EQUAL(NONE, b({3, 0x05, 0xA1}).type); // 1441
  TEST_ASSERT_EQUAL(NONE, b({3, 1}).type);
  TEST_ASSERT_EQUAL(NONE, b({0}).type);
  TEST_ASSERT_EQUAL(NONE, b({99}).type);
}
void test_status() {
  Status s = {DISCONNECTED, true, true, true, START_BUTTON, 3050, 1, 1440};
  uint8_t buf[5];
  TEST_ASSERT_EQUAL(2, heartbeat(s, buf));
  TEST_ASSERT_EQUAL_HEX8(0x3E, buf[0]);
  TEST_ASSERT_EQUAL(185, buf[1]);
  TEST_ASSERT_EQUAL(5, status(s, buf));
  const uint8_t expected[5] = {0x3E, 185, 1, 0x05, 0xA0};
  TEST_ASSERT_EQUAL_HEX8_ARRAY(expected, buf, 5);
  s.battery_mV = 0;    heartbeat(s, buf); TEST_ASSERT_EQUAL(0, buf[1]);
  s.battery_mV = 5000; heartbeat(s, buf); TEST_ASSERT_EQUAL(255, buf[1]);
}
void test_start_state() {
  TEST_ASSERT_EQUAL(DISCONNECTED, startState(START_FAULT, DISCONNECTED, false));
  TEST_ASSERT_EQUAL(CONNECTED, startState(START_FAULT, DISCONNECTED, true));
  TEST_ASSERT_EQUAL(CONNECTED, startState(START_FAULT, CONNECTED, false));
  TEST_ASSERT_EQUAL(CONNECTED, startState(START_FAULT, UNKNOWN, false));
  for (StartReason g : {START_OTHER, START_BUTTON, START_POWER})
    TEST_ASSERT_EQUAL(CONNECTED, startState(g, DISCONNECTED, false));
}
void test_timing() {
  TEST_ASSERT_EQUAL(60, joinPause_s(1));
  TEST_ASSERT_EQUAL(120, joinPause_s(2));
  TEST_ASSERT_EQUAL(1920, joinPause_s(6));
  TEST_ASSERT_EQUAL(3600, joinPause_s(7));
  TEST_ASSERT_EQUAL(3600, joinPause_s(4000000000u));
  for (uint32_t z = 0; z < 4000000000u; z += 99999989u) {
    uint32_t p = pause_ms(15, z);
    TEST_ASSERT_TRUE(p >= 855000 && p <= 945000);
    p = pause_ms(1440, z);
    TEST_ASSERT_TRUE(p >= 82080000 && p <= 90720000);
  }
  TEST_ASSERT_EQUAL(LINK_OK, linkAction(0));
  TEST_ASSERT_EQUAL(CHECK_LINK, linkAction(24));
  TEST_ASSERT_EQUAL(LINK_OK, linkAction(25));
  TEST_ASSERT_EQUAL(REJOIN, linkAction(48));
}

// Simulated flash: writes only to erased cells, power failure possible after n bytes
struct FakeFlash : FlashAccess {
  uint8_t m[4096]; long budget = -1; int erases[2] = {0, 0};
  FakeFlash() { memset(m, 0xFF, sizeof m); }
  const uint8_t *address(uint32_t o) override { return m + o; }
  bool erase(uint8_t s) override {
    if (budget == 0) return false;
    erases[s]++; memset(m + s * 2048, 0xFF, 2048); return true;
  }
  bool write(uint32_t o, const uint8_t *d, size_t n) override {
    for (size_t i = 0; i < n; i++) {
      if (budget == 0) return false;
      if (budget > 0) budget--;
      TEST_ASSERT_EQUAL_HEX8(0xFF, m[o + i]);
      m[o + i] = d[i];
    }
    return true;
  }
};
static void fill(uint8_t *d, uint32_t v) { memset(d, 0, RingLog::DATA); memcpy(d, &v, 4); }
static uint32_t value(const uint8_t *d) { uint32_t v; memcpy(&v, d, 4); return v; }

void test_storage() {
  FakeFlash f; RingLog r(f); uint8_t d[RingLog::DATA];
  TEST_ASSERT_FALSE(r.read(d));
  for (uint32_t i = 1; i <= 1000; i++) {
    fill(d, i); TEST_ASSERT_TRUE(r.store(d));
    memset(d, 0, sizeof d); TEST_ASSERT_TRUE(r.read(d)); TEST_ASSERT_EQUAL(i, value(d));
  }
  TEST_ASSERT_TRUE(f.erases[0] + f.erases[1] < 1000 / 30);
}
void test_storage_power_failure() {
  for (uint32_t count = 1; count <= 130; count++)
    for (long byte = 0; byte < 64; byte += 7) {
      FakeFlash f; RingLog r(f); uint8_t d[RingLog::DATA];
      for (uint32_t i = 1; i <= count; i++) { fill(d, i); r.store(d); }
      f.budget = byte; fill(d, count + 1); TEST_ASSERT_FALSE(r.store(d));
      f.budget = -1;
      TEST_ASSERT_TRUE(r.read(d)); TEST_ASSERT_EQUAL(count, value(d));   // the old record is kept
      fill(d, count + 2); TEST_ASSERT_TRUE(r.store(d));
      TEST_ASSERT_TRUE(r.read(d)); TEST_ASSERT_EQUAL(count + 2, value(d));
    }
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_commands); RUN_TEST(test_commands_invalid); RUN_TEST(test_status);
  RUN_TEST(test_start_state); RUN_TEST(test_timing); RUN_TEST(test_storage); RUN_TEST(test_storage_power_failure);
  return UNITY_END();
}
