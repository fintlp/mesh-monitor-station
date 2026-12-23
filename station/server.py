#!/usr/bin/env python3
"""Mesh monitor station: the screen. Runs on the computer with the display.

  python3 server.py serve     shows the panel at http://127.0.0.1:8137
  python3 server.py receive   stores the data that the gateway sends

The server answers only on this computer and has no way to reach the gateway or
a node. It only reads, unless you start it with --settings: then it hands
requests from the settings screen to admin.py, which checks the PIN.
Use "receive" as the forced command of the SSH key, so that the key can store
panel data and do nothing else.
"""
import argparse
import contextlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_BYTES = 256 * 1024
ETC = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station"))  # admin.py writes there
SYNCED = Path("/run/systemd/timesync/synchronized")  # there once the clock was set from the network
TICKER = Path(os.environ.get("MESH_STATION_TICKER", "/run/mesh-station-direct"))  # direct.py writes there
LOCALTIME = Path("/etc/localtime")
SENSORS = Path("/sys/class/hwmon")
HEAT = Path("/sys/class/thermal/thermal_zone0/temp")
TOO_HOT = 80  # degrees. A Raspberry Pi slows down from here
CALM_S = 60  # a short dip stays visible this long, so that the light does not flicker
ADMIN = os.environ.get("MESH_STATION_ADMIN", "/usr/local/sbin/mesh-station-admin")
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; font-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
STATIC = {
    "/": ("panel.html", "text/html; charset=utf-8"),
    "/panel.js": ("panel.js", "text/javascript; charset=utf-8"),
    "/panel.css": ("panel.css", "text/css; charset=utf-8"),
    "/inter.woff2": ("inter.woff2", "font/woff2"),
    "/licences.json": ("licences.json", "application/json"),
    "/licence.txt": ("licence.txt", "text/plain; charset=utf-8"),
    "/ofl-inter.txt": ("ofl-inter.txt", "text/plain; charset=utf-8"),
    "/ofl-jetbrains-mono.txt": ("ofl-jetbrains-mono.txt", "text/plain; charset=utf-8"),
    "/jetbrains-mono.woff2": ("jetbrains-mono.woff2", "font/woff2"),
}


def version():
    """The installer names the program folder after the release."""
    return HERE.name if HERE.name.startswith("v20") else ""


