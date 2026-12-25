#!/usr/bin/env python3
"""Server side of the firmware update over LoRaWAN (port 11).

  ota_update.py info   firmware.bin --version 5              shows the START downlink and the number of fragments
  ota_update.py answer firmware.bin --version 5 0110000500 03  downlink for one uplink of the device
  ota_update.py chirpstack firmware.bin --version 5 --application ID --dev-eui EUI [--host localhost]

The update key is read from include/secrets.h (or --key with 64 hex digits). The device only accepts an image
whose version is higher than the running one and whose variant matches."""
import argparse, base64, hashlib, hmac, json, pathlib, re, struct, sys, zlib

PORT = 11
VARIANTS = {"battery": 0, "universal": 1}
STATES = ["idle", "receiving", "ready", "failed"]
ERRORS = ["none", "format", "too large", "wrong variant", "version not newer", "checksum", "signature", "flash",
          "timeout", "aborted", "too many transfers"]


class Update:
    def __init__(self, image: bytes, version: int, variant: int, key: bytes, fragment: int = 48):
        if fragment % 8 or not 8 <= fragment <= 240:
            raise ValueError("fragment size must be a multiple of 8 from 8 to 240")
        if len(key) != 32:
            raise ValueError("the update key must have 32 bytes")
        self.image, self.version, self.fragment = image, version, fragment
        head = struct.pack(">IIHBB", len(image), zlib.crc32(image), version, variant, fragment)
        tag = hmac.new(key, head + image, hashlib.sha256).digest()[:16]
        self.start = bytes([1]) + head + tag
        self.count = (len(image) + fragment - 1) // fragment

    def data(self, index: int) -> bytes:
        part = self.image[index * self.fragment:(index + 1) * self.fragment]
        return bytes([2]) + struct.pack(">H", index) + part

    def answer(self, uplink: bytes):
        """Returns (downlink or None, text) for a report of the device."""
        if len(uplink) != 6 or uplink[0] != 1:
            return None, "not an update report"
        state, error = uplink[1] >> 4, uplink[1] & 15
        version, index = struct.unpack(">HH", uplink[2:])
        text = f"{STATES[state] if state < 4 else state}, version {version}, next fragment {index}/{self.count}"
        if state == 1 and version == self.version and index < self.count:
            return self.data(index), text
        if state == 2:
            return None, text + ": image accepted, the device restarts"
        if state == 3:
            return None, text + f": {ERRORS[error] if error < len(ERRORS) else error}"
        return self.start, text + ": sending START"


def read_key(path: pathlib.Path) -> bytes:
    m = re.search(r"UPDATE_KEY\[32\]\s*=\s*\{([^}]*)\}", path.read_text())
    if not m:
        sys.exit(f"No UPDATE_KEY in {path}. Run tools/generate_keys.py.")
    return bytes(int(x, 16) for x in re.findall(r"0x[0-9A-Fa-f]{2}", m.group(1)))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mode", choices=["info", "answer", "chirpstack"])
    p.add_argument("image", type=pathlib.Path, help=".pio/build/<environment>/firmware.bin")
    p.add_argument("uplink", nargs="?", help="report of the device in hex (mode answer)")
    p.add_argument("--version", type=int, required=True, help="FW_VERSION of the image")
    p.add_argument("--variant", choices=VARIANTS, default="battery")
    p.add_argument("--fragment", type=int, default=48, help="bytes per downlink; 48 fits every data rate")
    p.add_argument("--key", help="update key, 64 hex digits; default: include/secrets.h")
    p.add_argument("--host", default="localhost")
    p.add_argument("--mqtt-port", type=int, default=1883)
    p.add_argument("--application")
    p.add_argument("--dev-eui")
    a = p.parse_args()
    secrets = pathlib.Path(__file__).resolve().parent.parent / "include" / "secrets.h"
    key = bytes.fromhex(a.key) if a.key else read_key(secrets)
    image = a.image.read_bytes()
    if not image:
        sys.exit(f"{a.image} is empty.")
    try:
        up = Update(image, a.version, VARIANTS[a.variant], key, a.fragment)
    except ValueError as e:
        sys.exit(str(e))

    if a.mode == "info":
        print(f"Image: {len(up.image)} bytes, {up.count} fragments of {up.fragment} bytes, version {up.version}")
        print(f"START downlink, port {PORT}: {up.start.hex()}")
    elif a.mode == "answer":
        down, text = up.answer(bytes.fromhex(a.uplink or ""))
        print(text)
        if down:
            print(f"Downlink, port {PORT}: {down.hex()}")
    else:
        chirpstack(a, up)


def chirpstack(a, up):
    """ChirpStack 4, MQTT integration with JSON. Not yet tried against a real server."""
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        sys.exit("This mode needs the package paho-mqtt (pip install paho-mqtt).")
    if not a.application or not a.dev_eui:
        sys.exit("--application and --dev-eui are required.")
    eui = a.dev_eui.lower()
    topic = f"application/{a.application}/device/{eui}"

    def send(client, payload):
        client.publish(f"{topic}/command/down", json.dumps(
            {"devEui": eui, "confirmed": False, "fPort": PORT, "data": base64.b64encode(payload).decode()}))

    def on_connect(client, *_):
        client.subscribe(f"{topic}/event/up")
        send(client, up.start)
        print("START queued. It reaches the device after its next uplink.")

    def on_message(client, _, msg):
        event = json.loads(msg.payload)
        if event.get("fPort") != PORT:
            return
        down, text = up.answer(base64.b64decode(event.get("data", "")))
        print(text)
        if down:
            send(client, down)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect, client.on_message = on_connect, on_message
    client.connect(a.host, a.mqtt_port)
    client.loop_forever()


if __name__ == "__main__":
    main()
