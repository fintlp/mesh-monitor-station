#!/usr/bin/env python3
"""Mesh monitor station: reads a node directly, without OpenClaw.

Runs as mesh-station-direct.service and does nothing until a mesh is set to
network or USB in the settings. It changes no setting on the node. Messages of the
channels that you switched on under What to show are kept in memory, never on the
card. Direct messages are left out until they have been switched on, too. It asks the
node to send only one thing: a reply that somebody typed at the display, on a channel
that is switched on for it, or to a direct message.

A node serves one connection at a time. So a node that OpenClaw or an app uses
must not be read from here; the settings refuse it, and this script stops when
the gateway starts to report the same mesh.
"""
import argparse
import asyncio
import collections
import contextlib
import hashlib
import importlib.util
import json
import logging
import math
import os
import secrets
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

USB = Path("/dev/serial/by-id")
LABELS = {"meshtastic": "Meshtastic", "meshcore": "MeshCore"}
HOUR = 3600
KEEP_DAYS = 90
READ_EVERY_S = 60
SHORT_S = 60  # a connection that ends this fast was probably taken by another program
WAITS_S = (30, 60, 120, 300, 600)


def part(name):
    """Another file of the station. The programs run isolated, so Python does not look beside them."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plain = part("plain").plain


def iso(when):
    return datetime.fromtimestamp(when, timezone.utc).isoformat(timespec="seconds")


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


class Heard:
    """When each station was last heard. Ids stay in memory. Counts are kept, names only of the latest stations.
    everybody is the list of all stations that the node knows, as rows of listed(). It never goes to the card."""

    def __init__(self):
        self.last = {}
        self.about = {}
        self.everybody = []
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
            shown = [{k: v for k, v in message.items() if k not in ("sender", "packet")} for message in self.messages]
            write(self.file, json.dumps({"channels": list(self.channels.values()), "messages": shown, "send": self.outbox.about}))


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
        with self.lock:
            kept = [m for m in self.messages if m["at"] > now - 24 * HOUR] if self.messages and self.wanted() else []
            late = [m for m in kept if self.mesh == "meshcore" and m["state"] == "sent" and m["at"] < now - self.CONFIRM_S]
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


class Refused(Exception):
    """Why a reply was not sent, in words for the display."""


# channel: its number, or None for a direct message. to: the direct message that is answered. answers: the number of the message.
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
        if "private" in letter:
            to, about = self.private_target(letter), self.ticker.private.about
            reply = Reply(letter["id"], text, None, to["packet"], to)
        else:
            reply, about = Reply(letter["id"], text, self.channel_target(letter), self.ticker.packet_of(letter["answers"]), None), self.about
        if not text or not about or len(text.encode()) > about["limit"]:
            raise Refused("The text is empty or too long.")
        wait = max(self.times[-1] + self.WAIT_S - now if self.times else 0, self.times[0] + HOUR - now if len(self.times) == self.PER_HOUR else 0)
        if wait > 0:
            raise Refused(f"Not sent. The next message can go in {math.ceil(wait)} seconds." if wait <= 60
                          else f"Not sent. {self.PER_HOUR} messages in an hour are the limit. Try again in {math.ceil(wait / 60)} minutes.")
        if self.busy is not None and self.busy >= self.BUSY_PERCENT:
            raise Refused("Not sent. The radio channel is very busy now. Try again in some minutes.")
        return reply

    def take(self):
        """The reply that waits, or None.
        The file is gone before anything is sent, so a reply never goes out twice."""
        try:
            letter = json.loads(self.letter.read_text())
            self.letter.unlink()
            if not 0 <= time.time() - letter["at"] <= 20:  # admin.py has given up waiting
                return None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):  # also: no folder
            return None
        try:
            reply = self.check(letter)
        except (Refused, KeyError, TypeError) as error:
            self.tell(letter.get("id"), False, str(error) if isinstance(error, Refused) else "Bad request")
            return None
        self.times.append(time.time())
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
        self.rows = []
        with contextlib.suppress(OSError):
            for line in path.read_text().splitlines():
                with contextlib.suppress(ValueError):
                    row = json.loads(line)
                    if isinstance(row, list) and 4 <= len(row) <= FIELDS and number(row[0]):
                        self.rows.append(row + [None] * (FIELDS - len(row)))

    def add(self, now, noise, heard1h, heard24h, channel=None, packets=None, battery=None):
        slot = int(now // HOUR) * HOUR
        if self.rows and self.rows[-1][0] >= slot:
            return
        self.rows.append([slot, noise, heard1h, heard24h, channel, packets, battery])
        self.rows = [r for r in self.rows if r[0] > now - KEEP_DAYS * 24 * HOUR]
        write(self.path, "".join(json.dumps(r) + "\n" for r in self.rows))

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
    with os.fdopen(handle, "w") as out:
        out.write(text)
    os.replace(temp, path)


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


MESHTASTIC_BYTES = 200  # a packet has room for 233, but not on every firmware and with every extra
MESHCORE_BYTES = 160  # on a channel the name of the node and ": " are part of it, and the node cuts the rest without a word


def read_meshtastic(host, port, heard, publish, stopped, ticker):
    from pubsub import pub

    from meshtastic.protobuf import portnums_pb2
    from meshtastic.tcp_interface import TCPInterface

    class OneConnection(TCPInterface):
        def _reconnect(self):
            # The library would connect again every second and fight with another program.
            self._wantExit = True

    if port is None:
        from meshtastic.serial_interface import SerialInterface

        link = SerialInterface(host, timeout=60)
    else:
        link = OneConnection(host, portNumber=port, timeout=60)
    traffic = Load()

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
        if packet.get("from") != link.myInfo.my_node_num and not packet.get("viaMqtt"):
            port = packet.get("decoded", {}).get("portnum")
            heard.kinds.add(PACKETS_MESHTASTIC.get(port, "other") if port else "hidden")

    def on_routing(packet, interface):
        """The node tells whether another one has repeated a message, or that it has given up after three tries."""
        decoded = packet.get("decoded", {})
        if interface is link and decoded.get("requestId"):
            reason = decoded.get("routing", {}).get("errorReason", "NONE")
            ticker.outbox.heard_back(decoded["requestId"], {"NONE": "heard", "MAX_RETRANSMIT": "unheard"}.get(reason, "failed"))
            confirmed = reason == "NONE" and packet.get("from") != link.myInfo.my_node_num  # by the receiver, not only repeated on the way
            ticker.private.heard_back(decoded["requestId"], "delivered" if confirmed else {"NONE": "heard", "MAX_RETRANSMIT": "unheard"}.get(reason, "failed"))

    def send_reply():
        ticker.private.tick()
        reply = ticker.outbox.take()
        if reply:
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
            heard.everybody = everybody_meshtastic(list(link.nodes.values()), own.get("num"))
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
                if stopped() or link._wantExit:
                    break
                send_reply()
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


async def reply_meshcore(node, ticker):
    from meshcore import EventType

    ticker.private.tick()
    reply = ticker.outbox.take()
    if reply:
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

    sent, busy, traffic, since, book = Load(), Load(), Load(), 0, {}
    waiting = asyncio.Event()
    waiting.set()  # there can be messages from before
    try:
        node.subscribe(EventType.ADVERTISEMENT, lambda event: heard.add(event.payload.get("public_key"), time.time()))
        node.subscribe(EventType.RX_LOG_DATA, lambda event: "payload_type" in event.payload and heard.kinds.add(PACKETS_MESHCORE.get(event.payload["payload_type"], "other")))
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
                await reply_meshcore(node, ticker)
                await asyncio.sleep(1)
    finally:
        await node.disconnect()


READERS = {"meshtastic": read_meshtastic, "meshcore": read_meshcore}


class Station:
    def __init__(self, folder, gateway_file, memory=None, choice=Path("/etc/mesh-station/ticker.json")):
        self.folder, self.gateway_file, self.memory, self.choice = folder, gateway_file, memory, choice
        self.networks = {}
        self.lock = threading.Lock()

    def save(self, mesh, network):
        with self.lock:
            self.networks[mesh] = {"id": mesh, "label": LABELS[mesh], "direct": True, "readAt": time.time(), **network}
            write(self.folder / "direct.json", json.dumps({"version": 1, "networks": list(self.networks.values())}))

    def used_by_gateway(self, mesh):
        try:
            if time.time() - self.gateway_file.stat().st_mtime > 24 * HOUR:
                return False
            return any(n.get("id") == mesh for n in json.loads(self.gateway_file.read_text())["networks"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return False

    def watch(self, mesh, host, port, read=None, sleep=time.sleep):
        read = read or READERS[mesh]
        heard, history = Heard(), History(self.folder / f"history-{mesh}.jsonl")
        ticker = Ticker(mesh, self.memory, self.choice)
        failures = 0
        while True:
            if self.used_by_gateway(mesh):
                self.save(mesh, {"link": {"connected": False}, "error": "OpenClaw uses this mesh"})
                sleep(10 * 60)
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
                if self.memory:
                    rows = sorted(heard.everybody, key=lambda row: -(row[1] or 0))
                    rows = [[name, None if when is None else max(0, round(now - when)), *more] for name, when, *more in rows]
                    weather = [[name, max(0, round(now - when)), *more] for name, when, *more in sorted(heard.weather.values(), key=lambda row: -row[1])]
                    write(self.memory / f"stations-{mesh}.json", json.dumps({"total": len(rows), "list": rows[:LISTED], "weather": weather[:LISTED]}))

            try:
                read(host, port, heard, publish, lambda: self.used_by_gateway(mesh), ticker)
                continue
            except Exception as error:  # one node must not stop the other one
                print(f"{mesh}: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
                refused = isinstance(error, ConnectionRefusedError)  # for example Meshtastic with the colour screen, or a wrong port
            failures = failures + 1 if time.time() - started < SHORT_S * 2 else 1
            reason = "cannot reach the node"
            if failures >= 3 and port is None and mesh == "meshcore":
                reason = "no answer on USB, only the USB build of the MeshCore firmware can do that"
            elif refused:
                reason = "the node refuses the network connection. Try USB or another port"
            elif failures >= 3:
                reason = "cannot reach the node, or another program uses it"
            self.save(mesh, {"link": {"connected": False}, "error": reason, "history": history.view(time.time())})
            sleep(WAITS_S[min(failures, len(WAITS_S)) - 1])


def quiet_libraries():
    """They log names and keys, and print some packets as a whole. The system log can be on the card, so nothing of that may get there."""
    logging.basicConfig(level=logging.CRITICAL)
    sys.stdout = open(os.devnull, "w")  # this program itself writes to stderr


def main():
    top = argparse.ArgumentParser(description="Read nodes directly for the mesh monitor station.")
    top.add_argument("--folder", default="/var/lib/mesh-station")
    top.add_argument("--sources", default="/etc/mesh-station/sources.json")
    args = top.parse_args()
    quiet_libraries()
    try:
        sources = json.loads(Path(args.sources).read_text())
    except (OSError, ValueError):
        sources = {}
    folder = Path(args.folder)
    memory = os.environ.get("RUNTIME_DIRECTORY")  # from systemd
    station = Station(folder, folder / "data.json", Path(memory) if memory else None)
    write(folder / "direct.json", json.dumps({"version": 1, "networks": []}))
    for mesh in READERS:
        source = sources.get(mesh) or {}
        where = {"direct": (source.get("host"), source.get("port")), "usb": (str(USB / source.get("device", "")), None)}.get(source.get("mode"))
        if where:
            threading.Thread(target=station.watch, args=(mesh, *where), daemon=True).start()
    while True:  # settings restart the service
        time.sleep(HOUR)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
