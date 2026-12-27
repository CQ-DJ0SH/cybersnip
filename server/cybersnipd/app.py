"""cybersnip service: API for the apps and the dashboard, in front of ChirpStack.

Runs behind nginx on 127.0.0.1. nginx terminates TLS, demands a client certificate of the
cybersnip CA and passes its serial number on. There are no user names and no passwords:
the certificate decides which tenant a request belongs to and whether it may change the setup.
"""
import hashlib
import logging
import os
import re
import threading
import time

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import certs as cert_store, chirpstack, db, firmware as fw_store, system

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("cybersnip")

HOLD_SECONDS = 3
PENDING_TIMEOUT_S = 6 * 3600      # a command not confirmed after this time is no longer shown as pending
LOG_PAGE = 200                    # entries of the log per request; older ones are fetched with ?before=
LOG_KEEP_DAYS = 90                # log entries older than this are deleted
OFFLINE_AFTER_S = 3 * 5 * 60      # no contact for three heartbeat intervals: shown as offline
DEMO_VERSION = 4                  # firmware version a demo device reports until it is "updated"
DEMO_UPDATE_S = 30                # a simulated update takes this long
DEMO_VARIANT = 255                # placeholder images for demo devices; never offered to a real device
STATIC = os.path.join(os.path.dirname(__file__), "static")

app = FastAPI(title="cybersnip", docs_url=None, redoc_url=None, openapi_url=None)


# ---------------------------------------------------------------- authentication

class Client:
    def __init__(self, row):
        self.serial = row["serial"]
        self.tenant_id = row["tenant_id"]
        self.name = row["name"]
        self.role = row["role"]


def client(x_client_verify: str = Header(""), x_client_serial: str = Header("")) -> Client:
    if x_client_verify != "SUCCESS" or not x_client_serial:
        raise HTTPException(401, "client certificate required")
    row = db.one("select * from certs where serial=? and revoked=0", x_client_serial.upper().lstrip("0") or "0")
    if row is None:
        raise HTTPException(403, "certificate not registered or revoked")
    return Client(row)


def admin(c: Client = Depends(client)) -> Client:
    if c.role != "admin":
        raise HTTPException(403, "this certificate may switch, but not change the setup")
    return c


def note(c: Client, action: str, detail: str) -> None:
    db.run("insert into log (ts, tenant_id, who, action, detail) values (?,?,?,?,?)",
           int(time.time()), c.tenant_id, c.name, action, detail)


def prune_log(now: int | None = None) -> int:
    """Deletes the log entries past the retention period and returns how many went."""
    limit = (now if now is not None else int(time.time())) - LOG_KEEP_DAYS * 86400
    return db.run("delete from log where ts < ?", limit)


def prune_loop() -> None:
    while True:
        try:
            gone = prune_log()
            if gone:
                log.info("log: %d entries older than %d days deleted", gone, LOG_KEEP_DAYS)
        except Exception:
            log.exception("log: deleting old entries failed")
        time.sleep(6 * 3600)


# ---------------------------------------------------------------- demo devices

def _seed(dev_eui: str) -> int:
    return int(hashlib.sha256(dev_eui.encode()).hexdigest()[:8], 16)


def _offer(row, firmware: list):
    """The newest image this snip could take, or None. Unknown version: nothing is offered."""
    version = row["version"] if row["version"] is not None else (DEMO_VERSION if row["demo"] else None)
    if version is None:
        return None
    fit = [f for f in firmware if f["version"] > version and (f["dev_eui"] in (None, row["dev_eui"]))
           and (f["variant"] == DEMO_VARIANT) == bool(row["demo"]) and f.get("active", 1)]
    return max(fit, key=lambda f: (f["version"], f["dev_eui"] is not None), default=None)


def _finish_demo_updates(tenant_id: int) -> None:
    now = int(time.time())
    for r in db.query("select s.dev_eui, f.version from snips s join firmware f on f.id=s.update_fw"
                      " where s.tenant_id=? and s.demo=1 and s.update_state='receiving' and s.update_since<=?",
                      tenant_id, now - DEMO_UPDATE_S):
        db.run("update snips set version=?, update_state=null, update_fw=null, update_since=null where dev_eui=?",
               r["version"], r["dev_eui"])


