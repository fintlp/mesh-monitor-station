#!/usr/bin/env python3
"""Add-on of the mesh monitor station: shows and tunes an amateur radio on the USB port. It never transmits.

The page asks through one small file in memory. This program checks each wish and hands it to the driver of the radio.
This file knows no radio: each kind of radio, and each version of its language, has a driver in the folder drivers.
What may be said to the radio at all is the list ALLOWED of the driver, and the one way out is Desk.send.
"""
import collections
import contextlib
import fcntl
import importlib.util
import json
import math
import os
import re
import select
import termios
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETTINGS = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station")) / "radio.json"
SERIAL = Path(os.environ.get("MESH_STATION_SERIAL", "/dev/serial/by-id"))
DRIVERS = ("ferrite1",)
RUN = Path(os.environ.get("RUNTIME_DIRECTORY", "/run/mesh-station-radio"))
USB_NAME = re.compile(r"usb-[A-Za-z0-9_.:+-]{1,200}")
LOCATOR = re.compile(r"[A-R]{2}[0-9]{2}[A-X]{2}")
AGAIN_S = 5
TELL_S = 0.4
WISH_S = 5  # an older wish is not carried out any more
PAGES = 50
PLACED = 500  # channels on the map
ROUGH_KM = 5  # how far off a place from a locator can be
SHOWN = 256  # channels of one zone
KEPT = 400  # times that somebody was heard
KEEP_S = 24 * 3600
SHORTEST_S = 0.3
WEAKEST = -130  # dBm, for a receiver that is open and does not say how strong
PAUSE_S = 2  # a shorter gap belongs to the same call


def part(name):
    """A driver, a file beside this one, or a file of the station: on the Raspberry Pi, or in the repository."""
    top = HERE.parent.parent
    file = next(p for p in (HERE / "drivers" / f"{name}.py", HERE / f"{name}.py", top / "current" / f"{name}.py", top / "station" / f"{name}.py") if p.exists())
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plain = part("plain").plain
aprs = part("aprs")


class Activity:
    """When something was heard, and how strong. No sound, only in memory."""

    def __init__(self):
        self.past, self.now = collections.deque(maxlen=KEPT), {}

    def look(self, number, slot, now):
        call = self.now.get(number)
        heard = slot["open"] and not slot["sends"] and not slot["use"]
        if call and (not heard or slot["frequency"] != call["frequency"]):
            del self.now[number]
            call["end"] = now
            if now - call["start"] >= SHORTEST_S:
                self.past.append(call)
            call = None
        if not heard:
            return
        if not call:
            last = next((c for c in reversed(self.past) if c["slot"] == number), None)
            if last and last["frequency"] == slot["frequency"] and now - last["end"] <= PAUSE_S:
                self.past.remove(last)
                call = last
            else:
                call = {"slot": number, "label": slot["label"], "frequency": slot["frequency"], "name": plain(slot["name"], 16), "start": now, "signal": None}
            self.now[number] = call
        if slot["signal"] is not None:
            call["signal"] = max(slot["signal"], call["signal"] if call["signal"] is not None else -math.inf)

    def finish(self, now):
        """The connection is gone, so nobody knows how long a call goes on."""
        for number in list(self.now):
            call = self.now.pop(number)
            self.past.append({**call, "end": now})

    def view(self, now):
        while self.past and now - self.past[0]["end"] > KEEP_S:
            self.past.popleft()
        calls = [*self.past, *({**c, "end": now, "on": True} for c in self.now.values())]
        return [{"receiver": c["slot"], "label": c["label"], "frequency": c["frequency"], "name": c["name"], "ageS": round(now - c["end"], 1), "lastS": round(c["end"] - c["start"], 1),
                 "signal": c["signal"], "on": c.get("on", False)} for c in sorted(calls, key=lambda c: -c["end"])]


class Minute:
    """The signal of each receiver in the last minute, a value for each second: dBm, or None when it was quiet."""

    def __init__(self):
        self.past = {}

    def look(self, number, slot, now):
        second, past = int(now), self.past.setdefault(number, collections.deque(maxlen=60))
        for _ in range(min(60, second - past[-1][0]) if past else 1):
            past.append([second, None])
        if slot["open"] and not slot["sends"]:
            level = slot["signal"] if slot["signal"] is not None else WEAKEST
            past[-1][1] = max(level, past[-1][1] if past[-1][1] is not None else WEAKEST)

    def view(self, number):
        values = [level for _, level in self.past.get(number, ())]
        return [None] * (60 - len(values)) + values


