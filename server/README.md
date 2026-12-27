# cybersnip server

A small service in front of ChirpStack. It serves the dashboard and the API for the apps, keeps the
setup (tenants, three levels, eight group positions per level, the cybersnips placed in them) and turns
a snip command into LoRaWAN downlinks.

    phone app / browser ──TLS + client certificate──▶ nginx ──▶ cybersnipd ──gRPC──▶ ChirpStack ──▶ gateways ──▶ cybersnips
                                                                      ▲──MQTT (uplinks: state, battery)──┘

## Access

There are no user names and no passwords. nginx demands a client certificate signed by the server's
own CA; the service looks its serial number up and so knows the tenant and the role:

- `admin` may switch and change the setup (dashboard)
- `operator` may only switch (apps)

Certificates are issued as password-protected PKCS#12 files and can be revoked or deleted one by one.

Every certificate carries the address of its server (URI in the subject alternative name, taken from
`/etc/cybersnip/server-url`). The phone app therefore needs nothing but the certificate file and its
password: it imports the file, reads the server address from it and connects.

<img src="screenshots/dashboard.png" width="860" alt="Dashboard with three columns, each with a master switch, warnings and the devices as tiles">

The dashboard has three columns, one per level of the apps. Each has a master switch, warnings for cybersnips that are
offline or disconnected, the eight positions of the apps and the cybersnips as tiles with battery voltage, last contact
and firmware version. Settings (admin only) hold the firmware images and the certificates, a hardware tab with facts
about the server and graphs of processor, memory, load, disk and network over the last 24 hours, and an about tab
with the version and links to the manual and the sources.

## Installation

`install.sh` installs the service on a Linux server (dnf or apt, systemd, Python 3.10 or newer) on which ChirpStack 4
is already running: user, Python environment, certificate authority, systemd unit and the nginx site with
client-certificate authentication. It does not install ChirpStack and does not change the firewall.

    sudo ./install.sh --host cybersnip.example.com --api-key-file chirpstack-key.txt --email admin@example.com

`--email` requests the TLS certificate from Let's Encrypt (and accepts its Subscriber Agreement); `--tls-cert` and
`--tls-key` use your own certificate instead. The same script updates an installed server:

    sudo ./install.sh --update

It fetches the newest version with `git pull`, copies the database to `/var/lib/cybersnip/backup` (the last five
copies are kept), installs the new version and restarts the service. Settings, CA, certificates and database are kept.

The update has been run on a Rocky Linux 10 server with an existing installation. A first installation on an empty
machine, Debian/Ubuntu, the Let's Encrypt request and the `git pull` step have not been tried yet.

The [manual](../docs/cybersnip-manual-en.pdf) describes the first steps after the installation.

## Parts

| Path | Contents |
|---|---|
| `cybersnipd/app.py` | API and dashboard (FastAPI) |
| `cybersnipd/chirpstack.py` | device list and downlinks (gRPC), uplinks (MQTT) |
| `cybersnipd/db.py` | SQLite schema |
| `cybersnipd/certs.py` | issues client certificates as PKCS#12 files |
| `cybersnipd/firmware.py` | firmware images and the START downlink of an update |
| `cybersnipd/system.py` | version, facts about the server, load history for the hardware tab |
| `cybersnipd/ctl.py` | `cybersnipctl`: CA, tenants, certificates, firmware |
| `cybersnipd/static/index.html` | dashboard |
| `install.sh`, `requirements.txt` | installer and updater, Python packages |
| `deploy/` | systemd unit, nginx site, certbot hook |
| `demo/seed_demo.py` | creates 50 demo devices in ChirpStack |

## API (`/api/v1`)

| Call | Role | Purpose |
|---|---|---|
| `GET /me` | any | tenant, certificate name, role |
| `GET /config` | any | levels, the eight positions of each (unused ones marked), cybersnips with state, battery voltage, last contact |
| `POST /command` | any | `{"target": "all" \| "level" \| "group" \| "device", "action": "disconnect" \| "connect", "level", "position", "dev_eui", "reconnect_min"}` |
| `GET /log` | any | the last 200 commands and setup changes; `?before=<id>` returns the 200 before that entry; entries are deleted after 90 days |
| `GET /about` | any | version of the service, links to the manual and the sources |
| `GET /hardware` | admin | facts about the server and its load figures of the last 24 hours |
| `PUT /levels/{no}` | admin | name of a level |
| `PUT /levels/{no}/groups/{position}` | admin | name of a position; an empty name frees it |
| `GET /devices/unassigned` | admin | ChirpStack devices not placed yet |
| `POST /snips`, `PUT /snips/{dev_eui}`, `DELETE /snips/{dev_eui}` | admin | place, move, rename, remove a cybersnip |
| `POST /snips/{dev_eui}/update`, `DELETE /snips/{dev_eui}/update` | admin | start or abort a firmware update over LoRaWAN |
| `GET /firmware`, `POST /firmware`, `PUT /firmware/{id}`, `DELETE /firmware/{id}` | admin | list, upload, offer, delete firmware images |
| `GET /certs`, `POST /certs` | admin | list certificates; issue one and download it as a `.p12` file |
| `DELETE /certs/{serial}`, `DELETE /certs/{serial}/entry` | admin | revoke a certificate; delete it from the list |

## Administration on the server

    cybersnipctl tenant add <slug> "<name>" --chirpstack-tenant "<tenant in ChirpStack>"
    cybersnipctl cert issue <slug> "<name>" --role admin|operator
    cybersnipctl cert list
    cybersnipctl cert revoke <serial>
    cybersnipctl cert delete <serial>
    cybersnipctl firmware add <slug> <firmware.bin> --version <n> --key <update key>
    cybersnipctl firmware list

`deploy/nginx-cybersnip.conf` uses the placeholder `cybersnip.example.com`; the installer replaces it with the name of
your server and writes its address into `/etc/cybersnip/server-url`.

## State

- Demo devices (ChirpStack tag `demo=true`) are simulated: a command takes effect at once, battery
  voltage and last contact are made up. Nothing is sent over the air for them.
- Real devices: the command is queued in ChirpStack and shown as pending until the device confirms it
  with its next uplink. **This path has not been tried with a real device or gateway yet.**
- Firmware updates of demo devices are simulated as well; the update of a real device over LoRaWAN is untested.
- Battery-powered cybersnips are class A: a command reaches them only after their next heartbeat
  (default 5 minutes).
