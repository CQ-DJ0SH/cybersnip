#include <initializer_list>
#include <string.h>
#include <unity.h>
#include "identity.h"
#include "protocol.h"
#include "ring_log.h"
using namespace protocol;

void setUp() {}
void tearDown() {}

static Command b(std::initializer_list<uint8_t> d, uint8_t port = PORT_COMMAND) { return parseCommand(port, d.begin(), d.size()); }

void test_commands() {
  TEST_ASSERT_EQUAL(DISCONNECT, b({1}).type);
  TEST_ASSERT_EQUAL(CONNECT, b({2}).type);
  TEST_ASSERT_EQUAL(QUERY, b({5}).type);
  TEST_ASSERT_EQUAL(SET_INTERVAL, b({4, 0, 60}).type);
  TEST_ASSERT_EQUAL(60, b({4, 0, 60}).value);
  TEST_ASSERT_EQUAL(1440, b({4, 0x05, 0xA0}).value);
  TEST_ASSERT_EQUAL(DISCONNECT_FOR, b({3, 0, 30}).type);
  TEST_ASSERT_EQUAL(30, b({3, 0, 30}).value);
  TEST_ASSERT_EQUAL(1, b({3, 0, 1}).value);
  TEST_ASSERT_EQUAL(1440, b({3, 0x05, 0xA0}).value);
}
void test_commands_invalid() {
  TEST_ASSERT_EQUAL(NONE, b({}).type);
  TEST_ASSERT_EQUAL(NONE, b({2}, 1).type);          // wrong port
  TEST_ASSERT_EQUAL(NONE, b({2, 0}).type);          // wrong length
  TEST_ASSERT_EQUAL(NONE, b({4, 0, 0}).type);       // interval 0
  TEST_ASSERT_EQUAL(NONE, b({4, 0x05, 0xA1}).type); // 1441
  TEST_ASSERT_EQUAL(NONE, b({4, 1}).type);
  TEST_ASSERT_EQUAL(NONE, b({3}).type);
  TEST_ASSERT_EQUAL(NONE, b({3, 0, 0}).type);
  TEST_ASSERT_EQUAL(NONE, b({3, 0x05, 0xA1}).type);
  TEST_ASSERT_EQUAL(NONE, b({3, 0, 30, 0}).type);
  TEST_ASSERT_EQUAL(NONE, b({0}).type);
  TEST_ASSERT_EQUAL(NONE, b({99}).type);
}
void test_status() {
  Status s = {DISCONNECTED, true, true, true, START_BUTTON, 3050, 1, 1440, 0};
  uint8_t buf[7];
  TEST_ASSERT_EQUAL(2, heartbeat(s, buf));
  TEST_ASSERT_EQUAL_HEX8(0x3E, buf[0]);
  TEST_ASSERT_EQUAL(185, buf[1]);
  TEST_ASSERT_EQUAL(7, status(s, buf));
  const uint8_t expected[7] = {0x3E, 185, 1, 0x05, 0xA0, 0, 0};
  TEST_ASSERT_EQUAL_HEX8_ARRAY(expected, buf, 7);
  s.reconnect_min = 300;
  TEST_ASSERT_EQUAL(7, status(s, buf));
  const uint8_t timed[7] = {0xBE, 185, 1, 0x05, 0xA0, 0x01, 0x2C};
  TEST_ASSERT_EQUAL_HEX8_ARRAY(timed, buf, 7);
  s.reconnect_min = 0;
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
  TEST_ASSERT_EQUAL(30, minutesLeft(1800000, 0));
  TEST_ASSERT_EQUAL(30, minutesLeft(1800000, 1));
  TEST_ASSERT_EQUAL(29, minutesLeft(1800000, 60000));
  TEST_ASSERT_EQUAL(1, minutesLeft(1800000, 1799999));
  TEST_ASSERT_EQUAL(0, minutesLeft(1800000, 1800000));
  TEST_ASSERT_EQUAL(0, minutesLeft(1800000, 4000000000u));
  TEST_ASSERT_EQUAL(1440, minutesLeft(86400000, 0));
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

// ---- Firmware update ----
#include <vector>
#include "ota.h"
#include "sha256.h"

struct FakeSlot : ota::Slot {
  uint8_t mem[4096];
  bool marked = false, failWrite = false;
  uint32_t markSize = 0, markCrc = 0;
  int erases = 0;
  bool erase(uint32_t) override { memset(mem, 0xFF, sizeof mem); marked = false; erases++; return true; }
  bool write(uint32_t o, const uint8_t *d, size_t n) override {
    if (failWrite || n % 8 || o % 8 || o + n > sizeof mem) return false;
    for (size_t i = 0; i < n; i++) if (mem[o + i] != 0xFF) return false;    // flash is written once only
    memcpy(mem + o, d, n);
    return true;
  }
  const uint8_t *data() override { return mem; }
  bool markForInstall(uint32_t size, uint32_t crc) override { marked = true; markSize = size; markCrc = crc; return true; }
};

static uint8_t otaKey[32];
static std::vector<uint8_t> otaImage(size_t n) {
  std::vector<uint8_t> v(n);
  for (size_t i = 0; i < n; i++) v[i] = (uint8_t)(i * 7 + 3);
  return v;
}
// What tools/ota_update.py does on the server
static std::vector<uint8_t> otaStart(const std::vector<uint8_t> &img, uint16_t version, uint8_t variant, uint8_t frag,
                                     const uint8_t *key = otaKey) {
  const uint32_t size = (uint32_t)img.size(), crc = ota::crc32(img.data(), img.size());
  std::vector<uint8_t> m = {1, (uint8_t)(size >> 24), (uint8_t)(size >> 16), (uint8_t)(size >> 8), (uint8_t)size,
                            (uint8_t)(crc >> 24), (uint8_t)(crc >> 16), (uint8_t)(crc >> 8), (uint8_t)crc,
                            (uint8_t)(version >> 8), (uint8_t)version, variant, frag};
  ota::Hmac mac(key, 32);
  mac.update(m.data() + 1, 12);
  mac.update(img.data(), img.size());
  uint8_t tag[32];
  mac.finish(tag);
  m.insert(m.end(), tag, tag + 16);
  return m;
}
static std::vector<uint8_t> otaData(const std::vector<uint8_t> &img, uint16_t index, uint8_t frag) {
  std::vector<uint8_t> m = {2, (uint8_t)(index >> 8), (uint8_t)index};
  const size_t from = (size_t)index * frag, to = from + frag < img.size() ? from + frag : img.size();
  m.insert(m.end(), img.begin() + from, img.begin() + to);
  return m;
}
static const ota::Config otaCfg = {4, 0, 4000, otaKey};

void test_ota_hash() {
  uint8_t out[32];
  ota::Sha256 s; s.update((const uint8_t *)"abc", 3); s.finish(out);
  const uint8_t abc[4] = {0xba, 0x78, 0x16, 0xbf};
  TEST_ASSERT_EQUAL_MEMORY(abc, out, 4); TEST_ASSERT_EQUAL_HEX8(0xad, out[31]);
  // Longer than one block, fed in pieces
  uint8_t all[32]; std::vector<uint8_t> v = otaImage(1000);
  ota::Sha256 a; a.update(v.data(), 1000); a.finish(all);
  ota::Sha256 b; for (size_t i = 0; i < 1000; i += 37) b.update(v.data() + i, i + 37 <= 1000 ? 37 : 1000 - i); b.finish(out);
  TEST_ASSERT_EQUAL_MEMORY(all, out, 32);
  ota::Hmac m((const uint8_t *)"Jefe", 4); m.update((const uint8_t *)"what do ya want for nothing?", 28); m.finish(out);   // RFC 4231
  const uint8_t jefe[4] = {0x5b, 0xdc, 0xc1, 0x46};
  TEST_ASSERT_EQUAL_MEMORY(jefe, out, 4); TEST_ASSERT_EQUAL_HEX8(0x43, out[31]);
  TEST_ASSERT_EQUAL_HEX32(0xCBF43926, ota::crc32((const uint8_t *)"123456789", 9));
}
void test_ota_transfer() {
  for (int i = 0; i < 32; i++) otaKey[i] = (uint8_t)i;
  const auto img = otaImage(100);
  const auto start = otaStart(img, 9, 0, 48);
  // Same bytes as produced by tools/ota_update.py for this image and key
  const uint8_t python[29] = {0x01, 0x00, 0x00, 0x00, 0x64, 0xaa, 0x31, 0x6b, 0x09, 0x00, 0x09, 0x00, 0x30, 0x2d, 0xae, 0x1e,
                              0xfc, 0x5e, 0x3b, 0xf8, 0xf3, 0x68, 0xeb, 0x37, 0xa2, 0x27, 0x59, 0xe4, 0x33};
  TEST_ASSERT_EQUAL(29, start.size()); TEST_ASSERT_EQUAL_MEMORY(python, start.data(), 29);

  FakeSlot f; ota::Receiver r(f, otaCfg); uint8_t rep[6];
  TEST_ASSERT_FALSE(r.handle(otaData(img, 0, 48).data(), 51));         // no transfer running
  TEST_ASSERT_TRUE(r.handle(start.data(), start.size()));
  TEST_ASSERT_EQUAL(ota::RECEIVING, r.state()); TEST_ASSERT_EQUAL(3, r.fragments());
  r.report(rep); const uint8_t first[6] = {1, 0x10, 0, 9, 0, 0}; TEST_ASSERT_EQUAL_MEMORY(first, rep, 6);
  r.handle(otaData(img, 1, 48).data(), 51); TEST_ASSERT_EQUAL(0, r.next());   // not the one asked for
  r.handle(otaData(img, 0, 48).data(), 50); TEST_ASSERT_EQUAL(0, r.next());   // wrong length
  r.handle(otaData(img, 0, 48).data(), 51); TEST_ASSERT_EQUAL(1, r.next());
  r.handle(otaData(img, 0, 48).data(), 51); TEST_ASSERT_EQUAL(1, r.next());   // repeated
  r.handle(start.data(), start.size()); TEST_ASSERT_EQUAL(1, r.next()); TEST_ASSERT_EQUAL(1, f.erases);   // START repeated
  r.handle(otaData(img, 1, 48).data(), 51);
  TEST_ASSERT_FALSE(f.marked);
  r.handle(otaData(img, 2, 48).data(), 7);                                   // last fragment: 4 bytes
  TEST_ASSERT_EQUAL(ota::READY, r.state()); TEST_ASSERT_TRUE(f.marked);
  TEST_ASSERT_EQUAL(100, f.markSize); TEST_ASSERT_EQUAL_HEX32(ota::crc32(img.data(), 100), f.markCrc);
  TEST_ASSERT_EQUAL_MEMORY(img.data(), f.mem, 100);
  r.report(rep); const uint8_t last[6] = {1, 0x20, 0, 9, 0, 3}; TEST_ASSERT_EQUAL_MEMORY(last, rep, 6);
  // A further START does not discard the accepted image
  r.handle(otaStart(otaImage(50), 10, 0, 48).data(), 29); TEST_ASSERT_EQUAL(ota::READY, r.state()); TEST_ASSERT_TRUE(f.marked);

  const ota::Mark m = ota::mark(100, 0x1234);
  TEST_ASSERT_TRUE(ota::valid(m, 100)); TEST_ASSERT_FALSE(ota::valid(m, 99));
  ota::Mark bad = m; bad.crc ^= 1; TEST_ASSERT_FALSE(ota::valid(bad, 100));
  const ota::Mark erased = {0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF}; TEST_ASSERT_FALSE(ota::valid(erased, 0xFFFFFFFF));
}
static ota::Error otaRefused(const std::vector<uint8_t> &start, const ota::Config &c = otaCfg) {
  FakeSlot f; ota::Receiver r(f, c);
  r.handle(start.data(), start.size());
  TEST_ASSERT_FALSE(f.marked);
  return r.state() == ota::FAILED ? r.error() : ota::ERR_NONE;
}
void test_ota_refused() {
  const auto img = otaImage(100);
  TEST_ASSERT_EQUAL(ota::ERR_VERSION, otaRefused(otaStart(img, 4, 0, 48)));      // same version
  TEST_ASSERT_EQUAL(ota::ERR_VERSION, otaRefused(otaStart(img, 3, 0, 48)));      // older
  TEST_ASSERT_EQUAL(ota::ERR_VARIANT, otaRefused(otaStart(img, 9, 1, 48)));
  TEST_ASSERT_EQUAL(ota::ERR_TOO_LARGE, otaRefused(otaStart(otaImage(4001), 9, 0, 48)));
  TEST_ASSERT_EQUAL(ota::ERR_FORMAT, otaRefused(otaStart(img, 9, 0, 50)));
  TEST_ASSERT_EQUAL(ota::ERR_FORMAT, otaRefused(otaStart(img, 9, 0, 248)));
  const uint8_t zero[32] = {0}; const ota::Config off = {4, 0, 4000, zero};
  TEST_ASSERT_EQUAL(ota::ERR_SIGNATURE, otaRefused(otaStart(img, 9, 0, 48, zero), off));   // no key set
  auto shortStart = otaStart(img, 9, 0, 48); shortStart.pop_back();
  { FakeSlot f; ota::Receiver r(f, otaCfg); TEST_ASSERT_FALSE(r.handle(shortStart.data(), shortStart.size())); TEST_ASSERT_EQUAL(ota::IDLE, r.state()); }

  // Complete transfers that must not be installed
  auto run = [&](std::vector<uint8_t> start, std::vector<uint8_t> sent, bool failWrite = false) {
    FakeSlot f; ota::Receiver r(f, otaCfg);
    r.handle(start.data(), start.size());
    f.failWrite = failWrite;
    for (uint16_t i = 0; r.state() == ota::RECEIVING && i < r.fragments(); i++) { auto d = otaData(sent, i, 48); r.handle(d.data(), d.size()); }
    TEST_ASSERT_FALSE(f.marked); TEST_ASSERT_EQUAL(ota::FAILED, r.state());
    return r.error();
  };
  auto changed = img; changed[60] ^= 1;
  TEST_ASSERT_EQUAL(ota::ERR_CHECKSUM, run(otaStart(img, 9, 0, 48), changed));
  uint8_t other[32]; memcpy(other, otaKey, 32); other[5] ^= 1;
  TEST_ASSERT_EQUAL(ota::ERR_SIGNATURE, run(otaStart(img, 9, 0, 48, other), img));          // key of another device
  auto tampered = otaStart(img, 9, 0, 48); tampered[10] = 10;                           // version changed afterwards
  TEST_ASSERT_EQUAL(ota::ERR_SIGNATURE, run(tampered, img));
  auto tag = otaStart(img, 9, 0, 48); tag[28] ^= 1;
  TEST_ASSERT_EQUAL(ota::ERR_SIGNATURE, run(tag, img));
  TEST_ASSERT_EQUAL(ota::ERR_WRITE, run(otaStart(img, 9, 0, 48), img, true));
}
void test_ota_limits() {
  const auto img = otaImage(100); const auto start = otaStart(img, 9, 0, 48);
  { // The server stops answering
    FakeSlot f; ota::Receiver r(f, otaCfg); r.handle(start.data(), start.size());
    for (uint32_t i = 1; i < ota::STALL_LIMIT; i++) r.reported(false);
    TEST_ASSERT_EQUAL(ota::RECEIVING, r.state());
    r.reported(true); for (uint32_t i = 1; i < ota::STALL_LIMIT; i++) r.reported(false);
    TEST_ASSERT_EQUAL(ota::RECEIVING, r.state());
    r.reported(false); TEST_ASSERT_EQUAL(ota::FAILED, r.state()); TEST_ASSERT_EQUAL(ota::ERR_TIMEOUT, r.error());
    r.handle(start.data(), start.size()); TEST_ASSERT_EQUAL(ota::RECEIVING, r.state());   // can be started again
    const uint8_t abort[1] = {3}; TEST_ASSERT_TRUE(r.handle(abort, 1)); TEST_ASSERT_EQUAL(ota::ERR_ABORTED, r.error());
  }
  { // Many transfers in a row must not wear out the flash
    FakeSlot f; ota::Receiver r(f, otaCfg);
    for (uint16_t v = 0; v < 40; v++) { const auto s = otaStart(img, 100 + v, 0, 48); r.handle(s.data(), s.size()); }
    TEST_ASSERT_EQUAL(ota::START_LIMIT, f.erases); TEST_ASSERT_EQUAL(ota::ERR_TOO_MANY, r.error());
  }
  { // Larger image, other fragment size
    const auto big = otaImage(3999); const auto s = otaStart(big, 5, 0, 200);
    FakeSlot f; ota::Receiver r(f, otaCfg); r.handle(s.data(), s.size());
    TEST_ASSERT_EQUAL(20, r.fragments());
    for (uint16_t i = 0; i < 20; i++) { auto d = otaData(big, i, 200); r.handle(d.data(), d.size()); }
    TEST_ASSERT_EQUAL(ota::READY, r.state()); TEST_ASSERT_EQUAL_MEMORY(big.data(), f.mem, 3999);
  }
}

void test_identity() {
  // Record as written by tools/series_flash.py (DevEUI 0080E11500ABCDEF, JoinEUI 1, AppKey 10..1F)
  uint8_t page[identity::LENGTH] = {0x43, 0x53, 0x49, 0x44, 0x01, 0x00, 0x00, 0x00, 0x00, 0x80, 0xe1, 0x15, 0x00, 0xab, 0xcd, 0xef, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x1b, 0x1c, 0x1d, 0x1e, 0x1f, 0x68, 0xc8, 0x1e, 0x7f, 0x00, 0x00, 0x00, 0x00};
  identity::Identity id;
  TEST_ASSERT_TRUE(identity::read(page, id));
  TEST_ASSERT_EQUAL_HEX64(0x0080E11500ABCDEFULL, id.devEui);
  TEST_ASSERT_EQUAL_HEX64(1, id.joinEui);
  for (int i = 0; i < 16; i++) TEST_ASSERT_EQUAL_HEX8(0x10 + i, id.appKey[i]);
  page[30] ^= 1;                                  // one bit of the key damaged
  TEST_ASSERT_FALSE(identity::read(page, id));
  page[30] ^= 1; page[4] = 2;                     // unknown format
  TEST_ASSERT_FALSE(identity::read(page, id));
  uint8_t empty[identity::LENGTH]; memset(empty, 0xFF, sizeof empty);   // erased flash
  TEST_ASSERT_FALSE(identity::read(empty, id));
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_commands); RUN_TEST(test_commands_invalid); RUN_TEST(test_status);
  RUN_TEST(test_start_state); RUN_TEST(test_timing); RUN_TEST(test_storage); RUN_TEST(test_storage_power_failure);
  RUN_TEST(test_ota_hash); RUN_TEST(test_ota_transfer); RUN_TEST(test_ota_refused); RUN_TEST(test_ota_limits);
  RUN_TEST(test_identity);
  return UNITY_END();
}
