#!/usr/bin/env python3
"""Mesh monitor station: reads a node directly, without OpenClaw.

Runs as mesh-station-direct.service and does nothing until a mesh is set to
network or USB in the settings. It changes no setting on the node. Messages of the
channels that you switched on under What to show are kept in memory, never on the
card. Direct messages are left out until they have been switched on, too. It asks the
node to send only two things, and only after a tap at the display: a reply, on a channel
that is switched on for it or to a direct message, and one request of the page Tools.

A node serves one connection at a time. So a node that OpenClaw or an app uses
must not be read from here; the settings refuse it, and this script stops when
the gateway starts to report the same mesh.
"""
import argparse
import asyncio
import base64
import collections
import contextlib
import hashlib
import importlib.util
import json
import logging
import math
import os
import resource
import secrets
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

MAP_FILE = "map-direct.json"  # server.py reads it
CUT_BYTES = 300 * 1024 * 1024  # memory for loading a street map. It needs about 90 MB
STREETS_FILE = "streets-own.json"  # the street map that this station has loaded itself
HOUR = 3600
KEEP_DAYS = 90
READ_EVERY_S = 60
SHORT_S = 60  # a connection that ends this fast was probably taken by another program
WAITS_S = (30, 60, 120, 300, 600)
LOOK_S = 2  # how often to look whether a USB node is plugged in. That does not touch the node
AWAY_S = 10  # a node that restarts is back on USB sooner. Trying at once could restart it again and again