def _update_view(row, firmware: list) -> dict:
    now = int(time.time())
    offer = _offer(row, firmware)
    out = {"available": offer["version"] if offer else None, "state": row["update_state"], "progress": None,
           "target": None, "error": row["update_error"]}
    if row["update_state"]:
        fw = next((f for f in firmware if f["id"] == row["update_fw"]), None)
        out["target"] = fw["version"] if fw else None
        if row["demo"]:
            out["progress"] = min(99, int(100 * (now - (row["update_since"] or now)) / DEMO_UPDATE_S))
        elif fw:
            out["progress"] = min(100, int(100 * (row["update_next"] or 0) / max(1, fw["fragments"])))
        out["available"] = None
    return out


def _view(row, firmware: list = ()) -> dict:
    """A snip as the apps and the dashboard see it."""
    now = int(time.time())
    battery_mv, last_seen, pending = row["battery_mv"], row["last_seen"], row["pending"]
    if row["demo"]:
        # simulated: a plausible battery voltage and a heartbeat within the last 5 minutes
        s = _seed(row["dev_eui"])
        battery_mv = 2900 + s % 500
        last_seen = now - (now + s) % 300
        if s % 17 == 0:               # a few demo devices are out of reach, to show the warning
            last_seen = now - 3 * 3600 - s % 3600
    elif pending and row["pending_since"] and now - row["pending_since"] > PENDING_TIMEOUT_S:
        pending = None
    return {"dev_eui": row["dev_eui"], "name": row["name"], "level": row["level"], "position": row["position"],
            "state": row["state"], "pending": pending, "demo": bool(row["demo"]),
            "battery_v": None if battery_mv is None else round(battery_mv / 1000, 2),
            "last_seen": last_seen, "offline": last_seen is None or now - last_seen > OFFLINE_AFTER_S,
            "version": row["version"] if row["version"] is not None else (DEMO_VERSION if row["demo"] else None),
            "update": _update_view(row, firmware)}


# ---------------------------------------------------------------- reading

@app.get("/api/v1/me")
def me(c: Client = Depends(client)):
    t = db.one("select slug, name from tenants where id=?", c.tenant_id)
    return {"tenant": t["name"], "tenant_slug": t["slug"], "name": c.name, "role": c.role}


@app.get("/api/v1/config")
def config(c: Client = Depends(client)):
    """Everything an app needs: the three levels, their eight positions and the snips."""
    t = db.one("select name from tenants where id=?", c.tenant_id)
    names = {r["no"]: r["name"] for r in db.query("select no, name from levels where tenant_id=?", c.tenant_id)}
    groups = {(r["level"], r["position"]): r["name"]
              for r in db.query("select level, position, name from groups where tenant_id=?", c.tenant_id)}
    _finish_demo_updates(c.tenant_id)
    firmware = [dict(r) for r in db.query(
        "select id, version, variant, dev_eui, active, (length(image) + fragment - 1) / fragment as fragments"
        " from firmware where tenant_id=?", c.tenant_id)]
    snips = [_view(r, firmware) for r in db.query(
        "select * from snips where tenant_id=? order by position is null, position, name", c.tenant_id)]
    levels = []
    for no in range(1, db.LEVELS + 1):
        mine = [s for s in snips if s["level"] == no]
        positions = []
        for p in range(1, db.POSITIONS + 1):
            inside = [s for s in mine if s["position"] == p]
            positions.append({"position": p, "name": groups.get((no, p)), "used": (no, p) in groups,
                              "devices": len(inside),
                              "disconnected": sum(1 for s in inside if s["state"] == "disconnected")})
        levels.append({"no": no, "name": names.get(no, f"Level {no}"), "groups": positions, "snips": mine})
    return {"tenant": t["name"], "hold_seconds": HOLD_SECONDS, "role": c.role, "levels": levels,
            "server_time": int(time.time())}


@app.get("/api/v1/log")
def recent(before: int | None = None, c: Client = Depends(client)):
    """The newest entries; with before=<id> the ones older than that entry. A full page means there may be more."""
    return [dict(r) for r in db.query(
        "select id, ts, who, action, detail from log where tenant_id=? and id < ? order by id desc limit ?",
        c.tenant_id, before if before is not None else 2 ** 62, LOG_PAGE)]


# ---------------------------------------------------------------- switching

