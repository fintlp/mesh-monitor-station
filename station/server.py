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
import base64
import contextlib
import functools
import importlib.util
import json
import math
import os
import re
import socket
import ssl
import stat
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_BYTES = 256 * 1024
ETC = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station"))  # admin.py writes there
BOOT = Path("/proc/sys/kernel/random/boot_id")  # another one after each start of the computer
SYNCED = Path("/run/systemd/timesync/synchronized")  # there once the clock was set from the network
RADIO = Path(os.environ.get("MESH_STATION_RADIO", "/run/mesh-station-radio"))  # the add-on Radio writes there. More radios: folders with a number at the end
TICKER = Path(os.environ.get("MESH_STATION_TICKER", "/run/mesh-station-direct"))  # direct.py writes there
APPS = Path(os.environ.get("MESH_STATION_VIEW", "/run/mesh-station-view"))  # what AI apps may read, for apps.py
MESHES = ("meshtastic", "meshcore")  # through OpenClaw one node each. All nodes: configured()["names"]
OVERVIEW = ("day", "hour", "noise", "channel", "airtime", "battery", "message")  # what a card on the overview can show
MAP_FILE = "map-gateway.json"  # receive writes it into the same folder, so it is never on the card
OWN_MAP_FILE = "map-direct.json"  # the same from direct.py, for the nodes that the station reads itself
STATIONS_FILE = "stations-gateway.json"  # the same for the list of all stations
TWIN_S = 2 * 60  # so much later can the second node hear a message, or its clock be wrong
GPS_FILE = "gps-gateway.json"  # the same for what the nodes of OpenClaw say about their GPS
MAP_LASTS_S = 15 * 60  # all of them are forgotten after this time
SENT = ("sent", "heard", "delivered", "unheard", "failed", "unsure")  # what is known about a reply from this station
KINDS = ("client", "router", "repeater", "room", "tracker", "sensor")
MAP_KM = 1000
GROUNDS = ("streets", "satellite")  # their files are beside the numbers, on the card: they are sent only once
GROUND_FILES = (*GROUNDS, "streets-own")  # the last one is the street map that the station has loaded itself, for nodes that it reads itself
GROUND_BYTES = 2 * 1024 * 1024
PICTURE_PIXELS = 2048
STREETS_LINES = ("water", "river", "motor", "road", "border")
LOCALTIME = Path("/etc/localtime")
SENSORS = Path("/sys/class/hwmon")
HEAT = Path("/sys/class/thermal/thermal_zone0/temp")
TOO_HOT = 80  # degrees. A Raspberry Pi slows down from here
STALE_S = 5 * 60  # older numbers count as no data, also in panel.js
CALM_S = 60  # a short dip stays visible this long, so that the light does not flicker
ADMIN = os.environ.get("MESH_STATION_ADMIN", "/usr/local/sbin/mesh-station-admin")
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; font-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
STATIC = {
    "/": ("panel.html", "text/html; charset=utf-8"),
    "/panel.js": ("panel.js", "text/javascript; charset=utf-8"),
    "/map.js": ("map.js", "text/javascript; charset=utf-8"),
    "/demo.js": ("demo.js", "text/javascript; charset=utf-8"),
    "/chinese.js": ("chinese.js", "text/javascript; charset=utf-8"),
    "/chinese.txt": ("chinese.txt", "text/plain; charset=utf-8"),
    "/chinese-licence.txt": ("chinese-licence.txt", "text/plain; charset=utf-8"),
    "/panel.css": ("panel.css", "text/css; charset=utf-8"),
    "/inter.woff2": ("inter.woff2", "font/woff2"),
    "/licences.json": ("licences.json", "application/json"),
    "/licence.txt": ("licence.txt", "text/plain; charset=utf-8"),
    "/ofl-inter.txt": ("ofl-inter.txt", "text/plain; charset=utf-8"),
    "/ofl-jetbrains-mono.txt": ("ofl-jetbrains-mono.txt", "text/plain; charset=utf-8"),
    "/jetbrains-mono.woff2": ("jetbrains-mono.woff2", "font/woff2"),
}
JOB_FILE = Path(os.environ.get("MESH_STATION_PROGRESS", "/run/mesh-station-job.json"))  # admin.py writes it


def version():
    """The installer names the program folder after the release."""
    return HERE.name if HERE.name.startswith("v20") else ""


def configured():
    """The nodes that must show up: the ones read directly, and whether a gateway is bound. names: what the display calls each node."""
    stored = nodes.stored(ETC / "sources.json")
    return {"direct": [mesh for mesh, source in stored.items() if source.get("mode") in nodes.READ_HERE], "off": [mesh for mesh, source in stored.items() if source.get("mode") == "off"],
            "gateway": (ETC / "binding.json").exists(), "names": {mesh: plain(nodes.label(mesh, stored.get(mesh))) for mesh in sorted({*MESHES, *stored}, key=nodes.order)}}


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


class Network:
    """How this computer is connected. When the WiFi is gone, it asks admin.py to connect again."""

    GRACE_S = 20  # a short gap is normal, also after a start
    FIRST_TRY_S = 60  # NetworkManager tries first
    NEXT_TRY_S = 5 * 60
    HANDS_OFF_S = 2 * 60  # somebody may be choosing a network in the settings

    def __init__(self):
        self.state = self.signal = self.since = self.tried = None
        self.touched = -self.HANDS_OFF_S
        self.wired = False

    @staticmethod
    def ask(*what):
        done = subprocess.run(["nmcli", "-t", "-f", *what], capture_output=True, text=True, timeout=20, check=True, env={**os.environ, "LC_ALL": "C"})
        return [line.split(":") for line in done.stdout.splitlines()]

    def look(self):
        """Returns whether it is time to connect again."""
        now = time.monotonic()
        try:
            devices = [(kind, state.startswith("connected")) for kind, state in self.ask("TYPE,STATE", "device")]
            found = "wifi" if ("wifi", True) in devices else "cable" if ("ethernet", True) in devices else "no-wifi" if ("wifi", False) in devices else "no-cable"
            self.wired = ("ethernet", True) in devices
            strength = [int(row[1]) for row in self.ask("IN-USE,SIGNAL", "device", "wifi", "list", "--rescan", "no") if row[0] == "*"] if found == "wifi" else []
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):  # not NetworkManager
            self.state = self.signal = self.since = None
            self.wired = False
            return False
        self.signal = strength[0] if strength else None
        if found in ("wifi", "cable"):
            self.state, self.since, self.tried = found, None, None
            return False
        self.since = now if self.since is None else self.since
        self.state = found if now - self.since >= self.GRACE_S else "joining"
        if found != "no-wifi" or now - self.touched < self.HANDS_OFF_S:
            return False
        if now - self.since < self.FIRST_TRY_S or (self.tried is not None and now - self.tried < self.NEXT_TRY_S):
            return False
        self.tried = now
        return True

    def watch(self, settings):
        while True:
            if self.look() and settings:
                ask_admin(b'{"action": "wifi-again"}')
            time.sleep(10)

    def view(self):
        return {"state": self.state, "signal": self.signal, "wired": self.wired}


