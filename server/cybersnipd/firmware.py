"""Firmware images offered for the update over LoRaWAN."""
import hashlib
import hmac
import struct
import time
import zlib

from . import db

VARIANTS = {"battery": 0, "universal": 1, "demo": 255}   # demo: placeholder, offered to demo devices only
MAX_IMAGE = 116 * 1024                                   # firmware/README.md


def store(tenant_id: int, image: bytes, version: int, variant: str, key: bytes, dev_eui: str | None = None,
          fragment: int = 48) -> int:
    """Stores an image with its START downlink (as in firmware/tools/ota_update.py). The key is not kept."""
    if variant not in VARIANTS:
        raise ValueError("variant must be battery or universal")
    if len(key) != 32:
        raise ValueError("the update key must have 32 bytes (64 hex digits)")
    if fragment % 8 or not 8 <= fragment <= 240:
        raise ValueError("fragment size must be a multiple of 8 from 8 to 240")
    if not 1 <= version <= 65535:
        raise ValueError("version must be 1 to 65535")
    if not 0 < len(image) <= MAX_IMAGE:
        raise ValueError("the image must have 1 byte to 116 KB")
    head = struct.pack(">IIHBB", len(image), zlib.crc32(image), version, VARIANTS[variant], fragment)
    start = bytes([1]) + head + hmac.new(key, head + image, hashlib.sha256).digest()[:16]
    with db._lock:
        cur = db.conn().execute(
            "insert into firmware (tenant_id, version, variant, dev_eui, fragment, start, image, created, active)"
            " values (?,?,?,?,?,?,?,?,1)",
            (tenant_id, version, VARIANTS[variant], dev_eui.lower() if dev_eui else None, fragment, start, image,
             int(time.time())))
        return cur.lastrowid


def listing(tenant_id: int) -> list:
    names = {v: k for k, v in VARIANTS.items()}
    return [{"id": r["id"], "version": r["version"], "variant": names.get(r["variant"], str(r["variant"])),
             "dev_eui": r["dev_eui"], "size": r["size"], "fragments": r["fragments"], "fragment": r["fragment"],
             "created": r["created"], "active": bool(r["active"]), "in_use": r["in_use"]}
            for r in db.query(
                "select f.id, f.version, f.variant, f.dev_eui, f.fragment, f.created, f.active, length(f.image) as size,"
                " (length(f.image) + f.fragment - 1) / f.fragment as fragments,"
                " (select count(*) from snips s where s.update_fw=f.id) as in_use"
                " from firmware f where f.tenant_id=? order by f.version desc, f.id desc", tenant_id)]