class Command(BaseModel):
    target: str = Field(pattern="^(all|level|group|device)$")
    action: str = Field(pattern="^(disconnect|connect)$")
    level: int | None = Field(default=None, ge=1, le=db.LEVELS)
    position: int | None = Field(default=None, ge=1, le=db.POSITIONS)
    dev_eui: str | None = None
    reconnect_min: int | None = Field(default=None, ge=1, le=1440)


@app.post("/api/v1/command")
def command(cmd: Command, c: Client = Depends(client)):
    """Master snip (all), one level, one group or one device."""
    where, args = "tenant_id=?", [c.tenant_id]
    if cmd.target in ("level", "group"):
        if cmd.level is None:
            raise HTTPException(422, "level missing")
        where, args = where + " and level=?", args + [cmd.level]
    if cmd.target == "group":
        if cmd.position is None:
            raise HTTPException(422, "position missing")
        where, args = where + " and position=?", args + [cmd.position]
    if cmd.target == "device":
        if not cmd.dev_eui:
            raise HTTPException(422, "dev_eui missing")
        where, args = where + " and dev_eui=?", args + [cmd.dev_eui.lower()]
    rows = db.query(f"select dev_eui, demo from snips where {where}", *args)
    if not rows:
        raise HTTPException(404, "no cybersnip there")
    if cmd.action == "connect" and cmd.reconnect_min:
        raise HTTPException(422, "reconnect_min belongs to disconnect")

    data = chirpstack.command_bytes(cmd.action, cmd.reconnect_min)
    new_state = "disconnected" if cmd.action == "disconnect" else "connected"
    now, sent, failed = int(time.time()), 0, []
    for r in rows:
        if r["demo"]:
            db.run("update snips set state=?, pending=null where dev_eui=?", new_state, r["dev_eui"])
            sent += 1
            continue
        try:
            chirpstack.enqueue(r["dev_eui"], data)
            db.run("update snips set pending=?, pending_since=? where dev_eui=?", cmd.action, now, r["dev_eui"])
            sent += 1
        except Exception as e:      # one unreachable device must not stop the others
            log.error("downlink for %s failed: %s", r["dev_eui"], e)
            failed.append(r["dev_eui"])
    scope = {"all": "all levels", "level": f"level {cmd.level}", "group": f"level {cmd.level} group {cmd.position}",
             "device": cmd.dev_eui}[cmd.target]
    note(c, cmd.action, f"{scope}: {sent} of {len(rows)}" + (f", reconnect after {cmd.reconnect_min} min" if cmd.reconnect_min else ""))
    return {"devices": len(rows), "sent": sent, "failed": failed}


# ---------------------------------------------------------------- setup (admin certificates)

class Name(BaseModel):
    name: str = Field(max_length=40)


@app.put("/api/v1/levels/{no}")
def rename_level(no: int, body: Name, c: Client = Depends(admin)):
    if not 1 <= no <= db.LEVELS or not body.name.strip():
        raise HTTPException(422, "level 1 to 3 and a name")
    db.run("insert into levels (tenant_id, no, name) values (?,?,?) on conflict (tenant_id, no) do update set name=excluded.name",
           c.tenant_id, no, body.name.strip())
    note(c, "setup", f"level {no} named {body.name.strip()}")
    return {"ok": True}


@app.put("/api/v1/levels/{no}/groups/{position}")
def set_group(no: int, position: int, body: Name, c: Client = Depends(admin)):
    """A name puts the position in use; an empty name frees it and takes its snips out of the group."""
    if not (1 <= no <= db.LEVELS and 1 <= position <= db.POSITIONS):
        raise HTTPException(422, "level 1 to 3, position 1 to 8")
    name = body.name.strip()
    if name:
        db.run("insert into groups (tenant_id, level, position, name) values (?,?,?,?)"
               " on conflict (tenant_id, level, position) do update set name=excluded.name", c.tenant_id, no, position, name)
    else:
        db.run("delete from groups where tenant_id=? and level=? and position=?", c.tenant_id, no, position)
        db.run("update snips set position=null where tenant_id=? and level=? and position=?", c.tenant_id, no, position)
    note(c, "setup", f"level {no} position {position}: {name or 'unused'}")
    return {"ok": True}


@app.get("/api/v1/devices/unassigned")
def unassigned(c: Client = Depends(admin)):
    """Devices of the tenant that exist in ChirpStack but are in none of the three columns yet."""
    t = db.one("select cs_application_id from tenants where id=?", c.tenant_id)
    known = {r["dev_eui"] for r in db.query("select dev_eui from snips")}
    return [{"dev_eui": d["dev_eui"], "name": d["name"]} for d in chirpstack.devices(t["cs_application_id"])
            if d["dev_eui"] not in known]