def part(name):
    """Another file of the station. The programs run isolated, so Python does not look beside them."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plain = part("plain").plain
usb = part("usb")
nodes = part("nodes")
NOT_THIS = {"other": "another device is in its USB socket", "twins": "two USB devices have this name. Choose the right one in the settings"}
around = part("around")
towns = part("towns")


def iso(when):
    return datetime.fromtimestamp(when, timezone.utc).isoformat(timespec="seconds")


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


class Heard:
    """When each station was last heard. Ids stay in memory. Counts are kept, names only of the latest stations.
    everybody is the list of all stations that the node knows, as rows of listed(). It never goes to the card.
    home and spots are for the map: the place of the node, and of each station its name, place, time, hops and blur."""

    def __init__(self):
        self.last = {}
        self.about = {}
        self.everybody = []
        self.home, self.spots = None, []
        self.gps = None  # what the own node says about its GPS: gps_meshtastic() or gps_meshcore(). In memory only, like the two before
        self.kinds = Kinds()
        self.weather = {}

    def add(self, station, when, name=None, snr=None, hops=None):
        if station and name:
            self.about[station] = {"name": plain(name), "snr": number(snr), "hops": number(hops)}
        now = time.time()
        # Clocks on a mesh are often wrong, so a time ahead of ours does not count.
        if station and number(when) and now - 24 * HOUR < when <= now + 60:
            self.last[station] = max(when, self.last.get(station, 0))

    def feel(self, station, name, when, readings):
        """What a sensor out there measured. Like the names, it is what a stranger says, so the server checks the numbers."""
        values = [number(readings.get(key)) for key in WEATHER]
        now = time.time()
        if station and any(value is not None for value in values):
            self.weather[station] = [plain(name), when if number(when) and now - 24 * HOUR < when <= now else now, *(None if v is None else round(v, 1) for v in values)]
        self.weather = {k: v for k, v in self.weather.items() if v[1] > now - 24 * HOUR}

    def count(self, seconds):
        limit = time.time() - seconds
        self.last = {k: v for k, v in self.last.items() if v > time.time() - 24 * HOUR}
        return sum(1 for v in self.last.values() if v > limit)

    def latest(self, most=20):
        order = sorted(self.last, key=self.last.get, reverse=True)
        self.about = {k: v for k, v in self.about.items() if k in self.last}
        return [{**self.about[k], "ageS": max(0, round(time.time() - self.last[k]))} for k in order if k in self.about][:most]


WEATHER = ("temperature", "relativeHumidity", "barometricPressure")  # °C, % and hPa, as Meshtastic calls them


class Kinds:
    """How many packets of each kind came in during the last 24 hours. Only counts, in memory: no sender and no content."""

    def __init__(self):
        self.since, self.hours = None, {}

    def add(self, kind, now=None):
        now = now or time.time()
        self.since = self.since or now
        self.hours.setdefault(int(now // HOUR), collections.Counter())[kind] += 1

    def view(self, now):
        first = int(now // HOUR) - 23
        self.hours = {hour: counts for hour, counts in self.hours.items() if hour >= first}
        total = sum(self.hours.values(), collections.Counter())
        return {"sinceS": round(min(now - self.since, 24 * HOUR)), "counts": dict(total)} if total else None


# What a packet carries, in the few words that the display knows. The plugins for OpenClaw have the same lists.
PACKETS_MESHTASTIC = {"TEXT_MESSAGE_APP": "text", "TEXT_MESSAGE_COMPRESSED_APP": "text", "POSITION_APP": "position", "NODEINFO_APP": "name", "TELEMETRY_APP": "telemetry",
                      "ROUTING_APP": "confirmation", "TRACEROUTE_APP": "path"}
PACKETS_MESHCORE = {0: "request", 1: "request", 2: "text", 3: "confirmation", 4: "name", 5: "text", 7: "request", 8: "path", 9: "path"}


# What a station is for, in the few words that the display knows. mesh-station.py has the same list.
KINDS = {"client": "client", "client_mute": "client", "client_hidden": "client", "client_base": "client", "tak": "client",
         "router": "router", "router_client": "router", "router_late": "router", "repeater": "repeater",
         "tracker": "tracker", "tak_tracker": "tracker", "lost_and_found": "tracker", "sensor": "sensor"}
MESHCORE_KINDS = {1: "client", 2: "repeater", 3: "room", 4: "sensor"}
LISTED = 500  # per mesh, as through OpenClaw


def listed(name, when, hops, kind, snr=None, battery=None):
    """One station: name, time, hops, kind, signal, battery. The signal belongs to the last radio on the way, so it counts only without a hop."""
    when = number(when)
    return [plain(name), when if when and 0 < when <= time.time() + 5 * 60 else None, hops if hops == "MQTT" else number(hops), kind, number(snr) if hops == 0 else None, number(battery)]


def everybody_meshtastic(nodes, own):
    return [listed(node.get("user", {}).get("longName") or node.get("user", {}).get("shortName"), node.get("lastHeard"), "MQTT" if node.get("viaMqtt") else node.get("hopsAway"),
                   KINDS.get(node["user"].get("role", "CLIENT").lower()) if node.get("user") else None, node.get("snr"), node.get("deviceMetrics", {}).get("batteryLevel"))
            for node in nodes if node.get("num") != own]


def everybody_meshcore(contacts, last):
    """The time of an advert comes from the clock of its sender. What this program heard itself counts more."""
    return [listed(c.get("adv_name"), last.get(key) or c.get("last_advert"), hops if (number(hops := c.get("out_path_len")) or 0) >= 0 else None, MESHCORE_KINDS.get(c.get("type")))
            for key, c in contacts.items()]


def spots_meshtastic(nodes, own, rows):
    """For the map: the rows of everybody_meshtastic together with the places."""
    places = [n["position"] if isinstance(n.get("position"), dict) else {} for n in nodes if n.get("num") != own]
    return [(name, around.place(p.get("latitude"), p.get("longitude")), when, hops, around.blur(p.get("precisionBits"))) for (name, when, hops, *_), p in zip(rows, places, strict=True)]


def spots_meshcore(contacts, rows):
    """MeshCore sends a position as it is, or none."""
    return [(name, around.place(c.get("adv_lat"), c.get("adv_lon")), when, hops, 0) for (name, when, hops, *_), c in zip(rows, contacts.values(), strict=True)]


class Load:
    """What happened in the last hour, from counters that only grow."""

    def __init__(self):
        self.points = collections.deque()

    def add(self, seconds, now):
        if self.points and seconds < self.points[-1][1]:
            self.points.clear()  # the node restarted
        self.points.append((now, seconds))
        while self.points[0][0] < now - HOUR:
            self.points.popleft()

    def per_second(self):
        if len(self.points) < 2 or self.points[-1][0] - self.points[0][0] < 5 * 60:
            return None
        (t0, s0), (t1, s1) = self.points[0], self.points[-1]
        return (s1 - s0) / (t1 - t0)

    def percent(self):
        """For counters of seconds."""
        rate = self.per_second()
        return None if rate is None else round(min(100, 100 * rate), 1)

    def per_hour(self):
        rate = self.per_second()
        return None if rate is None else round(rate * HOUR)


MESHCORE_PUBLIC = bytes.fromhex("8b3387e9c5cdea6ac9e5edbaa115cd72")  # the well-known key of the channel "Public"


class Ticker:
    """The last messages of the channels that are switched on. The file is in memory (/run) and goes away with this program."""

    KEEP = 20
    EACH = 5  # so that one sender cannot fill the display

    def __init__(self, mesh, folder, choice):
        self.mesh, self.choice = mesh, choice
        self.file = folder and folder / f"ticker-{mesh}.json"  # no folder: a station that was updated without install.sh
        self.channels, self.messages = {}, []
        self.lock = threading.RLock()  # the library of Meshtastic reports in a thread of its own
        self.private = Private(mesh, folder, choice.with_name("private.json"))
        self.outbox = Outbox(self, folder, choice.with_name("reply.json"))
        self.tools = Tools(mesh, folder, choice.with_name("tools.json"))
        self.preset = Preset(mesh, folder, choice.with_name("preset.json"))
        self.slots = Slots(mesh, folder, choice.with_name("slots.json"))

    def offer(self, channels):
        """(number, name, public) of each channel. The id holds all three: a channel that changes is no longer the one you switched on."""
        self.channels = {index: {"id": f"{index}:{name}:{'public' if public else 'private'}", "name": name, "public": public} for index, name, public in channels}
        self.save()

    def wanted(self):
        try:
            stored = json.loads(self.choice.read_text())[self.mesh]
        except (OSError, ValueError, KeyError, TypeError):
            return set()
        return {index for index, channel in self.channels.items() if channel["id"] in stored} if self.file else set()

    def add(self, index, sender, name, text, sent, packet=None, state=None):
        """packet is the number that the node gave the message. state is only for what this station sent itself, see Outbox."""
        if index not in self.wanted() or not plain(text, 1):
            return
        channel = self.channels[index]
        with self.lock:
            self.messages.append({"channel": channel["id"], "channelName": channel["name"], "sender": sender, "name": plain(name) or "Unknown", "text": plain(text, 240),
                                  "at": sensible(sent), "packet": packet, **({"state": state} if state else {})})
            self.messages = latest(self.messages, self.EACH, self.KEEP)
            self.save()

    def packet_of(self, shown):
        """The number of the message that the display calls by this id. server.py makes the id."""
        with self.lock:
            return next((m["packet"] for m in self.messages if f"{m['at']} {m['name']}" == shown), None)

    def save(self):
        if self.file:
            shown = [{k: v for k, v in message.items() if k not in ("sender", "packet")} | ({"mark": fingerprint(message["packet"])} if message["packet"] is not None else {}) for message in self.messages]
            write(self.file, json.dumps({"channels": list(self.channels.values()), "messages": shown, "send": self.outbox.about}))


def fingerprint(packet):
    """Another node of the same mesh gives a message the same number. server.py needs to know only whether two are the same."""
    return hashlib.sha256(f"message {packet}".encode()).hexdigest()[:16]


def sensible(sent):
    """The time comes from the sender or the node. A clock that is wrong counts as now."""
    now = time.time()
    return sent if number(sent) and now - 24 * HOUR < sent <= now + 60 else now


def latest(messages, each, keep):
    """The newest ones first, and not too many of one sender."""
    kept, count = [], collections.Counter()
    for message in sorted(messages, key=lambda message: message["at"], reverse=True):
        count[message["sender"]] += 1
        if count[message["sender"]] <= each:
            kept.append(message)
    return kept[:keep]


class Private:
    """Direct messages to the node, in memory only. Without the switch nothing is taken in, and what was there is forgotten."""

    KEEP = 20
    EACH = 10
    CONFIRM_S = 60  # MeshCore: how long to wait for the other node

    def __init__(self, mesh, folder, rules):
        self.mesh, self.rules, self.file = mesh, rules, folder and folder / f"private-{mesh}.json"
        self.messages, self.about, self.lock = [], None, threading.RLock()
        self.people = People(mesh, folder, self)

    def allowed(self, what):
        try:
            rules = json.loads(self.rules.read_text())
            return self.file is not None and rules["on"] is True and rules[what] is True
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def wanted(self):
        return self.allowed("on")

    def add(self, sender, name, text, sent, packet=None, weak=False, key=None, state=None):
        """state is only for what this station sent. Then sender and name are those of the receiver."""
        if not isinstance(text, str) or not plain(text) or not self.wanted():
            return
        with self.lock:
            if state is None:
                self.people.answered(sender)
            self.messages.append({"id": secrets.token_hex(8), "sender": sender, "name": plain(name) or "Unknown", "text": plain(text, 240), "at": sensible(sent),
                                  "packet": packet, "key": key, "weak": weak, "state": state})
            self.messages = latest(self.messages, self.EACH, self.KEEP)
            self.save()

    def find(self, shown):
        with self.lock:
            return next((m for m in self.messages if m["id"] == shown), None)

    def tick(self):
        """Every second: forget what is a day old, or everything once the switch is off."""
        now = time.time()
        self.people.tick()
        with self.lock:
            kept = [m for m in self.messages if m["at"] > now - 24 * HOUR] if self.messages and self.wanted() else []
            late = [m for m in kept if nodes.kind(self.mesh) == "meshcore" and m["state"] == "sent" and m["at"] < now - self.CONFIRM_S]
            for message in late:
                message["state"] = "unheard"
            if late or len(kept) != len(self.messages):
                self.messages = kept
                self.save()

    def heard_back(self, packet, state):
        """A node on the way may have repeated it first, and the other node confirms it later, or never."""
        with self.lock:
            for message in self.messages:
                if message["packet"] == packet and (message["state"] in ("sent", "heard") or message["state"] == "unheard" and state == "delivered"):
                    message["state"] = state
                    self.save()

    def save(self):
        if self.file:
            write(self.file, json.dumps({"messages": [{k: m[k] for k in ("id", "name", "text", "at", "weak", "state")} for m in self.messages], "send": self.about}))


# usable: the node can encrypt a message for just this one. key: the public key, where the library needs it to send.
Person = collections.namedtuple("Person", "sender key name hops heard star usable")


class People:
    """Whom somebody at the display may write to first, without a message to answer. In memory only, and only while the owner allows it.
    The display gets a number for each one that means nothing outside of this program."""

    OPEN = 3  # messages in a day to one that has not answered

    def __init__(self, mesh, folder, private):
        self.private, self.file = private, folder and folder / f"people-{mesh}.json"
        self.people, self.ids, self.open, self.shown = [], {}, {}, None

    def allowed(self):
        return all(self.private.allowed(what) for what in ("on", "reply", "first"))

    def know(self, people):
        """The favourites come first, then the last one heard. The number belongs to the key, too: with another key it is another one."""
        with self.private.lock:
            self.people = sorted(people, key=lambda p: (not p.star, -(number(p.heard) or 0)))[:LISTED]
            self.ids = {p[:2]: self.ids.get(p[:2]) or secrets.token_hex(6) for p in self.people}

    def find(self, shown):
        person = next((p for p in self.people if self.ids[p[:2]] == shown), None)
        if person is None:
            raise Refused("Not sent. The station no longer knows this one.")
        if not person.usable:
            raise Refused("Not sent. Your node has no key of this station, so the message would not be private.")
        since = [at for at in self.open.get(person.sender, []) if at > time.time() - 24 * HOUR]
        if len(since) >= self.OPEN:
            raise Refused(f"Not sent. {self.OPEN} messages without an answer are the limit for one day.")
        return person

    def wrote(self, sender):
        """Counts before it is sent: also one that may have gone out."""
        self.open[sender] = [at for at in self.open.get(sender, []) if at > time.time() - 24 * HOUR] + [time.time()]

    def answered(self, sender):
        self.open.pop(sender, None)

    def tick(self):
        """Every second: the list for the display, or none once the switch is off."""
        if not self.file:
            return
        with self.private.lock:
            shown = None
            if self.allowed():
                names = collections.Counter(plain(p.name).casefold() for p in self.people)
                shown = [[self.ids[p[:2]], plain(p.name), number(p.hops), number(p.heard), p.star, names[plain(p.name).casefold()] > 1, p.usable] for p in self.people]
            if shown is None:
                self.file.unlink(missing_ok=True)
            elif shown != self.shown:
                write(self.file, json.dumps({"people": shown}))
            self.shown = shown


def people_meshtastic(nodes, own):
    """Without repeaters, sensors and all others that say that nobody reads their messages. Older firmware does not say it, so the kind counts.
    A node in the mode for licensed radio amateurs encrypts nothing."""
    licensed = next((node.get("user", {}).get("isLicensed") for node in nodes if node.get("num") == own), False)
    people = []
    for node in nodes:
        user = node.get("user", {})
        silent = user.get("isUnmessagable", KINDS.get(str(user.get("role", "CLIENT")).lower()) != "client")
        if node.get("num") in (None, own) or node.get("viaMqtt") or not user or silent:
            continue
        try:
            key = base64.b64decode(user.get("publicKey") or "", validate=True)
        except (ValueError, TypeError):
            key = b""
        name, heard, hops, *_ = everybody_meshtastic([node], None)[0]
        people.append(Person(node["num"], key, name, hops, heard, node.get("isFavorite") is True, len(key) == 32 and not licensed and not user.get("isLicensed")))
    return people


def people_meshcore(contacts, last):
    """The nodes of people. Each contact comes with its key. The lowest bit of the flags is the star in the app."""
    return [Person(key[:12], key, row[0], row[2], row[1], bool((number(c.get("flags")) or 0) & 1), True)
            for (key, c), row in zip(contacts.items(), everybody_meshcore(contacts, last), strict=True) if c.get("type") == 1]


class Refused(Exception):
    """Why a reply was not sent, in words for the display."""


class Tools:
    """The page TOOLS: the way to a station, who is around, and how strong a station comes in. Everything is in memory only.
    What the node hears anyway needs no permission. A request on the air needs the switch of the owner, and it has its own limits."""

    WAIT_S = 35  # a Meshtastic node refuses a second one within 30 seconds
    PER_HOUR = 10
    SAMPLES = 60  # per station
    TOOLS = ("trace", "around")

    def __init__(self, mesh, folder, rules):
        self.mesh, self.rules, self.file = mesh, rules, folder and folder / f"tools-{mesh}.json"
        self.stations, self.ids, self.samples = [], {}, {}
        self.times, self.asked, self.changed, self.lock = collections.deque(maxlen=self.PER_HOUR), None, True, threading.RLock()

    def allowed(self):
        try:
            return self.file is not None and json.loads(self.rules.read_text())["on"] is True
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def know(self, stations):
        """(key, name, kind, hops, last heard) of each station. The display gets a number that means nothing outside of this program."""
        with self.lock:
            self.stations = sorted(stations, key=lambda s: -(number(s[4]) or 0))[:LISTED]
            self.ids = {key: self.ids.get(key) or secrets.token_hex(6) for key, *_ in self.stations}
            self.changed = True

    def name(self, key):
        return next((plain(s[1]) for s in self.stations if s[0] == key), "")

    def hear(self, key, snr, rssi=None):
        """A packet that came straight from this station, not over another one."""
        if number(snr) is None:
            return
        with self.lock:
            now = time.time()
            self.samples.setdefault(key, collections.deque(maxlen=self.SAMPLES)).append((now, round(snr, 2), number(rssi)))
            self.samples = {k: v for k, v in self.samples.items() if v[-1][0] > now - HOUR}
            self.changed = True

    def check(self, letter):
        tool, now = letter["tool"], time.time()
        if tool not in self.TOOLS or not self.allowed():
            raise Refused("Requests on the air are not switched on.")
        key = next((k for k, shown in self.ids.items() if shown == letter.get("station")), None)
        if tool == "trace" and key is None:
            raise Refused("Not sent. The station no longer knows this one.")
        wait = max(self.times[-1] + self.WAIT_S - now if self.times else 0, self.times[0] + HOUR - now if len(self.times) == self.PER_HOUR else 0)
        if wait > 0:
            raise Refused(f"Not sent. The next request can go in {math.ceil(wait)} seconds." if wait <= 60
                          else f"Not sent. {self.PER_HOUR} requests in an hour are the limit. Try again in {math.ceil(wait / 60)} minutes.")
        return Request(letter["id"], tool, key, letter.get("near") is True)

    def sent(self, request, packet, wait_s, ends=False):
        """ends: a MeshCore client does not answer, so its way is known only up to the last repeater."""
        now = time.time()
        with self.lock:
            self.times.append(now)
            self.asked = {"id": request.letter, "tool": request.tool, "station": self.ids.get(request.key), "name": self.name(request.key), "state": "waiting", "at": now, "until": now + wait_s,
                          "ends": ends, "packet": packet, "key": request.key, "there": [], "back": [], "found": {}}
            self.changed = True

    def waits(self, packet):
        """The open request with this number."""
        return self.asked if self.asked and self.asked["state"] == "waiting" and self.asked["packet"] == packet else None

    def traced(self, packet, there, back):
        """(name, signal) of each radio on the way, the last one is the station, or this node on the way back."""
        with self.lock:
            asked = self.waits(packet)
            if asked and asked["tool"] == "trace":
                asked.update(state="done", there=there, back=back)
                self.changed = True

    def found(self, packet, key, name, kind, here, there):
        """One that has heard us directly. here: how it comes in at this node, there: how this node comes in at the other one."""
        with self.lock:
            asked = self.waits(packet)
            if asked and asked["tool"] == "around" and len(asked["found"]) < 50:
                asked["found"][key] = [plain(name), kind, number(here), number(there)]
                self.changed = True

    def failed(self, packet, state="failed"):
        with self.lock:
            asked = self.waits(packet)
            if asked:
                asked["state"] = state
                self.changed = True

    def tick(self):
        """Every second: end what nobody has answered, and tell the display."""
        with self.lock:
            if self.asked and self.asked["state"] == "waiting" and time.time() > self.asked["until"]:
                self.failed(self.asked["packet"], "done" if self.asked["found"] else "silent")
            if self.changed and self.file:
                self.changed = False
                asked = self.asked and {**{k: v for k, v in self.asked.items() if k not in ("packet", "key")}, "found": list(self.asked["found"].values())}
                write(self.file, json.dumps({"stations": [[self.ids[key], plain(name), kind, number(hops), number(when)] for key, name, kind, hops, when in self.stations],
                                             "samples": {self.ids[key]: list(rows) for key, rows in self.samples.items() if key in self.ids}, "asked": asked}))


# near: only the direct way, for the signal finder.
Request = collections.namedtuple("Request", "letter tool key near")

class Orders:
    """What somebody with the PIN wants changed on a Meshtastic node on the USB cable. Nothing else on a node is changed by this program.
    The order is in a file that only root can write: admin.py puts it there after it has checked the PIN. The letter only says that it is there.
    Whether it has worked is never guessed: the program connects again and reads what the node says then."""

    FRESH_S = 60  # so long an accepted order waits for the new connection
    CLOSE_S = 3  # after a change the connection ends
    REST_S = 5  # and the next one waits until then

    def __init__(self, mesh, folder, orders, name):
        self.mesh, self.orders, self.file = mesh, orders, folder and folder / f"{name}-{mesh}.json"
        self.read, self.taken, self.rest, self.next = 0, None, 0, None

    def accept(self, order):
        """The reader connects again before it changes something: what it has read may be hours old, and somebody may have changed the node since."""
        self.next = (order, time.time() + self.FRESH_S)

    def accepted(self):
        (order, until), self.next = self.next or (None, 0), None
        return order if time.time() < until else None

    def order(self):
        try:
            order = json.loads(self.orders.read_text())[self.mesh]
            return order if isinstance(order["id"], str) and isinstance(order["to"], str) and number(order["at"]) else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def valid(self, token):
        """The order that this letter means. It counts once, and not for long."""
        order = self.order()
        if not self.read or not order or order["id"] != token or order["id"] == self.taken or not 0 <= time.time() - order["at"] <= 20:
            raise Refused("Not changed. The order is not valid.")
        return order

    def put(self, **told):
        if self.file:
            write(self.file, json.dumps({**told, "read": self.read}))


class Preset(Orders):
    """The radio preset."""

    CHOICES = ("LONG_FAST", "MEDIUM_SLOW", "MEDIUM_FAST", "SHORT_SLOW", "SHORT_FAST")  # all 250 kHz wide, which every usual region allows
    FROM = (*CHOICES, "LONG_SLOW", "VERY_LONG_SLOW", "LONG_MODERATE", "SHORT_TURBO", "LONG_TURBO")  # others belong to regions with rules of their own
    REST_S = 30  # firmware 2.7 restarts 7 seconds after this change, 2.8 does not. Nobody should ask a starting node for everything

    def __init__(self, mesh, folder, orders):
        super().__init__(mesh, folder, orders, "preset")
        self.now, self.trouble, self.since = "", "", None

    def offer(self, now, trouble):
        """After each connection over USB: the name of the preset, and why it can not be changed here, or nothing."""
        self.now, self.trouble, self.read = now, trouble, time.time()
        self.save()

    def count(self, heard):
        """How many stations were heard since the last change."""
        order = self.order()
        since = heard.count(min(24 * HOUR, max(0, time.time() - order["at"]))) if order and self.read > order["at"] else None
        if since != self.since:
            self.since = since
            self.save()

    def check(self, letter):
        order = self.valid(letter["preset"])
        if self.trouble:
            raise Refused(f"Not changed. {self.trouble}")
        if order["to"] not in self.CHOICES or order["to"] == self.now:
            raise Refused("Not changed. The node can not take this preset, or has it already.")
        self.taken = order["id"]
        return Change(letter["id"], order["to"])

    def save(self):
        self.put(now=self.now, trouble=self.trouble, since=self.since)


class Slots(Orders):
    """The channels of the node: one more public one, in the next free place, or the last one away again. No other channel is ever written."""

    BYTES = 11
    SPECIAL = ("admin", "gpio", "serial", "mqtt")  # the firmware uses these names for something else

    def __init__(self, mesh, folder, orders):
        super().__init__(mesh, folder, orders, "slots")

    def offer(self, channels, trouble, why=""):
        """After each connection over USB: (name, kind) of each channel, why they can not be changed here, and why the last order was not carried out. Never a key."""
        self.read = time.time()
        self.put(channels=[{"name": name, "kind": kind} for name, kind in channels], trouble=trouble, why=why)

    def check(self, letter):
        order = self.valid(letter["slot"])
        name = order["to"]
        if order.get("do") not in ("add", "remove") or plain(name) != name or not 0 < len(name.encode()) <= self.BYTES or name.casefold() in self.SPECIAL:
            raise Refused("Not changed. The node can not take this name.")
        self.taken = order["id"]
        return Slot(letter["id"], order["do"], name)


Slot = collections.namedtuple("Slot", "letter do name")
Change = collections.namedtuple("Change", "letter to")

# channel: its number, or None for a direct message. to: the direct message that is answered, or somebody from the list. answers: the number of the message.
Reply = collections.namedtuple("Reply", "letter text channel answers to")


class Outbox:
    """The way of a reply from the display to the node. admin.py checks the switch and the PIN and leaves the reply in a file.
    Here all rules are checked once more, with the settings that only root can change, and the limits are kept."""

    WAIT_S = 30
    PER_HOUR = 20
    BUSY_PERCENT = 40

    def __init__(self, ticker, folder, rules):
        self.ticker, self.rules = ticker, rules
        self.letter, self.answer = (folder and folder / f"{kind}-{ticker.mesh}.json" for kind in ("send", "answer"))
        self.about, self.times, self.busy = None, collections.deque(maxlen=self.PER_HOUR), None

    def offer(self, name, limit, private_limit):
        """After the connection: the name that others see, and how many bytes a text may have."""
        self.about = {"name": plain(name), "limit": limit}
        self.ticker.private.about = {"name": plain(name), "limit": private_limit}
        self.ticker.save()
        self.ticker.private.save()

    def private_target(self, letter):
        """The message that is answered. The receiver comes from there, not from the letter, so nobody can choose another one."""
        private = self.ticker.private
        if not private.allowed("reply"):
            raise Refused("Replies to direct messages are not switched on.")
        message = private.find(letter["private"])
        if message is None or message["state"]:
            raise Refused("Not sent. The station no longer has the message that you answer.")
        if message["weak"]:
            raise Refused("Not sent. This message was not private, so the answer would not be either.")
        return message

    def first_target(self, letter):
        """Somebody from the list of this program. The letter has only the number that the display got for it."""
        people = self.ticker.private.people
        if not people.allowed():
            raise Refused("Writing first is not switched on.")
        person = people.find(letter["first"])
        return {"sender": person.sender, "key": person.key, "name": person.name, "packet": None}

    def channel_target(self, letter):
        """The number of the channel. It comes from the node, not from the letter."""
        try:
            rules = json.loads(self.rules.read_text())
            allowed = rules["channels"][self.ticker.mesh] if rules["on"] is True else []
        except (OSError, ValueError, KeyError, TypeError):
            allowed = []
        index = next((i for i in self.ticker.wanted() if self.ticker.channels[i]["id"] == letter["channel"]), None)
        if index is None or letter["channel"] not in allowed:
            raise Refused("Replies are not switched on for this channel.")
        return index

    def check(self, letter):
        text, now = plain(letter["text"], 240), time.time()
        if "private" in letter or "first" in letter:
            to, about = self.private_target(letter) if "private" in letter else self.first_target(letter), self.ticker.private.about
            reply = Reply(letter["id"], text, None, to["packet"], to)
        else:
            reply, about = Reply(letter["id"], text, self.channel_target(letter), self.ticker.packet_of(letter["answers"]), None), self.about
        if not text or not about or len(text.encode()) > about["limit"]:
            raise Refused("The text is empty or too long.")
        wait = max(self.times[-1] + self.WAIT_S - now if self.times else 0, self.times[0] + HOUR - now if len(self.times) == self.PER_HOUR else 0)
        if wait > 0:
            raise Refused(f"Not sent. The next message can go in {math.ceil(wait)} seconds." if wait <= 60
                          else f"Not sent. {self.PER_HOUR} messages in an hour are the limit. Try again in {math.ceil(wait / 60)} minutes.")
        self.quiet()
        return reply

    def quiet(self):
        if self.busy is not None and self.busy >= self.BUSY_PERCENT:
            raise Refused("Not sent. The radio channel is very busy now. Try again in some minutes.")

    def take(self):
        """The reply or the request that waits, or None.
        The file is gone before anything is sent, so a reply never goes out twice."""
        try:
            letter = json.loads(self.letter.read_text())
            self.letter.unlink()
            if not 0 <= time.time() - letter["at"] <= 20:  # admin.py has given up waiting
                return None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):  # also: no folder
            return None
        try:
            if "preset" in letter:
                return self.ticker.preset.check(letter)
            if "slot" in letter:
                return self.ticker.slots.check(letter)
            if "tool" in letter:
                request = self.ticker.tools.check(letter)
                self.quiet()
                return request
            reply = self.check(letter)
        except (Refused, KeyError, TypeError) as error:
            self.tell(letter.get("id"), False, str(error) if isinstance(error, Refused) else "Bad request")
            return None
        self.times.append(time.time())
        if "first" in letter:
            self.ticker.private.people.wrote(reply.to["sender"])
        return reply

    def tell(self, letter, sent, message=""):
        write(self.answer, json.dumps({"id": letter, "sent": sent, "message": message}))

    def sent(self, reply, state, packet=None):
        if reply.to:
            self.ticker.private.add(reply.to["sender"], reply.to["name"], reply.text, time.time(), packet, state=state)
        else:
            self.ticker.add(reply.channel, "this station", self.about["name"], reply.text, time.time(), packet, state)
        self.tell(reply.letter, True)

    def heard_back(self, packet, state):
        with self.ticker.lock:
            for message in self.ticker.messages:
                if message.get("state") == "sent" and message["packet"] == packet:
                    message["state"] = state
                    self.ticker.save()


FIELDS = 7  # of a line: time, noise, heard in 1 h, heard in 24 h, channel load, packets received in 1 h, battery


class History:
    """One line of numbers per hour. Lines of earlier versions have only the first four."""

    def __init__(self, path):
        self.path = path
        self.rows, self.unsaved = [], False
        with contextlib.suppress(OSError):
            for line in path.read_text().splitlines():
                with contextlib.suppress(ValueError):
                    row = json.loads(line)
                    if isinstance(row, list) and 4 <= len(row) <= FIELDS and number(row[0]):
                        self.rows.append(row + [None] * (FIELDS - len(row)))

    def add(self, now, noise, heard1h, heard24h, channel=None, packets=None, battery=None):
        slot = int(now // HOUR) * HOUR
        if not self.rows or self.rows[-1][0] < slot:
            self.rows.append([slot, noise, heard1h, heard24h, channel, packets, battery])
            self.rows = [r for r in self.rows if r[0] > now - KEEP_DAYS * 24 * HOUR]
            self.unsaved = True
        if self.unsaved:
            with contextlib.suppress(OSError):  # a full card. The next reading, a minute later, tries again
                write(self.path, "".join(json.dumps(r) + "\n" for r in self.rows))
                self.unsaved = False

    def view(self, now):
        days = {}
        for row in self.rows:
            if row[0] > now - 30 * 24 * HOUR:
                days.setdefault(iso(row[0])[:10], []).append(row)

        def middle(rows, field, digits=None):
            known = [row[field] for row in rows if row[field] is not None]
            return round(statistics.median(known), digits) if known else None

        return {
            "hours": [[iso(row[0]), row[1], row[2], *row[4:]] for row in self.rows if row[0] > now - 24 * HOUR],
            "days": [[day, middle(rows, 1), middle(rows, 3), middle(rows, 4, 1), middle(rows, 5), middle(rows, 6, 2)] for day, rows in days.items()],
        }


def write(path, text):
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".direct-")
    try:
        with os.fdopen(handle, "w") as out:
            out.write(text)
        os.replace(temp, path)
    except BaseException:  # on a full card nothing half done stays behind
        with contextlib.suppress(OSError):
            os.unlink(temp)
        raise


# ---- one reader per firmware ------------------------------------------------
# read(host, port, heard, publish, stopped, ticker) connects (without a port, host is a serial device), calls publish(values) about
# once a minute and returns or raises when the connection ends.

def known(values):
    """Without what the node did not tell."""
    return {k: v for k, v in values.items() if v is not None and v != ""}


def about_meshtastic(link, own, metrics, stats):
    from meshtastic.protobuf import config_pb2

    lora, kinds = link.localNode.localConfig.lora, config_pb2.Config.LoRaConfig
    user, told = own.get("user", {}), lora.region != 0
    total, free = number(stats.get("heapTotalBytes")), number(stats.get("heapFreeBytes"))
    return known({
        "name": plain(user.get("longName")),
        "model": plain(user.get("hwModel")).replace("_", " "),
        "role": plain(user.get("role", "CLIENT")).replace("_", " ").capitalize(),
        "firmware": plain(getattr(link.metadata, "firmware_version", "")),
        "uptimeS": number(stats.get("uptimeSeconds", metrics.get("uptimeSeconds"))),
        "memoryPercent": round(100 * (total - free) / total) if total and free is not None else None,
        "region": kinds.RegionCode.Name(lora.region).replace("_", " ") if told and lora.region in kinds.RegionCode.values() else None,
        "preset": kinds.ModemPreset.Name(lora.modem_preset).replace("_", " ").capitalize()
        if told and lora.use_preset and lora.modem_preset in kinds.ModemPreset.values() else None,
        "bandwidthKhz": lora.bandwidth if told and not lora.use_preset else None,
        "spreadingFactor": lora.spread_factor if told and not lora.use_preset else None,
        "codingRate": lora.coding_rate if told and not lora.use_preset else None,
        "slot": lora.channel_num or None,
        "hopLimit": lora.hop_limit if told else None,
        "powerDbm": lora.tx_power or None,  # 0 means the most that is allowed
    })


def gps_meshtastic(link, own, told):
    """What the own node says about its GPS. told: its last position packet and when it came, or None.
    The node sends speed, direction and satellites only in the packets for everybody, so they are as old as the last one. Nothing asks for a new one."""
    config = link.localNode.localConfig
    mode = config.position.gps_mode if config.HasField("position") else None
    state = "fixed" if mode is not None and config.position.fixed_position else {0: "off", 1: "on", 2: "none"}.get(mode, "")
    first = own.get("position", {})
    found = {"state": state, "place": around.place(first.get("latitude"), first.get("longitude")), "height": number(first.get("altitude")), "blurKm": around.blur(first.get("precisionBits"))}
    if told:
        packet, at = told
        course, spread = number(packet.get("groundTrack")), number(packet.get("PDOP"))
        found.update({"place": around.place(*((number(packet.get(name)) or 0) / 1e7 for name in ("latitudeI", "longitudeI"))),
                      "height": number(packet.get("altitude")), "blurKm": around.blur(packet.get("precisionBits")),
                      "speed": number(packet.get("groundSpeed")), "course": None if course is None else round(course / 1e5) % 360,
                      "spread": round(spread / 100, 1) if spread else None,
                      "used": number(packet.get("satsInView")) or None, "at": at})
    return found


def packets_meshtastic(stats):
    if not stats:  # comes some minutes after the start
        return None
    names = {"received": "numPacketsRx", "sent": "numPacketsTx", "damaged": "numPacketsRxBad", "repeated": "numTxRelay",
             "doubled": "numRxDupe", "dropped": "numTxDropped"}
    return {name: number(stats.get(key)) or 0 for name, key in names.items()}


def channels_meshtastic(link):
    from meshtastic.protobuf import config_pb2

    lora = link.localNode.localConfig.lora
    presets = config_pb2.Config.LoRaConfig.ModemPreset
    standard = "".join(w.capitalize() for w in presets.Name(lora.modem_preset).split("_")) if lora.use_preset and lora.modem_preset in presets.values() else "Custom"
    for channel in link.localNode.channels or []:
        if channel.role != channel.Role.DISABLED:
            yield channel.index, plain(channel.settings.name) or standard, len(channel.settings.psk) <= 1  # one byte stands for a well-known key


def preset_meshtastic(link):
    """The preset of the node, and why this program does not change it, or nothing. Each reason would leave the node alone on the air, or the change would not work."""
    from meshtastic.protobuf import config_pb2

    config, kinds = link.localNode.localConfig, config_pb2.Config.LoRaConfig
    lora = config.lora
    now = kinds.ModemPreset.Name(lora.modem_preset) if lora.modem_preset in kinds.ModemPreset.values() else ""
    names = {"".join(w.capitalize() for w in one.split("_")).casefold() for one in kinds.ModemPreset.keys()}
    typed = next((plain(c.settings.name) for c in link.localNode.channels or [] if c.role == c.Role.PRIMARY and len(c.settings.psk) <= 1 and plain(c.settings.name).casefold() in names), "")
    if lora.region == 0:
        trouble = "The node has no region yet. Set it in the app first."
    elif not lora.use_preset:
        trouble = "The node has radio values of its own instead of a preset."
    elif now not in Preset.FROM:
        trouble = "The node has a preset that this station does not know, or one for a special region."
    elif config.security.is_managed:
        trouble = "The node is locked (managed) and takes changes only from its administrator."
    elif lora.override_frequency or lora.channel_num and lora.region != kinds.RegionCode.EU_868:  # there, all these presets have the same single slot
        trouble = "The node has a fixed frequency or slot, which may be wrong for another preset. Change both in the app."
    elif typed:  # its name goes into each packet, so on the other preset nobody would understand it
        trouble = f"The public channel has the name {typed} typed in, so it would not follow the preset. Change both in the app."
    else:
        trouble = ""
    return now or "?", trouble


def slots_meshtastic(link):
    """What the node has: (name, kind) of its channels, and why this program does not change them, or nothing."""
    channels = [(name, "first" if index == 0 else "public" if public else "private") for index, name, public in channels_meshtastic(link)]
    trouble = ""
    if link.localNode.localConfig.security.is_managed:
        trouble = "The node is locked (managed) and takes changes only from its administrator."
    elif (link.getMyNodeInfo() or {}).get("user", {}).get("isLicensed"):
        trouble = "The node is in the mode for licensed radio amateurs, which has no keys. So nobody else would understand such a channel."
    return channels, trouble


def slot_message(link, order, places):
    """The message for the node, or why there is none, from what it has told just now. The places follow each other without a gap, as the apps expect it."""
    from meshtastic.protobuf import admin_pb2

    slots = list(link.localNode.channels or [])
    if places != list(range(8)):  # the library gives new numbers when one got lost on the cable, and then another channel would be written over
        raise Refused("The node has not told all its channels. Try it once more.")
    used = [one for one in slots if one.role != one.Role.DISABLED]
    if not used or used[0].index != 0 or [one.index for one in used] != list(range(len(used))):
        raise Refused("The channels of the node are not in the usual order. Change them in the app.")
    message = admin_pb2.AdminMessage()
    if order.do == "add":
        if order.name in [name for _, name, _ in channels_meshtastic(link)]:
            raise Refused("The node has a channel with this name already.")
        if len(used) >= len(slots):
            raise Refused("The node has no free place for one more channel.")
        new = message.set_channel
        new.index, new.role = len(used), new.Role.SECONDARY
        new.settings.name, new.settings.psk = order.name, b"\x01"  # the standard key, which everybody knows
        new.settings.uplink_enabled = new.settings.downlink_enabled = False  # not to the internet, and nothing from there
        new.settings.module_settings.position_precision = 0  # and not where the node is. It must be in the message, or old firmware decides itself
        new.settings.module_settings.SetInParent()
        return message
    last = used[-1]
    if last.index == 0 or last.settings.name != order.name or last.settings.psk != b"\x01":
        raise Refused("This is not the last channel of the node, or not a public one. Remove it in the app.")
    message.set_channel.index, message.set_channel.role = last.index, last.Role.DISABLED
    return message


MESHTASTIC_BYTES = 200  # a packet has room for 233, but not on every firmware and with every extra
MESHCORE_BYTES = 160  # on a channel the name of the node and ": " are part of it, and the node cuts the rest without a word


def read_meshtastic(host, port, heard, publish, stopped, ticker):
    from pubsub import pub

    from meshtastic.protobuf import admin_pb2, config_pb2, mesh_pb2, portnums_pb2
    from meshtastic.tcp_interface import TCPInterface

    places = []  # the numbers of the channels, as the node has told them

    class OneConnection(TCPInterface):
        def _reconnect(self):
            # The library would connect again every second and fight with another program.
            self._wantExit = True

    if port is None:
        from meshtastic.serial_interface import SerialInterface

        class OneCable(SerialInterface):
            def _handleChannel(self, channel):
                places.append(channel.index)
                super()._handleChannel(channel)

        link = OneCable(host, timeout=60)
    else:
        link = OneConnection(host, portNumber=port, timeout=60)
    traffic, positions, again = Load(), collections.deque(maxlen=1), []  # again: when to connect once more, to see if a change has worked

    def on_text(packet, interface):
        decoded, sender = packet.get("decoded", {}), packet.get("fromId")
        if interface is not link or decoded.get("emoji"):  # a reaction
            return
        name = (link.nodes.get(sender) or {}).get("user", {}).get("longName")
        if packet.get("to") == 0xFFFFFFFF:  # to everybody
            ticker.add(packet.get("channel", 0), sender, name, decoded.get("text"), packet.get("rxTime"), packet.get("id"))
        elif packet.get("to") == link.myInfo.my_node_num:
            # Without the keys of the two nodes, everybody with the key of the channel can read it.
            key = packet["raw"].public_key if packet.get("pkiEncrypted") else b""
            ticker.private.add(packet.get("from"), name, decoded.get("text"), packet.get("rxTime"), packet.get("id"), weak=len(key) != 32, key=key)

    def on_packet(packet, interface):
        """The node hands on what is for everybody or for itself. What came over the internet did not fill the channel."""
        if interface is not link:
            return
        weather = packet.get("decoded", {}).get("telemetry", {}).get("environmentMetrics")
        if weather:  # also from a sensor at the own node
            heard.feel(packet.get("fromId"), (link.nodes.get(packet.get("fromId")) or {}).get("user", {}).get("longName"), packet.get("rxTime"), weather)
        if packet.get("from") == link.myInfo.my_node_num and packet.get("decoded", {}).get("position", {}).get("latitudeI"):
            positions.append((packet["decoded"]["position"], time.time()))  # the node hands on a copy of what it sends
            heard.gps = gps_meshtastic(link, link.getMyNodeInfo() or {}, positions[0])
        if packet.get("from") != link.myInfo.my_node_num and not packet.get("viaMqtt"):
            port = packet.get("decoded", {}).get("portnum")
            heard.kinds.add(PACKETS_MESHTASTIC.get(port, "other") if port else "hidden")
            if packet.get("hopStart") and packet["hopStart"] == packet.get("hopLimit", 0):  # nobody has repeated it
                ticker.tools.hear(packet.get("from"), packet.get("rxSnr", 0), packet.get("rxRssi"))
            if port == "TRACEROUTE_APP" and packet["decoded"].get("requestId"):
                on_route(packet, packet["decoded"].get("traceroute", {}))

    def on_route(packet, route):
        """Each radio on the way has written down its number and how it heard the one before. The signals are in quarters of a dB, -128 stands for unknown."""
        def way(numbers, signals, end):
            stops = [((link.nodesByNum.get(n) or {}).get("user", {}).get("longName") if n != 0xFFFFFFFF else None) for n in numbers] + [end]
            known = signals if len(signals) == len(stops) else [-128] * len(stops)
            return [[plain(name), None if snr == -128 else snr / 4] for name, snr in zip(stops, known, strict=True)]

        request, sender = packet["decoded"]["requestId"], packet.get("from")
        about = link.nodesByNum.get(sender) or {}
        there, back = route.get("snrTowards", []), route.get("snrBack", [])
        ticker.tools.found(request, sender, about.get("user", {}).get("longName"), KINDS.get(about.get("user", {}).get("role", "CLIENT").lower()) if about.get("user") else None,
                           packet.get("rxSnr", 0), there[-1] / 4 if there and there[-1] != -128 else None)  # the last one: in a request to everybody the own node comes first, with 0
        asked = ticker.tools.waits(request)
        if asked and asked["tool"] == "trace" and sender == asked["key"]:
            name = about.get("user", {}).get("longName")
            own = (link.getMyNodeInfo() or {}).get("user", {}).get("longName")
            ticker.tools.traced(request, way(route.get("route", []), there, name), way(route.get("routeBack", []), back, own) if back else [])

    def on_routing(packet, interface):
        """The node tells whether another one has repeated a message, or that it has given up after three tries."""
        decoded = packet.get("decoded", {})
        if interface is link and decoded.get("requestId"):
            reason = decoded.get("routing", {}).get("errorReason", "NONE")
            ticker.outbox.heard_back(decoded["requestId"], {"NONE": "heard", "MAX_RETRANSMIT": "unheard"}.get(reason, "failed"))
            confirmed = reason == "NONE" and packet.get("from") != link.myInfo.my_node_num  # by the receiver, not only repeated on the way
            asked = ticker.tools.waits(decoded["requestId"])
            if reason not in ("MAX_RETRANSMIT", "NO_RESPONSE", "TIMEOUT", "NONE"):
                ticker.tools.failed(decoded["requestId"])
            elif reason != "NONE" and asked and asked["tool"] == "trace":  # to a request to everybody the own node says at once that it has no answer, and those of the others come later
                ticker.tools.failed(decoded["requestId"], "silent")
            ticker.private.heard_back(decoded["requestId"], "delivered" if confirmed else {"NONE": "heard", "MAX_RETRANSMIT": "unheard"}.get(reason, "failed"))

    def ask(request):
        """One request without content, as the apps send it. To everybody it goes no further than the first radios: the node refuses it otherwise."""
        lora = link.localNode.localConfig.lora
        with ticker.tools.lock:  # so that the answer does not come before the request is noted
            if request.tool == "around":
                to, way = 0xFFFFFFFF, {"hopLimit": 0}
            else:
                to, way = request.key, {"hopLimit": lora.hop_limit or 3, "channelIndex": (link.nodesByNum.get(request.key) or {}).get("channel", 0)}
            packet = link.sendData(mesh_pb2.RouteDiscovery(), to, portNum=portnums_pb2.PortNum.TRACEROUTE_APP, wantResponse=True, **way).id
            ticker.tools.sent(request, packet, 30 if request.tool == "around" else 60)
        ticker.outbox.tell(request.letter, True)

    def change(to):
        """Sends all radio values back as the node has told them, with another preset. A copy, so that the display shows the old one until the node says otherwise."""
        message = admin_pb2.AdminMessage()
        message.set_config.lora.CopyFrom(link.localNode.localConfig.lora)
        message.set_config.lora.modem_preset = config_pb2.Config.LoRaConfig.ModemPreset.Value(to)
        link.localNode._sendAdmin(message)
        again.append(time.time() + ticker.preset.CLOSE_S)
        ticker.preset.rest = time.time() + ticker.preset.REST_S

    def send_reply():
        ticker.private.tick()
        ticker.tools.tick()
        reply = None if again else ticker.outbox.take()  # after a change of the preset, nothing goes out before the node has told its settings again
        if isinstance(reply, (Change, Slot)):
            (ticker.preset if isinstance(reply, Change) else ticker.slots).accept(reply)
            ticker.outbox.tell(reply.letter, True)
            again.append(0)
        elif isinstance(reply, Request):
            ask(reply)
        elif reply:
            with ticker.lock, ticker.private.lock:  # so that the answer of the node does not come before the message is noted
                try:
                    if reply.to:  # with pkiEncrypted and the key, the node refuses it when it can not encrypt it for just this receiver
                        packet = link.sendData(reply.text.encode(), reply.to["sender"], portNum=portnums_pb2.PortNum.TEXT_MESSAGE_APP, wantAck=True,
                                               pkiEncrypted=True, publicKey=reply.to["key"], replyId=reply.answers).id
                    else:
                        packet = link.sendText(reply.text, channelIndex=reply.channel, wantAck=True, replyId=reply.answers).id
                except Exception:
                    ticker.outbox.sent(reply, "unsure")
                    raise
                ticker.outbox.sent(reply, "sent", packet)

    try:
        ticker.offer(channels_meshtastic(link))
        if port is None:  # the cable, so the node is here and stays reachable with every preset
            now, trouble = preset_meshtastic(link)
            order = ticker.preset.accepted()
            if order and not trouble and now != order.to:
                change(order.to)
            else:
                ticker.preset.offer(now, trouble)
            channels, trouble = slots_meshtastic(link)
            order, why = ticker.slots.accepted(), ""
            if order and not trouble:
                try:
                    link.localNode._sendAdmin(slot_message(link, order, places))
                    again.append(time.time() + ticker.slots.CLOSE_S)
                    ticker.slots.rest = time.time() + ticker.slots.REST_S
                except Refused as error:
                    why = str(error)
            if not again:
                ticker.slots.offer(channels, trouble, why)
        ticker.outbox.offer((link.getMyNodeInfo() or {}).get("user", {}).get("longName"), MESHTASTIC_BYTES, MESHTASTIC_BYTES)
        pub.subscribe(on_text, "meshtastic.receive.text")
        pub.subscribe(on_routing, "meshtastic.receive.routing")
        pub.subscribe(on_packet, "meshtastic.receive")
        while not stopped():
            if link._wantExit or not link._rxThread.is_alive():
                raise ConnectionError("the node closed the connection")
            own = link.getMyNodeInfo() or {}
            for station, node in list(link.nodes.items()):
                if node.get("num") != own.get("num") and not node.get("viaMqtt"):
                    heard.add(station, node.get("lastHeard"), node.get("user", {}).get("longName"), node.get("snr"), node.get("hopsAway"))
            ticker.preset.count(heard)
            nodes = list(link.nodes.values())
            heard.everybody = everybody_meshtastic(nodes, own.get("num"))
            heard.home = around.place(own.get("position", {}).get("latitude"), own.get("position", {}).get("longitude"))
            heard.gps = gps_meshtastic(link, own, positions[0] if positions else None)
            heard.spots = spots_meshtastic(nodes, own.get("num"), heard.everybody)
            ticker.tools.know([(node["num"], row[0], row[3], row[2], row[1]) for node in list(link.nodes.values())
                               if node.get("num") not in (None, own.get("num")) and not node.get("viaMqtt") for row in everybody_meshtastic([node], None)])
            ticker.private.people.know(people_meshtastic(list(link.nodes.values()), own.get("num")))
            metrics, stats = own.get("deviceMetrics", {}), own.get("localStats", {})
            level = number(metrics.get("batteryLevel"))
            channel, sent = (number(stats.get(k, metrics.get(k))) for k in ("channelUtilization", "airUtilTx"))
            packets = packets_meshtastic(stats)
            if packets:
                traffic.add(packets["received"], time.time())
            publish({
                "noiseDbm": number(stats.get("noiseFloor")) or None,  # 0 means unknown
                "channelPercent": None if channel is None else round(channel, 1),
                "ownPercent": None if sent is None else round(sent, 1),
                "battery": None if level is None else {"usb": True} if level > 100 else {"percent": level},
                "node": about_meshtastic(link, own, metrics, stats),
                "packets": packets,
                "packets1h": traffic.per_hour(),
            })
            for _ in range(READ_EVERY_S):
                if stopped() or link._wantExit or not link._rxThread.is_alive():
                    break
                send_reply()
                if again and time.time() > again[0]:
                    return
                time.sleep(1)
    finally:
        for listener, topic in ((on_text, ".text"), (on_routing, ".routing"), (on_packet, "")):
            with contextlib.suppress(Exception):  # not subscribed yet
                pub.unsubscribe(listener, f"meshtastic.receive{topic}")
        link.close()


def read_meshcore(host, port, heard, publish, stopped, ticker):
    asyncio.run(read_meshcore_async(host, port, heard, publish, stopped, ticker))


async def channels_meshcore(node, most):
    from meshcore import EventType

    found = []
    for index in range(most):
        answer = await node.commands.get_channel(index)
        if answer.type != EventType.CHANNEL_INFO:
            break
        name, secret = answer.payload["channel_name"], answer.payload["channel_secret"]
        if name:
            public = secret == MESHCORE_PUBLIC or name.startswith("#") and secret == hashlib.sha256(name.encode()).digest()[:16]
            found.append((index, plain(name), public))
    return found


async def messages_meshcore(node, ticker):
    """The node hands out each message once, direct ones too, so this runs only when a channel or direct messages are switched on. The rest is dropped here."""
    from meshcore import EventType

    for _ in range(300):  # more than a node keeps
        answer = await node.commands.get_msg()
        if answer.type in (EventType.NO_MORE_MSGS, EventType.ERROR):
            break
        if answer.type == EventType.CHANNEL_MSG_RECV:
            name, found, text = answer.payload["text"].partition(": ")  # the sender's name is part of the text
            if not found:
                name, text = "", answer.payload["text"]
            ticker.add(answer.payload["channel_idx"], name, name, text, answer.payload["sender_timestamp"])
        elif answer.type == EventType.CONTACT_MSG_RECV and answer.payload["txt_type"] == 0:  # a text, not the output of a command or a post in a room
            sender = answer.payload["pubkey_prefix"]
            ticker.private.add(sender, (node.get_contact_by_key_prefix(sender) or {}).get("adv_name"), answer.payload["text"], answer.payload["sender_timestamp"])


def named(book, start):
    """The names of the repeaters whose key starts like this. A way holds only one to three bytes of each key, so it can be more than one."""
    names = sorted({plain(c.get("adv_name")) or "Unknown" for key, c in book.items() if key.startswith(start) and c.get("type") in (2, 3)})
    return "" if not names else " or ".join(names) if len(names) < 3 else f"One of {len(names)} repeaters"


async def way_meshcore(node, key, contact):
    """The repeaters between this node and the station, as (how many bytes of each key, list). None: nobody knows it."""
    from meshcore import EventType

    if (number(contact.get("out_path_len")) or 0) >= 0 and "out_path" in contact:
        path, size = contact["out_path"], contact.get("out_path_hash_mode", 0) + 1
    else:  # the way that its last advert came, in the other direction. The node still has it, so nothing is sent for it
        advert = await node.commands.get_advert_path(key)
        if advert.type != EventType.ADVERT_PATH or advert.payload["path_len"] < 0:
            return None
        path, size = advert.payload["path"], advert.payload["path_hash_mode"] + 1
        stops = [path[i:i + 2 * size] for i in range(0, len(path), 2 * size)]
        return size, stops[::-1]
    return size, [path[i:i + 2 * size] for i in range(0, len(path), 2 * size)]


async def ask_meshcore(node, tools, book, request):
    """A trace goes along a way that is written in it, there and back. Only repeaters and rooms carry it on. Each one adds how it heard the one before."""
    from meshcore import EventType

    tag = secrets.randbits(31) + 1
    if request.tool == "around":
        answer = await node.commands.send_node_discover_req(1 << 2 | 1 << 3 | 1 << 4, tag=tag)  # repeaters, rooms and sensors
        if answer.type == EventType.ERROR and answer.payload.get("reason") != "no_event_received":
            raise Refused("Not sent. The firmware of the node does not know this request.")
        return tools.sent(request, tag, 20)
    contact = book.get(request.key) or {}
    repeats = contact.get("type") in (2, 3)
    if request.near:
        size, stops = 1, []
        if not repeats:
            raise Refused("Not sent. In MeshCore only repeaters and rooms answer.")
    else:
        found = await way_meshcore(node, request.key, contact)
        if found is None:
            raise Refused("Not sent. The node does not know a way to this station yet.")
        size, stops = found
    size = min(size, 2)  # a trace knows 1, 2 or 4 bytes
    there = [stop[:2 * size] for stop in stops] + ([request.key[:2 * size]] if repeats else [])
    if not there:
        raise Refused("Not sent. Your node hears this station directly, and in MeshCore only repeaters and rooms answer.")
    path = there + there[-2::-1]
    if len(path) > 60:
        raise Refused("Not sent. The way is too long.")
    answer = await node.commands.send_trace(tag=tag, flags=size - 1, path=bytes.fromhex("".join(path)))
    if answer.type == EventType.ERROR and answer.payload.get("reason") != "no_event_received":
        raise Refused("Not sent. The node refuses this request.")
    tools.sent(request, tag, min(60, max(10, (answer.payload.get("suggested_timeout") or 0) / 1000 * 1.5)), ends=not repeats)


def traced_meshcore(tools, book, own, trace):
    """The signals come in the order of the way: there, back, and at last this node."""
    asked, stops = tools.waits(trace.get("tag")), trace.get("path") or []
    if not asked or len(stops) < 2 or len(stops) % 2:
        return
    middle = len(stops) // 2
    names = [named(book, stop["hash"]) for stop in stops[:-1]]
    if not asked["ends"]:
        names[middle - 1] = asked["name"]
    way = [[name, stop["snr"]] for name, stop in zip([*names, plain(own)], stops, strict=True)]
    tools.traced(trace["tag"], way[:middle], way[middle:])
    if middle == 1 and not asked["ends"]:
        tools.hear(asked["key"], stops[-1]["snr"])


def found_meshcore(tools, book, answer):
    key = next((k for k in book if k.startswith(answer["pubkey"])), answer["pubkey"])
    tools.found(int.from_bytes(bytes.fromhex(answer["tag"]), "little"), key, (book.get(key) or {}).get("adv_name"), MESHCORE_KINDS.get(answer["node_type"]), answer["SNR"], answer["SNR_in"])
    if key in book:
        tools.hear(key, answer["SNR"], answer.get("RSSI"))


def heard_meshcore(tools, book, packet):
    """Who has sent this packet on its last piece of way? A flood names each repeater that carried it, and an advert its sender.
    With one byte of the key two repeaters can look the same. Then nobody gets the signal."""
    if packet.get("route_type") not in (0, 1) or "snr" not in packet:
        return
    size = 2 * packet.get("path_hash_size", 1)
    if packet.get("path"):
        last = packet["path"][-size:]
        senders = [key for key, c in book.items() if key.startswith(last) and c.get("type") in (2, 3)]
        if len(senders) == 1:
            tools.hear(senders[0], packet["snr"], packet.get("rssi"))
    elif packet.get("adv_key"):
        tools.hear(packet["adv_key"], packet["snr"], packet.get("rssi"))


async def reply_meshcore(node, ticker, book):
    from meshcore import EventType

    ticker.private.tick()
    ticker.tools.tick()
    reply = ticker.outbox.take()
    if isinstance(reply, Request):
        try:
            await ask_meshcore(node, ticker.tools, book, reply)
            ticker.outbox.tell(reply.letter, True)
        except Refused as error:
            ticker.outbox.tell(reply.letter, False, str(error))
    elif reply:
        packet = None
        if reply.to:
            answer = await node.commands.send_msg(reply.to["sender"], reply.text)
            if answer.type == EventType.MSG_SENT:
                packet = answer.payload["expected_ack"].hex()
        else:
            answer = await node.commands.send_chan_msg(reply.channel, reply.text)
        # Without an answer nobody knows. The library reports that as an error of its own.
        state = "sent" if answer.type in (EventType.OK, EventType.MSG_SENT) else "unsure" if (answer.payload or {}).get("reason") == "no_event_received" else "failed"
        ticker.outbox.sent(reply, state, packet)


def about_meshcore(own, device, core, radio):
    return known({
        "name": plain(own.get("name")),
        "model": plain(device.get("model")),
        "firmware": plain(device.get("ver")),
        "uptimeS": number(core.get("uptime_secs")),
        "queue": number(core.get("queue_len")),
        "frequencyMhz": number(own.get("radio_freq")),
        "bandwidthKhz": number(own.get("radio_bw")),
        "spreadingFactor": number(own.get("radio_sf")),
        "codingRate": number(own.get("radio_cr")),
        "powerDbm": number(own.get("tx_power")),
        "lastRssi": number(radio.get("last_rssi")) or None,
        "lastSnr": number(radio.get("last_snr")) if radio.get("last_rssi") else None,
    })


GPS_S = 3  # so long the station waits for both answers. A node that does not know the question says so at once


async def gps_meshcore(node, own):
    """What the own node says about its GPS. Both questions stay between the node and the station, nothing goes on the air.
    A height of exactly 0 is how the firmware says that there was no fix since the start. The place can then still be the stored one."""
    from meshcore import EventType

    settings = await node.commands.get_custom_vars()
    known = settings.type == EventType.CUSTOM_VARS
    state = {"1": "on", "0": "off"}.get(settings.payload.get("gps"), "none") if known else ""
    found = {"state": state, "place": around.place(own.get("adv_lat"), own.get("adv_lon")), "stored": True}
    if state == "on":
        answer = await node.commands.get_self_telemetry()
        readings = answer.payload.get("lpp") or [] if answer.type == EventType.TELEMETRY_RESPONSE else []
        for one in readings:
            if one.get("type") == "gps" and isinstance(one.get("value"), dict):
                height = number(one["value"].get("altitude")) or None
                found.update({"place": around.place(one["value"].get("latitude"), one["value"].get("longitude")), "height": height, "stored": height is None})
    return found


async def read_meshcore_async(host, port, heard, publish, stopped, ticker):
    from meshcore import EventType, MeshCore, SerialConnection

    if port is None:
        # Not create_serial: it tries other signal lines when nothing answers, and that restarts an ESP32.
        node = MeshCore(SerialConnection(host, 115200, cx_dly=0.1))
        if await asyncio.wait_for(node.connect(), 30) is None:
            await node.disconnect()
            raise ConnectionError("the node does not answer")
    else:
        node = await asyncio.wait_for(MeshCore.create_tcp(host, port), 30)
        if node is None:
            raise ConnectionError("the node does not answer")

    async def stats(ask, kind):
        """Older firmware does not know every question."""
        answer = await ask()
        return answer.payload if answer.type == kind else {}

    sent, busy, traffic, since, book, tells_gps = Load(), Load(), Load(), 0, {}, True
    waiting = asyncio.Event()
    waiting.set()  # there can be messages from before
    try:
        node.subscribe(EventType.ADVERTISEMENT, lambda event: heard.add(event.payload.get("public_key"), time.time()))
        node.subscribe(EventType.RX_LOG_DATA, lambda event: "payload_type" in event.payload and heard.kinds.add(PACKETS_MESHCORE.get(event.payload["payload_type"], "other")))
        node.subscribe(EventType.RX_LOG_DATA, lambda event: heard_meshcore(ticker.tools, book, event.payload))
        node.subscribe(EventType.TRACE_DATA, lambda event: traced_meshcore(ticker.tools, book, (node.self_info or {}).get("name"), event.payload))
        node.subscribe(EventType.DISCOVER_RESPONSE, lambda event: found_meshcore(ticker.tools, book, event.payload))
        node.subscribe(EventType.MESSAGES_WAITING, lambda _: waiting.set())
        node.subscribe(EventType.ACK, lambda event: ticker.private.heard_back(event.payload.get("code"), "delivered"))
        device = await stats(node.commands.send_device_query, EventType.DEVICE_INFO)
        ticker.offer(await channels_meshcore(node, device.get("max_channels") or 0))
        name = (node.self_info or {}).get("name") or ""
        ticker.outbox.offer(name, MESHCORE_BYTES - len(f"{name}: ".encode()), MESHCORE_BYTES)
        while not stopped():
            radio = await node.commands.get_stats_radio()
            if not node.is_connected or radio.type != EventType.STATS_RADIO:
                raise ConnectionError("the node does not answer")
            power = await node.commands.get_bat()
            contacts = await node.commands.get_contacts(lastmod=since)
            if contacts.type == EventType.CONTACTS:
                book.update(contacts.payload)
                for key, contact in contacts.payload.items():
                    hops = contact.get("out_path_len")
                    heard.add(key, contact.get("last_advert"), contact.get("adv_name"), None, hops if number(hops) is not None and hops >= 0 else None)
                    since = max(since, contact.get("lastmod") or 0)
                # The node forgets old contacts and tells nobody. So only the latest ones stay here, too.
                book = dict(sorted(book.items(), key=lambda item: (heard.last.get(item[0], 0), item[1].get("lastmod") or 0), reverse=True)[:2 * LISTED])
                heard.everybody = everybody_meshcore(book, heard.last)
                heard.home = around.place((node.self_info or {}).get("adv_lat"), (node.self_info or {}).get("adv_lon"))
                heard.spots = spots_meshcore(book, heard.everybody)
                ticker.tools.know([(key, row[0], row[3], row[2], row[1]) for key, row in zip(book, heard.everybody, strict=True)])
                ticker.private.people.know(people_meshcore(book, heard.last))
            if tells_gps:
                try:
                    heard.gps = await asyncio.wait_for(gps_meshcore(node, node.self_info or {}), GPS_S)
                except TimeoutError:  # a reply of somebody at the display must not wait for this every minute
                    tells_gps = False
            core = await stats(node.commands.get_stats_core, EventType.STATS_CORE)
            counts = await stats(node.commands.get_stats_packets, EventType.STATS_PACKETS)
            now = time.time()
            if counts:
                traffic.add(counts["recv"], now)
            sent.add(radio.payload["tx_air_secs"], now)
            busy.add(radio.payload["tx_air_secs"] + radio.payload["rx_air_secs"], now)
            level = power.payload.get("level") if power.type == EventType.BATTERY else None
            publish({
                "noiseDbm": number(radio.payload["noise_floor"]) or None,
                "channelPercent": busy.percent(),
                "ownPercent": sent.percent(),
                "battery": {"volts": round(level / 1000, 2)} if level else None,
                "node": about_meshcore(node.self_info or {}, device, core, radio.payload),
                "packets": {"received": counts["recv"], "sent": counts["sent"], "damaged": counts["recv_errors"], "flood": counts["flood_rx"],
                            "direct": counts["direct_rx"]} if counts else None,
                "packets1h": traffic.per_hour(),
            })
            for _ in range(READ_EVERY_S):
                if stopped() or not node.is_connected:
                    break
                if waiting.is_set() and (ticker.wanted() or ticker.private.wanted()):
                    waiting.clear()
                    await messages_meshcore(node, ticker)
                await reply_meshcore(node, ticker, book)
                await asyncio.sleep(1)
    finally:
        await node.disconnect()


class StreetMap:
    """Loads the street map once, after somebody with the PIN has asked for it. Another process does the work, so that its memory is free again."""

    LIMIT_S = 15 * 60  # a slow connection on a small computer
    STREETS_S = 60  # the names for the search, 1 to 3 MB

    def __init__(self, folder, memory, around):
        self.folder, self.memory, self.around = folder, memory, around
        self.worker = self.finder = None

    def tell(self, state, message=""):
        write(self.memory / "streets-state.json", json.dumps({"state": state, "message": message, "at": time.time()}))

    def take(self):
        """admin.py leaves what somebody has asked for. It is done once, or never when it is too old."""
        box = self.memory / "map-ask.json"
        try:
            told = json.loads(box.read_text())
            box.unlink()
            if not 0 <= time.time() - told["at"] < 30:
                return
            if told["do"] == "load" and not self.worker:
                self.load()
            elif told["do"] == "streets":
                self.look_for_streets(told["town"])
            elif told["do"] == "choose":
                self.choose(told)
            elif told["do"] == "place":
                spot = self.around.shown(told["id"], float(told["east"]), float(told["north"]))
                if spot:
                    write(self.folder / around.HOME_FILE, json.dumps({"lat": round(spot[0], 4), "lon": round(spot[1], 4)}))
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError) as error:
            print(f"map: {type(error).__name__}", file=sys.stderr, flush=True)

    def load(self):
        centre = self.around.cut_here()
        if not centre:
            return self.tell("failed", "No position is known yet, neither of your node nor of another station. Choose the middle of the map first.")
        number = secrets.token_hex(4)
        worker = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), "--cut", "--folder", str(self.folder)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        worker.stdin.write(json.dumps({"id": number, "lat": centre[0], "lon": centre[1]}))  # not as an argument, every program could read that
        worker.stdin.close()
        self.worker = worker, {"id": number, "lat": centre[0], "lon": centre[1], "near": 2}, time.time()
        self.tell("loading")

    def look_for_streets(self, number):
        """The names of the streets of a town, for the search. In memory only. Another process loads them, and only the last town counts."""
        town = towns.town(number)
        if not town:
            raise ValueError("no such town")
        if self.finder:
            self.finder.kill()
        worker = self.finder = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), "--streets"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        worker.stdin.write(json.dumps({"lat": town[1], "lon": town[2]}))
        worker.stdin.close()
        threading.Thread(target=self.collect, args=(worker, number), daemon=True).start()

    def collect(self, worker, number):
        kill = threading.Timer(self.STREETS_S, worker.kill)
        kill.start()
        try:
            streets = json.loads(worker.stdout.read(8_000_000))
        except (OSError, ValueError):
            streets = None
        kill.cancel()
        worker.kill()
        worker.wait()
        worker.stdout.close()
        if self.finder is worker:
            write(self.memory / "streets-near.json", json.dumps({"town": number, "streets": streets, "at": time.time()}))
            self.finder = None

    def choose(self, told):
        """Somebody has chosen the middle: a square, a town, or a street of it. The street map around it comes with it."""
        square = towns.square(told.get("square"))
        if square:
            sort, (name, *spot) = "square", square
        elif told.get("street") is not None:
            near = json.loads((self.memory / "streets-near.json").read_text())
            number = told["street"]
            if near["town"] != told["town"] or isinstance(number, bool) or not isinstance(number, int) or not 0 <= number < len(near["streets"]):
                raise ValueError("no such street")
            street, _, *spot = near["streets"][number]
            sort, name = "street", f"{street}, {towns.town(told['town'])[0]}"
        else:
            sort, (name, *spot) = "town", towns.town(told.get("town"))
        spot = around.place(*spot)
        write(self.folder / around.HOME_FILE, json.dumps({"lat": round(spot[0], 4), "lon": round(spot[1], 4), "name": plain(name, 80), "sort": sort}))
        self.around.look(self.folder)
        if not self.worker and self.around.far():
            self.load()

    def follow(self):
        if not self.worker:
            return
        worker, region, since = self.worker
        if worker.poll() is None:
            if time.time() - since > self.LIMIT_S:
                worker.kill()
            return
        problem = worker.stdout.read(500)
        worker.stdout.close()
        self.worker = None
        if worker.returncode == 0:
            write(self.folder / around.REGION_FILE, json.dumps(region))
            self.tell("done")
        else:
            self.tell("failed", problem or "The street map could not be loaded. Try again later.")

    def tick(self):
        self.take()
        self.follow()
        self.around.look(self.folder)


def lower_limits():
    with contextlib.suppress(OSError):
        os.nice(15)  # the display comes first
    # The limit of the service does not count on a Raspberry Pi, because its system starts without that part of the kernel.
    if sys.platform == "linux":  # macOS, where the tests run too, refuses this limit
        resource.setrlimit(resource.RLIMIT_DATA, (CUT_BYTES, CUT_BYTES))


def find_streets(source=None):
    """The other process for the search: the names of the streets around a town, on one line. null when it did not work."""
    lower_limits()
    told, cutter = json.load(sys.stdin), part("street-map")
    try:
        print(json.dumps(towns.streets_around(cutter, told["lat"], told["lon"], source or cutter.SOURCE, plain)))
    except (OSError, ValueError, IndexError, KeyError, StopIteration, RuntimeError, MemoryError, struct.error, zlib.error):
        print("null")


def cut_streets(folder, source=None):
    """The other process: loads the region, checks it like one from the gateway, and puts it on the card."""
    lower_limits()
    told = json.load(sys.stdin)
    try:
        cutter = part("street-map")
        levels = cutter.cut(told["lat"], told["lon"], source or cutter.SOURCE)
        levels.append(part("streets-near").level(cutter, told["lat"], told["lon"], source or cutter.SOURCE))
        part("server").receive_ground("streets", {"id": told["id"], "levels": levels}, folder / STREETS_FILE)
    except ValueError as error:
        return f"The street map does not work: {error}"
    except MemoryError:
        return "The street map of this region is too large for this computer."
    except OSError:
        return "No answer from the server of the map. Is the station connected to the internet?"
    return None


def told_gps(gps, now):
    """For the page GPS of the node: the place to about 10 m, and the age in the place of the time."""
    place, at = gps.get("place"), gps.get("at")
    return {**{name: gps.get(name) for name in ("state", "height", "speed", "course", "spread", "used", "blurKm")}, "stored": gps.get("stored") is True,
            "ageS": None if at is None else max(0, round(now - at)), "lat": place and round(place[0], 4), "lon": place and round(place[1], 4)}


READERS = {"meshtastic": read_meshtastic, "meshcore": read_meshcore}


class Station:
    def __init__(self, folder, gateway_file, memory=None, choice=Path("/etc/mesh-station/ticker.json")):
        self.folder, self.gateway_file, self.memory, self.choice = folder, gateway_file, memory, choice
        self.networks = {}
        self.around = around.Around()
        self.told = None  # which map is in the file
        self.lock, self.unsaved, self.full = threading.Lock(), True, False

    def save(self, mesh, network):
        with self.lock:
            self.networks[mesh] = {"id": mesh, "label": nodes.label(mesh), "direct": True, "readAt": time.time(), **network}
            self.unsaved = True
        self.keep()

    def keep(self):
        """The numbers for the display. A full card must stop neither a reader nor the program, so what could not be written stays here, and main() tries again."""
        with self.lock:
            if not self.unsaved:
                return
            try:
                write(self.folder / "direct.json", json.dumps({"version": 1, "networks": list(self.networks.values())}))
            except OSError as error:
                if not self.full:  # once, not every two seconds
                    print(f"card: {type(error).__name__}: {error.strerror}", file=sys.stderr, flush=True)
                self.full = True
            else:
                self.unsaved = self.full = False

    def tell_map(self):
        """The map goes into memory (/run) only while it is switched on under What to show. It holds no coordinates."""
        try:
            on = json.loads(self.choice.with_name("show.json").read_text()).get("map") is True
        except (OSError, ValueError, AttributeError):
            on = False
        file = self.memory / MAP_FILE
        if not on:
            file.unlink(missing_ok=True)
            self.told = None
        elif self.told != self.around.changed:
            changed = self.around.changed
            write(file, json.dumps(self.around.view()))
            self.told = changed

    def used_by_gateway(self, mesh):
        try:
            if not nodes.first(mesh) or time.time() - self.gateway_file.stat().st_mtime > 24 * HOUR:
                return False
            return any(n.get("id") == mesh for n in json.loads(self.gateway_file.read_text())["networks"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return False

    def watch(self, mesh, host, port, read=None, sleep=time.sleep, trouble=lambda: ""):
        read = read or READERS[nodes.kind(mesh)]
        heard, history = Heard(), History(self.folder / f"history-{mesh}.jsonl")
        ticker = Ticker(mesh, self.memory, self.choice)
        failures = 0
        while True:
            if (rest := max(ticker.preset.rest, ticker.slots.rest) - time.time()) > 0:  # the node may be starting again after a change
                sleep(rest)
            if self.used_by_gateway(mesh):
                self.save(mesh, {"link": {"connected": False}, "error": "OpenClaw uses this mesh"})
                self.around.drop(mesh)
                sleep(10 * 60)
                continue
            if port is None and not os.path.exists(host):
                self.save(mesh, {"link": {"connected": False}, "error": "the node is not plugged in", "history": history.view(time.time())})
                plugged_in(host, WAITS_S[-1], 0, sleep)
                failures = 0
                continue
            if port is None and (wrong := trouble()):  # it is not opened: whatever is there gets no word from here
                self.save(mesh, {"link": {"connected": False}, "error": NOT_THIS[wrong], "history": history.view(time.time())})
                sleep(AWAY_S)
                continue
            started = time.time()

            def publish(values, started=started):
                now = time.time()
                h1, h24 = heard.count(HOUR), heard.count(24 * HOUR)
                battery = values["battery"] or {}
                ticker.outbox.busy = values["channelPercent"]
                history.add(now, values["noiseDbm"], h1, h24, values["channelPercent"], values.get("packets1h"), battery.get("volts", battery.get("percent")))
                self.save(mesh, {"link": {"connected": True, "since": iso(started)}, "heard1h": h1, "heard24h": h24, "latest": heard.latest(), "kinds": heard.kinds.view(now),
                                 "history": history.view(now), **values})
                self.around.set(mesh, heard.home, heard.spots, now)
                if self.memory:
                    rows = sorted(heard.everybody, key=lambda row: -(row[1] or 0))
                    rows = [[name, None if when is None else max(0, round(now - when)), *more] for name, when, *more in rows]
                    weather = [[name, max(0, round(now - when)), *more] for name, when, *more in sorted(heard.weather.values(), key=lambda row: -row[1])]
                    write(self.memory / f"stations-{mesh}.json", json.dumps({"total": len(rows), "list": rows[:LISTED], "weather": weather[:LISTED]}))
                    if heard.gps:
                        write(self.memory / f"gps-{mesh}.json", json.dumps(told_gps(heard.gps, now)))

            try:
                read(host, port, heard, publish, lambda: self.used_by_gateway(mesh), ticker)
                continue
            except Exception as error:  # one node must not stop the other one
                print(f"{mesh}: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
                refused = isinstance(error, ConnectionRefusedError)  # for example Meshtastic with the colour screen, or a wrong port
            short = time.time() - started < SHORT_S * 2
            failures = failures + 1 if short else 1
            reason = "cannot reach the node"
            if failures >= 3 and port is None and nodes.kind(mesh) == "meshcore":
                reason = "no answer on USB, only the USB build of the MeshCore firmware can do that"
            elif refused:
                reason = "the node refuses the network connection. Try USB or another port"
            elif failures >= 3:
                reason = "cannot reach the node, or another program uses it"
            self.save(mesh, {"link": {"connected": False}, "error": reason, "history": history.view(time.time())})
            pause = WAITS_S[min(failures, len(WAITS_S)) - 1]
            if port is not None:
                sleep(pause)
            elif plugged_in(host, pause, AWAY_S if short else 0, sleep):
                failures = 0


def plugged_in(device, most, least, sleep):
    """Wait, but not longer than until the device is back after more than this many seconds away. True if it came back."""
    away = 0
    for _ in range(most // LOOK_S):
        sleep(LOOK_S)
        if not os.path.exists(device):
            away += LOOK_S
        elif away > least:
            sleep(LOOK_S)  # the system still sets who may open it
            return True
        else:
            away = 0
    return False


def quiet_libraries():
    """They log names and keys, and print some packets as a whole. The system log can be on the card, so nothing of that may get there."""
    logging.basicConfig(level=logging.CRITICAL)
    sys.stdout = open(os.devnull, "w")  # this program itself writes to stderr


def main():
    top = argparse.ArgumentParser(description="Read nodes directly for the mesh monitor station.")
    top.add_argument("--folder", default="/var/lib/mesh-station")
    top.add_argument("--sources", default="/etc/mesh-station/sources.json")
    top.add_argument("--cut", action="store_true", help=argparse.SUPPRESS)
    top.add_argument("--streets", action="store_true", help=argparse.SUPPRESS)
    args = top.parse_args()
    if args.streets:
        return find_streets()
    if args.cut:
        problem = cut_streets(Path(args.folder))
        print(problem or "", end="")
        return 1 if problem else 0
    quiet_libraries()
    folder = Path(args.folder)
    memory = os.environ.get("RUNTIME_DIRECTORY")  # from systemd
    station = Station(folder, folder / "data.json", Path(memory) if memory else None)
    for left in folder.glob(".direct-*"):  # of a start that was cut off
        with contextlib.suppress(OSError):
            left.unlink()
    station.keep()
    for mesh, source in nodes.stored(Path(args.sources)).items():
        device = source.get("device") or ""
        where = {"direct": (source.get("host"), source.get("port")), "usb": (usb.path(device), None)}.get(source.get("mode"))
        if where:
            threading.Thread(target=station.watch, args=(mesh, *where), kwargs={"trouble": lambda device=device: usb.trouble(device)}, daemon=True).start()
    streets = StreetMap(folder, station.memory, station.around)
    while True:  # settings restart the service, but not the switch of the map
        station.keep()
        if station.memory:
            try:
                streets.tick()
                station.tell_map()
            except OSError as error:  # a full memory must not stop the readers
                print(f"map: {type(error).__name__}", file=sys.stderr, flush=True)
        time.sleep(2)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
