#!/usr/bin/env bash
# cybersnip server installer
#
# Installs the cybersnip service (API and dashboard) on a Linux server on which ChirpStack 4
# is already running, and puts nginx with client-certificate authentication in front of it.
# The same script updates an installed service; settings, CA and database are kept.
#
#   install:  sudo ./install.sh --host cybersnip.example.com --api-key-file key.txt --email admin@example.com
#   update:   sudo ./install.sh --update
#
# Supported: RHEL family with dnf (Rocky, Alma, RHEL, Fedora) and Debian family with apt
# (Debian, Ubuntu). Needs systemd, Python 3.10 or newer and a public DNS name for the server.
set -euo pipefail

PREFIX=/opt/cybersnip
ETC=/etc/cybersnip
STATE=/var/lib/cybersnip
SERVICE_USER=cybersnip
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

HOST=""
API_KEY_FILE=""
EMAIL=""
TLS_CERT=""
TLS_KEY=""
NGINX=1
DO_UPDATE=0

usage() {
    cat <<'EOF'
Usage: sudo ./install.sh --host NAME [options]     first installation
       sudo ./install.sh --update                  update an installed service

  --update               fetch the newest version (git pull, if this folder is a git checkout),
                         back up the database and install the new version. Settings, the CA,
                         certificates and the database are kept.
  --host NAME            public DNS name of this server, e.g. cybersnip.example.com
                         (not needed when updating: the stored name is kept)
  --api-key-file FILE    file with a ChirpStack API key; it is copied to
                         /etc/cybersnip/chirpstack-api-key. Without it you are asked for the key.
  --email ADDRESS        request the TLS certificate from Let's Encrypt with certbot. By passing
                         this option you accept the Let's Encrypt Subscriber Agreement.
                         Port 80 must be reachable from the internet for the request.
  --tls-cert FILE        use your own TLS certificate (full chain) instead of Let's Encrypt
  --tls-key FILE         private key of --tls-cert
  --no-nginx             install only the service; set up the web server yourself
  -h, --help             this text

The firewall is not changed. Open port 443 yourself, and port 80 for Let's Encrypt.
EOF
}

say()  { printf '\n\033[1m== %s\033[0m\n' "$*"; }
note() { printf '   %s\n' "$*"; }
warn() { printf '\033[33m!! %s\033[0m\n' "$*" >&2; }
die()  { printf '\033[31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --host)          HOST="${2:?--host needs a name}"; shift 2 ;;
        --api-key-file)  API_KEY_FILE="${2:?--api-key-file needs a file}"; shift 2 ;;
        --email)         EMAIL="${2:?--email needs an address}"; shift 2 ;;
        --tls-cert)      TLS_CERT="${2:?--tls-cert needs a file}"; shift 2 ;;
        --tls-key)       TLS_KEY="${2:?--tls-key needs a file}"; shift 2 ;;
        --no-nginx)      NGINX=0; shift ;;
        --update)        DO_UPDATE=1; shift ;;
        -h|--help)       usage; exit 0 ;;
        *)               usage >&2; die "unknown option: $1" ;;
    esac
done

# ---------------------------------------------------------------- checks

[ "$(id -u)" -eq 0 ] || die "run this script as root (sudo ./install.sh ...)"
command -v systemctl >/dev/null || die "systemd is required"
[ -d "$HERE/cybersnipd" ] && [ -f "$HERE/requirements.txt" ] && [ -d "$HERE/deploy" ] \
    || die "run the script from the server folder of the cybersnip repository"

# --update: first bring this folder up to date, then start again with the new script
if [ "$DO_UPDATE" -eq 1 ]; then
    [ -s "$ETC/server-url" ] && [ -d "$PREFIX/cybersnipd" ] || die "nothing to update: cybersnip is not installed here"
    if [ -z "${CYBERSNIP_PULLED:-}" ]; then
        REPO="$(cd "$HERE" && git rev-parse --show-toplevel 2>/dev/null || true)"
        if [ -n "$REPO" ]; then
            say "Fetching the newest version"
            OWNER="$(stat -c %U "$REPO" 2>/dev/null || echo root)"
            if [ "$OWNER" != root ] && command -v runuser >/dev/null; then
                runuser -u "$OWNER" -- git -C "$REPO" pull --ff-only | sed 's/^/   /' || die "git pull failed"
            else
                git -C "$REPO" pull --ff-only | sed 's/^/   /' || die "git pull failed"
            fi
            CYBERSNIP_PULLED=1 exec "$HERE/install.sh" --update
        fi
        note "this folder is not a git checkout: installing the files as they are here"
    fi
    HOST=""          # an update never changes the server name
