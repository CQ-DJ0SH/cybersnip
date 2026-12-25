#!/usr/bin/env python3
"""Series programming of cybersnip devices with an ST-LINK (written for the STLINK-V3PWR).

One firmware image for all devices: each device gets its own AppKey in the identity page
(lib/identity), outside the firmware image. For every board the tool

  1. removes the read protection of the factory module (erases the factory firmware),
  2. reads the unique number of the chip, which gives the DevEUI,
  3. creates an AppKey, or takes the one this device already has in the device list,
  4. sets the option byte IWDG_STOP=0,
  5. writes bootloader, firmware and identity page in one pass and verifies them,
  6. turns the read protection on (level 1), so the AppKey cannot be read out,
  7. restarts the device and asks whether the self-test was seen.

The device list (production/devices.csv) holds DevEUI and AppKey of every device. It is needed to
register the devices on the LoRaWAN server (subcommand "register") and must be kept secret.

  python3 tools/series_flash.py check            what would be flashed, is a probe connected
  python3 tools/series_flash.py run --power      settings screen, then board after board (full-screen display)
  python3 tools/series_flash.py list             devices programmed so far (without keys)
  python3 tools/series_flash.py register ...     enter the devices on the cybersnip server

Needs STM32CubeProgrammer (STM32_Programmer_CLI). Not yet run against real hardware.
"""
import argparse, csv, datetime, hashlib, os, pathlib, re, secrets, shutil, struct, subprocess, sys, tempfile, time, zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "production"
LIST = DATA / "devices.csv"
LOG = DATA / "series.log"

# Flash layout, see include/layout.h
FLASH = 0x08000000
PAGE = 0x800
BOOT_SIZE = 0x4000
APP_START = FLASH + BOOT_SIZE
IMAGE_MAX = 0x1D800 - PAGE
IDENTITY_ADDRESS = APP_START + IMAGE_MAX
UID64 = 0x1FFF7580            # 64-bit unique number of the STM32WL: device number, then 0x0080E115
CHIP_PREFIX = "0080e115"      # ST company ID and device ID of the STM32WL

FIELDS = ["serial", "dev_eui", "join_eui", "app_key", "fw_version", "firmware", "bootloader", "locked", "result",
          "time", "registered"]

CLI_NAME = "STM32_Programmer_CLI"
CLI_PLACES = [
    "/Applications/STMicroelectronics/STM32Cube/STM32CubeProgrammer/STM32CubeProgrammer.app/Contents/Resources/bin",
    "/Applications/STMicroelectronics/STM32Cube/STM32CubeProgrammer/STM32CubeProgrammer.app/Contents/MacOs/bin",
    "~/Applications/STMicroelectronics/STM32Cube/STM32CubeProgrammer/STM32CubeProgrammer.app/Contents/MacOs/bin",
    "~/STMicroelectronics/STM32Cube/STM32CubeProgrammer/bin",
    "/opt/st/stm32cubeprogrammer/bin",
    "/usr/local/STMicroelectronics/STM32Cube/STM32CubeProgrammer/bin",
    "C:/Program Files/STMicroelectronics/STM32Cube/STM32CubeProgrammer/bin",
]


class Failed(Exception):
    """This device could not be finished. The series continues with the next one."""


# ---------------------------------------------------------------- images

def identity_page(dev_eui: str, join_eui: str, app_key: str) -> bytes:
    """The record of lib/identity/identity.h."""
    body = b"CSID" + struct.pack("<HH", 1, 0) + bytes.fromhex(dev_eui) + bytes.fromhex(join_eui) + bytes.fromhex(app_key)
    assert len(body) == 40
    return body + struct.pack("<I", zlib.crc32(body)) + bytes(4)


def check_image(data: bytes, start: int, limit: int, what: str):
    """The same test as the bootloader makes before it starts the firmware."""
    if len(data) < 8 or len(data) > limit:
        sys.exit(f"{what}: {len(data)} bytes, allowed are up to {limit}.")
    stack, reset = struct.unpack_from("<II", data)
    if not (0x20000000 < stack <= 0x20010000 and reset & 1 and start <= reset < start + limit):
        sys.exit(f"{what}: this is not an image for address 0x{start:08X} (wrong file or wrong build environment).")


def series_image(bootloader: bytes, firmware: bytes, identity: bytes) -> bytes:
    """Everything from the start of the flash to the identity page, gaps as erased flash."""
    image = bytearray(b"\xFF" * (IDENTITY_ADDRESS - FLASH)) + identity
    image[:len(bootloader)] = bootloader
    image[BOOT_SIZE:BOOT_SIZE + len(firmware)] = firmware
    return bytes(image) + b"\xFF" * (-len(image) % 8)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def source_value(name: str) -> str:
    m = re.search(rf"#define\s+{name}\s+(\d+)", (ROOT / "include" / "config.h").read_text())
    return m.group(1) if m else "?"


def update_key_set() -> bool:
    """Whether the firmware was built with an update key (without one, updates over LoRaWAN are off)."""
    try:
        text = (ROOT / "include" / "secrets.h").read_text()
    except OSError:
        return False
    m = re.search(r"UPDATE_KEY\[32\]\s*=\s*\{([^}]*)\}", text)
    return bool(m) and any(int(v, 0) for v in re.findall(r"0x[0-9A-Fa-f]+|\d+", m.group(1)))


SECRETS = ROOT / "include" / "secrets.h"
KEY_PATTERN = r"(UPDATE_KEY\[32\]\s*=\s*)\{([^}]*)\}"


def read_update_key() -> str:
    """The update key of include/secrets.h as 64 hex digits, empty if the file or the key is missing."""
    try:
        m = re.search(KEY_PATTERN, SECRETS.read_text())
    except OSError:
        return ""
    values = [int(v, 0) for v in re.findall(r"0x[0-9A-Fa-f]+|\d+", m.group(2))] if m else []
    return bytes(values + [0] * (32 - len(values))).hex() if m and len(values) <= 32 else ""