NETWORK = Network()


class Connection:
    """For the page Connection: the cable and the WiFi with their addresses, and whether the internet answers. Looks only while somebody has the page open."""

    HOST = "api.github.com"  # the station gets its updates there, so nobody new learns of it
    AGAIN_S = 15

    def __init__(self):
        self.internet = self.asked = None
        self.busy = threading.Lock()

    @staticmethod
    def run(*cmd):
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=True, env={**os.environ, "LC_ALL": "C"}).stdout.splitlines()

    def answers(self):
        """A full HTTPS greeting, because the login page of a hotel takes every connection, too."""
        safe = ssl.create_default_context()
        safe.minimum_version = ssl.TLSVersion.TLSv1_2
        try:
            with socket.create_connection((self.HOST, 443), timeout=5) as line, safe.wrap_socket(line, server_hostname=self.HOST):
                return True
        except OSError:
            return False

    def ask(self):
        try:
            self.internet = self.answers()
            self.asked = time.monotonic()
        finally:
            self.busy.release()

    def used(self):
        """The device this computer sends with. Without other settings, Linux prefers the cable."""
        best = []
        for line in self.run("ip", "-4", "route", "show", "default"):
            words = line.split()
            if "dev" in words[:-1]:
                metric = words[words.index("metric") + 1] if "metric" in words[:-1] else "0"
                best.append((int(metric) if metric.isdigit() else 0, words[words.index("dev") + 1]))
        return min(best)[1] if best else None

    def ways(self):
        found = {}
        used = self.used()
        for line in self.run("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device"):
            device, kind, state = (line.split(":") + ["", ""])[:3]
            way, on = {"ethernet": "cable", "wifi": "wifi"}.get(kind), state.startswith("connected")
            if not way or state == "unmanaged" or (way in found and (found[way]["on"] or not on)):
                continue
            found[way] = {"on": on, "used": on and device == used}
            if on:
                facts = dict(row.partition(":")[::2] for row in self.run("nmcli", "-t", "-f", "IP4.ADDRESS,IP4.GATEWAY", "device", "show", device))
                found[way].update(address=facts.get("IP4.ADDRESS[1]", "").partition("/")[0], router=facts.get("IP4.GATEWAY", ""))
        if found.get("wifi", {}).get("on"):
            for line in self.run("nmcli", "-t", "-f", "IN-USE,SIGNAL,SSID", "device", "wifi", "list", "--rescan", "no"):
                mark, signal, name = (line.split(":", 2) + ["", ""])[:3]
                if mark == "*":
                    found["wifi"].update(name=re.sub(r"\\(.)", r"\1", name), signal=int(signal) if signal.isdigit() else None)
        return found

    def view(self):
        try:
            ways = self.ways()
        except (OSError, ValueError, subprocess.SubprocessError):  # not NetworkManager
            ways = {}
        if (self.asked is None or time.monotonic() - self.asked >= self.AGAIN_S) and self.busy.acquire(blocking=False):
            if self.asked is None or time.monotonic() - self.asked >= 4 * self.AGAIN_S:
                self.internet = None  # what was true when somebody last looked is no answer for now
            threading.Thread(target=self.ask, daemon=True).start()
        return {"ways": tidy(ways), "internet": self.internet}


CONNECTION = Connection()