class NewSnip(BaseModel):
    dev_eui: str = Field(pattern="^[0-9a-fA-F]{16}$")
    level: int = Field(ge=1, le=db.LEVELS)
    name: str | None = Field(default=None, max_length=40)
    position: int | None = Field(default=None, ge=1, le=db.POSITIONS)
    app_key: str | None = Field(default=None, pattern="^[0-9a-fA-F]{32}$")   # only for a device new to ChirpStack


@app.post("/api/v1/snips")
def add_snip(body: NewSnip, c: Client = Depends(admin)):
    eui = body.dev_eui.lower()
    if db.one("select 1 from snips where dev_eui=?", eui):
        raise HTTPException(409, "this cybersnip is already placed")
    t = db.one("select * from tenants where id=?", c.tenant_id)
    existing = {d["dev_eui"]: d for d in chirpstack.devices(t["cs_application_id"])}
    if eui in existing:
        d = existing[eui]
    elif body.app_key:
        try:
            chirpstack.create_device(t["cs_tenant_id"], t["cs_application_id"], eui, body.name or eui, body.app_key.lower())
        except Exception as e:
            raise HTTPException(502, f"ChirpStack refused the device: {getattr(e, 'details', lambda: e)()}")
        d = {"name": body.name or eui, "tags": {}, "last_seen": None}
    else:
        raise HTTPException(404, "unknown DevEUI; give the AppKey to register a new device")
    if body.position and not db.one("select 1 from groups where tenant_id=? and level=? and position=?",
                                    c.tenant_id, body.level, body.position):
        raise HTTPException(422, "this position has no group")
    db.run("insert into snips (dev_eui, tenant_id, level, position, name, demo, state, last_seen) values (?,?,?,?,?,?,?,?)",
           eui, c.tenant_id, body.level, body.position, (body.name or d["name"]).strip(),
           1 if d["tags"].get("demo") == "true" else 0, "connected" if d["tags"].get("demo") == "true" else "unknown",
           d["last_seen"])
    note(c, "setup", f"{eui} added to level {body.level}")
    return {"ok": True}


class SnipChange(BaseModel):
    name: str | None = Field(default=None, max_length=40)
    level: int | None = Field(default=None, ge=1, le=db.LEVELS)
    position: int | None = Field(default=None, ge=0, le=db.POSITIONS)   # 0: no group


@app.put("/api/v1/snips/{dev_eui}")
def change_snip(dev_eui: str, body: SnipChange, c: Client = Depends(admin)):
    row = db.one("select * from snips where dev_eui=? and tenant_id=?", dev_eui.lower(), c.tenant_id)
    if row is None:
        raise HTTPException(404, "no such cybersnip")
    name = body.name.strip() if body.name and body.name.strip() else row["name"]
    level = body.level or row["level"]
    position = row["position"] if body.position is None else (body.position or None)
    if level != row["level"] and body.position is None:
        position = None             # the groups of another level are different ones
    if position and not db.one("select 1 from groups where tenant_id=? and level=? and position=?", c.tenant_id, level, position):
        raise HTTPException(422, "this position has no group")
    db.run("update snips set name=?, level=?, position=? where dev_eui=?", name, level, position, row["dev_eui"])
    note(c, "setup", f"{row['dev_eui']}: level {level}, position {position or '-'}, name {name}")
    return {"ok": True}


@app.delete("/api/v1/snips/{dev_eui}")
def remove_snip(dev_eui: str, c: Client = Depends(admin)):
    """Takes the tile off the dashboard. The device stays in ChirpStack."""
    if not db.run("delete from snips where dev_eui=? and tenant_id=?", dev_eui.lower(), c.tenant_id):
        raise HTTPException(404, "no such cybersnip")
    note(c, "setup", f"{dev_eui.lower()} removed")
    return {"ok": True}


# ---------------------------------------------------------------- firmware update

