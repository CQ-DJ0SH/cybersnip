"""Access to ChirpStack: device list and downlinks over gRPC, uplinks over the MQTT integration."""
import base64
import json
import logging
import os
import time

import grpc
from chirpstack_api import api

from . import db

log = logging.getLogger("cybersnip.chirpstack")

SERVER = os.environ.get("CHIRPSTACK_SERVER", "127.0.0.1:8080")
KEY_FILE = os.environ.get("CHIRPSTACK_API_KEY_FILE", "/etc/cybersnip/chirpstack-api-key")
MQTT_HOST = os.environ.get("MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))

COMMAND_PORT = 10          # firmware/README.md
UPDATE_PORT = 11
UPDATE_ERRORS = ["none", "format", "too large", "wrong variant", "version not newer", "checksum", "signature", "flash",
                 "timeout", "aborted", "too many transfers"]
STATES = ["unknown", "connected", "disconnected", "unknown"]

_channel = None


def _auth():
    return [("authorization", "Bearer " + open(KEY_FILE).read().strip())]


def _stub(cls):
    global _channel
    if _channel is None:
        _channel = grpc.insecure_channel(SERVER)
    return cls(_channel)


def devices(application_id: str) -> list:
    """All devices of an application: dev_eui, name, tags, last_seen."""
    out, offset = [], 0
    while True:
        page = _stub(api.DeviceServiceStub).List(
            api.ListDevicesRequest(limit=200, offset=offset, application_id=application_id), metadata=_auth())
        for d in page.result:
            out.append({"dev_eui": d.dev_eui, "name": d.name, "tags": dict(d.tags),
                        "last_seen": d.last_seen_at.seconds or None})
        offset += len(page.result)
        if not page.result or offset >= page.total_count:
            return out


def profile_id(tenant_id: str) -> str:
    found = _stub(api.DeviceProfileServiceStub).List(
        api.ListDeviceProfilesRequest(limit=100, tenant_id=tenant_id), metadata=_auth()).result
    if not found:
        raise RuntimeError("the tenant has no device profile in ChirpStack")
    return found[0].id


def create_device(tenant_id: str, application_id: str, dev_eui: str, name: str, app_key: str) -> None:
    stub = _stub(api.DeviceServiceStub)
    stub.Create(api.CreateDeviceRequest(device=api.Device(
        dev_eui=dev_eui, name=name, application_id=application_id, device_profile_id=profile_id(tenant_id),
        join_eui="0000000000000000")), metadata=_auth())
    # LoRaWAN 1.0.x: ChirpStack expects the AppKey in the nwk_key field.
    stub.CreateKeys(api.CreateDeviceKeysRequest(device_keys=api.DeviceKeys(dev_eui=dev_eui, nwk_key=app_key)),
                    metadata=_auth())


def command_bytes(action: str, reconnect_min: int | None = None) -> bytes:
    if action == "connect":
        return bytes([2])
    if action == "disconnect" and reconnect_min:
        return bytes([3, reconnect_min >> 8, reconnect_min & 255])
    if action == "disconnect":
        return bytes([1])
    raise ValueError("unknown action")


def enqueue(dev_eui: str, data: bytes, port: int = COMMAND_PORT) -> None:
    stub = _stub(api.DeviceServiceStub)
    # an older command that is still waiting must not be executed after the new one; a fragment of a
    # firmware update lost this way is simply asked for again by the device
    stub.FlushQueue(api.FlushDeviceQueueRequest(dev_eui=dev_eui), metadata=_auth())
    stub.Enqueue(api.EnqueueDeviceQueueItemRequest(queue_item=api.DeviceQueueItem(
        dev_eui=dev_eui, confirmed=False, f_port=port, data=data)), metadata=_auth())


def fragment_count(fw) -> int:
    return (len(fw["image"]) + fw["fragment"] - 1) // fw["fragment"]


def handle_update_report(dev_eui: str, data: bytes) -> None:
    """Report of the device on port 11 (6 bytes): answer with the fragment it asks for.
    Same rules as firmware/tools/ota_update.py."""
    if len(data) != 6 or data[0] != 1:
        return
    row = db.one("select update_fw from snips where dev_eui=? and update_state in ('requested','receiving')", dev_eui)
    if row is None:
        return
    fw = db.one("select * from firmware where id=?", row["update_fw"])
    if fw is None:
        return
    state, error = data[1] >> 4, data[1] & 15
    version, index = int.from_bytes(data[2:4], "big"), int.from_bytes(data[4:6], "big")
    now = int(time.time())
    if state == 1 and version == fw["version"] and index < fragment_count(fw):
        part = bytes(fw["image"])[index * fw["fragment"]:(index + 1) * fw["fragment"]]
        enqueue(dev_eui, bytes([2]) + index.to_bytes(2, "big") + part, UPDATE_PORT)
        db.run("update snips set update_state='receiving', update_next=?, last_seen=? where dev_eui=?", index, now, dev_eui)
    elif state == 2:      # image accepted; the device restarts and reports the new version in its status message
        db.run("update snips set update_state='ready', update_next=?, last_seen=? where dev_eui=?",
               fragment_count(fw), now, dev_eui)
    elif state == 3:
        db.run("update snips set update_state='failed', update_error=?, last_seen=? where dev_eui=?",
               UPDATE_ERRORS[error] if error < len(UPDATE_ERRORS) else str(error), now, dev_eui)
    else:
        enqueue(dev_eui, bytes(fw["start"]), UPDATE_PORT)


def handle_uplink(dev_eui: str, port: int, data: bytes) -> None:
    """Heartbeat (port 1, 2 bytes) and status (port 2, 7 bytes) of the firmware; update reports on port 11."""
    if port == UPDATE_PORT:
        handle_update_report(dev_eui, data)
        return
    if not ((port == 1 and len(data) == 2) or (port == 2 and len(data) == 7)):
        return
    state = STATES[data[0] & 3]
    battery_mv = (120 + data[1]) * 10
    version = data[2] if port == 2 else None
    row = db.one("select pending from snips where dev_eui=?", dev_eui)
    if row is None:
        return
    done = row["pending"] is not None and state == {"disconnect": "disconnected", "connect": "connected"}.get(row["pending"])
    db.run("update snips set state=?, battery_mv=?, last_seen=?, version=coalesce(?, version),"
           " pending=case when ? then null else pending end where dev_eui=?",
           state, battery_mv, int(time.time()), version, 1 if done else 0, dev_eui)
    if version is not None:
        # the restarted device reports the new version: the update is finished
        db.run("update snips set update_state=null, update_fw=null, update_next=null, update_error=null where dev_eui=?"
               " and update_state='ready' and exists (select 1 from firmware f where f.id=update_fw and f.version<=?)",
               dev_eui, version)


def mqtt_loop() -> None:
    """Runs in a thread; reconnects by itself."""
    import paho.mqtt.client as mqtt

    def on_connect(client, userdata, flags, reason, properties=None):
        client.subscribe("application/+/device/+/event/up")
        log.info("mqtt connected")

    def on_message(client, userdata, msg):
        try:
            m = json.loads(msg.payload)
            handle_uplink(m["deviceInfo"]["devEui"].lower(), int(m.get("fPort", 0)), base64.b64decode(m.get("data", "")))
        except Exception:
            log.exception("uplink not understood")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    client.reconnect_delay_set(1, 60)
    while True:
        try:
            client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
            client.loop_forever(retry_first_connection=True)
        except Exception:
            log.exception("mqtt connection failed")
            time.sleep(10)