def part(name):
    """Another file of the station. The programs run isolated, so Python does not look beside them."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plain, tidy, Events = part("plain").plain, part("plain").tidy, part("events").Events
nodes = part("nodes")
apps = part("apps-view")
write = functools.partial(part("writer").write, mark=".panel-")


def heard(off=()):
    """The channels that are switched on, and their messages, newest first. A channel that is switched off is gone at once."""
    channels, found = [], []
    try:
        chosen = json.loads((ETC / "ticker.json").read_text())
        for mesh, ids in chosen.items():
            for file in (f"ticker-{mesh}.json", f"gateway-{mesh}.json"):  # from direct.py, or from OpenClaw. Their ids differ
                if mesh in off:
                    continue
                with contextlib.suppress(OSError):
                    kept = json.loads((TICKER / file).read_text())
                    channels += [{"id": c["id"], "mesh": mesh, "name": c["name"]} for c in kept["channels"] if c["id"] in ids]
                    own = file.startswith("ticker")  # only this station sends, never OpenClaw for it
                    found += [{"id": f"{m['at']} {m['name']}", **m, "mesh": mesh, "state": m.get("state") if own else None} for m in kept["messages"]
                              if m["channel"] in ids and m["at"] > time.time() - 24 * 3600]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return [], []
    shown = []
    for copies in joined(found):
        m = next((m for m in copies if m["state"] in SENT), copies[0])
        shown.append({**{k: m[k] for k in ("id", "mesh", "channel", "channelName", "name", "text")}, "at": min(c["at"] for c in copies), **({"state": m["state"]} if m["state"] in SENT else {}),
                      **({"copies": [{k: c[k] for k in ("id", "mesh", "channel")} for c in copies]} if len(copies) > 1 else {})})
    return channels, sorted(shown, key=lambda m: m["at"], reverse=True)


def twins(a, b):
    """Is it the same message, heard by two nodes of one mesh? The words always count, so that nobody can hide a message behind the number of another one.
    Meshtastic has such a number. MeshCore and OpenClaw have none, so there the sender and about the same time decide."""
    if a["mesh"] == b["mesh"] or nodes.kind(a["mesh"]) != nodes.kind(b["mesh"]) or (a["channelName"], a["text"]) != (b["channelName"], b["text"]):
        return False
    if a.get("mark") and b.get("mark"):
        return a["mark"] == b["mark"]
    return abs(a["at"] - b["at"]) <= TWIN_S and (a["name"] == b["name"] or "Unknown" in (a["name"], b["name"]))


def joined(messages):
    """Groups of the same message, at most one of each node. The nodes come in their usual order. The nearest in time belong together when somebody writes the same thing twice."""
    groups = []
    for m in sorted(messages, key=lambda m: (nodes.order(m["mesh"]), m["at"])):
        fitting = [g for g in groups if all(m["mesh"] != c["mesh"] for c in g) and any(twins(m, c) for c in g)]
        if fitting:
            min(fitting, key=lambda g: abs(g[0]["at"] - m["at"])).append(m)
        else:
            groups.append([m])
    return groups


def private():
    """Direct messages to the nodes that this station reads itself. None while they are off. Hidden texts are not in it: the page asks admin.py, with the PIN."""
    try:
        rules = json.loads((ETC / "private.json").read_text())
        if rules["on"] is not True:
            return None
        hide, found, send = rules["hide"] is not False, [], {}
        for mesh in configured()["names"]:
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
                kept = json.loads((TICKER / f"private-{mesh}.json").read_text())
                for m in kept["messages"]:
                    if m["at"] > time.time() - 24 * 3600:
                        found.append({"id": m["id"], "mesh": mesh, "name": m["name"], "at": m["at"], "weak": m["weak"] is True, "direct": True,
                                      **({"hidden": True} if hide else {"text": m["text"]}), **({"state": m["state"]} if m["state"] in SENT else {})})
                send[mesh] = {"name": plain(kept["send"]["name"]), "limit": kept["send"]["limit"]}
        pin, each, quick = hide, rules.get("ask") is not False, []
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            stored = json.loads((ETC / "reply.json").read_text())
            pin, each, quick = hide or stored["pin"] is not False, each or stored["pin"] is not False, stored["quick"]
        first = rules["reply"] is True and rules.get("first") is True
        return {"messages": found, "send": send if rules["reply"] is True else {}, "pin": pin, "quick": quick, "first": first, "ask": each}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def replies():
    """On which channels somebody at the display may answer, and per mesh the sender and the bytes that a text may have. None while it is off."""
    try:
        stored = json.loads((ETC / "reply.json").read_text())
        if stored["on"] is not True:
            return None
        send = {}
        for mesh in configured()["names"]:
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
                about = json.loads((TICKER / f"ticker-{mesh}.json").read_text())["send"]
                send[mesh] = {"name": plain(about["name"]), "limit": about["limit"], "channels": stored["channels"][mesh]}
        return {"pin": stored["pin"] is not False, "quick": stored["quick"], "send": send}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def tools():
    """Whether somebody at the display may send a request on the air."""
    try:
        stored = json.loads((ETC / "tools.json").read_text())
        return {"on": stored["on"] is True, "pin": stored["pin"] is not False}
    except (OSError, ValueError, KeyError, TypeError):
        return {"on": False, "pin": False}


def people(mesh):
    """For NEW MESSAGE: whom somebody at the display may write to first. direct.py writes this list only while that is switched on."""
    try:
        rules = json.loads((ETC / "private.json").read_text())
        if not all(rules.get(what) is True for what in ("on", "reply", "first")):
            return {"people": []}
        file = {name: TICKER / f"people-{name}.json" for name in configured()["names"]}[mesh]  # the name comes from the page, so it never becomes part of a path
        now = time.time()
        return tidy({"people": [{"id": key, "name": name, "hops": hops, "ageS": None if heard is None else max(0, round(now - heard)), "star": star, "twin": twin, "usable": usable}
                                for key, name, hops, heard, star, twin, usable in json.loads(file.read_text())["people"]]})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"people": []}


def workshop(mesh, station):
    """For the page Tools: the stations to choose from, how the chosen one came in, and the last request with its answers. The names come from strangers."""
    try:
        file = {name: TICKER / f"tools-{name}.json" for name in configured()["names"]}[mesh]  # the name comes from the page, so it never becomes part of a path
        kept, now = json.loads(file.read_text()), time.time()
        age = lambda when: None if when is None else max(0, round(now - when))  # noqa: E731
        asked = kept["asked"]
        if asked:
            asked = {**{k: asked[k] for k in ("id", "tool", "station", "name", "state", "ends", "there", "back", "found")}, "ageS": age(asked["at"]), "leftS": max(0, round(asked["until"] - now))}
        return tidy({"stations": [{"id": key, "name": name, "kind": kind if kind in KINDS else None, "hops": hops, "ageS": age(when)} for key, name, kind, hops, when in kept["stations"]],
                     "samples": [[age(when), snr, rssi] for when, snr, rssi in kept["samples"].get(station, []) if when > now - 3600], "asked": asked})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"stations": [], "samples": [], "asked": None}


def show():
    """What the display shows, from the settings. admin.py has checked it."""
    try:
        stored = json.loads((ETC / "show.json").read_text())
        now = {"first": stored["first"], "overview": stored["overview"], "channel": stored["channel"], **{part: stored.get(part) is True for part in ("map", "stations", "gps", "quiet", "chinese", "large")}}
    except (OSError, ValueError, KeyError, TypeError):
        stored, now = {}, {"first": "numbers", "overview": [part for part in OVERVIEW if part != "battery"], "channel": "",
                       "map": False, "stations": False, "gps": False, "quiet": False, "chinese": False, "large": False}
    # Before 2026.12.6 there was one list for both meshes.
    now["look"] = stored["look"] if stored.get("look") in ("bright", "dark") else "auto"
    numbers = stored.get("numbers") if isinstance(stored.get("numbers"), dict) else {}
    return {**now, "numbers": {mesh: numbers[mesh] if mesh in numbers else [part for part in now["overview"] if part != "message"] for mesh in configured()["names"]}}


CLOCK = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")


def night():
    """The two times of the night, for the brightness and for a display that is bright by day and dark at night."""
    try:
        plan = json.loads((ETC / "brightness.json").read_text())
        times = {name: plan[name] for name in ("from", "to")}
        if all(isinstance(at, str) and CLOCK.fullmatch(at) for at in times.values()):
            return times
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"from": "22:00", "to": "07:00"}


def wakes():
    """The display gets brighter for a new message at night. admin.py looks at the time."""
    try:
        plan = json.loads((ETC / "brightness.json").read_text())
        return plan["on"] is True and plan.get("wake") is True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def is_number(value, low, high):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high


def on_the_map(row):
    """One station as the gateway sends it: name, km east, km north, seconds since it was heard, hops, blur in km."""
    if not isinstance(row, list) or len(row) != 6 or not is_number(row[1], -MAP_KM, MAP_KM) or not is_number(row[2], -MAP_KM, MAP_KM):
        return None
    name, east, north, age, hops, blur = row
    return [plain(name, 40), east, north, age if is_number(age, 0, 1e9) else None,
            hops if hops == "MQTT" or is_number(hops, 0, 64) else None, blur if is_number(blur, 0, 100) else None]


def one_map(one, age):
    """The map of one mesh, checked. Names come from strangers, and km from the gateway or from direct.py."""
    stations = [s for s in map(on_the_map, one["stations"][:500]) if s]
    total = one["total"] if is_number(one["total"], 0, 1e6) else 0
    found = {"ageS": round(age), "centre": "own" if one["centre"] == "own" else "middle", "total": max(len(stations), total), "stations": stations}
    first = one.get("first")
    if isinstance(first, list) and len(first) == 2 and all(is_number(km, -100, 100) for km in first):
        found["first"] = first
    for kind in GROUNDS:
        ground = one.get(kind)
        if isinstance(ground, list) and len(ground) == 3 and is_number(ground[1], -100, 100) and is_number(ground[2], -100, 100):
            found[kind] = [plain(ground[0], 40), *ground[1:]]
    if one.get("byHand") is True:
        found["byHand"] = True
    return found


def maps(own=False):
    """The stations around each mesh, from the gateway, or own: from the nodes that direct.py reads.
    They are in memory only, and gone when nobody renews them."""
    try:
        file = TICKER / (OWN_MAP_FILE if own else MAP_FILE)
        written, found = file.stat().st_mtime, {}
        for mesh, one in json.loads(file.read_text())["maps"].items():
            age = max(0, time.time() - (one["at"] if own else written))
            if age <= MAP_LASTS_S:
                found[mesh] = one_map(one, age)
        return found
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}


def map_place():
    """For the marks of the add-on Radio and for the settings: where the middle comes from, and how far it is from the middle of the street map."""
    try:
        told = json.loads((TICKER / OWN_MAP_FILE).read_text())["station"]
        ground, name, away = told["streets"], plain(told["name"], 80), told["away"]
        good = isinstance(ground, list) and len(ground) == 3 and all(is_number(km, -100, 100) for km in ground[1:])
        return {"from": told["place"] if told["place"] in ("radio", "hand", "square") else "none", "name": name,
                "away": away if is_number(away, 0, 25000) else None, "streets": [plain(ground[0], 40), *ground[1:]] if good else None}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


def older(seconds, by):
    return round(seconds + by) if is_number(seconds, 0, 1e6) else None


def on_screen(told, by):
    """What a radio shows on its own GPS pages: accuracy, height, speed and course, and the satellites, each as number, system, signal, azimuth and height."""
    def pick(one, **limits):
        return {name: one[name] if is_number(one.get(name), *limit) else None for name, limit in limits.items()} | {"ageS": older(one.get("ageS"), by)}

    detail, sky = told.get("detail"), told.get("sky")
    if detail is not None:
        detail = {**pick(detail, seen=(0, 99), accuracy=(0, 9999), height=(-1000, 100_000), speed=(0, 5000), course=(0, 360)), "still": detail.get("still") is True}
    if sky is not None:
        satellites = [[number, plain(system, 10), signal, azimuth if is_number(azimuth, 0, 360) else None, height if is_number(height, 0, 90) else None]
                      for number, system, signal, azimuth, height in sky["satellites"][:40] if is_number(number, 0, 999) and is_number(signal, 0, 99)]
        sky = {**pick(sky, seen=(0, 99), used=(0, 99), accuracy=(0, 9999)), "satellites": satellites}
    return {"detail": detail, "sky": sky}


def positions():
    """What each radio of the add-on Radio says about its connection and its GPS, for its page GPS and the one about the middle of the map. The place is exact to 10 m."""
    found = []
    for file in (RADIO / "gps.json", *sorted(RADIO.parent.glob(f"{RADIO.name}-[2-9]/gps.json"))):
        try:
            age, told = max(0, time.time() - file.stat().st_mtime), json.loads(file.read_text())
            gps, known = told["gps"], is_number(told["lat"], -90, 90) and is_number(told["lon"], -180, 180)
            reception = {"state": plain(gps["state"], 20), "used": gps["used"] if is_number(gps["used"], 0, 99) else None, "fix": plain(gps["fix"], 4),
                         "from": plain(gps["from"], 10), "ageS": older(gps["ageS"], age)} if gps else None
            found.append({"radio": file.parent.name.removeprefix(RADIO.name).strip("-"), "gps": reception,
                          "state": plain(told["state"], 20) if age < 10 else "stopped", "answeredS": older(told["answeredS"], age),
                          "help": plain(told["help"], 200), "hint": plain(told["hint"], 200), "lat": told["lat"] if known else None, "lon": told["lon"] if known else None,
                          "locator": plain(told.get("locator", ""), 6), "screen": [plain(one, 60) for one in told.get("screen", [])[:2]], **on_screen(told, age)})
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
    return found


def gateway_gps():
    """What OpenClaw has sent about the GPS of its nodes, and how old that is. In memory only, and forgotten like the map."""
    try:
        file = TICKER / GPS_FILE
        age, sent = max(0, time.time() - file.stat().st_mtime), json.loads(file.read_text())["gps"]
        return ({}, 0) if age > MAP_LASTS_S or not isinstance(sent, dict) else (sent, age)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return {}, 0


def nodes_gps():
    """What each node says about its GPS, for its page GPS. Of a node through OpenClaw only while somebody has switched that on here, too."""
    known, found = configured(), []
    limits = {"height": (-1000, 100_000), "speed": (0, 5000), "course": (0, 360), "spread": (0, 100), "used": (0, 99), "blurKm": (0, 40_000), "lat": (-90, 90), "lon": (-180, 180)}
    sent, sent_age = gateway_gps() if show()["gps"] else ({}, 0)
    ways = [(mesh, False) for mesh in known["direct"]] + [(mesh, True) for mesh in ("meshtastic", "meshcore") if mesh in sent and mesh not in known["direct"] and mesh not in known["off"]]
    for mesh, through in ways:
        file = TICKER / f"gps-{mesh}.json"
        try:
            age, told = (sent_age, sent[mesh]) if through else (max(0, time.time() - file.stat().st_mtime), json.loads(file.read_text()))
            one = {name: told[name] if is_number(told.get(name), *limit) else None for name, limit in limits.items()}
            if one["lat"] is None or one["lon"] is None:
                one["lat"] = one["lon"] = None
            found.append({"mesh": mesh, "state": plain(told["state"], 10), "stored": told.get("stored") is True, "ageS": older(told.get("ageS"), age), "readS": round(age), "openclaw": through, **one})
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
    return found


def own_map():
    """The station can load a street map itself: it reads a node, or the add-on Radio may use the map."""
    if configured()["direct"]:
        return True
    for file in (ETC / "radio.json", *ETC.glob("radio-[2-9].json")):
        with contextlib.suppress(OSError, ValueError, AttributeError):
            if json.loads(file.read_text()).get("here") is True:
                return True
    return False


def streets_near(file):
    """What the street map that this station has loaded has around it: 0 only the larger roads, 1 also the small streets, 2 those with all their names."""
    try:
        return int(json.loads(file.read_text()).get("near", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        return 0


def streets_job():
    """How far direct.py is with loading a street map."""
    try:
        told = json.loads((TICKER / "streets-state.json").read_text())
        return {"state": told["state"], "message": plain(told["message"], 160)} if told["state"] in ("loading", "done", "failed") else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def all_maps(found):
    """For each network the map of the way it takes."""
    sent, own = maps(), maps(own=True)
    around = {n.get("id"): (own if n.get("direct") else sent).get(n.get("id")) for n in found}
    ways = {bool(n.get("direct")) for n in found if around[n.get("id")]}
    # The two ways do not know how far their centres are apart, so "first" means another place in each.
    return {mesh: {k: v for k, v in one.items() if k != "first" or len(ways) == 1} for mesh, one in around.items() if one}


def in_the_list(row, more):
    """One station from the gateway or from direct.py: name, seconds since it was heard, hops, kind, signal, battery."""
    if not isinstance(row, list) or len(row) != 6:
        return None
    name, age, hops, kind, snr, battery = row
    return {"name": plain(name, 40), "ageS": round(age + more) if is_number(age, 0, 1e10) else None, "hops": hops if hops == "MQTT" or is_number(hops, 0, 64) else None,
            "kind": kind if kind in KINDS else None, "snr": snr if is_number(snr, -50, 50) else None, "battery": battery if is_number(battery, 0, 101) else None}


def in_the_weather(row, more):
    """One sensor: name, seconds since it told, °C, % humidity, hPa. A number that no weather on earth has is left out."""
    if not isinstance(row, list) or len(row) != 5 or not is_number(row[1], 0, 1e6):
        return None
    name, age, warmth, humidity, pressure = row
    found = {"warmth": warmth if is_number(warmth, -90, 90) else None, "humidity": humidity if is_number(humidity, 0, 100) else None,
             "pressure": pressure if is_number(pressure, 300, 1100) else None}
    return {"name": plain(name, 40), "ageS": round(age + more), **found} if any(value is not None for value in found.values()) else None


def everybody(mesh=None):
    """The list of all stations of each mesh from the gateway, or of the mesh that direct.py reads. In memory only, and forgotten like the map."""
    try:
        file = TICKER / (f"stations-{mesh}.json" if mesh else STATIONS_FILE)
        age = max(0, time.time() - file.stat().st_mtime)
        told = json.loads(file.read_text())
        lists = {mesh: told} if mesh else told["stations"]
        if age > MAP_LASTS_S:
            return {}
        found = {}
        for one, sent in lists.items():
            rows = [s for s in (in_the_list(row, age) for row in sent["list"][:500]) if s]
            found[one] = {"total": max(len(rows), sent["total"] if is_number(sent["total"], 0, 1e6) else 0), "list": rows}
            weather = [w for w in (in_the_weather(row, age) for row in (sent.get("weather") or [])[:500]) if w]
            if weather:
                found[one]["weather"] = weather
        return found
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}


def json_file(path):
    """The file plus its age, so the panel does not depend on equal clocks."""
    try:
        raw = path.read_bytes()
        age = max(0, time.time() - path.stat().st_mtime)
        data = json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return {"ageS": None, "data": None}
    return {"ageS": round(age), "data": data}


def clock():
    """The time zone by name. A Raspberry Pi has no battery clock, so its time counts only after a sync."""
    zone = os.path.realpath(LOCALTIME).partition("/zoneinfo/")[2]
    return {"synced": SYNCED.exists(), "zone": zone or "UTC"}


def receive_messages(told, choose=False):
    """Texts from the channels that the owner allowed on the gateway. In memory only (/run), never on the card.
    choose: the owner lets this station pick, so all channels are listed, and the answer is the numbers of those that are switched on here."""
    if not TICKER.is_dir():
        sys.exit("no place for messages, run install.sh once more")
    now, wanted = time.time(), {}
    try:
        switched_on = json.loads((ETC / "ticker.json").read_text())
    except (OSError, ValueError):
        switched_on = {}
    for mesh in MESHES:
        sent = told.get(mesh)
        sent = sent if isinstance(sent, dict) else {}
        channels, found = {}, []
        for c in sent.get("channels") or []:
            name = plain(c.get("name")) if isinstance(c, dict) else ""
            if name and isinstance(c.get("index"), int) and len(channels) < 40:
                # Another name is another channel, and that one is off until somebody switches it on.
                channels[c["index"]] = {"id": f"{c['index']}:{name}:openclaw", "name": plain(c.get("label")) or name}
        for m in (sent.get("messages") or [])[:200]:
            channel = channels.get(m.get("channel")) if isinstance(m, dict) and isinstance(m.get("channel"), int) else None
            text, at = plain(m.get("text"), 240) if channel else "", m.get("at") if channel else None
            if text and isinstance(at, (int, float)) and math.isfinite(at):
                found.append({"id": plain(m.get("id")), "channel": channel["id"], "channelName": channel["name"], "name": plain(m.get("name")) or "Unknown",
                              "text": text, "at": min(at, now)})  # the clock of the gateway can be ahead
        write(TICKER / f"gateway-{mesh}.json", json.dumps({"channels": list(channels.values()), "messages": found, "choose": choose, "stored": sent.get("stored") is not False}).encode())
        wanted[mesh] = [index for index, c in channels.items() if c["id"] in switched_on.get(mesh, [])]
    if choose:
        print(json.dumps({"chosen": wanted}))


def streets_level(level):
    """One level of the street map: lines as steps of 10 m, and names of towns with their place in km.
    The level with the small streets (streets-near.py) has finer steps, and the names of the streets with their direction and length."""
    if not is_number(level["km"], 1, MAP_KM):
        raise ValueError("size")
    out = {"km": level["km"], "names": []}
    fine = "street" in level
    if fine and not is_number(level["perKm"], 100, 1000):
        raise ValueError("steps")
    if fine:
        titles, titled = level["titles"][:5000], {key: level["titled"][key] for key in ("motor", "road", "street")}
        if any(len(some) > len(level[key]) or not all(type(one) is int and 0 <= one < len(titles) for one in some) for key, some in titled.items()):
            raise ValueError("titles")
        out.update(perKm=level["perKm"], titles=[plain(name, 60) for name in titles], titled=titled)
    for key in (*STREETS_LINES, "street") if fine else STREETS_LINES:
        for line in level[key]:
            if not isinstance(line, list) or len(line) % 2 or not all(type(step) is int and abs(step) <= 1_000_000 for step in line):
                raise ValueError("line")
        out[key] = level[key]
    for name, east, north in level["names"][:200]:
        if is_number(east, -MAP_KM, MAP_KM) and is_number(north, -MAP_KM, MAP_KM) and plain(name, 40):
            out["names"].append([plain(name, 40), east, north])
    return out


def satellite_picture(one):
    """A square JPEG of a size that a small computer can hold. Only the browser unpacks it."""
    km, text = one
    raw = base64.b64decode(text, validate=True)
    at = 2
    while raw[:3] == b"\xff\xd8\xff" and at + 9 <= len(raw) and raw[at] == 0xFF:
        mark, size = struct.unpack_from(">BH", raw, at + 1)
        if mark == 0xC0:
            high, wide = struct.unpack_from(">HH", raw, at + 5)
            if is_number(km, 1, MAP_KM) and high == wide and 0 < wide <= PICTURE_PIXELS:
                return [km, text]
            break
        at += 2 + size
    raise ValueError("picture")


def receive_ground(kind, told, file):
    """A street map or a satellite picture comes once and stays on the card. An empty one deletes it."""
    if not told:
        return file.unlink(missing_ok=True)
    parts = {"levels": [streets_level(level) for level in told["levels"][:6]]} if kind == "streets" else {"pictures": [satellite_picture(one) for one in told["pictures"][:3]]}
    write(file, json.dumps({"id": plain(told["id"], 40), **parts}, separators=(",", ":"), ensure_ascii=False).encode())


def ground_sent(file):
    """Changes with every new one, so that the panel loads it only once."""
    try:
        return str(file.stat().st_mtime_ns)
    except OSError:
        return None


def receive(data_file):
    raw = sys.stdin.buffer.read(GROUND_BYTES + 1)
    if len(raw) > GROUND_BYTES or (len(raw) > MAX_BYTES and not any(f'"{kind}":{{'.encode() in raw[:40] for kind in GROUNDS)):
        sys.exit("too much data")
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError):
        sys.exit("not JSON")
    for kind in ("messages", "choose"):
        if isinstance(doc, dict) and doc.get("version") == 1 and isinstance(doc.get(kind), dict):
            try:
                return receive_messages(doc[kind], kind == "choose")
            except (TypeError, AttributeError):
                sys.exit("not messages")
    for kind in GROUNDS:
        if isinstance(doc, dict) and doc.get("version") == 1 and isinstance(doc.get(kind), dict):
            try:
                data_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                return receive_ground(kind, doc[kind], data_file.with_name(f"{kind}.json"))
            except (TypeError, ValueError, KeyError, AttributeError, struct.error):
                sys.exit("not a map")
    if len(raw) > MAX_BYTES:
        sys.exit("too much data")
    if isinstance(doc, dict) and doc.get("version") == 1 and isinstance(doc.get("maps"), dict):
        if not TICKER.is_dir():
            sys.exit("no place for the map, run install.sh once more")
        return write(TICKER / MAP_FILE, raw)
    if isinstance(doc, dict) and doc.get("version") == 1 and isinstance(doc.get("stations"), dict):
        if not TICKER.is_dir():
            sys.exit("no place for the stations, run install.sh once more")
        return write(TICKER / STATIONS_FILE, raw)
    if isinstance(doc, dict) and doc.get("version") == 1 and isinstance(doc.get("gps"), dict):
        if not TICKER.is_dir():
            sys.exit("no place for the GPS, run install.sh once more")
        return write(TICKER / GPS_FILE, raw)
    if not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("networks"), list):
        sys.exit("not panel data")
    data_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    write(data_file, raw)


def ask_admin(raw):
    try:
        done = subprocess.run(["sudo", "-n", ADMIN, "request"], input=raw, capture_output=True, timeout=180)
        json.loads(done.stdout)
        return done.stdout
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return b'{"ok": false, "message": "The settings helper does not answer"}'


def networks(gateway, direct):
    """The gateway's networks plus the ones read directly, each with its own age and the name that somebody has given it."""
    now, names, stored = time.time(), configured()["names"], nodes.stored(ETC / "sources.json")
    named = lambda mesh: bool(stored.get(mesh, {}).get("name"))  # noqa: E731
    found = []
    if gateway["data"]:
        found = [{**n, "ageS": gateway["ageS"]} for n in gateway["data"]["networks"] if isinstance(n, dict) and (not nodes.right(n.get("id")) or nodes.first(n["id"]))]
    known = {n.get("id") for n in found}
    for n in (direct["data"] or {}).get("networks", []):
        if n["id"] not in known or gateway["ageS"] > 24 * 3600:
            found = [f for f in found if f.get("id") != n["id"]]
            found.append({**n, "ageS": max(0, round(now - n["readAt"]))})
    place = {mesh: at for at, mesh in enumerate(names)}
    return sorted([{**n, "label": names[n["id"]]} if named(n.get("id")) else n for n in found], key=lambda n: place.get(n.get("id"), len(place)))