@app.post("/api/v1/snips/{dev_eui}/update")
def start_update(dev_eui: str, c: Client = Depends(admin)):
    """Starts the update to the newest image offered for this cybersnip."""
    row = db.one("select * from snips where dev_eui=? and tenant_id=?", dev_eui.lower(), c.tenant_id)
    if row is None:
        raise HTTPException(404, "no such cybersnip")
    if row["update_state"] in ("requested", "receiving", "ready"):
        raise HTTPException(409, "an update is already running")
    firmware = [dict(r) for r in db.query("select id, version, variant, dev_eui, active from firmware where tenant_id=?",
                                          c.tenant_id)]
    offer = _offer(row, firmware)
    if offer is None:
        raise HTTPException(404, "no newer firmware for this cybersnip")
    now = int(time.time())
    if row["demo"]:
        db.run("update snips set update_fw=?, update_state='receiving', update_next=0, update_error=null, update_since=?"
               " where dev_eui=?", offer["id"], now, row["dev_eui"])
    else:
        start = db.one("select start from firmware where id=?", offer["id"])["start"]
        try:
            chirpstack.enqueue(row["dev_eui"], bytes(start), chirpstack.UPDATE_PORT)
        except Exception as e:
            raise HTTPException(502, f"ChirpStack did not take the downlink: {e}")
        db.run("update snips set update_fw=?, update_state='requested', update_next=0, update_error=null, update_since=?"
               " where dev_eui=?", offer["id"], now, row["dev_eui"])
    note(c, "update", f"{row['dev_eui']}: firmware {offer['version']} started")
    return {"ok": True, "version": offer["version"]}


@app.delete("/api/v1/snips/{dev_eui}/update")
def abort_update(dev_eui: str, c: Client = Depends(admin)):
    row = db.one("select * from snips where dev_eui=? and tenant_id=?", dev_eui.lower(), c.tenant_id)
    if row is None or not row["update_state"]:
        raise HTTPException(404, "no update running")
    if not row["demo"] and row["update_state"] in ("requested", "receiving"):
        try:
            chirpstack.enqueue(row["dev_eui"], bytes([3]), chirpstack.UPDATE_PORT)
        except Exception as e:
            raise HTTPException(502, f"ChirpStack did not take the downlink: {e}")
    db.run("update snips set update_fw=null, update_state=null, update_next=null, update_error=null, update_since=null"
           " where dev_eui=?", row["dev_eui"])
    note(c, "update", f"{row['dev_eui']}: update aborted")
    return {"ok": True}


class NewFirmware(BaseModel):
    image: str = Field(max_length=170000)                 # base64
    version: int = Field(ge=1, le=65535)
    variant: str = Field(pattern="^(battery|universal|demo)$")
    key: str | None = Field(default=None, pattern="^[0-9a-fA-F]{64}$")   # UPDATE_KEY of the devices; not stored
    dev_eui: str | None = Field(default=None, pattern="^([0-9a-fA-F]{16})?$")
    fragment: int = 48


@app.get("/api/v1/firmware")
def firmware_list(c: Client = Depends(admin)):
    return fw_store.listing(c.tenant_id)


@app.post("/api/v1/firmware")
def firmware_upload(body: NewFirmware, c: Client = Depends(admin)):
    import base64
    import binascii
    try:
        image = base64.b64decode(body.image, validate=True)
    except binascii.Error:
        raise HTTPException(422, "the image is not valid base64")
    if body.variant != "demo" and not body.key:
        raise HTTPException(422, "the update key of the devices is needed to sign the image")
    try:
        fid = fw_store.store(c.tenant_id, image, body.version, body.variant,
                             bytes.fromhex(body.key) if body.variant != "demo" else bytes(32),
                             body.dev_eui or None, body.fragment)
    except ValueError as e:
        raise HTTPException(422, str(e))
    note(c, "firmware", f"version {body.version} ({body.variant}) uploaded, {len(image)} bytes")
    return {"ok": True, "id": fid}


class Offer(BaseModel):
    active: bool


@app.put("/api/v1/firmware/{fid}")
def firmware_offer(fid: int, body: Offer, c: Client = Depends(admin)):
    """Chooses whether an image is offered as an update."""
    if not db.run("update firmware set active=? where id=? and tenant_id=?", 1 if body.active else 0, fid, c.tenant_id):
        raise HTTPException(404, "no such image")
    note(c, "firmware", f"image {fid} {'offered' if body.active else 'no longer offered'}")
    return {"ok": True}


