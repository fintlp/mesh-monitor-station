#!/usr/bin/env python3
"""Mesh monitor station: the part for the OpenClaw gateway machine.

  python3 mesh-station.py bind mesh-station.local CODE   pair with the station (code on its display)
  python3 mesh-station.py show                           show what would be sent, send nothing
  python3 mesh-station.py service install                send the numbers every minute from now on
  python3 mesh-station.py service remove
  python3 mesh-station.py push                           send once

It reads the read-only dashboard feed of openclaw-meshtastic and
openclaw-meshcore (whichever is installed) and hands the numbers to the station
over SSH. It never talks to a node, sends nothing on air and changes no setting.
Station names, ids of strangers, positions, keys and message text are left out.
The only names it sends are the ones on your own warning list.
"""
import argparse
import hashlib
import hmac
import json
import os
import plistlib
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PLUGINS = (("meshtastic", "Meshtastic"), ("meshcore", "MeshCore"))
WARNING_FIELDS = ("kind", "since", "until", "text")
MAX_WARNINGS = 20
BIND_PORT = 8138
USER = "mesh-station"
HOME = Path(os.environ.get("MESH_STATION_HOME", Path.home() / ".config" / "mesh-station"))
SERVICE = "mesh-station-push"


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def percent(part, whole):
    part, whole = number(part), number(whole)
    return round(100 * part / whole, 1) if part is not None and whole else None


def first_json(text):
    """The OpenClaw command line may print a line before the JSON."""
    start = text.find("{")
    while start >= 0:
        try:
            return json.JSONDecoder().raw_decode(text[start:])[0]
        except ValueError:
            start = text.find("{", start + 1)
    return None


# ---- reading the feed: a list of allowed fields, everything else stays here ----

def battery(plugin, own):
    if plugin == "meshcore":
        millivolts = number(own.get("batteryMv"))
        return {"volts": round(millivolts / 1000, 2)} if millivolts else None
    level = number(own.get("batteryLevel"))
    if level is None:
        return None
    return {"usb": True} if level > 100 else {"percent": level}


def link(account, own):
    found = account.get("link")
    if isinstance(found, dict) and isinstance(found.get("connected"), bool):
        return {"connected": found["connected"], "since": found.get("since")}
    state = own.get("connectionState")
    if isinstance(state, str):
        return {"connected": state in ("connected", "ready"), "since": own.get("since")}
    return None


def warnings(account):
    found = account.get("warnings")
    if not isinstance(found, dict):
        return None

    def items(key):
        value = found.get(key)
        return [x for x in value if isinstance(x, dict)][:MAX_WARNINGS] if isinstance(value, list) else []

    def rows(key):
        # "node" says that the warning is about a watched node, not about the own radio.
        return [{**{f: str(w[f])[:200] for f in WARNING_FIELDS if w.get(f) is not None}, "node": bool(w.get("node"))}
                for w in items(key)]

    checks = found.get("checks") if isinstance(found.get("checks"), dict) else {}
    return {
        "enabled": found.get("enabled") is True,
        "checkedAt": found.get("checkedAt"),
        "checks": {k: str(checks[k])[:20] for k in ("noise", "reception") if checks.get(k)},
        "nodes": [{"name": str(n.get("name") or n.get("id"))[:40], "silentHours": number(n.get("silentHours")),
                   "battery": number(n.get("battery")), "unit": str(n.get("unit") or "%")[:4]} for n in items("nodes")],
        "open": rows("open"),
        "past": rows("past"),
    }


def history(account):
    """Hourly rows [time, noise, heard] for the last day, daily rows for the last month."""
    out = {}
    hourly = account.get("history")
    if isinstance(hourly, dict) and hourly.get("days") != 0 and isinstance(hourly.get("rows"), list):
        out["hours"] = [[r.get("ts"), number(r["gauges"].get("noiseFloorDbm")), number(r["gauges"].get("heard1h"))]
                        for r in hourly["rows"] if isinstance(r, dict) and isinstance(r.get("gauges"), dict)][-24:]
    daily = account.get("stationHistory")
    if isinstance(daily, dict) and isinstance(daily.get("days"), list):
        def middle(day, key):
            gauge = (day.get("gauges") or {}).get(key)
            return number(gauge.get("median")) if isinstance(gauge, dict) else None

        out["days"] = [[d.get("date"), middle(d, "noiseFloorDbm"), middle(d, "heard24h")]
                       for d in daily["days"] if isinstance(d, dict)][-30:]
    return out or None