def wrong(network):
    """Why the display has no fresh numbers of a mesh, in words, or nothing. The same rules as trouble() in panel.js."""
    if not is_number(network.get("ageS"), 0, STALE_S):
        return "no new data"
    connected = (network.get("link") or {}).get("connected")
    if network.get("direct") and not connected:
        return plain(network.get("error"), 120) or "no connection to the node"
    return "no data" if network.get("error") else "the node has no connection to OpenClaw" if connected is False else ""


def ways(found, shown):
    """The lists of stations that the display may show: of a node that is read here, and through OpenClaw only when somebody has switched them on."""
    return {f"{n['id']} direct" if n.get("direct") else f"{n['id']} openclaw": n for n in found if nodes.right(n.get("id")) and (n.get("direct") or shown["stations"])}


def look_around(data_file):
    """What events.py wants to know."""
    known, health, network = configured(), HEALTH.view(), NETWORK.view()["state"]
    found = [n for n in networks(json_file(data_file), json_file(data_file.with_name("direct.json"))) if nodes.right(n.get("id")) and n["id"] not in known["off"]]
    meshes = {mesh: (None, "no data") for mesh in known["direct"]}
    meshes.update({n["id"]: (time.time() - n["ageS"] if is_number(n.get("ageS"), 0, 1e10) else None, wrong(n)) for n in found})
    sent, lists = everybody(), {}
    for way, n in ways(found, show()).items():
        listed = (everybody(n["id"]) if n.get("direct") else sent).get(n["id"])
        if listed:
            lists[way] = [(s["name"], s["ageS"]) for s in listed["list"] if s["name"] and s["hops"] != "MQTT"]  # what came over the internet, no radio here has heard
    try:
        boot = BOOT.read_text().strip()
    except OSError:
        boot = ""
    return {"synced": SYNCED.exists(), "boot": boot, "version": version(), "meshes": meshes, "stations": lists, "states": {
        "power": (None if health["power"] is None else health["power"] == "low", ""),
        "heat": (None if health["degrees"] is None else health["hot"], ""),
        "network": ({"no-wifi": True, "no-cable": True, "wifi": False, "cable": False}.get(network), "WiFi" if network == "no-wifi" else "network")}}