def write_update_key(key: str):
    """Puts a new update key into include/secrets.h; the file before the change is kept in production/."""
    text = SECRETS.read_text()
    DATA.mkdir(exist_ok=True)
    backup = DATA / f"secrets-{datetime.datetime.now():%Y%m%d-%H%M%S}.h"
    backup.write_text(text)
    backup.chmod(0o600)
    array = "{" + ", ".join(f"0x{b:02X}" for b in bytes.fromhex(key)) + "}"
    SECRETS.write_text(re.sub(KEY_PATTERN, lambda m: m.group(1) + array, text, count=1))
    SECRETS.chmod(0o600)
    return backup


def load_images(args):
    variant = args.variant
    paths = {"bootloader": pathlib.Path(args.bootloader or ROOT / ".pio/build/bootloader/firmware.bin"),
             "firmware": pathlib.Path(args.firmware or ROOT / f".pio/build/{variant}/firmware.bin")}
    if args.build:
        pio = shutil.which("pio") or os.path.expanduser("~/.platformio/penv/bin/pio")
        if subprocess.run([pio, "run", "-d", str(ROOT), "-e", "bootloader", "-e", variant]).returncode:
            sys.exit("The build failed.")
    for what, p in paths.items():
        if not p.is_file():
            sys.exit(f"{p} is missing. Build it first (pio run -e bootloader -e {variant}) or start with --build.")
    boot, fw = paths["bootloader"].read_bytes(), paths["firmware"].read_bytes()
    check_image(boot, FLASH, BOOT_SIZE, "Bootloader")
    check_image(fw, APP_START, IMAGE_MAX, "Firmware")
    return paths, boot, fw


# ---------------------------------------------------------------- device list

def read_list() -> list[dict]:
    if not LIST.exists():
        return []
    with open(LIST, newline="") as f:
        return [{k: r.get(k, "") or "" for k in FIELDS} for r in csv.DictReader(f)]


def write_list(rows: list[dict]):
    """Replaces the list in one step, so a crash never leaves half a file. Only the owner may read it."""
    DATA.mkdir(exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA, prefix=".devices-")
    with os.fdopen(fd, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, LIST)


def note(text: str):
    DATA.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {text}\n")


# ---------------------------------------------------------------- programmer

def find_cli() -> str:
    given = os.environ.get("CYBERSNIP_STM32_CLI")
    if given:
        return given
    found = shutil.which(CLI_NAME)
    for place in CLI_PLACES:
        for name in (CLI_NAME, CLI_NAME + ".exe"):
            p = pathlib.Path(os.path.expanduser(place)) / name
            if not found and p.is_file():
                found = str(p)
    if not found:
        sys.exit(f"{CLI_NAME} not found. Install STM32CubeProgrammer, or set CYBERSNIP_STM32_CLI to the program.")
    return found


class Supply:
    """Output OUT of the STLINK-V3PWR, switched through its second serial port (ST manual UM3291):
    text commands ending in CR LF, answered with "ack ..." or "err ...". The output is off after the
    probe is plugged in. Uses pyserial if it is installed, otherwise the serial port directly
    (macOS and Linux)."""

    def __init__(self, port: str | None, millivolt: int | None = None):
        import glob
        self.fd = self.serial = None
        self.on, self.millivolt = False, millivolt
        candidates = [port] if port else sorted(glob.glob("/dev/cu.usbmodem*") + glob.glob("/dev/ttyACM*"))
        if not port:
            try:
                from serial.tools import list_ports
                candidates = candidates or [p.device for p in list_ports.comports()]
            except ImportError:
                pass
        for c in candidates:
            try:
                self._open(c)
                if "V3PWR" in self.command("whoami", quiet=True).upper() or port:
                    self.port = c
                    break
            except (OSError, Failed):
                pass
            self.close()
        else:
            raise Failed("No STLINK-V3PWR power port found" + (f" at {port}" if port else "") +
                         ". Give it with --power-port, or supply the board yourself (without --power).")
        if millivolt:
            self.command(f"volt vout {millivolt}m")
            time.sleep(1.5)                 # the probe calibrates itself after a change of the voltage

    def _open(self, port: str):
        try:
            import serial
            self.serial = serial.Serial(port, 115200, timeout=0.2)
            return
        except ImportError:
            pass
        import termios, tty
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        tty.setraw(self.fd)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def close(self):
        if self.serial:
            self.serial.close()
        if self.fd is not None:
            os.close(self.fd)
        self.fd = self.serial = None

    def command(self, text: str, quiet: bool = False) -> str:
        import select
        data = (text + "\r\n").encode()
        answer, end = b"", time.time() + 3
        if self.serial:
            self.serial.write(data)
        else:
            os.write(self.fd, data)
        while time.time() < end:
            if self.serial:
                answer += self.serial.read(256)
            elif select.select([self.fd], [], [], 0.2)[0]:
                answer += os.read(self.fd, 256)
            lines = [l.strip() for l in answer.decode(errors="replace").splitlines() if l.strip()]
            done = [l for l in lines if l.lower().startswith(("ack", "err"))]
            if done and answer.endswith(b"\n"):
                if not quiet:
                    note(f"power port: {text} -> {' | '.join(lines)}")
                if done[0].lower().startswith("err"):
                    raise Failed(f"The probe refused '{text}': {' '.join(lines)}")
                return " ".join(lines)
        raise Failed(f"No answer of the probe to '{text}'.")

    def switch(self, on: bool):
        self.command("pwr vout " + ("on" if on else "off"))
        self.on = on


