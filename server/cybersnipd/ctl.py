"""cybersnipctl: administration on the server (run as root).

    cybersnipctl ca init
    cybersnipctl tenant add <slug> <name> --chirpstack-tenant <name in ChirpStack> [--application cybersnip]
    cybersnipctl tenant list
    cybersnipctl import-tags <slug>            # place devices by their ChirpStack tags level/position/group
    cybersnipctl cert issue <slug> <name> [--role admin|operator] [--days 825]
    cybersnipctl cert qr <file.p12> [<out.svg>]
    cybersnipctl cert list [<slug>]
    cybersnipctl cert revoke <serial>
    cybersnipctl cert delete <serial>
    cybersnipctl firmware add <slug> <firmware.bin> --version N --key <64 hex digits> [--variant battery|universal]
                              [--dev-eui EUI] [--fragment 48]
    cybersnipctl firmware add <slug> --demo --version N      # placeholder, offered to demo devices only
    cybersnipctl firmware list [<slug>]
    cybersnipctl firmware remove <id>

Certificates are the only credentials: a client certificate belongs to one tenant and is either
"admin" (may change the setup) or "operator" (may only switch). `cert issue` writes a PKCS#12 file
protected by a random password; file and password are stored for root only and never printed.
"""
import argparse
import os
import secrets
import subprocess
import sys
import time

from . import db

CA_DIR = os.environ.get("CYBERSNIP_CA", "/etc/cybersnip/ca")
OUT_DIR = os.environ.get("CYBERSNIP_CERTS", "/var/lib/cybersnip/certs")


def sh(*args, **kw):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kw).stdout