def ham_radios():
    """What the program of each radio says, with its age. apps-view.py takes only numbers and states out of it, and APRS messages only with their switch. One that says nothing is in it, too."""
    found = []
    for number in ("", *"23456789"):
        if (ETC / f"radio{number and f'-{number}'}.json").exists():
            told = json_file(RADIO.with_name(f"{RADIO.name}{number and f'-{number}'}") / "radio.json")
            good = isinstance(told["data"], dict)
            found.append((told["data"] if good else {"name": f"Radio {number}".strip()}, told["ageS"] if good else math.inf))
    return found


def tell_apps(events, data_file):
    """What AI apps in the home network may read, or no file at all while they are switched off. The switches of the display count here, too: a channel or a list that it does not show stays here."""
    allowed, file = apps.allowed(ETC), APPS / "view.json"
    if not allowed["on"]:
        return file.unlink(missing_ok=True)
    off, shown, health, network = configured()["off"], show(), HEALTH.view(), NETWORK.view()["state"]
    found = [n for n in networks(json_file(data_file), json_file(data_file.with_name("direct.json"))) if nodes.right(n.get("id")) and n["id"] not in off]
    listed, sent, lists, messages = ways(found, shown), everybody(), {}, []
    if allowed["strangers"]:
        lists = {n["id"]: told for n in listed.values() if (told := (everybody(n["id"]) if n.get("direct") else sent).get(n["id"]))}
        messages = heard(off)[1]
    computer = {"network": network, "power": health["power"], "degrees": health["degrees"], "tooHot": health["hot"] or None}
    told = apps.view(found, wrong, events.view(listed), lists, messages, computer, version(), SYNCED.exists(), allowed["strangers"], time.time(),
                     ham_radios(), json_file(ETC / "addons" / "satellites" / "addon.json")["data"], allowed["aprs"])
    write(file, json.dumps(told, ensure_ascii=False), 0o644)  # apps.py has a user of its own, so everybody on this computer may read this file
    if apps.allowed(ETC) != allowed:  # a switch went off meanwhile, and admin.py may have deleted the file before this one was there
        file.unlink(missing_ok=True)