class Refused(Exception):
    """This request is not on the list of the driver."""


class Desk:
    """Between the page and one driver. It knows no protocol: what a driver has to offer is written in DRIVERS.md."""

    def __init__(self, driver, write, tune=True, home=None, here=False):
        self.module, self.write, self.may_tune, self.home, self.here = driver, write, tune, home, here
        self.near = None, []
        self.activity, self.minute, self.resting, self.zone = Activity(), Minute(), False, None
        self.state, self.driver = "unplugged", None

    def send(self, kind, payload, number):
        """The one way to the radio, for every driver. What is not on its list does not get out."""
        allowed = self.module.ALLOWED.get(kind)
        if not allowed or not allowed(payload):
            raise Refused
        data, number = self.module.frame(kind, payload, number)
        self.write(data)
        return number

    def connect(self):
        self.state, self.driver = "silent", self.module.Driver(self.send, self.activity.look, self.home)

    def lost(self, now, state):
        self.activity.finish(now)
        self.minute = Minute()
        self.state, self.driver = state, None

    def turn(self, now):
        """A few times each second."""
        if self.driver and not self.resting:
            self.driver.turn(now)
            for number, one in self.driver.receivers.items():
                self.minute.look(number, one, now)
            if self.driver.state == "lost":
                self.lost(now, "silent")
                self.connect()

    def feed(self, data, now):
        if self.driver and not self.resting:
            self.driver.feed(data, now)

    def wish(self, asked, now):
        """What somebody has tapped. Every part of it is checked here, and once more by the list of the driver."""
        can, do, on = self.driver.can if self.driver else self.module.CAN, asked.get("do"), asked.get("on")
        if do == "rest" and isinstance(on, bool) and can.get("rest"):
            if on != self.resting and self.driver:
                self.lost(now, "silent")
                self.connect()
            self.resting = on
            return
        if do == "zone-list" and (asked.get("zone") is None or whole(asked["zone"], 0, 65535)):
            self.zone = asked.get("zone")
            return
        receiver = asked.get("receiver")
        if not self.may_tune or self.resting or not self.driver or self.driver.state != "ready" or not whole(receiver, 0, 7) or receiver not in self.driver.receivers:
            return
        if not isinstance(do, str) or not can.get(do):
            return
        value = {"step": asked.get("by"), "zone": asked.get("by"), "scan": on, "mute": on, "off": on, "channel": asked.get("channel"), "frequency": asked.get("frequency")}.get(do)
        if {"step": whole(value, -1, 1) and value != 0, "zone": whole(value, -1, 1) and value != 0, "scan": isinstance(value, bool), "mute": isinstance(value, bool), "off": isinstance(value, bool),
                "channel": whole(value, 0, 65535) and value in self.driver.channels, "frequency": any(whole(value, *reach) for reach in can.get("frequency", []))}.get(do):
            self.driver.do(do, receiver, value, now)

    def repeaters(self):
        """The channels with a place, the nearest first. Worked out again only when the radio has moved 100 m or the list has grown."""
        home, places, channels = self.driver.place, self.driver.places, self.driver.channels
        key = round(home[0], 3), round(home[1], 3), len(places), len(channels)
        if self.near[0] != key:
            found = [(number, aprs.steps(home, place)) for number, place in places.items() if number in channels and aprs.sound(place)]
            near = sorted((math.hypot(*at), number, at) for number, at in found if at)[:PLACED]
            self.near = key, [[number, plain(channels[number][2], 16), channels[number][1], *at] for _, number, at in near]
        return self.near[1]

    def view(self, now):
        found = {"state": "resting" if self.resting else self.state, "tune": self.may_tune, "can": self.driver.can if self.driver else self.module.CAN, "heard": self.activity.view(now),
                 "about": "", "radio": {}, "receivers": [], "zones": [], "zone": self.zone, "channels": [], "complete": False, "message": "", "aprs": None, "pages": None, "map": None}
        if self.resting or not self.driver:
            return found
        zones, channels = self.driver.zones, self.driver.channels
        counts = collections.Counter(zone for zone, *_ in channels.values())
        stations = self.driver.stations
        found["aprs"] = None if stations is None else aprs.rows(stations, self.driver.place, now, plain, self.here)
        if self.here and aprs.sound(self.driver.place):
            found["map"] = {"blurKm": ROUGH_KM if self.driver.rough else 0, "channels": self.repeaters()}
        if self.driver.pages is not None:
            found["pages"] = [{"number": page["number"], "text": plain(page["text"], 240), "ageS": max(0, round(now - page["at"]))} for page in self.driver.pages if now - page["at"] < KEEP_S][:PAGES]
        return {**found, "state": self.driver.state, "about": plain(self.driver.about, 16), "radio": self.driver.radio, "complete": self.driver.complete, "message": plain(self.driver.message, 100),
                "receivers": [{**one, "number": number, "name": plain(one["name"], 16), "zoneName": plain(zones.get(one["zone"], ""), 16),
                               "minute": self.minute.view(number)} for number, one in sorted(self.driver.receivers.items())],
                "zones": [[number, plain(name, 16), counts[number]] for number, name in sorted(zones.items()) if counts[number]] + ([[None, "No zone", counts[None]]] if counts[None] else []),
                "channels": [[number, plain(name, 16), frequency] for number, (zone, frequency, name) in sorted(channels.items()) if zone == self.zone][:SHOWN]}