def reduce_account(plugin, label, account):
    own = account.get("own") or {}
    stations = account.get("stations") or {}
    airtime = account.get("airtime") or {}
    local = own.get("localStats") or {}
    window = airtime.get("windowMs")
    return {
        "id": plugin,
        "label": label,
        "link": link(account, own),
        "heard1h": number(stations.get("heard1h")),
        "heard24h": number(stations.get("heard24h")),
        "noiseDbm": number(own.get("noiseFloor")) if plugin == "meshcore" else number(local.get("noiseFloor")),
        "channelPercent": number(airtime.get("channelPercent")),
        "botPercent": percent(airtime.get("botUsedMs"), window),
        "botLimitPercent": percent(airtime.get("botBudgetMs"), window) if airtime.get("budgetEnabled") else None,
        "battery": battery(plugin, own),
        "history": history(account),
        "warnings": warnings(account),
    }


def read_plugin(openclaw, plugin, label, account_id):
    params = {"hours": 24, "historyDays": 30}
    if account_id:
        params["accountId"] = account_id
    cmd = [openclaw, "gateway", "call", f"{plugin}.dashboard.snapshot", "--params", json.dumps(params), "--json"]
    problem = {"id": plugin, "label": label, "error": "no answer from the gateway"}
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=45, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return problem
    if done.returncode != 0:
        return None if "unknown method" in (done.stdout + done.stderr).lower() else problem
    doc = first_json(done.stdout)
    accounts = doc.get("accounts") if isinstance(doc, dict) else None
    if not accounts:
        return problem
    return reduce_account(plugin, label, accounts[0])


def collect(openclaw, accounts):
    found = [read_plugin(openclaw, plugin, label, accounts.get(plugin)) for plugin, label in PLUGINS]
    return {
        "version": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "networks": [n for n in found if n],
    }


# ---- pairing (the protocol is described in station/admin.py) ---------------------

def bind_proof(code, *parts):
    clean = re.sub(r"[^A-Z0-9]", "", code.upper()).encode()
    secret = hashlib.pbkdf2_hmac("sha256", clean, b"mesh-monitor-station bind 1", 200_000)  # the Python of macOS has no scrypt
    return hmac.new(secret, json.dumps(parts).encode(), hashlib.sha256).hexdigest()


def write_private(path, text):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_name(f".{path.name}.{os.getpid()}")
    with os.fdopen(os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
        out.write(text)
    os.replace(temp, path)


def bind(host, code, name, port=BIND_PORT):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
        sys.exit("The station address is a name or an IPv4 address, for example mesh-station.local")
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    new_key = HOME / "key.new"
    for old in (new_key, HOME / "key.new.pub"):
        old.unlink(missing_ok=True)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", str(new_key)], check=True)
    key = " ".join((HOME / "key.new.pub").read_text().split()[:2])
    nonce = secrets.token_hex(16)
    ask = {"key": key, "nonce": nonce, "name": name, "proof": bind_proof(code, "gateway", key, nonce, name)}
    try:
        with socket.create_connection((host, port), timeout=10) as link_:
            link_.sendall(json.dumps(ask).encode() + b"\n")
            answer = json.loads(link_.makefile("rb").readline(4096) or b"{}")
    except (OSError, ValueError) as error:
        sys.exit(f"The station does not answer ({error}). Is the code still on its display?")
    if answer.get("error"):
        sys.exit("The station refused the code. Check it, and get a new one after three tries.")
    host_key, proof = str(answer.get("hostKey", "")), str(answer.get("proof", ""))
    if not re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]{68}", host_key) or not hmac.compare_digest(
            bind_proof(code, "station", host_key, key, nonce).encode(), proof.encode()):
        sys.exit("The answer does not come from the station with this code. Nothing was saved.")
    new_key.replace(HOME / "key")
    (HOME / "key.new.pub").replace(HOME / "key.pub")
    write_private(HOME / "known_hosts", f"mesh-station {host_key}\n")
    write_private(HOME / "config.json", json.dumps({"host": host}))


# ---- sending --------------------------------------------------------------------