def remember(events, data_file):
    while True:
        try:
            events.look(look_around(data_file), time.time(), time.monotonic())
        except Exception as error:  # the list must not stop because of one odd file, and says no names in the log
            print(f"events: {type(error).__name__}", file=sys.stderr, flush=True)
        try:
            tell_apps(events, data_file)
        except Exception as error:
            print(f"apps: {type(error).__name__}", file=sys.stderr, flush=True)
            with contextlib.suppress(OSError):  # the old one may hold what a switch has taken away since
                (APPS / "view.json").unlink(missing_ok=True)
        time.sleep(10)


ADDON = re.compile(r"/addons/([a-z][a-z0-9-]{0,19})/(addon\.js|addon\.json|ask|pictures/[0-9]{1,6})")
PICTURE = re.compile(r"/addon/(pictures/[0-9]{1,6})")
PICTURE_MOST = 1_000_000
ADDONS = 6  # the bar at the bottom has room for three, the others are radios at the top


def addons(folder):
    """The add-ons with a folder of their own, by name. Only root can put one there. The one in `addon` itself has no name and goes on as before."""
    if not folder:
        return {}
    found = sorted(place.parent for place in folder.with_name("addons").glob("*/addon.js") if ADDON.fullmatch(f"/addons/{place.parent.name}/ask"))
    return {place.name: place for place in found[:ADDONS]}