def whole(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def open_port(path, baud=115200):
    """Quiet at once: a terminal echoes at first, and what the radio says must not go back to it."""
    port = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        fcntl.ioctl(port, termios.TIOCEXCL)
        quiet = termios.tcgetattr(port)
        quiet[0] = quiet[1] = quiet[3] = 0
        quiet[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        quiet[4] = quiet[5] = getattr(termios, f"B{baud}")
        quiet[6][termios.VMIN], quiet[6][termios.VTIME] = 1, 0
        termios.tcsetattr(port, termios.TCSAFLUSH, quiet)
        if termios.tcgetattr(port)[3] & (termios.ECHO | termios.ECHONL | termios.ICANON):
            raise OSError("the port does not become quiet")
        with contextlib.suppress(OSError):  # some radios take these two lines as the key of the transmitter
            fcntl.ioctl(port, termios.TIOCMBIC, (termios.TIOCM_DTR | termios.TIOCM_RTS).to_bytes(4, "little"))
        return port
    except BaseException:
        os.close(port)
        raise


def settings():
    try:
        stored = json.loads(SETTINGS.read_text())
        if USB_NAME.fullmatch(stored["device"]):
            if stored["driver"] in DRIVERS:
                locator = stored.get("locator") or ""
                if not locator or LOCATOR.fullmatch(locator):
                    return stored["device"], stored["driver"], stored.get("tune") is True, aprs.centre(locator) if locator else None, stored.get("here") is True
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    raise SystemExit("radio.json is missing or wrong. Run install.sh of the add-on again.")


def tell(view):
    new = RUN / "radio.new"
    new.write_text(json.dumps(view))
    new.replace(RUN / "radio.json")


def wished():
    """The wish of the page, once. It is deleted before anything happens."""
    file = RUN / "ask.json"
    try:
        fresh = time.time() - file.stat().st_mtime < WISH_S
        raw = file.read_bytes()[:4096]
        file.unlink()
        asked = json.loads(raw)
        return asked if fresh and isinstance(asked, dict) else None
    except (OSError, ValueError, RecursionError):
        return None


def main():
    device, driver, tune, home, here = settings()
    driver = part(driver)
    port = None

    def write(data):
        with contextlib.suppress(OSError):  # the reading side notices a pulled cable
            os.write(port, data)

    desk, opened, told = Desk(driver, write, tune, home, here), -math.inf, -math.inf
    while True:
        now = time.monotonic()
        if port is None and now - opened >= AGAIN_S:
            opened = now
            try:
                port = open_port(SERIAL / device, driver.BAUD)
                desk.connect()
            except FileNotFoundError:
                desk.state = "unplugged"
            except (OSError, termios.error):
                desk.state = "failed"
        if asked := wished():
            desk.wish(asked, now)
        if port is not None:
            desk.turn(now)
        if now - told >= TELL_S:
            tell(desk.view(now))
            told = now
        if port is None:
            time.sleep(0.2)
            continue
        if select.select([port], [], [], 0.05)[0]:
            try:
                data = os.read(port, 4096)
            except BlockingIOError:
                continue
            except OSError:
                data = b""
            if data:
                desk.feed(data, time.monotonic())
            else:  # pulled out
                os.close(port)
                port = None
                desk.lost(now, "unplugged")


if __name__ == "__main__":
    main()