@app.delete("/api/v1/firmware/{fid}")
def firmware_delete(fid: int, c: Client = Depends(admin)):
    if db.one("select 1 from snips where update_fw=? and update_state in ('requested','receiving','ready')", fid):
        raise HTTPException(409, "an update with this image is running")
    if not db.run("delete from firmware where id=? and tenant_id=?", fid, c.tenant_id):
        raise HTTPException(404, "no such image")
    db.run("update snips set update_fw=null, update_state=null, update_error=null where update_fw=?", fid)
    note(c, "firmware", f"image {fid} deleted")
    return {"ok": True}


# ---------------------------------------------------------------- certificates

class NewCert(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    role: str = Field(pattern="^(admin|operator)$")
    password: str = Field(min_length=8, max_length=128)


@app.get("/api/v1/certs")
def cert_list(c: Client = Depends(admin)):
    return [{"serial": r["serial"], "name": r["name"], "role": r["role"], "created": r["created"],
             "revoked": bool(r["revoked"]), "own": r["serial"] == c.serial}
            for r in db.query("select * from certs where tenant_id=? order by created desc", c.tenant_id)]


@app.post("/api/v1/certs")
def cert_issue(body: NewCert, c: Client = Depends(admin)):
    """Issues a client certificate for this tenant. The PKCS#12 file is returned once, as a file and as a
    QR code of the same file, and not kept on the server."""
    import base64
    tenant = db.one("select * from tenants where id=?", c.tenant_id)
    try:
        serial, data, compact = cert_store.issue(tenant, body.name, body.role, body.password)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        log.error("certificate not issued: %s", e)
        raise HTTPException(500, "the certificate could not be issued")
    note(c, "certificate", f"{body.name} ({body.role}) issued, serial {serial[:8]}")
    stem = "".join(ch if ch.isalnum() else "-" for ch in f"cybersnip-{tenant['slug']}-{body.name}").lower()
    try:
        qr = cert_store.qr_svg(compact)
    except Exception as e:                      # the file is what counts; the code is a convenience
        log.warning("no QR code for the certificate: %s", e)
        qr = None
    return {"serial": serial, "filename": stem + ".p12", "p12": base64.b64encode(data).decode(), "qr": qr}


@app.delete("/api/v1/certs/{serial}")
def cert_revoke(serial: str, c: Client = Depends(admin)):
    if serial.upper() == c.serial:
        raise HTTPException(409, "this is the certificate you are using; revoke it with another one")
    if not db.run("update certs set revoked=1 where serial=? and tenant_id=?", serial.upper(), c.tenant_id):
        raise HTTPException(404, "no such certificate")
    note(c, "certificate", f"serial {serial.upper()[:8]} revoked")
    return {"ok": True}


@app.delete("/api/v1/certs/{serial}/entry")
def cert_delete(serial: str, c: Client = Depends(admin)):
    """Removes a certificate from the list. An unknown serial number is refused like a revoked one,
    so a deleted certificate stops working as well."""
    if serial.upper() == c.serial:
        raise HTTPException(409, "this is the certificate you are using; delete it with another one")
    row = db.one("select name from certs where serial=? and tenant_id=?", serial.upper(), c.tenant_id)
    if row is None:
        raise HTTPException(404, "no such certificate")
    db.run("delete from certs where serial=? and tenant_id=?", serial.upper(), c.tenant_id)
    note(c, "certificate", f"{row['name']} deleted, serial {serial.upper()[:8]}")
    return {"ok": True}


# ---------------------------------------------------------------- about and hardware

@app.get("/api/v1/about")
def about(c: Client = Depends(client)):
    """Version of the service and where the manual and the sources are."""
    return system.about()


@app.get("/api/v1/hardware")
def hardware(c: Client = Depends(admin)):
    """Facts about the server and the load figures of the last 24 hours."""
    return system.hardware()


# ---------------------------------------------------------------- dashboard

@app.get("/")
def dashboard(c: Client = Depends(client)):
    return FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-cache"})


@app.get("/static/{name}")
def static(name: str, c: Client = Depends(client)):
    if not re.fullmatch(r"[a-z0-9_-]+\.(svg|png|css|js|woff2)", name) or not os.path.exists(os.path.join(STATIC, name)):
        raise HTTPException(404)
    return FileResponse(os.path.join(STATIC, name))


@app.on_event("startup")
def start():
    db.conn()
    threading.Thread(target=chirpstack.mqtt_loop, daemon=True).start()
    threading.Thread(target=prune_loop, daemon=True).start()
    system.start()