def send(text):
    try:
        host = json.loads((HOME / "config.json").read_text())["host"]
    except (OSError, ValueError, KeyError):
        raise OSError("not bound to a station yet") from None
    cmd = ["ssh", "-F", "none", "-T", "-i", str(HOME / "key"), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
           "-o", "StrictHostKeyChecking=yes", "-o", f'UserKnownHostsFile="{HOME / "known_hosts"}"', "-o", "HostKeyAlias=mesh-station",
           "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "ConnectTimeout=10", f"{USER}@{host}", "receive"]
    done = subprocess.run(cmd, input=text, text=True, capture_output=True, timeout=30)
    if done.returncode != 0:
        raise OSError(done.stderr.strip()[:200] or f"ssh ended with code {done.returncode}")


def push(openclaw, accounts, every):
    last_problem = None
    while True:
        started = time.monotonic()
        problem = None
        try:
            send(json.dumps(collect(openclaw, accounts), separators=(",", ":")))
        except (OSError, subprocess.TimeoutExpired) as error:
            problem = str(error)
        if problem != last_problem or not every:  # one line per change, not one per minute
            print(f"{datetime.now().isoformat(timespec='seconds')} {problem or 'sending works'}", file=sys.stderr, flush=True)
            last_problem = problem
        if not every:
            return 1 if problem else 0
        time.sleep(max(1, max(30, every) - (time.monotonic() - started)))


# ---- background service -------------------------------------------------------------

def service_files(openclaw, accounts):
    """Where the service goes, its text, and the commands to start and stop it."""
    command = [sys.executable, "-I", str(HOME / "mesh-station.py"), "push", "--every", "60", "--openclaw", openclaw]
    for plugin, account in accounts.items():
        command += ["--account", f"{plugin}={account}"]
    if sys.platform == "darwin":
        label = f"local.{SERVICE}"
        path = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
        text = plistlib.dumps({
            "Label": label, "ProgramArguments": command, "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 30,
            "EnvironmentVariables": {"PATH": os.environ.get("PATH", "")}, "StandardErrorPath": str(HOME / "push.log"),
        }).decode()
        domain = f"gui/{os.getuid()}"
        return path, text, [["launchctl", "bootstrap", domain, str(path)]], [["launchctl", "bootout", f"{domain}/{label}"]]
    path = Path.home() / ".config" / "systemd" / "user" / f"{SERVICE}.service"

    def quoted(value):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'

    text = "\n".join(["[Unit]", "Description=Numbers for the mesh monitor station", "", "[Service]",
                      f"Environment={quoted('PATH=' + os.environ.get('PATH', '')).replace('$$', '$')}",
                      "ExecStart=" + " ".join(map(quoted, command)), "Restart=always", "RestartSec=30", "",
                      "[Install]", "WantedBy=default.target", ""])
    start = [["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "--now", path.name]]
    return path, text, start, [["systemctl", "--user", "disable", "--now", path.name]]


def service(action, openclaw, accounts):
    found = shutil.which(openclaw)
    if action == "install" and not found:
        sys.exit("The openclaw command was not found. Add --openclaw with its full path.")
    path, text, start, stop = service_files(found or openclaw, accounts)
    if path.exists():
        for cmd in stop:
            subprocess.run(cmd, capture_output=True)
    if action == "remove":
        path.unlink(missing_ok=True)
        print("The service is removed. The station shows its last data as old.")
        return
    if not (HOME / "config.json").exists():
        sys.exit("Bind this machine to the station first.")
    source = Path(__file__).resolve()
    if source != HOME / "mesh-station.py":  # the service must not depend on a folder you may delete
        shutil.copyfile(source, HOME / "mesh-station.py")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    for cmd in start:
        for attempt in range(5):  # launchd needs a moment after bootout
            if subprocess.run(cmd, capture_output=attempt < 4).returncode == 0:
                break
            time.sleep(1)
        else:
            sys.exit(f"Could not start the service: {' '.join(cmd)}")
    print("The service sends the numbers every minute.")


def main():
    top = argparse.ArgumentParser(description="Send the numbers of the OpenClaw mesh plugins to the mesh monitor station.")
    sub = top.add_subparsers(dest="command", required=True)
    pair = sub.add_parser("bind", help="pair this machine with the station")
    pair.add_argument("station", help="name or IP address of the station")
    pair.add_argument("code", help="the code on its display")
    pair.add_argument("--name", default="OpenClaw gateway", help="shown on the station")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--account", action="append", default=[], metavar="PLUGIN=ID", help="a named account")
    common.add_argument("--openclaw", default="openclaw", help="path of the openclaw command")
    sub.add_parser("show", parents=[common], help="show the data and send nothing")
    sub.add_parser("push", parents=[common], help="send once").add_argument(
        "--every", type=int, metavar="SECONDS", help="keep sending (at least 30)")
    sub.add_parser("service", parents=[common], help="send in the background").add_argument("action", choices=("install", "remove"))
    args = top.parse_args()
    if args.command == "bind":
        bind(args.station, args.code, args.name)
        print("Bound. Next: python3 mesh-station.py show, then python3 mesh-station.py service install")
        return 0
    accounts = dict(a.split("=", 1) for a in args.account if "=" in a)
    if args.command == "show":
        print(json.dumps(collect(args.openclaw, accounts), indent=2))
        return 0
    if args.command == "service":
        return service(args.action, args.openclaw, accounts)
    return push(args.openclaw, accounts, args.every)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