fi

if [ -z "$HOST" ] && [ -s "$ETC/server-url" ]; then
    HOST="$(sed -e 's#^https://##' -e 's#/.*$##' "$ETC/server-url")"
    UPDATE=1
else
    UPDATE=0
fi
[ -n "$HOST" ] || { usage >&2; die "--host is required for the first installation"; }
[[ "$HOST" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || die "not a host name: $HOST"
[ -z "$TLS_CERT$TLS_KEY" ] || { [ -r "$TLS_CERT" ] && [ -r "$TLS_KEY" ]; } \
    || die "--tls-cert and --tls-key must both name readable files"
[ -z "$API_KEY_FILE" ] || [ -r "$API_KEY_FILE" ] || die "cannot read $API_KEY_FILE"

if command -v dnf >/dev/null; then PKG=dnf
elif command -v apt-get >/dev/null; then PKG=apt
else die "neither dnf nor apt-get found; this system is not supported"
fi

say "cybersnip server for https://$HOST"
[ "$UPDATE" -eq 1 ] && note "existing installation found: updating, settings are kept"

# ---------------------------------------------------------------- packages

say "Packages"
if [ "$PKG" = dnf ]; then
    pkgs=(python3 openssl)
    [ "$NGINX" -eq 1 ] && pkgs+=(nginx)
    dnf -y -q install "${pkgs[@]}"
else
    export DEBIAN_FRONTEND=noninteractive
    pkgs=(python3 python3-venv openssl ca-certificates)
    [ "$NGINX" -eq 1 ] && pkgs+=(nginx)
    apt-get -qq update
    apt-get -y -qq install "${pkgs[@]}"
fi

# the newest Python that is at least 3.10
PYTHON=""
for p in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$p" >/dev/null && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
        PYTHON="$(command -v "$p")"; break
    fi
done
if [ -z "$PYTHON" ] && [ "$PKG" = dnf ]; then
    dnf -y -q install python3.12 && PYTHON="$(command -v python3.12)"
fi
[ -n "$PYTHON" ] || die "Python 3.10 or newer is required"
note "Python: $("$PYTHON" -V 2>&1)"

# ---------------------------------------------------------------- user, folders, code

say "Service"
if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    useradd --system --home-dir "$STATE" --no-create-home --shell /sbin/nologin "$SERVICE_USER"
    note "user $SERVICE_USER created"
fi
install -d -m 0755 "$PREFIX"
install -d -m 0750 -o root -g "$SERVICE_USER" "$ETC"
install -d -m 0750 -o "$SERVICE_USER" -g "$SERVICE_USER" "$STATE"
install -d -m 0700 -o root -g root "$STATE/certs"

# before an update: a copy of the database, the last five are kept
if [ "$UPDATE" -eq 1 ] && [ -f "$STATE/cybersnip.db" ] && [ -x "$PREFIX/venv/bin/python" ]; then
    install -d -m 0700 -o root -g root "$STATE/backup"
    BACKUP="$STATE/backup/cybersnip-$(date +%Y%m%d-%H%M%S).db"
    "$PREFIX/venv/bin/python" - "$STATE/cybersnip.db" "$BACKUP" <<'PY'
import sqlite3, sys
src = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
src.backup(dst)
dst.close(); src.close()
PY
    chmod 0600 "$BACKUP"
    ls -1t "$STATE"/backup/cybersnip-*.db | tail -n +6 | xargs -r rm -f
    note "database copied to $BACKUP"
fi

# replace the code in one step, so that a failed copy leaves the old version in place
rm -rf "$PREFIX/cybersnipd.new"
cp -R "$HERE/cybersnipd" "$PREFIX/cybersnipd.new"
find "$PREFIX/cybersnipd.new" -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$PREFIX/cybersnipd.old"
[ -d "$PREFIX/cybersnipd" ] && mv "$PREFIX/cybersnipd" "$PREFIX/cybersnipd.old"
mv "$PREFIX/cybersnipd.new" "$PREFIX/cybersnipd"
rm -rf "$PREFIX/cybersnipd.old"
rm -rf "$PREFIX/deploy" && cp -R "$HERE/deploy" "$PREFIX/deploy"
[ -f "$HERE/demo/seed_demo.py" ] && install -m 0600 "$HERE/demo/seed_demo.py" "$PREFIX/seed_demo.py"
# commit and date of the installed version, shown in the settings of the dashboard
BUILD="$(cd "$HERE" && git log -1 --format='%h %cs' 2>/dev/null || true)"
[ -n "$BUILD" ] && printf '%s\n' "$BUILD" > "$PREFIX/cybersnipd/BUILD"
chown -R root:root "$PREFIX/cybersnipd" "$PREFIX/deploy"
chmod -R a+rX "$PREFIX/cybersnipd" "$PREFIX/deploy"
note "code installed in $PREFIX/cybersnipd"

[ -x "$PREFIX/venv/bin/python" ] || "$PYTHON" -m venv "$PREFIX/venv"
"$PREFIX/venv/bin/pip" install --quiet --disable-pip-version-check -r "$HERE/requirements.txt"
note "Python packages installed in $PREFIX/venv"

cat > /usr/local/bin/cybersnipctl <<EOF
#!/bin/sh
# cybersnip administration; see cybersnipd/ctl.py
cd $PREFIX && CHIRPSTACK_API_KEY_FILE=$ETC/chirpstack-api-key exec $PREFIX/venv/bin/python -m cybersnipd.ctl "\$@"
EOF
chmod 0755 /usr/local/bin/cybersnipctl

# ---------------------------------------------------------------- settings

say "Settings"
if [ ! -s "$ETC/server-url" ] || [ "$UPDATE" -eq 0 ]; then
    printf 'https://%s\n' "$HOST" > "$ETC/server-url"
fi
chown root:"$SERVICE_USER" "$ETC/server-url"; chmod 0640 "$ETC/server-url"
note "server address: $(cat "$ETC/server-url")"

KEY="$ETC/chirpstack-api-key"
if [ -n "$API_KEY_FILE" ]; then
    tr -d ' \r\n' < "$API_KEY_FILE" > "$KEY"
elif [ ! -s "$KEY" ] && [ -t 0 ]; then
    printf '   ChirpStack API key (input is hidden, empty to skip): '
    IFS= read -rs key_input; echo
    [ -n "$key_input" ] && printf '%s' "$key_input" | tr -d ' \r\n' > "$KEY"
    unset key_input
fi
if [ -s "$KEY" ]; then
    chown root:"$SERVICE_USER" "$KEY"; chmod 0640 "$KEY"
    note "ChirpStack API key: stored in $KEY"
else
    warn "no ChirpStack API key yet. Create one in ChirpStack (Network Server → API keys), write it"
    warn "into $KEY (owner root:$SERVICE_USER, mode 0640) and restart cybersnipd."
fi

if [ ! -f "$ETC/ca/ca.key" ]; then
    cybersnipctl ca init | sed 's/^/   /'
fi
chown -R root:"$SERVICE_USER" "$ETC/ca"
chmod 0750 "$ETC/ca"; chmod 0640 "$ETC/ca/ca.key"; chmod 0644 "$ETC/ca/ca.pem"
note "certificate authority for client certificates: $ETC/ca"

# ---------------------------------------------------------------- systemd

install -m 0644 "$HERE/deploy/cybersnipd.service" /etc/systemd/system/cybersnipd.service
systemctl daemon-reload
systemctl enable --quiet cybersnipd
systemctl restart cybersnipd
sleep 2
systemctl is-active --quiet cybersnipd || die "cybersnipd did not start; see: journalctl -u cybersnipd -n 50"
note "cybersnipd is running on 127.0.0.1:8090"

for check in "127.0.0.1 8080 ChirpStack" "127.0.0.1 1883 MQTT-broker"; do
    set -- $check
    if ! (exec 3<>"/dev/tcp/$1/$2") 2>/dev/null; then
        warn "nothing answers on $1:$2 ($3). The service needs ChirpStack 4 and its MQTT broker on this host."
    fi
done

# ---------------------------------------------------------------- nginx and TLS

SITE_DONE=0
if [ "$NGINX" -eq 1 ]; then
    say "Web server"
    CERT="/etc/letsencrypt/live/$HOST/fullchain.pem"
    CERTKEY="/etc/letsencrypt/live/$HOST/privkey.pem"
    if [ -n "$TLS_CERT" ]; then
        install -d -m 0750 "$ETC/tls"
        install -m 0644 "$TLS_CERT" "$ETC/tls/fullchain.pem"
        install -m 0600 "$TLS_KEY" "$ETC/tls/privkey.pem"
        CERT="$ETC/tls/fullchain.pem"; CERTKEY="$ETC/tls/privkey.pem"
    elif [ -d "$ETC/tls" ] && [ -f "$ETC/tls/fullchain.pem" ]; then
        CERT="$ETC/tls/fullchain.pem"; CERTKEY="$ETC/tls/privkey.pem"
    elif [ ! -f "$CERT" ] && [ -n "$EMAIL" ]; then
        if [ "$PKG" = dnf ]; then
            dnf -y -q install certbot python3-certbot-nginx \
                || die "certbot is not available; on RHEL-like systems enable EPEL first (dnf install epel-release)"
        else
            apt-get -y -qq install certbot python3-certbot-nginx
        fi
        systemctl enable --quiet --now nginx
        certbot certonly --nginx -d "$HOST" --non-interactive --agree-tos -m "$EMAIL" \
            || die "Let's Encrypt did not issue a certificate. Is port 80 of $HOST reachable from the internet?"
    fi

    if [ -f "$CERT" ] && [ -f "$CERTKEY" ]; then
        sed -e "s#/etc/letsencrypt/live/cybersnip.example.com/fullchain.pem#$CERT#" \
            -e "s#/etc/letsencrypt/live/cybersnip.example.com/privkey.pem#$CERTKEY#" \
            -e "s#cybersnip\.example\.com#$HOST#g" \
            "$HERE/deploy/nginx-cybersnip.conf" > /etc/nginx/conf.d/cybersnip.conf
        if [ -d /etc/letsencrypt/renewal-hooks/deploy ]; then
            install -m 0755 "$HERE/deploy/certbot-reload-nginx.sh" /etc/letsencrypt/renewal-hooks/deploy/10-reload-nginx.sh
        fi
        # SELinux: let nginx reach the service on 127.0.0.1:8090
        if command -v getenforce >/dev/null && [ "$(getenforce)" = Enforcing ] && command -v setsebool >/dev/null; then
            setsebool -P httpd_can_network_connect 1
        fi
        nginx -t 2>&1 | sed 's/^/   /' || die "nginx rejects its configuration"
        systemctl enable --quiet nginx
        systemctl reload nginx 2>/dev/null || systemctl restart nginx
        note "nginx serves https://$HOST and demands a client certificate"
        SITE_DONE=1
    else
        warn "no TLS certificate for $HOST yet, so the nginx site was not written."
        warn "Run the script again with --email ADDRESS (Let's Encrypt) or --tls-cert/--tls-key."
    fi
fi

# ---------------------------------------------------------------- what is left to do

say "Done"
if [ "$UPDATE" -eq 1 ]; then
    VERSION="$(cd "$HERE" && git log -1 --format='%h of %cs' 2>/dev/null || true)"
    note "The service was updated and restarted.${VERSION:+ Version: $VERSION}"
else
    cat <<EOF
   Next steps:

   1. Create the tenant (the ChirpStack tenant must have an application named "cybersnip"):
        cybersnipctl tenant add <slug> "<name>" --chirpstack-tenant "<tenant in ChirpStack>"

   2. Issue the first admin certificate for the dashboard:
        cybersnipctl cert issue <slug> "<your name>" --role admin
      The .p12 file and its password are written to $STATE/certs (readable by root only).
      Copy both to your computer, import the .p12 file into the browser or the system
      keychain and open https://$HOST

   3. Open port 443 in the firewall for the networks that may reach the dashboard and the apps.

   Further certificates, firmware images and all cybersnips are managed in the dashboard.
EOF
fi
[ "$NGINX" -eq 1 ] && [ "$SITE_DONE" -eq 0 ] && warn "the web server is not set up yet, see above"
exit 0