class Programmer:
    def __init__(self, cli: str, probe: str | None, freq: int | None, mode: str):
        self.cli = cli
        self.supply = None
        self.probe = None          # (serial number, firmware) of the ST-LINK, None = not found
        self.board_volt = None     # supply of the board as the probe measured it at the last connection
        self.last = ""             # what the programmer did last
        self.connect = ["-c", "port=SWD", f"mode={mode}"] + ([f"sn={probe}"] if probe else []) + ([f"freq={freq}"] if freq else [])

    def raw(self, *command: str, timeout: int = 120) -> tuple[int, str]:
        try:
            p = subprocess.run([self.cli, *command], capture_output=True, text=True, errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            note(f"{' '.join(command)} -> no answer after {timeout} s")
            return 1, "no answer from the programmer"
        out = re.sub(r"\x1b\[[0-9;]*m", "", p.stdout + p.stderr)
        note(f"{' '.join(command)} -> {p.returncode}\n{out.strip()}")
        volt = re.search(r"Voltage\s*:\s*([0-9.]+)\s*V", out)
        if volt:
            self.board_volt = float(volt.group(1))
        sn, fw = re.search(r"ST-LINK SN\s*:\s*(\S+)", out), re.search(r"ST-LINK FW\s*:\s*(\S+)", out)
        if sn:
            self.probe = (sn.group(1), fw.group(1) if fw else "?")
        elif "No debug probe" in out or "No ST-Link detected" in out:
            self.probe = None
        return p.returncode, out

    def find_probe(self):
        """Asks the programmer for the connected ST-LINK, without touching a board."""
        self.raw("-l", "st-link-only", timeout=30)
        return self.probe

    def status(self) -> tuple[str, bool]:
        """One line for the display, and whether everything needed is there."""
        if not self.probe:
            return "Programmer  no ST-LINK found", False
        text = f"Programmer  ST-LINK {self.probe[0]}  FW {self.probe[1]}"
        if self.supply:
            text += f"   OUT {self.supply.millivolt / 1000:.1f} V {'on' if self.supply.on else 'off'}"
        if self.board_volt is not None:
            text += f"   board {self.board_volt:.2f} V"
        if self.last:
            text += f"   {self.last}"
        return text, True

    def run(self, *command: str, what: str, timeout: int = 120) -> str:
        """One call with a connection to the chip. The program reports errors as text and by its exit code."""
        self.last = what.lower() + " ..."
        code, out = self.raw(*self.connect, *command, timeout=timeout)
        self.last = ""
        errors = [line.strip() for line in out.splitlines() if line.strip().lower().startswith("error")]
        if code or errors:
            reason = errors[0] if errors else "exit code " + str(code)
            volt = re.search(r"Voltage\s*:\s*([0-9.]+)\s*V", out)
            if "target" in reason.lower() and volt:        # the probe measures the supply of the board
                reason += f" (the probe measures {volt.group(1)} V at the board)"
            raise Failed(f"{what}: {reason}")
        return out

    def power(self, on: bool):
        self.supply.switch(on)

    def option_bytes(self) -> dict[str, int]:
        out = self.run("-ob", "displ", what="Reading the option bytes")
        found = {m.group(1): int(m.group(2), 16) for m in re.finditer(r"^\s*(\w+)\s*:\s*0x([0-9A-Fa-f]+)", out, re.M)}
        if "RDP" not in found:
            raise Failed("The read protection level was not found in the answer of the programmer (see production/series.log).")
        return found

    def chip_eui(self) -> str:
        out = self.run("-r32", f"0x{UID64:08X}", "8", what="Reading the number of the chip")
        m = re.search(rf"0x{UID64:08X}\s*:\s*([0-9A-Fa-f]{{8}})\s+([0-9A-Fa-f]{{8}})", out, re.I)
        if not m:
            raise Failed("The number of the chip was not found in the answer of the programmer (see production/series.log).")
        return (m.group(2) + m.group(1)).lower()    # as the firmware builds it: company and device ID, then the number


# ---------------------------------------------------------------- display

STEPS = [("power", "Supply on"), ("connect", "Connect"), ("unlock", "Remove the read protection"),
         ("chip", "Read the chip number"), ("key", "AppKey and device list"), ("option", "Option byte IWDG_STOP"),
         ("write", "Write and verify"), ("lock", "Read protection on"), ("restart", "Restart"), ("selftest", "Self-test")]
QUESTIONS = {
    "next": "Connect the next board and press Enter (q = quit).",
    "repower": "Disconnect the supply of the board for a moment, connect it again, then press Enter.",
    "selftest": "Self-test: both LEDs, then yellow with a relay click, then green with a relay click? [Enter = yes, n = no]",
    "end": "The series is complete. Press Enter.",
}


class Plain:
    """Line by line, for a terminal without curses or for a log."""

    def start(self, info: list[str], rows: list[dict], target: int | None, prog=None):
        print("\n".join(info))
        if prog:
            print(prog.status()[0])

    def board(self):
        pass

    def begin(self, step: str, text: str = ""):
        if text:
            print(f"  {text} ...")

    def skip(self, step: str, text: str = ""):
        pass

    def device(self, row: dict, known: bool):
        print(f"  DevEUI {row['dev_eui'].upper()}: " + (f"known as no. {row['serial']}, keeps its AppKey" if known else f"new, no. {row['serial']}"))

    def ask(self, kind: str) -> str:
        try:
            return input(("\n" if kind == "next" else "  ") + QUESTIONS[kind] + " ").strip().lower()
        except EOFError:
            return "q"

    def result(self, row: dict | None, error: str | None):
        print(f"  FAILED: {error}" if error else f"  OK   no. {row['serial']}   DevEUI {row['dev_eui'].upper()}")

    def loop(self, work):
        work()


class Screen:
    """Full-screen display with curses. The work runs in a second thread, this one draws and reads the keys."""
    MARK = {"pending": "·", "running": "▸", "done": "✓", "skipped": "–", "failed": "✗"}
    SHORT = {"next": "Connect the next board.",
             "repower": "Disconnect the supply of the board for a moment and connect it again.",
             "selftest": "Self-test seen? Both LEDs, then yellow with a click, then green with a click.",
             "end": "The series is complete."}

    def __init__(self):
        import threading
        self.lock = threading.Lock()
        self.answer = threading.Event()
        self.question = None
        self.reply = ""
        self.steps = {}
        self.row = None
        self.banner = ("wait", "")
        self.info, self.rows, self.target = [], [], None
        self.stop = False
        self.tick = 0

    # --- called from the working thread
    def start(self, info, rows, target, prog=None):
        self.info, self.rows, self.target, self.prog = info, rows, target, prog

    def board(self):
        with self.lock:
            self.steps = {k: ["pending", ""] for k, _ in STEPS}
            self.row = None
            self.banner = ("work", "")

    def _finish_running(self, state="done"):
        for v in self.steps.values():
            if v[0] == "running":
                v[0] = state

    def begin(self, step, text=""):
        with self.lock:
            self._finish_running()
            self.steps[step] = ["running", ""]

    def skip(self, step, text=""):
        with self.lock:
            self._finish_running()
            self.steps[step] = ["skipped", text]

    def device(self, row, known):
        with self.lock:
            self.row = dict(row, known=known)

    def ask(self, kind):
        if self.stop:
            return "q"
        with self.lock:
            self.question = kind
            self.answer.clear()
        self.answer.wait()
        return self.reply

    def result(self, row, error):
        with self.lock:
            self._finish_running("failed" if error else "done")
            self.banner = ("fail", error) if error else ("pass", f"no. {row['serial']}   DevEUI {eui_text(row['dev_eui'])}")

    # --- drawing
    def loop(self, work):
        import curses, locale, threading
        locale.setlocale(locale.LC_ALL, "")
        failure = []

        def guarded():
            try:
                work()
            except BaseException as e:           # shown after the screen has been restored
                failure.append(e)

        def main(win):
            curses.curs_set(0)
            curses.use_default_colors()
            for i, c in enumerate((curses.COLOR_GREEN, curses.COLOR_RED, curses.COLOR_YELLOW, curses.COLOR_CYAN), 1):
                curses.init_pair(i, c, -1)
            curses.init_pair(5, curses.COLOR_BLACK, curses.COLOR_GREEN)
            curses.init_pair(6, curses.COLOR_WHITE, curses.COLOR_RED)
            curses.init_pair(7, curses.COLOR_BLACK, curses.COLOR_YELLOW)
            win.timeout(120)
            worker = threading.Thread(target=guarded, daemon=True)
            worker.start()
            while worker.is_alive():
                self.tick += 1
                try:
                    self.draw(win, curses)
                    key = win.getch()
                except KeyboardInterrupt:
                    key = ord("q")
                    self.stop = True             # the board in work is finished first
                except curses.error:
                    key = -1
                with self.lock:
                    kind = self.question
                    if kind is None or key == -1 or key == curses.KEY_RESIZE:
                        continue
                    if key in (10, 13, curses.KEY_ENTER):
                        reply = ""
                    elif key in (ord("q"), ord("Q")) and kind in ("next", "end") or self.stop:
                        reply = "q"
                    elif key in (ord("n"), ord("N")) and kind == "selftest":
                        reply = "n"
                    else:
                        continue
                    self.reply, self.question = reply, None
                    self.answer.set()

        curses.wrapper(main)
        if failure:
            raise failure[0]

    def draw(self, win, curses):
        green, red, yellow, cyan = (curses.color_pair(i) for i in (1, 2, 3, 4))
        dim, bold = curses.A_DIM, curses.A_BOLD
        h, w = win.getmaxyx()
        win.erase()

        def put(y, x, text, attr=0):
            if 0 <= y < h and x < w - 1:
                try:
                    win.addstr(y, x, text[:w - 1 - x], attr)
                except curses.error:
                    pass

        if h < 22 or w < 78:
            put(0, 0, "The window is too small: at least 78 x 22.")
            win.refresh()
            return
        with self.lock:
            rows = list(self.rows)
            ok = sum(r["result"] == "ok" for r in rows)
            bad = sum(r["result"].startswith("failed") for r in rows)

            put(0, 1, "cybersnip", green | bold)
            put(0, 11, "series programming", bold)
            right = "   ".join(self.info[:1])
            put(0, max(31, w - 2 - len(right)), right, dim)
            put(1, 1, "─" * (w - 2), dim)
            if getattr(self, "prog", None):
                text, good = self.prog.status()
                put(2, 2, text, dim if good else red | bold)

            # series: bar of all boards
            width = min(40, w - 44)
            if self.target:
                filled = min(width, max(1 if ok else 0, round(width * ok / self.target)))
                put(3, 2, "Series")
                put(3, 10, "█" * filled, green)
                put(3, 10 + filled, "░" * (width - filled), dim)
                put(3, 12 + width, f"{ok} of {self.target} finished", bold)
            else:
                put(3, 2, f"Series    {ok} finished", bold)
            if bad:
                put(3, w - 14, f"{bad} not ok", red | bold)

            # the board in work
            left = min(w - 32, 56)
            title = " Board "
            if self.row:
                title = f" Board no. {self.row['serial']} "
            put(5, 2, "┌" + title + "─" * (left - len(title) - 2) + "┐", dim)
            put(5, 3, title, bold)
            for i in range(len(STEPS) + 2):
                put(6 + i, 2, "│", dim)
                put(6 + i, 1 + left, "│", dim)
            put(8 + len(STEPS), 2, "└" + "─" * (left - 2) + "┘", dim)
            if self.row:
                put(6, 5, "DevEUI ", dim)
                put(6, 12, eui_text(self.row["dev_eui"]), cyan | bold)
                put(6, 34, "known" if self.row["known"] else "new", dim)
                put(7, 5, "AppKey ", dim)
                put(7, 12, self.row["app_key"].upper(), cyan)
            for i, (key, label) in enumerate(STEPS):
                state, text = self.steps.get(key, ["pending", ""])
                mark = self.MARK[state] if state != "running" else "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"[self.tick % 10]
                attr = {"done": green, "failed": red | bold, "running": yellow | bold, "skipped": dim, "pending": dim}[state]
                put(8 + i, 5, mark, attr)
                put(8 + i, 8, label + (f"  ({text})" if text else ""), attr if state != "done" else 0)

            # the last boards
            x = left + 4
            put(5, x, "Last boards", bold)
            for i, r in enumerate(reversed(rows[-(len(STEPS) + 2):])):
                good = r["result"] == "ok"
                put(6 + i, x, r["serial"], bold)
                put(6 + i, x + 5, r["dev_eui"][8:].upper(), dim)
                put(6 + i, x + 15, "ok" if good else "started" if r["result"] == "started" else "failed", green if good else yellow if r["result"] == "started" else red)

            # result of the board, question
            y = 10 + len(STEPS)
            kind, text = self.banner
            if kind == "pass":
                bar, line = curses.color_pair(5) | bold, "  PASS    " + text
            elif kind == "fail":
                bar, line = curses.color_pair(6) | bold, "  FAILED    " + text
            else:
                bar, line = 0, ""
            if line:
                for k in range(3):
                    put(y + k, 2, " " * (w - 4), bar)
                put(y + 1, 2, line[:w - 4], bar)
            if self.question:
                q = self.SHORT[self.question]
                put(h - 3, 2, " " + q + " ", curses.color_pair(7) | bold if self.question != "next" else bold)
            elif self.stop:
                put(h - 3, 2, "Stopping after this board ...", yellow)
            put(h - 2, 1, "─" * (w - 2), dim)
            keys = {"next": "Enter  next board     Q  quit", "selftest": "Enter  seen     N  not seen", "repower": "Enter  done",
                    "end": "Enter  close"}
            put(h - 1, 2, keys.get(self.question, "working ...     Ctrl-C  stop after this board"), dim)
        win.refresh()


def settings_screen(args, status, update_key: str):
    """Form shown before the series starts. Returns the update key as edited, or None if the user quit."""
    import curses, locale
    locale.setlocale(locale.LC_ALL, "")
    os.environ.setdefault("ESCDELAY", "25")
    hexa = lambda n, empty=False: lambda v: (empty and v == "") or re.fullmatch(rf"[0-9A-Fa-f]{{{n}}}", v) is not None
    number = lambda low, high: lambda v: v.isdigit() and low <= int(v) <= high
    volt = lambda v: re.fullmatch(r"[123](\.\d)?", v) is not None and 1.6 <= float(v) <= 3.6
    # key, label, kind, check or choices, hint
    fields = [
        ("target", "Boards in this series", "text", number(1, 9999), "The series stops when this many boards of the device list are finished."),
        ("first", "Number of the first board", "text", number(1, 9999), "Only used while the device list is empty."),
        ("variant", "Firmware", "choice", ["battery", "universal"], "Build to flash. A build that is missing is made before the start."),
        ("join_eui", "JoinEUI", "text", hexa(16), "16 hex digits, written to every board."),
        ("app_key", "AppKey", "text", hexa(32, True), "Empty = a new random key for each board (recommended). 32 hex digits = the same key for all boards."),
        ("update_key", "Update key", "text", hexa(64), "64 hex digits, signs updates over LoRaWAN. Part of the firmware: a change rebuilds it. Boards made with another key reject updates signed with this one. All zero = no updates."),
        ("power", "Supply", "choice", ["probe", "external"], "probe: the STLINK-V3PWR supplies the board and switches it. external: batteries or a bench supply."),
        ("volt", "Supply voltage (V)", "text", volt, "1.6 to 3.6 V in steps of 0.1 V, only with the supply from the probe."),
        ("lock", "Read protection", "choice", ["on", "off"], "off leaves the AppKey readable through the debug connector: only for tests."),
        ("confirm", "Ask for the self-test", "choice", ["yes", "no"], "The operator confirms LEDs and relay clicks after the restart."),
    ]
    value = {"target": str(args.target), "first": str(args.first), "variant": args.variant, "join_eui": args.join_eui.upper(),
             "app_key": (args.app_key or "").upper(), "update_key": update_key.upper(), "power": "probe" if args.power else "external",
             "volt": f"{args.volt:.1f}", "lock": "on" if args.lock else "off", "confirm": "yes" if args.confirm else "no"}

    def main(win):
        curses.curs_set(0)
        curses.use_default_colors()
        for i, c in enumerate((curses.COLOR_GREEN, curses.COLOR_RED, curses.COLOR_YELLOW, curses.COLOR_CYAN), 1):
            curses.init_pair(i, c, -1)
        green, red, yellow, cyan = (curses.color_pair(i) for i in (1, 2, 3, 4))
        win.keypad(True)
        at, editing, error = 0, None, ""
        put0 = lambda text: (win.erase(), win.addstr(0, 1, text), win.refresh())
        put0("Looking for the programmer ...")
        facts = status(value["power"] == "probe")
        while True:
            h, w = win.getmaxyx()
            win.erase()

            def put(y, x, text, attr=0):
                if 0 <= y < h and x < w - 1:
                    try:
                        win.addstr(y, x, text[:w - 1 - x], attr)
                    except curses.error:
                        pass

            if h < 22 or w < 78:
                put(0, 0, "The window is too small: at least 78 x 22.")
                win.refresh()
                if win.getch() in (ord("q"), ord("Q")):
                    return False
                continue
            put(0, 1, "cybersnip", green | curses.A_BOLD)
            put(0, 11, "series programming · settings", curses.A_BOLD)
            put(1, 1, "─" * (w - 2), curses.A_DIM)
            for i, (key, label, kind, rule, hint) in enumerate(fields):
                y, chosen = 3 + i, i == at
                put(y, 2, "▸" if chosen else " ", green | curses.A_BOLD)
                put(y, 4, label, curses.A_BOLD if chosen else 0)
                shown = editing if chosen and editing is not None else value[key]
                if key == "app_key" and shown == "" and not (chosen and editing is not None):
                    shown = "random for each board"
                if kind == "choice":
                    x = 30
                    for option in rule:
                        put(y, x, f" {option} ", (curses.A_REVERSE | (green if chosen else 0)) if option == value[key] else curses.A_DIM)
                        x += len(option) + 3
                else:
                    attr = (yellow | curses.A_BOLD) if chosen and editing is not None else (cyan if chosen else 0)
                    put(y, 30, shown + ("▏" if chosen and editing is not None else ""), attr)
            y = 4 + len(fields)
            chosen = at == len(fields)
            put(y, 2, "▸" if chosen else " ", green | curses.A_BOLD)
            put(y, 4, " Start ", curses.A_REVERSE | green | curses.A_BOLD if chosen else curses.A_BOLD)
            put(y + 2, 1, "─" * (w - 2), curses.A_DIM)
            hint = fields[at][4] if at < len(fields) else "Starts the series with these settings."
            text, line = hint, y + 3
            while text and line < h - 3 - len(facts):             # wrap the hint
                cut = text if len(text) <= w - 6 else text[:text.rfind(" ", 0, w - 6)]
                put(line, 3, cut, red | curses.A_BOLD if error else 0)
                text, line = text[len(cut):].strip(), line + 1
            for i, (fact, good) in enumerate(facts):
                put(h - 2 - len(facts) + i, 3, fact, curses.A_DIM if good is None else green if good else red | curses.A_BOLD)
            put(h - 1, 2, "Enter  confirm     Esc  discard" if editing is not None else
                "↑ ↓  select     Enter  edit     ← →  change     R  check programmer     S  start     Q  quit", curses.A_DIM)
            if error:
                put(y + 3, 3, " " * (w - 6))
                put(y + 3, 3, error, red | curses.A_BOLD)
            win.refresh()

            k = win.getch()
            error = ""
            if editing is not None:
                key, label, kind, rule, hint = fields[at]
                if k in (10, 13, curses.KEY_ENTER):
                    if rule(editing):
                        value[key], editing = editing.upper() if key != "volt" else editing, None
                    else:
                        error = f"{label}: not a valid value."
                elif k == 27:
                    editing = None
                elif k in (curses.KEY_BACKSPACE, 127, 8):
                    editing = editing[:-1]
                elif 32 <= k < 127 and len(editing) < 64:
                    editing += chr(k)
                continue
            if k in (curses.KEY_UP, ord("k")):
                at = (at - 1) % (len(fields) + 1)
            elif k in (curses.KEY_DOWN, 9, ord("j")):
                at = (at + 1) % (len(fields) + 1)
            elif k in (ord("q"), ord("Q")):
                return False
            elif k in (ord("r"), ord("R")):
                put0("Looking for the programmer ...")
                facts = status(value["power"] == "probe")
            elif k in (ord("s"), ord("S")) or at == len(fields) and k in (10, 13, curses.KEY_ENTER):
                return True
            elif at < len(fields):
                key, label, kind, rule, hint = fields[at]
                if kind == "choice" and k in (curses.KEY_LEFT, curses.KEY_RIGHT, ord(" "), 10, 13, curses.KEY_ENTER):
                    step = -1 if k == curses.KEY_LEFT else 1
                    value[key] = rule[(rule.index(value[key]) + step) % len(rule)]
                elif kind == "text" and k in (10, 13, curses.KEY_ENTER):
                    editing = value[key]
                elif kind == "text" and k in (curses.KEY_BACKSPACE, 127, 8):
                    editing = ""

    try:
        if not curses.wrapper(main):
            return None
    except KeyboardInterrupt:
        return None
    args.target, args.first, args.variant = int(value["target"]), int(value["first"]), value["variant"]
    args.join_eui, args.app_key = value["join_eui"].lower(), value["app_key"].lower() or None
    args.power, args.volt = value["power"] == "probe", float(value["volt"])
    args.lock, args.confirm = value["lock"] == "on", value["confirm"] == "yes"
    return value["update_key"].lower()


def eui_text(eui: str) -> str:
    e = eui.upper()
    return " ".join(e[i:i + 4] for i in range(0, 16, 4))


# ---------------------------------------------------------------- one device

def program(prog: Programmer, args, rows: list[dict], boot: bytes, fw: bytes, hashes: dict, ui) -> dict:
    if args.power:
        ui.begin("power")
        prog.power(True)
        time.sleep(args.settle)
    else:
        ui.skip("power", "supplied externally")

    ui.begin("connect")
    ob = prog.option_bytes()
    if ob["RDP"] != 0xAA:
        ui.begin("unlock", "read protection is on: removing it (erases the whole chip)")
        prog.run("-ob", "RDP=0xAA", what="Removing the read protection", timeout=180)
        time.sleep(1)
        ob = prog.option_bytes()
        if ob["RDP"] != 0xAA:
            raise Failed("The read protection is still on.")
    else:
        ui.skip("unlock", "not protected")

    ui.begin("chip")
    eui = prog.chip_eui()
    if not eui.startswith(CHIP_PREFIX):
        raise Failed(f"Unexpected chip number {eui}: this is not an STM32WL.")
    ui.begin("key")
    row = next((r for r in rows if r["dev_eui"] == eui), None)
    known = row is not None
    if not known:
        number = max([int(r["serial"]) for r in rows if r["serial"].isdigit()] + [args.first - 1]) + 1
        row = dict.fromkeys(FIELDS, "")
        row.update(serial=f"{number:03d}", dev_eui=eui, app_key=secrets.token_hex(16))
        rows.append(row)
    if args.app_key:              # a fixed AppKey was asked for
        row["app_key"] = args.app_key.lower()
    row.update(join_eui=args.join_eui.lower(), fw_version=source_value("FW_VERSION"), firmware=hashes["firmware"],
               bootloader=hashes["bootloader"], locked="no", result="started",
               time=datetime.datetime.now().isoformat(timespec="seconds"))
    ui.device(row, known)
    write_list(rows)          # the key is on disk before it goes into a chip

    try:
        if ob.get("IWDG_STOP") != 0:
            ui.begin("option")
            prog.run("-ob", "IWDG_STOP=0", what="Setting IWDG_STOP")
        else:
            ui.skip("option", "already set")

        # One file and one pass: nothing starts between bootloader, firmware and identity.
        ui.begin("write", "writing and verifying")
        fd, path = tempfile.mkstemp(dir=DATA, prefix=".image-", suffix=".bin")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(series_image(boot, fw, identity_page(eui, row["join_eui"], row["app_key"])))
            out = prog.run("-w", path, f"0x{FLASH:08X}", "-v", what="Writing the flash", timeout=300)
            if not re.search(r"verified successfully", out, re.I):      # warnings do not change the exit code
                raise Failed("Writing the flash: the programmer did not confirm the verification (see production/series.log).")
        finally:
            os.unlink(path)

        if args.lock:
            ui.begin("lock", "turning the read protection on")
            prog.run("-ob", "RDP=0xBB", what="Turning the read protection on")
            time.sleep(0.5)
            if prog.option_bytes()["RDP"] == 0xAA:
                raise Failed("The read protection is still off.")
            row["locked"] = "yes"
        else:
            ui.skip("lock", "--no-lock")

        # After the protection level changed the chip runs the firmware only after a power cycle.
        ui.begin("restart")
        if args.power:
            prog.power(False)
            time.sleep(args.off_time)
            prog.power(True)
        elif args.lock:
            ui.ask("repower")
        else:
            prog.run("-hardRst", what="Restarting the device")

        if args.confirm:
            ui.begin("selftest")
            if ui.ask("selftest") not in ("", "y", "yes", "j", "ja"):
                raise Failed("self-test not seen")
        else:
            ui.skip("selftest", "--no-confirm")
        row["result"] = "ok"
    except Failed as e:
        row["result"] = f"failed: {e}"
        raise
    finally:
        write_list(rows)
        if args.power:
            try:
                prog.power(False)
            except Failed:
                pass
    return row


# ---------------------------------------------------------------- subcommands

def summary(paths, boot, fw, args) -> list[str]:
    lines = [f"FW {source_value('FW_VERSION')} · {args.variant} · {digest(fw)[:8]}",
             f"Bootloader  {paths['bootloader']}  {len(boot)} bytes  {digest(boot)}",
             f"Firmware    {paths['firmware']}  {len(fw)} bytes  {digest(fw)}  (FW_VERSION in the source: {source_value('FW_VERSION')})",
             f"JoinEUI     {args.join_eui.upper()}"]
    if not update_key_set():
        lines.append("Note: include/secrets.h has no update key. Devices flashed with this firmware cannot be updated over LoRaWAN.")
    else:
        lines.append("Update key: set. All devices of this series share it; keep include/secrets.h, it signs later updates.")
    return lines


def cmd_check(args):
    paths, boot, fw = load_images(args)
    print("\n".join(summary(paths, boot, fw, args)[1:]))
    cli = find_cli()
    print(f"Programmer  {cli}")
    code, out = Programmer(cli, args.probe, args.freq, args.mode).raw("-l", "st-link-only")
    probes = re.findall(r"ST-LINK SN\s*:\s*(\S+)", out)
    print("Probes      " + (", ".join(probes) if probes else "none found"))
    rows = read_list()
    print(f"Device list {LIST}: {len(rows)} devices, {sum(r['result'] == 'ok' for r in rows)} finished")


def cmd_run(args):
    screens = not args.plain and sys.stdin.isatty() and sys.stdout.isatty()
    if screens:
        try:
            import curses  # noqa: F401  (not part of Python on Windows)
        except ImportError:
            screens = False
    cli = find_cli()
    rows = read_list()
    if screens:
        key = read_update_key()
        if not key:
            sys.exit("include/secrets.h is missing or has no update key: run python3 tools/generate_keys.py first.")
        finder = Programmer(cli, args.probe, args.freq, args.mode)

        def status(with_supply: bool) -> list:
            probe = finder.find_probe()
            lines = [(f"Programmer   ST-LINK {probe[0]}  FW {probe[1]}", True) if probe else
                     ("Programmer   no ST-LINK found: connect the probe and press R", False)]
            if with_supply:
                try:
                    supply = Supply(args.power_port)
                    lines.append((f"Power port   {supply.port}", True))
                    supply.close()
                except Failed:
                    lines.append(("Power port   not found: is it a STLINK-V3PWR? Otherwise set Supply to external", False))
            lines.append((f"Device list  firmware/production/{LIST.name}   ({len(rows)} boards, {sum(r['result'] == 'ok' for r in rows)} finished)", None))
            lines.append(("The device list holds the AppKeys: keep it secret and back it up.", None))
            return lines

        new = settings_screen(args, status, key)
        if new is None:
            return
        if new != key:
            backup = write_update_key(new)
            print(f"Update key changed in include/secrets.h (the file before: {backup}). Building the firmware with it ...")
            args.build = True
        for name in ("bootloader", args.variant):                 # a missing build is made now
            if not (args.firmware if name != "bootloader" else args.bootloader) and not (ROOT / f".pio/build/{name}/firmware.bin").is_file():
                args.build = True
    paths, boot, fw = load_images(args)
    info = summary(paths, boot, fw, args)
    prog = Programmer(cli, args.probe, args.freq, args.mode)
    prog.find_probe()
    hashes = {"bootloader": digest(boot), "firmware": digest(fw)}
    write_list(rows)              # fails now, not after the first chip, if the folder cannot be written
    if not screens:
        print("\n".join(info[1:]))
        print(f"Device list: {LIST} ({len(rows)} devices so far). It holds the AppKeys: keep it secret and back it up.")
        if not args.lock:
            print("Read protection stays OFF (--no-lock): the AppKey can be read out through the debug connector.")
    if args.power:
        try:
            prog.supply = Supply(args.power_port, round(args.volt * 1000))
        except Failed as e:
            sys.exit(str(e))

    ui = Screen() if screens else Plain()
    done = [0]

    def finished():
        return sum(r["result"] == "ok" for r in rows)

    def work():
        ui.start(info, rows, args.target, prog)
        while (args.count is None or done[0] < args.count) and finished() < args.target:
            if ui.ask("next") == "q":
                break
            ui.board()
            try:
                row = program(prog, args, rows, boot, fw, hashes, ui)
                done[0] += 1
                ui.result(row, None)
            except Failed as e:
                ui.result(None, str(e))
        if finished() >= args.target:
            ui.ask("end")

    try:
        ui.loop(work)
    finally:
        if prog.supply:
            try:
                prog.supply.switch(False)
            except Failed:
                pass
            prog.supply.close()
    print(f"\n{done[0]} programmed in this run. Device list: {finished()} of {args.target} finished, {len(rows) - finished()} not finished.")
    print(f"Device list: {LIST}")


def cmd_list(args):
    rows = read_list()
    for r in rows:
        print(f"{r['serial']:>4}  {r['dev_eui'].upper()}  FW {r['fw_version']:<3} locked {r['locked']:<3} "
              f"{'registered' if r['registered'] else '          '}  {r['result']}")
    print(f"{len(rows)} devices, {sum(r['result'] == 'ok' for r in rows)} finished, {sum(bool(r['registered']) for r in rows)} registered")


def cmd_register(args):
    """Enters finished devices on the cybersnip server, which creates them in ChirpStack with their AppKey."""
    import getpass, json, ssl, urllib.error, urllib.request
    rows = [r for r in read_list()]
    todo = [r for r in rows if r["result"] == "ok" and not r["registered"]]
    if not todo:
        sys.exit("Nothing to register: no finished device without a registration.")
    context = None
    pem = None
    if args.p12:
        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.serialization import pkcs12
        except ImportError:
            sys.exit("The certificate file needs the Python package 'cryptography' (pip install cryptography).")
        password = getpass.getpass("Password of the certificate: ").encode()
        try:
            key, cert, more = pkcs12.load_key_and_certificates(pathlib.Path(args.p12).read_bytes(), password)
        except ValueError:
            sys.exit("The certificate could not be opened (wrong password?).")
        fd, pem = tempfile.mkstemp(prefix="cybersnip-", suffix=".pem")     # only readable by the owner, removed below
        with os.fdopen(fd, "wb") as f:
            f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            for c in [cert, *more]:
                f.write(c.public_bytes(serialization.Encoding.PEM))
        context = ssl.create_default_context()
        context.load_cert_chain(pem)
    elif not re.match(r"http://(localhost|127\.0\.0\.1)(:|/|$)", args.url):
        sys.exit("The server only admits clients with a certificate: give it with --p12.")
    try:
        for r in todo:
            body = {"dev_eui": r["dev_eui"], "level": args.level, "name": f"{args.name} {r['serial']}".strip(), "app_key": r["app_key"]}
            request = urllib.request.Request(args.url.rstrip("/") + "/api/v1/snips", json.dumps(body).encode(),
                                             {"Content-Type": "application/json"})
            try:
                urllib.request.urlopen(request, context=context, timeout=30).read()
                state = "registered"
            except urllib.error.HTTPError as e:
                if e.code != 409:       # 409: already placed on the server
                    print(f"{r['serial']}  {r['dev_eui'].upper()}  refused: {e.code} {e.read().decode(errors='replace')[:200]}")
                    continue
                state = "was already on the server"
            r["registered"] = datetime.date.today().isoformat()
            write_list(rows)
            print(f"{r['serial']}  {r['dev_eui'].upper()}  {state}")
    finally:
        if pem:
            os.unlink(pem)


def main():
    p = argparse.ArgumentParser(description="Series programming of cybersnip devices", epilog=__doc__.split("\n\n", 1)[1],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    def images(s):
        s.add_argument("--variant", choices=["battery", "universal"], default="battery", help="firmware build to flash")
        s.add_argument("--firmware", help="firmware image (default: .pio/build/<variant>/firmware.bin)")
        s.add_argument("--bootloader", help="bootloader image (default: .pio/build/bootloader/firmware.bin)")
        s.add_argument("--build", action="store_true", help="build bootloader and firmware with PlatformIO first")
        s.add_argument("--join-eui", default="0" * 16, type=hex_of(16), help="JoinEUI, 16 hex digits (default: 0)")
        s.add_argument("--probe", help="serial number of the ST-LINK, if several are connected")
        s.add_argument("--freq", type=int, help="SWD clock in kHz (default: that of the programmer)")
        s.add_argument("--mode", default="UR", choices=["UR", "HOTPLUG", "NORMAL"], help="how to connect (default: UR, under reset)")

    s = sub.add_parser("check", help="show the images, the programmer and the device list")
    images(s)
    s.set_defaults(run=cmd_check)

    s = sub.add_parser("run", help="program boards one after the other")
    images(s)
    s.add_argument("--power", action="store_true", help="the probe supplies the board and switches it on and off (STLINK-V3PWR)")
    s.add_argument("--power-port", help="serial port of the power interface of the probe (default: found by itself)")
    s.add_argument("--volt", type=float, default=3.3, help="supply voltage from the probe, 1.6 to 3.6 V (default: 3.3)")
    s.add_argument("--app-key", type=hex_of(32), help="the same AppKey for all boards (default: a random key for each)")
    s.add_argument("--settle", type=float, default=0.5, help="seconds to wait after switching the supply on (default: 0.5)")
    s.add_argument("--off-time", type=float, default=1.5, help="seconds without supply for the restart (default: 1.5)")
    s.add_argument("--no-lock", dest="lock", action="store_false", help="leave the read protection off (only for tests)")
    s.add_argument("--no-confirm", dest="confirm", action="store_false", help="do not ask whether the self-test was seen")
    s.add_argument("--count", type=int, help="stop after this many boards")
    s.add_argument("--first", type=int, default=1, help="number of the first device of an empty list (default: 1)")
    s.add_argument("--target", type=int, default=150, help="size of the series, for the progress bar (default: 150)")
    s.add_argument("--plain", action="store_true", help="line-by-line output instead of the full-screen display")
    s.set_defaults(run=cmd_run)

    s = sub.add_parser("list", help="devices programmed so far, without keys")
    s.set_defaults(run=cmd_list)

    s = sub.add_parser("register", help="enter finished devices on the cybersnip server")
    s.add_argument("--url", required=True, help="address of the server, e.g. https://server.example")
    s.add_argument("--p12", help="client certificate of an administrator (.p12); the password is asked for")
    s.add_argument("--level", type=int, required=True, choices=[1, 2, 3], help="level (column) the devices are added to")
    s.add_argument("--name", default="cybersnip", help="name before the device number (default: cybersnip)")
    s.set_defaults(run=cmd_register)

    args = p.parse_args()
    args.run(args)


def hex_of(digits: int):
    def check(v: str) -> str:
        if not re.fullmatch(rf"[0-9A-Fa-f]{{{digits}}}", v):
            raise argparse.ArgumentTypeError(f"{digits} hex digits expected")
        return v
    return check


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
