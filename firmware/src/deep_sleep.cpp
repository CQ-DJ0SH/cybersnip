#include "deep_sleep.h"
#include <IWatchdog.h>
#include <SubGhz.h>
#include "stm32wlxx_ll_exti.h"

extern "C" __IO uint32_t uwTick;
extern "C" void SystemClock_Config(void);

static RTC_HandleTypeDef rtc;
static volatile bool alarmFired = false;

static constexpr uint32_t TICKS_PER_S = 4096;             // 32768 Hz / 8
static constexpr uint32_t MARKER = 0xC5A11E57;

extern "C" void RTC_Alarm_IRQHandler(void) { HAL_RTC_AlarmIRQHandler(&rtc); }
extern "C" void HAL_RTC_AlarmAEventCallback(RTC_HandleTypeDef *) { alarmFired = true; }

// 32-bit RTC counter, counts down and keeps running in Stop mode
static uint32_t counter() {
  uint32_t a, b = RTC->SSR;
  do { a = b; b = RTC->SSR; } while (a != b);
  return b;
}

namespace deep_sleep {

void begin() {
  HAL_PWR_EnableBkUpAccess();
  RCC_PeriphCLKInitTypeDef clk = {};
  clk.PeriphClockSelection = RCC_PERIPHCLK_RTC;
  clk.RTCClockSelection = RCC_RTCCLKSOURCE_LSE;    // 32.768 kHz crystal in the module
  if (HAL_RCCEx_PeriphCLKConfig(&clk) != HAL_OK) Error_Handler();
  __HAL_RCC_RTC_ENABLE();
  __HAL_RCC_RTCAPB_CLK_ENABLE();

  // Settings of a previous firmware (e.g. the factory firmware) survive flashing.
  // HAL_RTC_Init() would keep them, so reset the backup domain in that case.
  const bool binary = (RTC->ICSR & RTC_ICSR_BIN) == RTC_BINARY_ONLY;
  if ((RTC->ICSR & RTC_ICSR_INITS) || (RTC->ICSR & RTC_ICSR_BIN && !binary) ||
      (binary && (RTC->PRER >> RTC_PRER_PREDIV_A_Pos) != 32768 / TICKS_PER_S - 1)) {
    __HAL_RCC_BACKUPRESET_FORCE();
    __HAL_RCC_BACKUPRESET_RELEASE();
    SystemClock_Config();              // restarts the crystal
    if (HAL_RCCEx_PeriphCLKConfig(&clk) != HAL_OK) Error_Handler();
    __HAL_RCC_RTC_ENABLE();
  }

  rtc.Instance = RTC;
  rtc.Init.HourFormat = RTC_HOURFORMAT_24;
  rtc.Init.AsynchPrediv = 32768 / TICKS_PER_S - 1;
  rtc.Init.SynchPrediv = 0x7FFF;
  rtc.Init.OutPut = RTC_OUTPUT_DISABLE;
  rtc.Init.OutPutRemap = RTC_OUTPUT_REMAP_NONE;
  rtc.Init.OutPutPolarity = RTC_OUTPUT_POLARITY_HIGH;
  rtc.Init.OutPutType = RTC_OUTPUT_TYPE_OPENDRAIN;
  rtc.Init.OutPutPullUp = RTC_OUTPUT_PULLUP_NONE;
  rtc.Init.BinMode = RTC_BINARY_ONLY;
  if (HAL_RTC_Init(&rtc) != HAL_OK) Error_Handler();
  HAL_RTCEx_EnableBypassShadow(&rtc);
  HAL_NVIC_SetPriority(RTC_Alarm_IRQn, 5, 0);
  HAL_NVIC_EnableIRQ(RTC_Alarm_IRQn);

  LL_EXTI_EnableIT_32_63(LL_EXTI_LINE_44);         // allow the radio to wake the CPU from Stop 2
#ifndef CS_DEBUG
  // A previously attached debugger may leave the clocks enabled in Stop mode
  HAL_DBGMCU_DisableDBGStopMode();
  HAL_DBGMCU_DisableDBGSleepMode();
  HAL_DBGMCU_DisableDBGStandbyMode();
#endif
}

void sleepFor(uint32_t ms, bool wakeOnRadio, volatile bool *abort) {
  const uint32_t msStart = uwTick;
  const uint32_t start = counter();
  const uint32_t target = (uint32_t)((uint64_t)ms * TICKS_PER_S / 1000);
  auto elapsed = [&] { return start - counter(); };

#ifdef CS_DEBUG
  Serial.flush();
#endif
  if (IWatchdog.isEnabled()) IWatchdog.reload();

  if (target > 16) {
    RTC_AlarmTypeDef a = {};
    a.Alarm = RTC_ALARM_A;
    a.AlarmTime.SubSeconds = start - target;
    a.AlarmMask = RTC_ALARMMASK_NONE;
    a.AlarmSubSecondMask = RTC_ALARMSUBSECONDBINMASK_NONE;
    a.BinaryAutoClr = RTC_ALARMSUBSECONDBIN_AUTOCLR_NO;
    alarmFired = false;
    if (HAL_RTC_SetAlarm_IT(&rtc, &a, RTC_FORMAT_BIN) == HAL_OK) {
      HAL_SuspendTick();
      for (;;) {
        // Check and fall asleep with interrupts disabled so that no wake-up signal is lost:
        // WFI also ends on a pending interrupt that has not been handled yet.
        __disable_irq();
        bool done = alarmFired || (abort && *abort) || (wakeOnRadio && SubGhz.isInterruptPending()) ||
                    elapsed() + 8 >= target;
        if (!done) {
          HAL_PWREx_EnterSTOP2Mode(PWR_STOPENTRY_WFI);
          if (__HAL_RCC_GET_SYSCLK_SOURCE() != RCC_SYSCLKSOURCE_STATUS_MSI ||
              __HAL_RCC_GET_MSI_RANGE() != RCC_MSIRANGE_11) {
            SystemClock_Config();
            HAL_SuspendTick();
          }
          done = wakeOnRadio && SubGhz.isInterruptPending();
        }
        __enable_irq();
        __ISB();
        if (done) break;
      }
      HAL_RTC_DeactivateAlarm(&rtc, RTC_ALARM_A);
      HAL_ResumeTick();
    }
  }
  // Wait out the remainder (a few milliseconds at most) unless there was a wake-up signal
  const bool early = (abort && *abort) || (wakeOnRadio && elapsed() + 16 < target);
  while (!early && elapsed() < target) {}
  uwTick = msStart + (uint32_t)((uint64_t)elapsed() * 1000 / TICKS_PER_S);
  if (IWatchdog.isEnabled()) IWatchdog.reload();
}

void idleFor(uint32_t ms) {
  const uint32_t t = millis();
  while (millis() - t < ms) HAL_PWR_EnterSLEEPMode(PWR_MAINREGULATOR_ON, PWR_SLEEPENTRY_WFI);
}

void setMarker(bool on) { TAMP->BKP0R = on ? MARKER : 0; }
bool marker() { return TAMP->BKP0R == MARKER; }
void saveState(uint8_t z) { TAMP->BKP1R = (MARKER & 0xFFFFFF00) | z; }
uint8_t savedState() {
  const uint32_t w = TAMP->BKP1R;
  return (w & 0xFFFFFF00) == (MARKER & 0xFFFFFF00) ? (uint8_t)w : 0;
}
void setKeepState(bool on) { TAMP->BKP3R = on ? MARKER : 0; }
bool keepState() { return TAMP->BKP3R == MARKER; }
void saveReconnect(uint16_t minutes) { TAMP->BKP2R = (MARKER & 0xFFFF0000) | minutes; }
uint16_t savedReconnect() {
  const uint32_t w = TAMP->BKP2R;
  return (w & 0xFFFF0000) == (MARKER & 0xFFFF0000) ? (uint16_t)w : 0;
}

}