def configured():
    """The nodes that must show up: the ones read directly, and whether a gateway is bound."""
    try:
        stored = json.loads((ETC / "sources.json").read_text())
        direct = [mesh for mesh, source in stored.items() if source["mode"] in ("direct", "usb")]
        off = [mesh for mesh, source in stored.items() if source["mode"] == "off"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        direct = off = []
    return {"direct": direct, "off": off, "gateway": (ETC / "binding.json").exists()}


def updates():
    """What the weekly look has found."""
    try:
        found = json.loads((ETC / "updates-found.json").read_text())
        return {"station": found.get("station"), "system": found.get("system")}
    except (OSError, ValueError, AttributeError):
        return {"station": None, "system": None}


class Health:
    """Voltage and heat of this computer. Without a sensor there is no value, and the display shows nothing."""

    def __init__(self):
        self.low = self.last_low = self.degrees = None

    def look(self):
        for name in SENSORS.glob("*/name"):
            with contextlib.suppress(OSError, ValueError):
                if name.read_text().strip() == "rpi_volt":
                    self.low = name.with_name("in0_lcrit_alarm").read_text().strip() == "1"
                    if self.low:
                        self.last_low = time.time()
        with contextlib.suppress(OSError, ValueError):
            self.degrees = round(int(HEAT.read_text()) / 1000)

    def watch(self):
        while True:  # the kernel looks every two seconds, too
            self.look()
            time.sleep(2)

    def view(self):
        return {"power": None if self.low is None else "low" if self.last_low and time.time() - self.last_low < CALM_S else "ok",
                "lastLow": self.last_low, "degrees": self.degrees, "hot": self.degrees is not None and self.degrees >= TOO_HOT}


HEALTH = Health()


def part(name):
    """Another file of the station. The programs run isolated, so Python does not look beside them."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tidy = part("plain").tidy


def messages():
    """The last messages of each mesh from the channels that are switched on, newest first. A channel that is switched off is gone at once."""
    found = []
    try:
        chosen = json.loads((ETC / "ticker.json").read_text())
        for mesh, ids in chosen.items():
            with contextlib.suppress(OSError):
                kept = json.loads((TICKER / f"ticker-{mesh}.json").read_text())["messages"]
                found += [{**m, "mesh": mesh} for m in kept if m["channel"] in ids and m["at"] > time.time() - 24 * 3600]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    return [{k: m[k] for k in ("mesh", "channelName", "name", "text", "at")} for m in sorted(found, key=lambda m: m["at"], reverse=True)]


def clock():
    """The time zone by name. A Raspberry Pi has no battery clock, so its time counts only after a sync."""
    zone = os.path.realpath(LOCALTIME).partition("/zoneinfo/")[2]
    return {"synced": SYNCED.exists(), "zone": zone or "UTC"}


def receive(data_file):
    raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        sys.exit("too much data")
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError):
        sys.exit("not JSON")
    if not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("networks"), list):
        sys.exit("not panel data")
    data_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle, temp = tempfile.mkstemp(dir=data_file.parent, prefix=".panel-")
    with os.fdopen(handle, "wb") as out:
        out.write(raw)
    os.replace(temp, data_file)


def ask_admin(raw):
    try:
        done = subprocess.run(["sudo", "-n", ADMIN, "request"], input=raw, capture_output=True, timeout=180)
        json.loads(done.stdout)
        return done.stdout
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return b'{"ok": false, "message": "The settings helper does not answer"}'


def networks(gateway, direct):
    """The gateway's networks plus the ones read directly, each with its own age."""
    now = time.time()
    found = []
    if gateway["data"]:
        found = [{**n, "ageS": gateway["ageS"]} for n in gateway["data"]["networks"] if isinstance(n, dict)]
    known = {n.get("id") for n in found}
    for n in (direct["data"] or {}).get("networks", []):
        if n["id"] not in known or gateway["ageS"] > 24 * 3600:
            found = [f for f in found if f.get("id") != n["id"]]
            found.append({**n, "ageS": max(0, round(now - n["readAt"]))})
    return sorted(found, key=lambda n: n.get("id") != "meshtastic")


def handler(data_file, addon_dir, port, settings, flash_file=Path("/var/lib/mesh-flash/status.json"), job_file=Path("/run/mesh-station-job.json")):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def answer(self, code, kind, body):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def json_file(self, path):
            """The file plus its age, so the panel does not depend on equal clocks."""
            try:
                raw = path.read_bytes()
                age = max(0, time.time() - path.stat().st_mtime)
                data = json.loads(raw)
            except (OSError, ValueError, RecursionError):
                return {"ageS": None, "data": None}
            return {"ageS": round(age), "data": data}

        def do_GET(self):
            # A web page on another name must not be able to read this server.
            if self.headers.get("Host") not in allowed_hosts:
                return self.answer(403, "text/plain", b"forbidden")
            path = self.path.split("?", 1)[0]
            if path in STATIC:
                name, kind = STATIC[path]
                return self.answer(200, kind, (HERE / name).read_bytes())
            if path == "/data.json":
                found = networks(self.json_file(data_file), self.json_file(data_file.with_name("direct.json")))
                nodes = configured()
                found = [n for n in found if n.get("id") not in nodes["off"]]
                state = {"networks": tidy(found), "settings": settings, "pinSet": (ETC / "pin.json").exists(), "version": version(), "turned": (ETC / "display-turned").exists(),
                         "splash": not (ETC / "splash-off").exists(), "configured": nodes, "clock": clock(), "updates": updates(), "messages": tidy(messages()), "health": HEALTH.view()}
                return self.answer(200, "application/json", json.dumps(state).encode())
            if path == "/flash.json":
                return self.answer(200, "application/json", json.dumps(self.json_file(flash_file)).encode())
            if path == "/job.json":
                return self.answer(200, "application/json", json.dumps(self.json_file(job_file)).encode())
            if path == "/addon.js":
                file = addon_dir / "addon.js" if addon_dir else None
                return self.answer(200, "text/javascript; charset=utf-8", file.read_bytes() if file and file.is_file() else b"")
            if path == "/addon.json" and addon_dir:
                return self.answer(200, "application/json", json.dumps(self.json_file(addon_dir / "addon.json")).encode())
            return self.answer(404, "text/plain", b"not found")

        def do_POST(self):
            host = self.headers.get("Host")
            # Only the panel's own page may ask. A foreign page would send another Origin.
            if (not settings or host not in allowed_hosts or self.path != "/admin"
                    or self.headers.get("Origin") != f"http://{host}"
                    or self.headers.get("Content-Type") != "application/json"):
                return self.answer(403, "text/plain", b"forbidden")
            length = self.headers.get("Content-Length", "")
            if not length.isdigit() or int(length) > 4096:
                return self.answer(413, "text/plain", b"too big")
            return self.answer(200, "application/json", ask_admin(self.rfile.read(int(length))))

        def log_message(self, *_):
            pass

    return Handler


def main():
    top = argparse.ArgumentParser(description="Show the mesh monitor on this computer.")
    top.add_argument("command", choices=("serve", "receive"))
    top.add_argument("--data", default="/var/lib/mesh-station/data.json", help="the data file")
    top.add_argument("--port", type=int, default=8137)
    top.add_argument("--addon-dir", help="folder with addon.js and addon.json, a screen of your own")
    top.add_argument("--settings", action="store_true", help="offer the settings screen (needs admin.py)")
    args = top.parse_args()
    data_file = Path(args.data).expanduser()
    if args.command == "receive":
        return receive(data_file)
    addon = Path(args.addon_dir).expanduser() if args.addon_dir else None
    threading.Thread(target=HEALTH.watch, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(data_file, addon, args.port, args.settings))
    server.daemon_threads = True
    print(f"mesh monitor at http://127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
