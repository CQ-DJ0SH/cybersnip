"""Version of the service and the hardware it runs on: a few facts and a short history of load figures.

The figures are read from /proc and kept in memory only (one sample a minute, 24 hours); after a restart
of the service the history starts again. On systems without /proc a value is simply missing.
"""
import collections
import os
import platform
import shutil
import threading
import time

from . import __version__, db

SAMPLE_S = int(os.environ.get("CYBERSNIP_SAMPLE_S", "60"))
KEEP = 24 * 3600 // max(1, SAMPLE_S)
SERIES = ("cpu", "memory", "load", "disk", "rx", "tx")

LINKS = {
    "manual_en": "https://github.com/CQ-DJ0SH/cybersnip/blob/main/docs/cybersnip-manual-en.pdf",
    "manual_de": "https://github.com/CQ-DJ0SH/cybersnip/blob/main/docs/cybersnip-handbuch-de.pdf",
    "github": "https://github.com/CQ-DJ0SH/cybersnip",
    "homepage": "https://cybersnip.de/en/",
}

_samples = collections.deque(maxlen=KEEP)
_lock = threading.Lock()
_started = time.time()


def build() -> str | None:
    """Commit and date of the installed version, written by install.sh; None when run from a checkout."""
    try:
        return open(os.path.join(os.path.dirname(__file__), "BUILD")).read().strip() or None
    except OSError:
        return None


# ---------------------------------------------------------------- readers

def _cpu_times():
    """(busy, total) jiffies of all CPUs."""
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:9]]
    idle = v[3] + v[4]
    return sum(v) - idle, sum(v)


def _meminfo() -> dict:
    out = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, _, rest = line.partition(":")
            out[k] = int(rest.split()[0]) * 1024
    return out


def _net_bytes():
    """(received, sent) bytes of all interfaces except loopback."""
    rx = tx = 0
    with open("/proc/net/dev") as f:
        for line in f.readlines()[2:]:
            name, _, rest = line.partition(":")
            if name.strip() == "lo":
                continue
            v = rest.split()
            rx += int(v[0])
            tx += int(v[8])
    return rx, tx


def _try(fn):
    try:
        return fn()
    except (OSError, ValueError, IndexError, KeyError):
        return None


def _data_dir() -> str:
    d = os.path.dirname(db.PATH)
    return d if os.path.isdir(d) else "/"


def _cpu_model() -> str | None:
    def read():
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.lower().startswith(("model name", "hardware")):
                    return line.partition(":")[2].strip()
        return None
    return _try(read) or platform.processor() or platform.machine() or None


def _os_name() -> str:
    def read():
        with open("/etc/os-release") as f:
            for line in f:
                if line.startswith("PRETTY_NAME="):
                    return line.partition("=")[2].strip().strip('"')
        return None
    return _try(read) or platform.platform()


def _uptime() -> float | None:
    def read():
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    return _try(read)


# ---------------------------------------------------------------- history

def _sampler() -> None:
    cpu0, net0, t0 = _try(_cpu_times), _try(_net_bytes), time.time()
    while True:
        time.sleep(SAMPLE_S)
        now = time.time()
        cpu1, net1, mem = _try(_cpu_times), _try(_net_bytes), _try(_meminfo)
        s = {"t": int(now), "cpu": None, "memory": None, "load": None, "disk": None, "rx": None, "tx": None}
        if cpu0 and cpu1 and cpu1[1] > cpu0[1]:
            s["cpu"] = round(100 * (cpu1[0] - cpu0[0]) / (cpu1[1] - cpu0[1]), 1)
        if mem and mem.get("MemTotal"):
            s["memory"] = round(100 * (1 - mem.get("MemAvailable", 0) / mem["MemTotal"]), 1)
        load = _try(os.getloadavg)
        if load:
            s["load"] = round(load[0], 2)
        disk = _try(lambda: shutil.disk_usage(_data_dir()))
        if disk:
            s["disk"] = round(100 * disk.used / disk.total, 1)
        if net0 and net1 and now > t0:
            s["rx"] = round(max(0, net1[0] - net0[0]) * 8 / (now - t0) / 1000, 1)     # kbit/s
            s["tx"] = round(max(0, net1[1] - net0[1]) * 8 / (now - t0) / 1000, 1)
        cpu0, net0, t0 = cpu1, net1, now
        with _lock:
            _samples.append(s)


def start() -> None:
    threading.Thread(target=_sampler, daemon=True, name="system-sampler").start()


# ---------------------------------------------------------------- views

def about() -> dict:
    return {"version": __version__, "build": build(), "links": LINKS}


def hardware() -> dict:
    mem = _try(_meminfo) or {}
    disk = _try(lambda: shutil.disk_usage(_data_dir()))
    load = _try(os.getloadavg)
    with _lock:
        samples = list(_samples)
    return {
        "facts": {
            "os": _os_name(),
            "kernel": platform.release(),
            "architecture": platform.machine(),
            "cpu": _cpu_model(),
            "cores": os.cpu_count(),
            "memory_total": mem.get("MemTotal"),
            "memory_used": mem["MemTotal"] - mem.get("MemAvailable", 0) if mem.get("MemTotal") else None,
            "swap_total": mem.get("SwapTotal"),
            "swap_used": mem["SwapTotal"] - mem.get("SwapFree", 0) if mem.get("SwapTotal") else None,
            "disk_total": disk.total if disk else None,
            "disk_used": disk.used if disk else None,
            "load": [round(x, 2) for x in load] if load else None,
            "uptime_s": _uptime(),
            "service_uptime_s": int(time.time() - _started),
            "python": platform.python_version(),
            "database_bytes": _try(lambda: os.path.getsize(db.PATH)),
        },
        "interval_s": SAMPLE_S,
        "samples": {k: [s[k] for s in samples] for k in ("t",) + SERIES},
    }