def picture(folder, name):
    """One picture of an add-on, as plain bytes. Root has made the link `pictures`, or there is no way. A link in it is not followed."""
    try:
        file = os.open((folder / "pictures").resolve(strict=True) / name.partition("/")[2], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(file, "rb") as opened:
            found = opened.read(PICTURE_MOST + 1) if stat.S_ISREG(os.fstat(file).st_mode) else b""
        return found if 0 < len(found) <= PICTURE_MOST else None
    except OSError:
        return None


def ask_addon(folder, raw):
    """Hands a wish of the add-on's page to its own program, as one file. Root has made the link `ask`, or there is no way."""
    try:
        place = (folder / "ask").resolve(strict=True)
        if not isinstance(json.loads(raw), dict):
            return False
        new = place / "ask.new"
        new.write_bytes(raw)
        new.replace(place / "ask.json")
        return True
    except (OSError, ValueError, TypeError, RecursionError):
        return False


def handler(data_file, addon_dir, port, settings, flash_file=Path("/var/lib/mesh-flash/status.json"), job_file=JOB_FILE, events=None):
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

        def do_GET(self):
            # A web page on another name must not be able to read this server.
            if self.headers.get("Host") not in allowed_hosts:
                return self.answer(403, "text/plain", b"forbidden")
            path = self.path.split("?", 1)[0]
            if path in STATIC:
                name, kind = STATIC[path]
                body = (HERE / name).read_bytes()
                if path == "/" and (ETC / "display-turned").exists():
                    body = body.replace(b'class="dark"', b'class="dark turned"', 1)  # panel.js turns the pages later, but the start is already there
                return self.answer(200, kind, body)
            if path == "/data.json":
                found = networks(json_file(data_file), json_file(data_file.with_name("direct.json")))
                known = configured()
                found = [n for n in found if n.get("id") not in known["off"]]
                channels, texts = heard(known["off"])
                around, shown = all_maps(found), show()
                found = [{**{k: v for k, v in n.items() if k != "map"}, **({"map": around[n["id"]]} if shown["map"] and n.get("id") in around else {})} for n in found]
                # A node that the station reads itself shows its stations anyway. Through OpenClaw somebody has to switch them on here, too.
                sent = everybody()
                lists = {n.get("id"): (everybody(n["id"]) if n.get("direct") else sent if shown["stations"] else {}).get(n.get("id")) for n in found}
                found = [{**{k: v for k, v in n.items() if k != "stations"}, **({"stations": lists[n.get("id")]} if lists[n.get("id")] else {})} for n in found]
                state = {"networks": tidy(found), "settings": settings, "pinSet": (ETC / "pin.json").exists(), "version": version(), "turned": (ETC / "display-turned").exists(),
                         "configured": known, "clock": clock(), "updates": updates(), "messages": tidy(texts), "channels": tidy(channels), "show": shown,
                         "reply": tidy(replies()), "private": tidy(private()), "tools": tools(), "wakes": wakes(), "night": night(),
                         "mapSent": bool(around), "stationsSent": bool(sent), "gpsSent": [mesh for mesh in ("meshtastic", "meshcore") if mesh in gateway_gps()[0]],
                         **{kind: ground_sent(data_file.with_name(f"{kind}.json")) if shown["map"] else None for kind in GROUNDS},
                         "streetsOwn": ground_sent(data_file.with_name("streets-own.json")), "streetsNear": streets_near(data_file.with_name("streets-own-place.json")), "streetsJob": streets_job(),
                         "ownMap": own_map(), "mapPlace": map_place(),
                         "addons": list(addons(addon_dir)), "events": tidy(events.view(ways(found, shown))) if events else [],
                         "health": HEALTH.view(), "network": NETWORK.view()}
                return self.answer(200, "application/json", json.dumps(state).encode())
            if path == "/connection.json":
                return self.answer(200, "application/json", json.dumps(CONNECTION.view()).encode())
            if path == "/gps.json":
                return self.answer(200, "application/json", json.dumps({"radios": positions(), "nodes": nodes_gps()}).encode())
            if path == "/tools.json":
                chosen = urllib.parse.parse_qs(self.path.partition("?")[2])
                mesh, station = (chosen.get(name, [""])[0] for name in ("mesh", "station"))
                found = workshop(mesh, station) if mesh in configured()["direct"] else {"stations": [], "samples": [], "asked": None}
                return self.answer(200, "application/json", json.dumps(found).encode())
            if path == "/people.json":
                mesh = urllib.parse.parse_qs(self.path.partition("?")[2]).get("mesh", [""])[0]
                return self.answer(200, "application/json", json.dumps(people(mesh) if mesh in configured()["direct"] else {"people": []}).encode())
            if path in [f"/{kind}.json" for kind in GROUND_FILES] and show()["map"]:
                try:
                    return self.answer(200, "application/json", data_file.with_name(path[1:]).read_bytes())
                except OSError:
                    return self.answer(404, "text/plain", b"not found")
            if path == "/flash.json":
                return self.answer(200, "application/json", json.dumps(json_file(flash_file)).encode())
            if path == "/job.json":
                return self.answer(200, "application/json", json.dumps(json_file(job_file)).encode())
            if path == "/addon.js":
                file = addon_dir / "addon.js" if addon_dir else None
                return self.answer(200, "text/javascript; charset=utf-8", file.read_bytes() if file and file.is_file() else b"")
            if path == "/addon.json" and addon_dir:
                return self.answer(200, "application/json", json.dumps(json_file(addon_dir / "addon.json")).encode())
            unnamed = PICTURE.fullmatch(path)
            wanted = ADDON.fullmatch(path)
            place = addons(addon_dir).get(wanted[1]) if wanted else None
            if place and wanted[2] == "addon.js":
                return self.answer(200, "text/javascript; charset=utf-8", (place / "addon.js").read_bytes())
            if place and wanted[2] == "addon.json":
                return self.answer(200, "application/json", json.dumps(json_file(place / "addon.json")).encode())
            shown = picture(addon_dir, unnamed[1]) if unnamed and addon_dir else picture(place, wanted[2]) if place and wanted[2].startswith("pictures/") else None
            if shown:
                return self.answer(200, "application/octet-stream", shown)
            return self.answer(404, "text/plain", b"not found")

        def do_POST(self):
            host = self.headers.get("Host")
            wanted = ADDON.fullmatch(self.path)
            place = addon_dir if self.path == "/addon" else addons(addon_dir).get(wanted[1]) if wanted and wanted[2] == "ask" else None
            # Only the panel's own page may ask. A foreign page would send another Origin.
            if (not settings or host not in allowed_hosts or not (self.path in ("/admin", "/addon") or place)
                    or self.headers.get("Origin") != f"http://{host}"
                    or self.headers.get("Content-Type") != "application/json"):
                return self.answer(403, "text/plain", b"forbidden")
            length = self.headers.get("Content-Length", "")
            if not length.isdigit() or int(length) > 4096:
                return self.answer(413, "text/plain", b"too big")
            if self.path != "/admin":
                return self.answer(200, "application/json", json.dumps({"ok": ask_addon(place, self.rfile.read(int(length)))}).encode())
            NETWORK.touched = time.monotonic()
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
    threading.Thread(target=NETWORK.watch, args=(args.settings,), daemon=True).start()
    events = Events(data_file.with_name("events.json"), write)
    threading.Thread(target=remember, args=(events, data_file), daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(data_file, addon, args.port, args.settings, events=events))
    server.daemon_threads = True
    print(f"mesh monitor at http://127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
