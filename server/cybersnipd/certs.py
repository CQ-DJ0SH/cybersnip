"""Client certificates of the cybersnip CA: the only credentials of apps and dashboard users."""
import os
import secrets
import subprocess
import tempfile
import time

from . import db

CA_DIR = os.environ.get("CYBERSNIP_CA", "/etc/cybersnip/ca")
URL_FILE = os.environ.get("CYBERSNIP_URL_FILE", "/etc/cybersnip/server-url")


def server_url() -> str:
    """Public address of this server, e.g. https://svr.example.com. It is written into every client
    certificate, so an app needs nothing but the certificate file to find and reach the server."""
    url = open(URL_FILE).read().strip().rstrip("/")
    if not url.startswith("https://") or any(ch in url for ch in " ,\n"):
        raise RuntimeError(f"{URL_FILE} must hold one https:// address")
    return url


def _sh(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def issue(tenant, name: str, role: str, password: str, days: int = 825):
    """Creates key and certificate, registers the serial number and returns (serial, PKCS#12 bytes,
    compact PKCS#12 bytes). The private key exists only inside the returned files, protected by the
    password. The compact file leaves out the CA certificate, which no app needs: it makes the QR code
    of the certificate much less dense."""
    if role not in ("admin", "operator"):
        raise ValueError("role must be admin or operator")
    name = " ".join(name.split())
    if not name or len(name) > 60 or any(ch in name for ch in '/\\"=,+<>;#'):
        raise ValueError("the name must have 1 to 60 characters and none of / \\ \" = , + < > ; #")
    if len(password) < 8:
        raise ValueError("the password must have at least 8 characters")
    if not os.access(f"{CA_DIR}/ca.key", os.R_OK):
        raise RuntimeError("the CA key is not available")
    url = server_url()
    serial = "7" + secrets.token_hex(16).upper()[1:]      # no leading zero, positive
    old = os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            key, csr, crt, ext, pw, p12 = (f"{tmp}/{n}" for n in ("key.pem", "req.csr", "cert.pem", "ext.cnf", "pw", "out.p12"))
            _sh("openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", key)
            _sh("openssl", "req", "-new", "-key", key, "-out", csr, "-subj", f"/O={tenant['slug']}/OU={role}/CN={name}")
            open(ext, "w").write("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                                 f"extendedKeyUsage=clientAuth\nsubjectAltName=URI:{url}\n")
            _sh("openssl", "x509", "-req", "-in", csr, "-CA", f"{CA_DIR}/ca.pem", "-CAkey", f"{CA_DIR}/ca.key",
                "-set_serial", "0x" + serial, "-days", str(days), "-sha256", "-extfile", ext, "-out", crt)
            open(pw, "w").write(password + "\n")
            # 3DES and SHA-1 MAC: the PKCS#12 variant that iOS, Android and macOS all import
            _sh("openssl", "pkcs12", "-export", "-inkey", key, "-in", crt, "-certfile", f"{CA_DIR}/ca.pem",
                "-name", f"cybersnip {tenant['slug']} {name}", "-out", p12, "-passout", f"file:{pw}",
                "-certpbe", "PBE-SHA1-3DES", "-keypbe", "PBE-SHA1-3DES", "-macalg", "sha1")
            data = open(p12, "rb").read()
            _sh("openssl", "pkcs12", "-export", "-inkey", key, "-in", crt, "-out", p12, "-passout", f"file:{pw}",
                "-certpbe", "PBE-SHA1-3DES", "-keypbe", "PBE-SHA1-3DES", "-macalg", "sha1")
            compact = open(p12, "rb").read()
    finally:
        os.umask(old)
    db.run("insert into certs (serial, tenant_id, name, role, created) values (?,?,?,?,?)",
           serial, tenant["id"], name, role, int(time.time()))
    return serial, data, compact


def compact(p12: bytes, password: str) -> bytes:
    """The same key and certificate as in a PKCS#12 file, repacked without the CA certificate."""
    old = os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            src, pw, key, crt, out = (f"{tmp}/{n}" for n in ("in.p12", "pw", "key.pem", "cert.pem", "out.p12"))
            open(src, "wb").write(p12)
            open(pw, "w").write(password + "\n")
            def read(*what):
                try:        # OpenSSL 3 reads the 3DES variant only with its legacy provider
                    _sh("openssl", "pkcs12", "-legacy", "-in", src, "-passin", f"file:{pw}", *what)
                except subprocess.CalledProcessError:
                    _sh("openssl", "pkcs12", "-in", src, "-passin", f"file:{pw}", *what)
            read("-nodes", "-nocerts", "-out", key)
            read("-nokeys", "-clcerts", "-out", crt)
            _sh("openssl", "pkcs12", "-export", "-inkey", key, "-in", crt, "-out", out, "-passout", f"file:{pw}",
                "-certpbe", "PBE-SHA1-3DES", "-keypbe", "PBE-SHA1-3DES", "-macalg", "sha1")
            return open(out, "rb").read()
    finally:
        os.umask(old)


# ---- the certificate file as a QR code, for phones that scan it instead of receiving a file

QR_PREFIX = "CYBERSNIP-P12:"
_B45 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"


def qr_payload(p12: bytes) -> str:
    """The PKCS#12 file as text of the alphanumeric QR character set: a fixed prefix, then Base45 (RFC 9285).
    The file stays protected by its password; the code carries nothing else."""
    out = []
    for i in range(0, len(p12) - 1, 2):
        n = p12[i] * 256 + p12[i + 1]
        out += [_B45[n % 45], _B45[n // 45 % 45], _B45[n // 2025]]
    if len(p12) % 2:
        out += [_B45[p12[-1] % 45], _B45[p12[-1] // 45]]
    return QR_PREFIX + "".join(out)


def qr_svg(p12: bytes) -> str:
    """QR code of the certificate file as an SVG picture, black on white with the quiet zone."""
    import io
    import segno
    out = io.BytesIO()
    segno.make(qr_payload(p12), error="l", micro=False, boost_error=False).save(
        out, kind="svg", scale=4, border=4, dark="#000", light="#fff", xmldecl=False, svgns=True, nl=False)
    return out.getvalue().decode()
