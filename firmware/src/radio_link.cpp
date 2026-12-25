#include "radio_link.h"
#include <RadioLib.h>
#include "pins.h"
#include "deep_sleep.h"
#include "identity.h"
#include "layout.h"
#include "storage.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "include/secrets.h is missing: run python3 tools/generate_keys.py"
#endif

// The Wio-E5 transmits only via the high-power output. Its default setting is designed for 22 dBm
// and inefficient at 14 to 16 dBm. Values from RadioLib (SX1262.cpp, MIT license),
// measured there for the SX1262; power and current on the Wio-E5 still have to be measured.
struct PaSetting { uint8_t duty, hpMax; int8_t power; };
static const PaSetting PA_EFFICIENT[] = {  // 0 to 16 dBm
  {2, 1, 11}, {1, 1, 14}, {2, 1, 14}, {1, 1, 20}, {1, 1, 22}, {2, 2, 11}, {3, 1, 21}, {1, 2, 17}, {4, 2, 13},
  {1, 2, 20}, {1, 2, 22}, {2, 2, 21}, {3, 2, 21}, {1, 4, 19}, {1, 4, 20}, {3, 3, 20}, {2, 5, 19}};

class RadioE5 : public STM32WLx {
 public:
  using STM32WLx::STM32WLx;
  using STM32WLx::sleep;
  using STM32WLx::standby;
  bool asleep = false;
  int16_t sleep() override { asleep = true; return STM32WLx::sleep(); }
  int16_t standby() override { asleep = false; return STM32WLx::standby(); }
  int16_t standby(uint8_t m) override { asleep = false; return STM32WLx::standby(m); }
  int16_t setOutputPower(int8_t p) override {
    int16_t s = STM32WLx::setOutputPower(p);
    if (s != RADIOLIB_ERR_NONE || p < 0 || p >= (int8_t)(sizeof PA_EFFICIENT / sizeof *PA_EFFICIENT)) return s;
    const PaSetting &e = PA_EFFICIENT[p];
    s = setPaConfig(e.duty, 0x00, e.hpMax);
    return s != RADIOLIB_ERR_NONE ? s : setTxParams(e.power, RADIOLIB_SX126X_PA_RAMP_200U);
  }
};

static RadioE5 radio(new STM32WLx_Module());
static LoRaWANNode node(&radio, &EU868);
static uint32_t unanswered = 0;
static bool c = false;

static const uint32_t rfSwitchPins[] = {PIN_RF_1, PIN_RF_2, RADIOLIB_NC, RADIOLIB_NC, RADIOLIB_NC};
static const Module::RfSwitchMode_t rfSwitch[] = {
  {STM32WLx::MODE_IDLE, {LOW, LOW}},
  {STM32WLx::MODE_RX, {HIGH, LOW}},
  {STM32WLx::MODE_TX_HP, {LOW, HIGH}},
  END_OF_MODE_TABLE,
};

static uint64_t chipEui() {
  return ((uint64_t)LL_FLASH_GetSTCompanyID() << 40) | ((uint64_t)(LL_FLASH_GetDeviceID() & 0xFF) << 32) |
         LL_FLASH_GetUDN();
}

namespace radio_link {

bool begin() {
  radio.setRfSwitchTable(rfSwitchPins, rfSwitch);
  radio.tcxoVoltage = RadioLibTCXOVoltage_t::Voltage1V7;
  ConfigLoRa_t cfg;
  cfg.frequency = RADIOLIB_UNIT_MEGA(868);
  int16_t s = radio.begin(cfg);
#ifdef CS_DEBUG
  Serial.printf("Radio: %d\n", s);
#endif
  if (s != RADIOLIB_ERR_NONE) return false;
  srand((unsigned)radio.random(0x7FFFFFFF));

  // Devices from series production carry their keys in the identity page; without it the
  // values compiled in from secrets.h apply (single devices, development).
  static identity::Identity id;
  const bool own = identity::read((const uint8_t *)IDENTITY_ADDRESS, id);
  if (!own) {
    id.devEui = DEV_EUI;
    id.joinEui = JOIN_EUI;
    memcpy(id.appKey, APP_KEY, sizeof id.appKey);
  }
  const uint64_t eui = id.devEui ? id.devEui : chipEui();
#ifdef CS_DEBUG
  Serial.printf("DevEUI %08lX%08lX (%s)\n", (uint32_t)(eui >> 32), (uint32_t)eui, own ? "identity page" : "secrets.h");
#endif
  // RAM is retained during sleep, so the session is not written to flash.
  // Flash only holds what LoRaWAN 1.0.4 requires to survive a restart.
  node.setCallbackRestorePersistence(storage::readLorawan);
  node.setCallbackStorePersistence(storage::writeLorawan);
  node.setSleepFunction([](RadioLibTime_t ms) { deep_sleep::sleepFor(ms, !radio.asleep); });
  s = node.beginOTAA(id.joinEui, eui, nullptr, id.appKey);
  if (s != RADIOLIB_ERR_NONE) return false;
  node.loadBuffers();                  // empty on first start
  node.setADR(true);                   // the network selects the most economical data rate
  node.setDutyCycle(true);
  return true;
}

bool join() {
  const int16_t s = node.activateOTAA();
  (void)s;
#ifdef CS_DEBUG
  Serial.printf("Join: %d\n", s);
#endif
  c = false;
  if (!node.isActivated()) return false;
  unanswered = 0;
  return true;
}

bool joined() { return node.isActivated(); }
void leave() { node.clearSession(); c = false; }
void classC(bool on) {
  if (on != c && node.setClass(on ? RADIOLIB_LORAWAN_CLASS_C : RADIOLIB_LORAWAN_CLASS_A) == RADIOLIB_ERR_NONE) c = on;
}
bool isClassC() { return c; }

bool send(uint8_t port, const uint8_t *d, size_t n, bool checkLink, Reception &e) {
  e = {};
  if (checkLink) node.sendMacCommandReq(RADIOLIB_LORAWAN_MAC_LINK_CHECK);
  LoRaWANEvent_t up = {}, down = {};
  int16_t s = node.sendReceive(d, n, port, e.data, &e.length, false, &up, &down);
#ifdef CS_DEBUG
  Serial.printf("Uplink port %u: %d, DR%u, %d dBm, %lu ms, unanswered %lu\n", port, s, up.datarate, up.power,
                (uint32_t)node.getLastToA(), unanswered);
#endif
  if (s > 0) {
    unanswered = 0;
    e.received = e.length > 0;
    e.more = down.frmPending;
    e.port = down.fPort;
  } else {
    unanswered++;
  }
  return s >= 0;
}

bool readClassC(Reception &e) {
  e = {};
  LoRaWANEvent_t down = {};
  if (node.getDownlinkClassC(e.data, &e.length, &down) <= 0) return false;
  unanswered = 0;
  e.received = e.length > 0;
  e.port = down.fPort;
  return e.received;
}

uint32_t lockout_ms() { return node.timeUntilUplink(); }
uint32_t silent() { return unanswered; }
void sleep() { radio.sleep(); }

}