def ca_init(a):
    os.makedirs(CA_DIR, mode=0o700, exist_ok=True)
    key, pem = f"{CA_DIR}/ca.key", f"{CA_DIR}/ca.pem"
    if os.path.exists(key):
        sys.exit("the CA exists already")
    old = os.umask(0o077)
    sh("openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", key)
    os.umask(old)
    sh("openssl", "req", "-x509", "-new", "-key", key, "-sha256", "-days", "3650", "-out", pem,
       "-subj", "/O=cybersnip/CN=cybersnip client CA",
       "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    os.chmod(pem, 0o644)
    print(f"CA created: {pem}")


def tenant_add(a):
    import grpc  # noqa: F401
    from chirpstack_api import api
    from . import chirpstack as cs
    tenants = cs._stub(api.TenantServiceStub).List(api.ListTenantsRequest(limit=100, search=a.chirpstack_tenant),
                                                   metadata=cs._auth()).result
    t = next((x for x in tenants if x.name == a.chirpstack_tenant), None)
    if t is None:
        sys.exit(f"ChirpStack has no tenant named {a.chirpstack_tenant!r}")
    apps = cs._stub(api.ApplicationServiceStub).List(api.ListApplicationsRequest(limit=100, tenant_id=t.id),
                                                     metadata=cs._auth()).result
    ap = next((x for x in apps if x.name == a.application), None)
    if ap is None:
        sys.exit(f"the ChirpStack tenant has no application named {a.application!r}")
    db.run("insert into tenants (slug, name, cs_tenant_id, cs_application_id) values (?,?,?,?)", a.slug, a.name, t.id, ap.id)
    tid = db.one("select id from tenants where slug=?", a.slug)["id"]
    for no in range(1, db.LEVELS + 1):
        db.run("insert into levels (tenant_id, no, name) values (?,?,?)", tid, no, f"Level {no}")
    print(f"tenant {a.slug} created")


def tenant_list(a):
    for t in db.query("select t.slug, t.name, (select count(*) from snips s where s.tenant_id=t.id) n from tenants t order by slug"):
        print(f"{t['slug']:<16} {t['name']:<30} {t['n']} cybersnips")


def _tenant(slug):
    t = db.one("select * from tenants where slug=?", slug)
    if t is None:
        sys.exit(f"no tenant {slug!r}")
    return t


def import_tags(a):
    from . import chirpstack as cs
    t = _tenant(a.slug)
    n = 0
    for d in cs.devices(t["cs_application_id"]):
        tags = d["tags"]
        if "level" not in tags or db.one("select 1 from snips where dev_eui=?", d["dev_eui"]):
            continue
        level = int(tags["level"])
        position = int(tags["position"]) if tags.get("position") else None
        if tags.get("level_name"):
            db.run("update levels set name=? where tenant_id=? and no=?", tags["level_name"], t["id"], level)
        if position and tags.get("group"):
            db.run("insert or ignore into groups (tenant_id, level, position, name) values (?,?,?,?)",
                   t["id"], level, position, tags["group"])
        demo = tags.get("demo") == "true"
        db.run("insert into snips (dev_eui, tenant_id, level, position, name, demo, state, last_seen) values (?,?,?,?,?,?,?,?)",
               d["dev_eui"], t["id"], level, position, d["name"], 1 if demo else 0, "connected" if demo else "unknown",
               d["last_seen"])
        n += 1
    print(f"{n} cybersnips placed")


def cert_issue(a):
    from . import certs
    t = _tenant(a.slug)
    os.makedirs(OUT_DIR, mode=0o700, exist_ok=True)
    stem = "".join(ch if ch.isalnum() else "-" for ch in f"{a.slug}-{a.name}").strip("-").lower()
    p12, pwfile = f"{OUT_DIR}/{stem}.p12", f"{OUT_DIR}/{stem}.password"
    if os.path.exists(p12):
        sys.exit(f"{p12} exists already; choose another name or revoke and delete the old one")
    password = secrets.token_urlsafe(18)
    try:
        serial, data, _ = certs.issue(t, a.name, a.role, password, a.days)
    except (ValueError, RuntimeError) as e:
        sys.exit(str(e))
    old = os.umask(0o077)
    open(pwfile, "w").write(password + "\n")
    open(p12, "wb").write(data)
    os.umask(old)
    print(f"certificate {serial} for {a.name} ({a.role}, tenant {a.slug})")
    print(f"  file:     {p12}")
    print(f"  password: in {pwfile}")


def cert_qr(a):
    """Writes the QR code of a certificate file, for import by scanning in the apps."""
    from . import certs
    if not os.path.isabs(a.file) or not os.path.isfile(a.file):
        sys.exit("give the certificate file with its full path, e.g. " + OUT_DIR + "/<name>.p12")
    out = a.out or os.path.splitext(a.file)[0] + ".svg"
    data = open(a.file, "rb").read()
    # with the password file of `cert issue` next to it, the CA certificate is left out: a less dense code
    pwfile = os.path.splitext(a.file)[0] + ".password"
    if os.path.isfile(pwfile):
        try:
            data = certs.compact(data, open(pwfile).read().strip())
        except Exception:
            print("the file could not be repacked; the code holds it as it is")
    old = os.umask(0o077)
    try:
        open(out, "w").write(certs.qr_svg(data))
    finally:
        os.umask(old)
    print(f"QR code of {a.file}: {out}")


def cert_list(a):
    rows = db.query("select c.*, t.slug from certs c join tenants t on t.id=c.tenant_id"
                    + (" where t.slug=?" if a.slug else "") + " order by c.created", *([a.slug] if a.slug else []))
    for r in rows:
        print(f"{r['serial']}  {r['slug']:<12} {r['role']:<9} {'REVOKED ' if r['revoked'] else ''}{r['name']}")


def cert_revoke(a):
    n = db.run("update certs set revoked=1 where serial=?", a.serial.upper())
    print("revoked" if n else "no such serial")


def cert_delete(a):
    print("deleted" if db.run("delete from certs where serial=?", a.serial.upper()) else "no such serial")


def firmware_add(a):
    from . import firmware
    t = _tenant(a.slug)
    try:
        if a.demo:
            firmware.store(t["id"], secrets.token_bytes(4096), a.version, "demo", bytes(32), None, a.fragment)
        else:
            if not a.file or not a.key:
                sys.exit("give the image file and --key (UPDATE_KEY of the device's secrets.h), or --demo")
            firmware.store(t["id"], open(a.file, "rb").read(), a.version, a.variant, bytes.fromhex(a.key), a.dev_eui, a.fragment)
    except ValueError as e:
        sys.exit(str(e))
    print(f"firmware {a.version} stored" + (" (demo placeholder)" if a.demo else ""))


def firmware_list(a):
    rows = db.query("select f.*, t.slug from firmware f join tenants t on t.id=f.tenant_id"
                    + (" where t.slug=?" if a.slug else "") + " order by f.id", *([a.slug] if a.slug else []))
    for r in rows:
        kind = {0: "battery", 1: "universal", 255: "demo"}.get(r["variant"], r["variant"])
        print(f"{r['id']:>3}  {r['slug']:<12} version {r['version']:<4} {kind:<9} {len(r['image'])} bytes  "
              f"{r['dev_eui'] or 'all devices'}")


def firmware_remove(a):
    print("removed" if db.run("delete from firmware where id=?", a.id) else "no such image")


def main():
    p = argparse.ArgumentParser(prog="cybersnipctl")
    sub = p.add_subparsers(required=True)
    ca = sub.add_parser("ca").add_subparsers(required=True)
    ca.add_parser("init").set_defaults(f=ca_init)
    te = sub.add_parser("tenant").add_subparsers(required=True)
    x = te.add_parser("add"); x.add_argument("slug"); x.add_argument("name")
    x.add_argument("--chirpstack-tenant", required=True); x.add_argument("--application", default="cybersnip")
    x.set_defaults(f=tenant_add)
    te.add_parser("list").set_defaults(f=tenant_list)
    x = sub.add_parser("import-tags"); x.add_argument("slug"); x.set_defaults(f=import_tags)
    ce = sub.add_parser("cert").add_subparsers(required=True)
    x = ce.add_parser("issue"); x.add_argument("slug"); x.add_argument("name")
    x.add_argument("--role", choices=["admin", "operator"], default="operator"); x.add_argument("--days", type=int, default=825)
    x.set_defaults(f=cert_issue)
    x = ce.add_parser("qr"); x.add_argument("file"); x.add_argument("out", nargs="?"); x.set_defaults(f=cert_qr)
    x = ce.add_parser("list"); x.add_argument("slug", nargs="?"); x.set_defaults(f=cert_list)
    x = ce.add_parser("revoke"); x.add_argument("serial"); x.set_defaults(f=cert_revoke)
    x = ce.add_parser("delete"); x.add_argument("serial"); x.set_defaults(f=cert_delete)
    fw = sub.add_parser("firmware").add_subparsers(required=True)
    x = fw.add_parser("add"); x.add_argument("slug"); x.add_argument("file", nargs="?")
    x.add_argument("--version", type=int, required=True); x.add_argument("--key")
    x.add_argument("--variant", choices=["battery", "universal"], default="battery"); x.add_argument("--dev-eui")
    x.add_argument("--fragment", type=int, default=48); x.add_argument("--demo", action="store_true")
    x.set_defaults(f=firmware_add)
    x = fw.add_parser("list"); x.add_argument("slug", nargs="?"); x.set_defaults(f=firmware_list)
    x = fw.add_parser("remove"); x.add_argument("id", type=int); x.set_defaults(f=firmware_remove)
    a = p.parse_args()
    db.conn()
    a.f(a)


if __name__ == "__main__":
    main()
