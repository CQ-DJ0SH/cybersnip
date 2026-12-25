#!/usr/bin/env python3
"""Generates the schematic of the universal board (battery OR PoE) from a netlist in Python.
Derived from ../gen_schematic.py (Rev. 1.0, battery only); described in ../universal-poe-concept.md.

Usage:  python3 gen_schematic.py
Connections are made with net labels on short stubs; this keeps the schematic
machine-checkable (ERC + netlist export).
"""
import math, re, uuid, os

SYMDIR = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cybersnip-universal.kicad_sch")
NS = uuid.UUID("c1be55a1-0000-4000-8000-000000000002")
_n = [0]
def uid(tag=""):
    _n[0] += 1
    return str(uuid.uuid5(NS, f"{tag}-{_n[0]}"))
ROOT = str(uuid.uuid5(NS, "root"))
POWER = {"GND", "VDD"}

# ---------------------------------------------------------------- lib symbols
def block(txt, name):
    i = txt.find('(symbol "%s"' % name)
    if i < 0:
        raise KeyError(name)
    d = 0
    for j in range(i, len(txt)):
        if txt[j] == "(":
            d += 1
        elif txt[j] == ")":
            d -= 1
            if d == 0:
                return txt[i:j + 1]

_cache = {}
def libsym(lib_id):
    if lib_id in _cache:
        return _cache[lib_id]
    lib, name = lib_id.split(":")
    if lib == "cybersnip":
        b = PROJECT_SYMS[name]
    else:
        t = open(SYMDIR + lib + ".kicad_sym").read()
        b = block(t, name)
        m = re.search(r'\(extends "([^"]+)"\)', b)
        if m:
            parent = m.group(1)
            pb = block(t, parent)
            pb = pb.replace('(symbol "%s_' % parent, '(symbol "%s_' % name)
            pb = pb.replace('(symbol "%s"' % parent, '(symbol "%s"' % name, 1)
            pb = re.sub(r'\(property "Value" "[^"]*"', '(property "Value" "%s"' % name, pb, count=1)
            b = pb
    pins = {}
    for at_x, at_y, ang, num in re.findall(
            r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\)\s*\(length [\d.]+\)(?:\s*\(hide yes\))?\s*\(name "[^"]*".*?\(number "([^"]*)"',
            b, re.S):
        pins[num] = (float(at_x), float(at_y), int(ang))
    emb = b.replace('(symbol "%s"' % name, '(symbol "%s"' % lib_id, 1)
    _cache[lib_id] = (emb, pins)
    return _cache[lib_id]

def _pin(kind, num, name, x, y, ang):
    return (f'(pin {kind} line (at {x} {y} {ang}) (length 2.54) '
            f'(name "{name}" (effects (font (size 1.27 1.27)))) '
            f'(number "{num}" (effects (font (size 1.27 1.27)))))')

def make_wio():
    left = [("1", "VCC", "power_in"), ("17", "RST", "input"), ("3", "PA13/SWDIO", "bidirectional"),
            ("4", "PA14/SWCLK", "bidirectional"), ("8", "PB3/SWO", "bidirectional"),
            ("7", "PB4/ADC", "bidirectional"), ("11", "PB5", "bidirectional"),
            ("10", "PB6/TX1", "bidirectional"), ("9", "PB7/RX1", "bidirectional"),
            ("25", "PB9", "bidirectional"), ("20", "PB10", "bidirectional"),
            ("24", "PB13/BOOT", "bidirectional"), ("26", "PB14", "bidirectional"),
            ("5", "PB15", "bidirectional")]
    right = [("15", "RFIO", "bidirectional"), ("23", "PA0/WKUP", "bidirectional"),
             ("19", "PA2/TX2", "bidirectional"), ("18", "PA3/RX2", "bidirectional"),
             ("21", "PA9", "bidirectional"), ("27", "PA10", "bidirectional"),
             ("6", "PA15", "bidirectional"), ("13", "PC0", "bidirectional"),
             ("12", "PC1", "bidirectional"), ("28", "PB0(float)", "no_connect")]
    p = []
    for i, (num, name, kind) in enumerate(left):
        p.append(_pin(kind, num, name, -17.78, round(16.51 - 2.54 * i, 2), 0))
    for i, (num, name, kind) in enumerate(right):
        p.append(_pin(kind, num, name, 17.78, round(16.51 - 2.54 * i, 2), 180))
    for num, x in zip(("2", "14", "16", "22"), (-7.62, -2.54, 2.54, 7.62)):
        p.append(_pin("power_in", num, "GND", x, -21.59, 90))
    return ('(symbol "Wio-E5" (pin_names (offset 1.016)) (exclude_from_sim no) (in_bom yes) (on_board yes)\n'
            '(property "Reference" "U" (at -15.24 20.32 0) (effects (font (size 1.27 1.27)) (justify left)))\n'
            '(property "Value" "Wio-E5" (at 15.24 20.32 0) (effects (font (size 1.27 1.27)) (justify right)))\n'
            '(property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            '(property "Datasheet" "https://files.seeedstudio.com/products/317990687/res/LoRa-E5%20module%20datasheet_V1.1.pdf" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            '(property "Description" "Seeed Wio-E5 / LoRa-E5 LoRaWAN module, STM32WLE5JC, 28 pads, 12x12 mm" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            '(symbol "Wio-E5_0_1" (rectangle (start -15.24 19.05) (end 15.24 -19.05) (stroke (width 0.254) (type default)) (fill (type background))))\n'
            '(symbol "Wio-E5_1_1"\n' + "\n".join(p) + '))')
WIO_E5 = make_wio()

def make_tq2():
    """Panasonic TQ2SA-L2-3V: graphics of the EC2-3TNU, pin numbers from the Panasonic datasheet ASCTB14E, page 11 (SMD, top view):
    SET coil 1(+)/5(-), RESET coil 10(+)/6(-), COM 3/8, after RESET to 2/9, after SET to 4/7."""
    b = block(open(SYMDIR + "Relay.kicad_sym").read(), "EC2-3TNU").replace("EC2-3TNU", "TQ2SA-L2-3V")
    m = {"1": "1", "12": "5", "6": "10", "7": "6", "4": "3", "5": "4", "3": "2", "9": "8", "8": "7", "10": "9"}
    b, n = re.subn(r'\(number "(\d+)"', lambda k: '(number "%s"' % m[k.group(1)], b)
    assert n == 10, n
    for prop, val in (("Footprint", ""),
                      ("Datasheet", "https://datasheet.octopart.com/TQ2-L2-5V-Panasonic-datasheet-14176074.pdf"),
                      ("Description", "Panasonic TQ2SA-L2-3V, latching signal relay, 2 coils, 2 changeover contacts, SMD, 3 V, 64.3 ohms"),
                      ("ki_fp_filters", "*TQ2SA*")):
        b, n = re.subn(r'\(property "%s" "[^"]*"' % prop, '(property "%s" "%s"' % (prop, val), b)
        assert n == 1, prop
    return b

def make_rj():
    """RJ45 with LEDs: graphics from the KiCad library, LED pins as on Wuerth 634008137521 (anode 9 and 11, cathode 10 and 12)."""
    b = block(open(SYMDIR + "Connector.kicad_sym").read(), "8P8C_LED_Shielded").replace("8P8C_LED_Shielded", "RJ45_LED_634008137521")
    m = {"9": "10", "10": "9", "11": "12", "12": "11"}
    b, n = re.subn(r'\(number "(9|10|11|12)"', lambda k: '(number "%s"' % m[k.group(1)], b)
    assert n == 4, n
    return b

TQ2 = make_tq2()
RJ = make_rj()

def make_box(name, ref, descr, ds, w, h, left, right):
    """Simple rectangular symbol; left/right = (pin, name, type, y)."""
    p = [_pin(k, n, t, -w - 2.54, y, 0) for n, t, k, y in left] + [_pin(k, n, t, w + 2.54, y, 180) for n, t, k, y in right]
    hid = "(effects (font (size 1.27 1.27)) (hide yes))"
    return (f'(symbol "{name}" (pin_names (offset 1.016)) (exclude_from_sim no) (in_bom yes) (on_board yes)\n'
            f'(property "Reference" "{ref}" (at {-w} {h + 1.27} 0) (effects (font (size 1.27 1.27)) (justify left)))\n'
            f'(property "Value" "{name}" (at {w} {h + 1.27} 0) (effects (font (size 1.27 1.27)) (justify right)))\n'
            f'(property "Footprint" "" (at 0 0 0) {hid})\n(property "Datasheet" "{ds}" (at 0 0 0) {hid})\n(property "Description" "{descr}" (at 0 0 0) {hid})\n'
            f'(symbol "{name}_0_1" (rectangle (start {-w} {h}) (end {w} {-h}) (stroke (width 0.254) (type default)) (fill (type background))))\n'
            f'(symbol "{name}_1_1"\n' + "\n".join(p) + '))')
# Wuerth 749022011, datasheet rev. 002.000: line side X = pins 13-24 (PoE up to 600 mA), device side D = pins 1-12
_X = [("23", "X1+"), ("24", "CX1"), ("22", "X1-"), ("20", "X2+"), ("21", "CX2"), ("19", "X2-"), ("17", "X3+"), ("18", "CX3"), ("16", "X3-"), ("14", "X4+"), ("15", "CX4"), ("13", "X4-")]
_D = [("2", "D1+"), ("1", "CD1"), ("3", "D1-"), ("5", "D2+"), ("4", "CD2"), ("6", "D2-"), ("8", "D3+"), ("7", "CD3"), ("9", "D3-"), ("11", "D4+"), ("10", "CD4"), ("12", "D4-")]
_y = lambda i: round(16.51 - 2.54 * i - 2.54 * (i // 3) + 2.54, 2)
LAN = make_box("749022011", "T", "Wuerth WE-LAN 1000BASE-T transformer 1:1, PoE up to 600 mA per centre tap (pins 13-24)",
               "https://www.we-online.com/components/products/datasheet/749022011.pdf", 12.7, 21.59,
               [(n, t, "passive", _y(i)) for i, (n, t) in enumerate(_X)], [(n, t, "passive", _y(i)) for i, (n, t) in enumerate(_D)])
PSE = make_box("Ag9903-LPB", "PS", "Silvertel Ag9903-LPB, isolated PoE module IEEE 802.3af, 3.3 V, 4.9 W",
               "https://silvertel.com/images/datasheets/Ag9900M-datasheet-ultra-miniature-isolated-Power-over-Ethernet-POE-module.pdf", 10.16, 7.62,
               [("4", "VIN+", "passive", 5.08), ("5", "VIN-", "passive", -5.08)], [("1", "+VDC", "power_out", 5.08), ("3", "ADJ", "passive", 0), ("2", "-VDC", "passive", -5.08)])
PROJECT_SYMS = {"749022011": LAN, "Ag9903-LPB": PSE, "Wio-E5": WIO_E5, "TQ2SA-L2-3V": TQ2, "RJ45_LED_634008137521": RJ}

# Pins of the bridge rectifier symbols (KiCad: 3 = +, 4 = -, 1/2 = AC)
BR_AC1, BR_AC2, BR_P, BR_N = "1", "2", "3", "4"

# ---------------------------------------------------------------- primitives
items = []
used_libs = []
pwr_n = [0]

def rot(x, y, r):
    """Rotate screen coordinates (y downwards) counter-clockwise."""
    c, s = round(math.cos(math.radians(r))), round(math.sin(math.radians(r)))
    return (x * c + y * s, -x * s + y * c)

def f(v):
    return ("%.4f" % v).rstrip("0").rstrip(".")

def wire(x1, y1, x2, y2):
    items.append(f'(wire (pts (xy {f(x1)} {f(y1)}) (xy {f(x2)} {f(y2)})) (stroke (width 0) (type default)) (uuid "{uid("w")}"))')

def label(net, x, y, d):
    ang, just = {(1, 0): (0, "left"), (-1, 0): (180, "right"), (0, -1): (90, "left"), (0, 1): (270, "right")}[d]
    items.append(f'(label "{net}" (at {f(x)} {f(y)} {ang}) (effects (font (size 1.27 1.27)) (justify {just} bottom)) (uuid "{uid("l")}"))')

def noconn(x, y):
    items.append(f'(no_connect (at {f(x)} {f(y)}) (uuid "{uid("nc")}"))')

def text(s, x, y, size=1.5, bold=False):
    s = s.replace("\n", "\\n").replace('"', "'")
    b = " (bold yes)" if bold else ""
    items.append(f'(text "{s}" (exclude_from_sim no) (at {f(x)} {f(y)} 0) (effects (font (size {size} {size}){b}) (justify left top)) (uuid "{uid("t")}"))')

def box(x1, y1, x2, y2, title):
    items.append(f'(rectangle (start {x1} {y1}) (end {x2} {y2}) (stroke (width 0.2) (type dash)) (fill (type none)) (uuid "{uid("b")}"))')
    text(title, x1 + 2, y1 + 2, 2.2, True)

def instance(lib_id, ref, value, x, y, r=0, footprint="", props_at=None, hide_ref=False, extra=None, variant="both"):
    emb, pins = libsym(lib_id)
    if lib_id not in used_libs:
        used_libs.append(lib_id)
    rx, ry, vx, vy = props_at or (x + 2.54, y - 1.27, x + 2.54, y + 1.27)
    hr = " (hide yes)" if hide_ref else ""
    s = [f'(symbol (lib_id "{lib_id}") (at {f(x)} {f(y)} {r}) (unit 1) (exclude_from_sim no) (in_bom {"no" if "TestPoint" in lib_id else "yes"}) (on_board yes) (dnp {"yes" if value == "DNP" or variant == "battery" else "no"}) (uuid "{uid("s")}")',
         f'(property "Reference" "{ref}" (at {f(rx)} {f(ry)} 0) (effects (font (size 1.27 1.27)) (justify left){hr}))',
         f'(property "Value" "{value}" (at {f(vx)} {f(vy)} 0) (effects (font (size 1.27 1.27)) (justify left)))',
         f'(property "Footprint" "{footprint}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) (hide yes)))']
    extra = dict(extra or {})
    if not ref.startswith("#"):
        extra["Variant"] = variant
    for k, v in extra.items():
        s.append(f'(property "{k}" "{v}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) (hide yes)))')
    for num in pins:
        s.append(f'(pin "{num}" (uuid "{uid("p")}"))')
    s.append(f'(instances (project "cybersnip-universal" (path "/{ROOT}" (reference "{ref}") (unit 1)))))')
    items.append("\n".join(s))
    return pins

def power(net, x, y, d):
    """Power symbol at point x,y; d = direction it should point to."""
    pwr_n[0] += 1
    base = (0, 1) if net == "GND" else (0, -1)
    r = next(a for a in (0, 90, 180, 270) if tuple(round(v) for v in rot(base[0], base[1], a)) == d)
    lx, ly = x + d[0] * 4.5 - (2.5 if d[0] == 0 else (0 if d[0] > 0 else 5)), y + d[1] * 5.2
    instance("power:" + net, f"#PWR{pwr_n[0]:03d}", net, x, y, r, props_at=(x, y, lx, ly), hide_ref=True)

netmap = {}  # (ref, pin) -> net, for verification

def snap(v):
    return round(round(v / 2.54) * 2.54, 2)

def part(lib_id, ref, value, x, y, nets, r=0, stub=2.54, **kw):
    x, y = snap(x), snap(y)
    pins = instance(lib_id, ref, value, x, y, r, **kw)
    drawn = set()
    for num, (px, py, ang) in pins.items():
        net = nets.get(num, "NC")
        ex, ey = rot(px, -py, r)
        ex, ey = x + ex, y + ey
        a = math.radians(ang)
        dx, dy = rot(-round(math.cos(a)), round(math.sin(a)), r)
        d = (round(dx), round(dy))
        if (ex, ey) in drawn:      # stacked pins (TPS2116, pins 2 and 7)
            netmap[(ref, num)] = net
            continue
        drawn.add((ex, ey))
        if net == "NC":
            noconn(ex, ey)
            continue
        netmap[(ref, num)] = net
        sx, sy = ex + d[0] * stub, ey + d[1] * stub
        wire(ex, ey, sx, sy)
        if net in POWER:
            power(net, sx, sy, d)
        else:
            label(net, sx, sy, d)
    missing = set(nets) - set(pins)
    assert not missing, (ref, missing)

R, C = "Device:R", "Device:C"
FP_R, FP_C = "Resistor_SMD:R_0603_1608Metric", "Capacitor_SMD:C_0603_1608Metric"
FP_RJ = "cybersnip:RJ45_Wuerth_634008137521"
FP_C12 = "Capacitor_SMD:C_1206_3216Metric"

# =============================================================== POWER SUPPLY
box(15, 20, 260, 92, "Battery and switch-over: PoE has priority, 2x AA lithium as backup (2.4 ... 3.6 V)")
part("Connector_Generic_MountingPin:Conn_01x02_MountingPin", "J4", "JST-PH 2 (battery)", 30, 55, {"1": "VBAT_RAW", "2": "GND", "MP": "GND"}, r=180,
     footprint="Connector_JST:JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal", props_at=(41, 62, 41, 64.5))
part("Device:Polyfuse", "F1", "PTC 500mA", 52, 55, {"1": "VBAT_RAW", "2": "VBAT_F"}, footprint="Fuse:Fuse_1206_3216Metric")
part("Transistor_FET:Q_PMOS_GSD", "Q5", "DMG2305UX", 78, 55, {"1": "GND", "3": "VBAT_F", "2": "VBAT"},
     footprint="Package_TO_SOT_SMD:SOT-23", props_at=(83, 53.7, 83, 56.3))
part(C, "C14", "1u", 104, 55, {"1": "VBAT", "2": "GND"}, footprint=FP_C, variant="PoE")
part("Power_Management:TPS2116DRL", "U2", "TPS2116DRL", 142, 52, {"3": "VPOE", "4": "MUX_PR1", "5": "VPOE", "6": "VBAT", "1": "GND", "2": "VDD", "7": "VDD", "8": "NC"},
     footprint="Package_TO_SOT_SMD:SOT-583-8", props_at=(144, 40, 144, 42.5), variant="PoE")
part(R, "R15", "180k 1%", 174, 55, {"1": "VPOE", "2": "MUX_PR1"}, footprint=FP_R, variant="PoE")
part(R, "R16", "100k 1%", 191, 55, {"1": "MUX_PR1", "2": "GND"}, footprint=FP_R, variant="PoE")
part(R, "R17", "0R", 209, 55, {"1": "VBAT", "2": "VDD"}, footprint=FP_R, variant="battery")
part(C, "C1", "10u", 226, 55, {"1": "VDD", "2": "GND"}, footprint=FP_C)
part(C, "C5", "100u/6V3 X5R", 240, 55, {"1": "VDD", "2": "GND"}, footprint=FP_C12)
text("Q5 = reverse polarity protection. U2 switches to PoE while VPOE is above approx. 2.8 V (R15/R16, 2.6 ... 3.0 V), otherwise to battery; no reverse current into the batteries.\nBattery only: U2, R15, R16, C14 are omitted, R17 = 0 ohms instead. Never fit R17 and U2 together.", 60, 80, 1.3)
# Power flags (VDD and VPOE are driven by U2 and PS1)
for i, net in enumerate(("VBAT", "GND")):
    x, y = snap(22 + i * 14), snap(81)
    instance("power:PWR_FLAG", f"#FLG{i+1:03d}", "PWR_FLAG", x, y, 0, props_at=(x, y, x - 4, y - 5.5), hide_ref=True)
    wire(x, y, x, y + 2.54)
    if net in POWER:
        power(net, x, y + 2.54, (0, 1))
    else:
        label(net, x, y + 2.54, (0, 1))

# =============================================================== MCU
box(15, 97, 205, 215, "LoRaWAN module Wio-E5 (STM32WLE5JC), ISP/SWD, UART, reset, antenna")
part("cybersnip:Wio-E5", "U1", "Wio-E5 (LoRa-E5-HF)", 95, 150,
     {"1": "VDD", "2": "GND", "14": "GND", "16": "GND", "22": "GND",
      "17": "NRST", "3": "SWDIO", "4": "SWCLK", "8": "SWO", 
      "23": "K1_SET", "5": "K1_RESET", "20": "K2_SET", "13": "K2_RESET",
      "10": "UART_TX", "9": "UART_RX", "25": "LED_GN", "26": "LED_YE", "24": "BOOT",
      "15": "RF", "7": "VBAT_SENSE", "11": "POE_OK"},
     props_at=(79.76, 128.4, 95, 128.4), footprint="cybersnip:Wio-E5")
part(C, "C7", "100n", 28, 150, {"1": "VDD", "2": "GND"}, footprint=FP_C)
part(C, "C8", "10u", 40, 150, {"1": "VDD", "2": "GND"}, footprint=FP_C)
part(C, "C9", "100n", 52, 150, {"1": "NRST", "2": "GND"}, footprint=FP_C)
part("Switch:SW_Push", "SW2", "Reset (long stem, H 13 mm)", 160, 134, {"1": "NRST", "2": "GND"},
     props_at=(155, 127, 155, 129.5), footprint="cybersnip:SW_Wuerth_430182130816")
# Chip antenna with pi network; initial population: 0R only, shunt elements not fitted (DNP)
part(C, "C12", "DNP", 26, 184, {"1": "RF", "2": "GND"}, footprint="Capacitor_SMD:C_0402_1005Metric")
part(R, "R11", "0R", 42, 184, {"1": "RF", "2": "ANT"}, footprint="Resistor_SMD:R_0402_1005Metric")
part(C, "C13", "DNP", 56, 184, {"1": "ANT", "2": "GND"}, footprint="Capacitor_SMD:C_0402_1005Metric")
part("Device:Antenna_Chip", "AE1", "Pulse W3013", 76, 180, {"1": "ANT", "2": "GND"},
     props_at=(60, 170, 60, 172.5), footprint="cybersnip:Antenna_Pulse_W3013")
part("Connector_Generic:Conn_02x07_Odd_Even", "J3", "STDC14 (SWD + UART)", 160, 188,
     {"3": "VDD", "4": "SWDIO", "5": "GND", "6": "SWCLK", "7": "GND", "8": "SWO",
      "11": "GND", "12": "NRST", "13": "UART_RX", "14": "UART_TX"},
     footprint="Connector_PinHeader_1.27mm:PinHeader_2x07_P1.27mm_Vertical_SMD", props_at=(153, 174, 153, 176.5))
part(R, "R18", "1M", 140, 160, {"1": "VBAT", "2": "VBAT_SENSE"}, footprint=FP_R)
part(R, "R19", "1M", 154, 160, {"1": "VBAT_SENSE", "2": "GND"}, footprint=FP_R)
part(C, "C15", "100n", 168, 160, {"1": "VBAT_SENSE", "2": "GND"}, footprint=FP_C)
part(R, "R20", "100k", 182, 160, {"1": "VPOE", "2": "POE_OK"}, footprint=FP_R)
part(R, "R21", "1M", 196, 160, {"1": "POE_OK", "2": "GND"}, footprint=FP_R)
part("Connector:TestPoint", "TP1", "BOOT", 192, 188, {"1": "BOOT"},
     footprint="TestPoint:TestPoint_Pad_D1.5mm", props_at=(194, 184, 194, 186.5))
text("J3 = ST-LINK standard STDC14, 2x7, pitch 1.27 mm, SMD (plain pin header, Samtec FTSH-107 fits as well)\n3 VCC | 4 SWDIO | 5 GND | 6 SWCLK | 7 GND | 8 SWO | 11 GND | 12 NRST | 13 RX (to the Wio-E5) | 14 TX (from the Wio-E5)\nPins 1, 2, 9, 10 stay unconnected. Fits the ribbon cable of the STLINK-V3MINIE (1.65 to 3.6 V).", 60, 204, 1.3)

# =============================================================== LEDs IN THE RJ45 JACKS
box(15, 220, 205, 280, "Series resistors of the LEDs in the RJ45 jacks (green = connected, yellow = disconnected)")
for i, (rr, sig, led) in enumerate((("R5", "LED_GN", "J1_GN"), ("R12", "LED_YE", "J1_YE"), ("R13", "LED_GN", "J2_GN"), ("R14", "LED_YE", "J2_YE"))):
    part(R, rr, "470R", 40 + i * 40, 246, {"1": sig, "2": led}, footprint=FP_R)
text("The LEDs are inside J1 and J2 (forward voltage 1.8 to 2.45 V according to the datasheet). Flash them only briefly.", 20, 272, 1.3)

# =============================================================== RELAYS + ETHERNET
box(215, 97, 405, 250, "CAT7 disconnector: 2x latching relay DPDT (pairs 1/2 and 3/6), drivers")
part("cybersnip:RJ45_LED_634008137521", "J1", "RJ45 Switch (A) 634008137521", 246, 150,
     {"1": "ETH_A1", "2": "ETH_A2", "3": "ETH_A3", "6": "ETH_A6", "4": "ETH_A4", "5": "ETH_A5", "7": "ETH_A7",
      "8": "ETH_A8", "SH": "SHIELD", "9": "J1_YE", "10": "GND", "11": "J1_GN", "12": "GND"}, footprint=FP_RJ, props_at=(236, 133, 236, 135.5))
part("cybersnip:RJ45_LED_634008137521", "J2", "RJ45 device (B) 634008137521", 374, 150,
     {"1": "ETH_B1", "2": "ETH_B2", "3": "ETH_B3", "6": "ETH_B6", "4": "ETH_T4", "5": "ETH_T5", "7": "ETH_T7",
      "8": "ETH_T8", "SH": "SHIELD", "9": "J2_YE", "10": "GND", "11": "J2_GN", "12": "GND"}, r=180, footprint=FP_RJ, props_at=(366, 164.5, 366, 167))
def relay(ref, x, y, k, a1, a2):
    part("cybersnip:TQ2SA-L2-3V", ref, "TQ2SA-L2-3V", x, y,
         {"1": "VDD", "5": f"{k}_SET_D", "10": "VDD", "6": f"{k}_RST_D",
          "3": f"ETH_T{a1}", "4": f"ETH_B{a1}", "2": "NC",
          "8": f"ETH_T{a2}", "7": f"ETH_B{a2}", "9": "NC"},
         props_at=(x + 22, y - 1.27, x + 22, y + 1.27), footprint="cybersnip:Relay_Panasonic_TQ2SA")
relay("K1", 310, 130, "K1", 2, 1)  # contacts swapped: fewer crossings in the layout
relay("K2", 310, 182, "K2", 3, 6)
for i, (sig, drain) in enumerate((("K1_SET", "K1_SET_D"), ("K1_RESET", "K1_RST_D"),
                                   ("K2_SET", "K2_SET_D"), ("K2_RESET", "K2_RST_D"))):
    qx = 247 + i * 42
    part("Transistor_FET:AO3400A", f"Q{i+1}", "AO3400A", qx, 232, {"1": sig, "3": drain, "2": "GND"},
         footprint="Package_TO_SOT_SMD:SOT-23", props_at=(qx + 4.5, 230.7, qx + 4.5, 233.3))
    part(R, f"R{i+6}", "100k", qx - 22, 232, {"1": sig, "2": "GND"}, footprint=FP_R,
         props_at=(qx - 20.5, 230.7, qx - 20.5, 233.3))
    part("Device:D", f"D{i+3}", "1N4148W", qx + 15, 232, {"1": "VDD", "2": drain}, r=270,
         footprint="Diode_SMD:D_SOD-123", props_at=(qx + 17, 230.7, qx + 17, 233.3))
part(R, "R10", "1M", 370, 195, {"1": "SHIELD", "2": "GND"}, footprint="Resistor_SMD:R_1206_3216Metric")
part(C, "C11", "1n/2kV", 384, 195, {"1": "SHIELD", "2": "GND"}, footprint="Capacitor_SMD:C_1206_3216Metric")

# =============================================================== POE
box(415, 20, 580, 250, "PoE input (IEEE 802.3af), PoE assembly only")
P = {"variant": "PoE"}
part("cybersnip:749022011", "T1", "749022011", 480, 62,
     {"23": "ETH_A1", "22": "ETH_A2", "24": "CT_12", "20": "ETH_A3", "19": "ETH_A6", "21": "CT_36",
      "17": "ETH_A4", "16": "ETH_A5", "18": "CT_45", "14": "ETH_A7", "13": "ETH_A8", "15": "CT_78",
      "2": "ETH_T1", "3": "ETH_T2", "1": "NC", "5": "ETH_T3", "6": "ETH_T6", "4": "NC",
      "8": "ETH_T4", "9": "ETH_T5", "7": "NC", "11": "ETH_T7", "12": "ETH_T8", "10": "NC"},
     footprint="cybersnip:LAN_Wuerth_749022011", props_at=(467, 36.5, 480, 36.5), **P)
text("Line side (J1) on the left = pins 13-24, only this\nside carries PoE. Device side on the right: taps open.", 440, 91, 1.3)
for ref, x, a, b_ in (("BR1", 450, "CT_12", "CT_36"), ("BR2", 500, "CT_45", "CT_78")):
    part("Diode_Bridge:MB6S", ref, "MB6S", x, 120, {BR_AC1: a, BR_AC2: b_, BR_P: "POE_P", BR_N: "POE_N"},
         footprint="Package_TO_SOT_SMD:TO-269AA", props_at=(x + 6, 112, x + 6, 114.5), **P)
part("Diode:SMAJ58A", "D1", "SMAJ58A", 545, 120, {"1": "POE_P", "2": "POE_N"}, r=270, footprint="Diode_SMD:D_SMA", props_at=(549, 118.7, 549, 121.3), **P)
part("Device:FerriteBead", "FB1", "MMZ2012S102A", 440, 160, {"1": "POE_P", "2": "VIN_P"}, footprint="Inductor_SMD:L_0805_2012Metric", props_at=(443, 158.7, 443, 161.3), **P)
part("Device:FerriteBead", "FB2", "MMZ2012S102A", 440, 190, {"1": "POE_N", "2": "VIN_N"}, footprint="Inductor_SMD:L_0805_2012Metric", props_at=(443, 188.7, 443, 191.3), **P)
part("cybersnip:Ag9903-LPB", "PS1", "Ag9903-LPB", 500, 165, {"4": "VIN_P", "5": "VIN_N", "1": "VPOE", "2": "GND", "3": "NC"},
     footprint="cybersnip:PoE_Silvertel_Ag9900-LPB", props_at=(490, 154, 500, 154), **P)
part(C, "C16", "4n7/2kV", 480, 200, {"1": "VIN_P", "2": "GND"}, footprint=FP_C12, **P)
part(C, "C17", "4n7/2kV", 500, 200, {"1": "VIN_N", "2": "GND"}, footprint=FP_C12, **P)
part("Device:C_Polarized", "C18", "150u/6V3 Polymer", 535, 165, {"1": "VPOE", "2": "GND"}, footprint="Capacitor_Tantalum_SMD:CP_EIA-3528-21_Kemet-B", **P)
part(C, "C19", "10u", 562, 165, {"1": "VPOE", "2": "GND"}, footprint=FP_C, **P)
for ref, x in (("R22", 535), ("R23", 558)):
    part(R, ref, "30R/1W", x, 200, {"1": "VPOE", "2": "GND"}, footprint="Resistor_SMD:R_2512_6332Metric", **P)
text("R22 || R23 = base load 220 mA / 0.73 W: PS1 needs min. 200 mA, otherwise the\nswitch may turn PoE off. Heat source: keep away from batteries and antenna.\nIsolation: at least 3 mm between ETH_A*, CT_*, POE_*, VIN_* and GND on all\nlayers, no ground plane under the PoE side. Only T1, PS1, C16, C17 bridge\nthe barrier; R24-R31 are therefore 1206 (pad spacing).", 420, 226, 1.3)

box(215, 255, 580, 300, "Links instead of the transformer, battery assembly only (do NOT fit for PoE operation)")
for i, n in enumerate("12364578"):
    part(R, f"R{24 + i}", "0R", 240 + i * 42, 280, {"1": f"ETH_A{n}", "2": f"ETH_T{n}"}, footprint="Resistor_SMD:R_1206_3216Metric", variant="battery")

# =============================================================== NOTES
box(265, 20, 405, 92, "Notes")
text(
    "1) SET pulse (approx. 10 ms) = connected: contacts 3-4 / 8-7 closed.\n"
    "   RESET pulse = disconnected. Latching: no holding current, the state\n"
    "   is kept even without supply.\n"
    "2) K1 disconnects pair 1/2, K2 disconnects pair 3/6. Without these pairs\n"
    "   neither 10/100/1000BASE-T nor 2.5G/10G can link (autonegotiation).\n"
    "   Pairs 4/5 and 7/8 stay connected. PoE reaches J2 only in the battery\n"
    "   assembly (mode B), not in the PoE assembly.\n"
    "3) VDD = PoE 3.3 V or battery direct: the Wio-E5 works from 1.8 to 3.6 V.\n"
    "   Fresh L91 cells are at approx. 3.6 V open circuit (upper limit, check).\n"
    "   Relays 3 V: operate voltage approx. 2.25 V -> the firmware reports\n"
    "   low battery in good time before that.\n"
    "4) C5 (100 uF) buffers the PoE/battery switch-over and contact\n"
    "   interruptions. PB4 measures VBAT/2, PB5 = PoE present (class C).\n"
    "5) Leave U1 pin 28 (PB0) open. BOOT (PB13) only for the factory bootloader.\n"
    "6) All SMD: J4 = JST PH for a 2xAA holder with cable, J1/J2 = Wuerth 634008137521,\n"
    "   K1/K2 = Panasonic TQ2SA-L2-3V (coil + on pins 1 and 10),\n"
    "   SW2 = Wuerth 430182130816 (pads 1+3 = NRST, 2+4 = GND).\n"
    "   SW2 only restarts the controller, the relays keep their state.\n"
    "   AE1 = Pulse W3013: at the edge, min. 10 mm from the corner, keep-out\n"
    "   10.8 x 8.25 mm on all layers, RF trace 50 ohms. Fit C12/R11/C13\n"
    "   after measuring in the finished enclosure.\n"
    "7) Route the Ethernet pairs as 100 ohm differential pairs, short and\n"
    "   symmetrical, across the relays.", 268, 28, 1.3)

# ---------------------------------------------------------------- output
libs = "\n".join(libsym(l)[0] for l in used_libs)
doc = f'''(kicad_sch (version 20250114) (generator "eeschema") (generator_version "9.0") (uuid "{ROOT}") (paper "A2")
(title_block (title "cybersnip - network disconnector, universal") (date "2026-12-17") (rev "2.0 draft") (company "cybersnip") (comment 1 "Out-of-band network kill switch over LoRa"))
(lib_symbols
{libs}
)
{chr(10).join(items)}
(sheet_instances (path "/" (page "1")))
(embedded_fonts no)
)
'''
open(OUT, "w").write(doc)
import json
json.dump({f"{r}.{p}": n for (r, p), n in netmap.items()}, open(os.path.join(os.path.dirname(OUT), "expected_nets.json"), "w"), indent=1, sort_keys=True)
print("written:", OUT, len(netmap), "pins")

# Project library + project files, so that KiCad knows the Wio-E5 symbol
D = os.path.dirname(OUT)
open(os.path.join(D, "cybersnip.kicad_sym"), "w").write(
    '(kicad_symbol_lib (version 20241209) (generator "cybersnip") (generator_version "9.0")\n' + WIO_E5 + "\n" + LAN + "\n" + PSE + "\n" + TQ2 + "\n" + RJ + "\n)\n")
open(os.path.join(D, "sym-lib-table"), "w").write(
    '(sym_lib_table\n  (version 7)\n  (lib (name "cybersnip")(type "KiCad")(uri "${KIPRJMOD}/cybersnip.kicad_sym")(options "")(descr "cybersnip project symbols"))\n)\n')
pro = os.path.join(D, "cybersnip-universal.kicad_pro")
if not os.path.exists(pro):
    open(pro, "w").write('{\n  "meta": {"filename": "cybersnip-universal.kicad_pro", "version": 3},\n  "sheets": [],\n  "text_variables": {}\n}\n')
