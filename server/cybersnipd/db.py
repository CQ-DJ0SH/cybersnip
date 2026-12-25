"""SQLite storage of the cybersnip service: tenants, levels, groups, snips, client certificates."""
import os
import sqlite3
import threading

PATH = os.environ.get("CYBERSNIP_DB", "/var/lib/cybersnip/cybersnip.db")
LEVELS = 3        # pages of the app, columns of the dashboard
POSITIONS = 8     # small switches per page

SCHEMA = """
create table if not exists tenants (
  id integer primary key,
  slug text not null unique,
  name text not null,
  cs_tenant_id text not null,
  cs_application_id text not null
);
create table if not exists levels (
  tenant_id integer not null references tenants(id) on delete cascade,
  no integer not null,
  name text not null,
  primary key (tenant_id, no)
);
-- one row per used position; a position without a row is unused and greyed out in the app
create table if not exists groups (
  tenant_id integer not null references tenants(id) on delete cascade,
  level integer not null,
  position integer not null,
  name text not null,
  primary key (tenant_id, level, position)
);
create table if not exists snips (
  dev_eui text primary key,
  tenant_id integer not null references tenants(id) on delete cascade,
  level integer not null,
  position integer,                 -- null: in the column, but in no group
  name text not null,
  demo integer not null default 0,  -- 1: simulated, no radio traffic
  state text not null default 'unknown',   -- connected | disconnected | unknown
  pending text,                     -- command sent, not yet confirmed by the device
  pending_since integer,
  battery_mv integer,
  last_seen integer,
  version integer
);
create table if not exists certs (
  serial text primary key,          -- upper-case hex, as nginx reports it
  tenant_id integer not null references tenants(id) on delete cascade,
  name text not null,
  role text not null,               -- admin | operator
  created integer not null,
  revoked integer not null default 0
);
-- firmware images offered for the update over LoRaWAN; dev_eui null: for every device of the tenant
create table if not exists firmware (
  id integer primary key,
  tenant_id integer not null references tenants(id) on delete cascade,
  version integer not null,
  variant integer not null,         -- 0 battery, 1 universal
  dev_eui text,
  fragment integer not null,
  start blob not null,              -- complete START downlink including the authentication tag
  image blob not null,
  created integer not null
);
create table if not exists log (
  id integer primary key,
  ts integer not null,
  tenant_id integer not null,
  who text not null,
  action text not null,
  detail text not null
);
"""

_lock = threading.RLock()
_conn = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        _conn = sqlite3.connect(PATH, check_same_thread=False, isolation_level=None)
        _conn.row_factory = sqlite3.Row
        _conn.execute("pragma journal_mode=wal")
        _conn.execute("pragma foreign_keys=on")
        _conn.executescript(SCHEMA)
        have = {r["name"] for r in _conn.execute("pragma table_info(snips)")}
        for column in ("update_fw integer", "update_state text", "update_next integer", "update_error text",
                       "update_since integer"):
            if column.split()[0] not in have:
                _conn.execute(f"alter table snips add column {column}")
        if "active" not in {r["name"] for r in _conn.execute("pragma table_info(firmware)")}:
            _conn.execute("alter table firmware add column active integer not null default 1")   # 1: offered
    return _conn


def query(sql: str, *args) -> list:
    with _lock:
        return conn().execute(sql, args).fetchall()


def one(sql: str, *args):
    rows = query(sql, *args)
    return rows[0] if rows else None


def run(sql: str, *args) -> int:
    with _lock:
        return conn().execute(sql, args).rowcount
