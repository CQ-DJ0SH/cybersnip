# cybersnip firmware

Firmware for the Wio-E5 (STM32WLE5JC), a PlatformIO project for VSCodium.
Status: compiles, logic tested, **not yet run on real hardware**.

## Setup

1. Open the `firmware` folder in VSCodium (extension "PlatformIO IDE").
2. Run `python3 tools/generate_keys.py` to create `include/secrets.h` with a random AppKey and a random update key.
   Existing keys are not overwritten; a file from an earlier version only gets the update key added.
   A single device uses the AppKey from this file. Devices from series production get their own AppKey in a flash
   page outside the firmware (see [Series production](#series-production)); the update key is the same for a series.
   Never publish this file.
3. During the first build, PlatformIO downloads the compiler and libraries (about 2 GB).

| Environment | Purpose |
|---|---|
| `battery` | battery version Rev. 1.0, lowest consumption |
| `battery_debug` | as above, with messages via UART (J3, 115200 baud) |
| `universal` | Rev. 2.0 draft with PoE detection |
| `bootloader` | starts the firmware and installs images received over LoRaWAN |
| `test` | logic tests on the computer: `pio test -e test` |

## First flash (ST-LINK on J3)

The module ships with AT firmware and read protection. Using STM32CubeProgrammer, remove the read protection once
(RDP to AA, **permanently erases the factory firmware**), then make the watchdog pause during sleep:

    STM32_Programmer_CLI -c port=SWD mode=UR -ob RDP=0xAA
    STM32_Programmer_CLI -c port=SWD mode=UR -ob IWDG_STOP=0

Without the second setting the firmware leaves the watchdog off, because it would otherwise have to wake the device constantly.

Then flash the bootloader once and the firmware after it:

    pio run -e bootloader -t upload
    pio run -e battery -t upload

The firmware no longer starts at the beginning of the flash (layout in `include/layout.h`), so it does not run without
the bootloader. A device flashed with an earlier version needs both steps again.
Turn the read protection back on before use; otherwise the AppKey can be read out via J3.

## Series production

`tools/series_flash.py` programs many boards one after the other with one firmware image. It drives
`STM32_Programmer_CLI` (STM32CubeProgrammer 2.13 or newer) and was written for the STLINK-V3PWR, which can also supply the board.
Status: the sequence is tested on the computer against stand-ins for the programmer and for the power port of the
probe, **not yet with a probe and a board**. Program the first boards one at a time and check them before running a series.

    python3 tools/series_flash.py check
    python3 tools/series_flash.py run --power

Wiring of the STLINK-V3PWR (from the ST manuals UM3097 and UM3291, not yet tried here):

- SWDIO, SWCLK, GND and **NRST**: the tool connects under reset, which needs the reset line.
- **T_VCC** of the debug connector to the supply of the board. It is an input; without it the probe finds no chip.
- With `--power`: output OUT to the supply of the board. The output is off after the probe is plugged in; the tool
  sets the voltage and switches it through the second serial port of the probe.
- The USB port has to deliver at least 1.5 A (USB LED of the probe green, not orange), otherwise the output stays off.
- OUT delivers 500 mA and switches off above 550 mA for more than 1 ms; it then needs to be unplugged. Whether the relay
  pulses of the board stay below that has not been measured.

For every board the tool removes the read protection of the factory module (this erases the factory firmware), reads
the unique number of the chip (the DevEUI), creates an AppKey, sets `IWDG_STOP=0`, writes bootloader, firmware and
identity page in one pass with verification, turns the read protection on and restarts the device. It then asks whether
the self-test was seen.

In a terminal, `run` opens a full-screen display (curses), first with the settings: number of boards in the series,
number of the first board, firmware build, JoinEUI, AppKey (random for each board, or one fixed key), update key,
supply and voltage, read protection, self-test question. Arrow keys select, Enter edits, S starts, Q quits.
Below the fields the screen shows whether the ST-LINK and, with the supply from the probe, its power port were found
(green or red); R looks again. During the series a line under the title shows the serial number and firmware of the
probe, the state of its output, the board voltage it measured and what it is doing.
The options below preset these fields. A changed update key is written to `include/secrets.h` (the file before the
change is kept in `production/`) and the firmware is rebuilt with it; boards made with another update key reject
updates signed with the new one.

During the series the display shows the progress, the steps of the board in work, its number, DevEUI and AppKey, a
green PASS or red FAILED bar and the last boards. Enter continues, N marks a self-test that was not seen, Q quits,
Ctrl-C stops after the board in work. The window needs at least 78 x 22 characters. The keys are visible on this
screen: mind who can see it.

| Option | Meaning |
|---|---|
| `--power` | the probe supplies the board and switches it on and off; without it, supply the board yourself |
| `--volt`, `--power-port` | supply voltage from the probe (1.6 to 3.6 V, default 3.3) and the serial port of its power interface (default: found by itself) |
| `--app-key` | the same AppKey for all boards instead of a random one for each |
| `--variant universal` | flash the build for the universal board |
| `--build` | build bootloader and firmware first |
| `--join-eui` | JoinEUI written to the devices (default 0) |
| `--count n` | stop after n boards |
| `--target n` | number of boards in the series (default 150); the run ends when that many are finished |
| `--plain` | line-by-line output without the settings screen (also used on Windows, where Python has no curses; `--power` then needs the package `pyserial`) |
| `--no-lock` | leave the read protection off (only for tests) |
| `--no-confirm` | do not ask for the self-test |
| `--probe`, `--freq`, `--mode` | serial number of the probe, SWD clock in kHz, connection mode (default: under reset) |

The identity page (2 KB at `0x08021000`, format in `lib/identity/identity.h`) holds DevEUI, JoinEUI and AppKey. It lies
behind the firmware and is not touched by an update over LoRaWAN. A device without it uses the values from `secrets.h`.

The device list `production/devices.csv` records number, DevEUI, AppKey, firmware and result of every board. It is
written before the key goes into a chip, is readable only by its owner and is not part of the repository.
**Keep it secret and back it up:** it is the only copy of the AppKeys. A board that is programmed again keeps its number
and its AppKey. `python3 tools/series_flash.py list` shows the list without keys.

    python3 tools/series_flash.py register --url https://<server> --p12 <admin certificate>.p12 --level 1

enters the finished devices on the cybersnip server, which creates them in ChirpStack with their AppKey. They are added
to the given level without a group and named `cybersnip <number>`. The password of the certificate is asked for
(needs the Python package `cryptography`). This path has only been tried against a stand-in for the server.

## LoRaWAN server

OTAA, LoRaWAN 1.0.4, EU868. DevEUI: taken from the chip, printed by `battery_debug` and listed by the series tool. JoinEUI: 0.
Class A; Class C for the PoE assembly. Decoder for ChirpStack and The Things Stack: `tools/decoder.js`.

| Port | Direction | Contents |
|---|---|---|
| 1 | uplink | heartbeat, 2 bytes: state, battery voltage |
| 2 | uplink | status, 7 bytes: additionally version, interval, minutes until the automatic reconnect |
| 10 | downlink | `01` disconnect, `02` connect, `03 hh ll` disconnect and reconnect automatically after hh ll minutes (1–1440), `04 hh ll` heartbeat interval in minutes (1–1440), `05` request status |
| 11 | both | firmware update, see below |

On battery power, a command arrives only after the next heartbeat (default: 5 minutes).
The status message contains the firmware version (`version` in the decoder, `FW_VERSION` in `include/config.h`).

Bit 7 of the state byte is set while a timed disconnection is running.

## Behaviour

- **After every reset the network is connected**, also after a battery change and even if it was disconnected before.
  Only exception: after a crash (watchdog reset) a disconnected network stays disconnected. In all other cases the server
  has to disconnect the segment again. It recognises the restart by the status message on port 2 (state, start reason).
- **Self-test** after reset button, power-on or flashing: both LEDs on, both off, relays disconnect (yellow), relays
  connect (green). The network is disconnected for about 1 s, after which the devices renegotiate the link.
  The board has no feedback from the relay contacts: the test can be heard and seen, but the firmware does not measure the result.
- The test is skipped after a watchdog reset, if the voltage is too low or if the previous test was interrupted.
- **Timed disconnection (`03 hh ll`):** the device disconnects at once and reconnects by itself when the time is over,
  also without radio contact, and then sends a status message. `01` makes the disconnection permanent, `02` ends it early,
  a new `03` restarts the time. A button or power-on reset ends it (connected, as after every reset). After a watchdog
  reset it continues with the remaining minutes noted before the last sleep, so it can last up to one heartbeat interval longer.
- If the radio network fails, the last switching state is kept.

## Firmware update over LoRaWAN

Status: the transfer logic is tested on the computer, including a complete transfer of the real image between
`tools/ota_update.py` and the receiving code. **The bootloader and the update have not yet run on real hardware.**
Test them on a device you can reach with the ST-LINK before relying on them.

How it works:

1. The server sends `START` on port 11: size, CRC-32, version, variant, fragment size and a 16-byte authentication tag.
2. The device erases the download area and asks for one fragment with each uplink on port 11 (6 bytes: state, error,
   version, number of the next fragment). The server answers with that fragment. Lost messages are simply asked for again.
   Heartbeats pause during the transfer; commands on port 10 are still executed.
3. When the image is complete, the device checks the CRC-32 and the tag (HMAC-SHA-256 over header and image with the
   update key from `secrets.h`). Only then does it mark the image, report `ready` and restart.
4. The bootloader checks the CRC-32 again, copies the image over the firmware and starts it. If the power fails while
   copying, the copy is repeated at the next start.

Downlinks on port 11 (numbers big-endian):

| Bytes | Meaning |
|---|---|
| `01` + 28 bytes | `START`: size (4), CRC-32 (4), version (2), variant (1: 0 = battery, 1 = universal), fragment size (1: multiple of 8, up to 240), authentication tag (16) |
| `02 hh ll` + data | fragment number hh ll, as requested by the device in its last uplink |
| `03` | abort a running update |

Uplink on port 11, 6 bytes: `01`, state (upper 4 bits: 0 idle, 1 receiving, 2 ready, 3 failed) and error (lower 4 bits),
version (2), number of the next fragment (2).

The switching state is kept: a disconnected network stays disconnected through the update, a timed disconnection
continues, and there is no self-test after this restart.

    pio run -e battery
    python3 tools/ota_update.py info .pio/build/battery/firmware.bin --version 5
    python3 tools/ota_update.py chirpstack .pio/build/battery/firmware.bin --version 5 --application <id> --dev-eui <eui>

`--version` must be the `FW_VERSION` of the image. `info` prints the `START` downlink, `answer` the downlink for one
uplink (for other servers), `chirpstack` runs the whole transfer over the MQTT integration of ChirpStack 4 (needs
`paho-mqtt`; this mode has not been tried against a real server).

Limits:

- The device accepts only a higher version than the running one and only its own variant (`battery` or `universal`).
- The tag is made with the update key from `secrets.h`; a device rejects an image made with another key. Devices from
  series production share the update key of their series, and their AppKey is not part of the image, so one image
  serves the whole series. A single device without identity page takes its AppKey from the image: build that image
  with the `secrets.h` of the device. With an all-zero update key, updates over LoRaWAN are switched off.
- There is no automatic return to the previous firmware. An image that is accepted but does not work has to be
  replaced with the ST-LINK.
- Size: at most 116 KB. One fragment per uplink: about 1650 fragments of 48 bytes for the current firmware, or about
  400 of 200 bytes (`--fragment 200`, only at data rates DR4 and DR5 and if the server answers in the first receive
  window). The duty cycle sets the pace: roughly 3 hours respectively 40 minutes at SF7, days at SF12 (estimated, not measured).
- Each fragment costs the battery about as much as a heartbeat; 1650 fragments correspond to about 6 days of heartbeats
  at the default interval.
- Not for community networks with a downlink limit such as The Things Network; meant for your own gateway and server.
- The device gives up after 30 requests without a new fragment and after 20 transfers started between two resets.

## Saving energy

- Deep sleep (Stop 2) between heartbeats, while transmitting and between receive windows, with its own RTC wake-up
- Heartbeat of only 2 bytes, unconfirmed; data rate and power controlled by the network (ADR)
- Power amplifier tuned for 16 dBm instead of 22 dBm (output still to be measured)
- Join attempts at increasing intervals, up to 60 minutes
- No permanently lit LED, flash written only when joining or changing the interval, unused pins analog

`python3 tools/battery_life.py` estimates the battery life. The assumptions are listed in the script.

## To be checked on hardware

1. Sleep current (target: a few µA) and transmit current
2. Output power and range with the tuned amplifier
3. Join, downlink in both receive windows, timing accuracy after deep sleep
4. Relays and LEDs in the self-test, also at 2.4 V
5. Bootloader: start of the firmware, reset flags and start reason; update over LoRaWAN including a power failure while copying
6. Series tool with the STLINK-V3PWR: supply from the probe, removing and setting the read protection, restart, join with the key from the identity page

## License

[MIT License](LICENSE). The power amplifier table in `src/radio_link.cpp` is taken from RadioLib (MIT License).
