#!/usr/bin/env python3
"""Add-on of the mesh monitor station: shows and tunes an amateur radio on the USB port. It presses no transmit key.

One wish can make the radio send by itself: receiver C for APRS, after a question that says what the radio would send.

The page asks through one small file in memory. This program checks each wish and hands it to the driver of the radio.
This file knows no radio: each kind of radio, and each version of its language, has a driver in a file of its own, radio-NAME.py.
What may be said to the radio at all is the list ALLOWED of the driver, and the one way out is Desk.send.
"""
import base64
import collections
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import math
import os
import re
import select
import signal
import sys
import termios
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ETC = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station"))
NUMBER = sys.argv[1] if __name__ == "__main__" and len(sys.argv) > 1 else ""  # nothing for the first radio, 2 for the second one
SETTINGS = ETC / (f"radio-{int(NUMBER)}.json" if NUMBER else "radio.json")
DRIVERS = ("ferrite1", "rfoundry1")
RUN = Path(os.environ.get("RUNTIME_DIRECTORY", "/run/mesh-station-radio"))
STATE = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/mesh-station-radio"))
LOCATOR = re.compile(r"[A-R]{2}[0-9]{2}[A-X]{2}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,15}")
AGAIN_S = 5
SOON_S = 1  # a radio that is a network adapter leaves the cable again if nobody speaks to it in the first seconds
TELL_S = 0.4
WISH_S = 5  # an older wish is not carried out any more
PAGES = 50
PLACED = 500  # channels on the map
CHOSEN = ETC / "radio-place.json"  # the place that somebody has chosen on the display. admin.py of the station writes it
CHOSEN_S = 5
TRIAL = ETC / "experimental.json"  # what somebody has switched on under Extended functionality. Without this file, nothing
ROUGH_KM = 5  # how far off a place from a locator can be
SHOWN = 256  # channels of one zone
SIGNS = 200  # channels in the picture of the band scope
SAVED = 40  # channels on the frequency of one receiver
KEPT = 400  # times that somebody was heard
KEEP_S = 24 * 3600
SHORTEST_S = 0.3
WEAKEST = -130  # dBm, for a receiver that is open and does not say how strong
FOLLOW_S = 40 * 60  # the longest plan for a satellite
FOLLOW_STEPS = 40
FOLLOW_WIDTH = 50_000  # Hz between its lowest and highest frequency
FOLLOW_MODES = ("FM", "NFM")
SAME_HZ = 100  # closer than this is the same frequency
ARRIVE_S = 3  # so long the state of the radio can still be the old one
TRY_S = 5  # until a step that did not work is sent again
BETWEEN_S = 1.5  # between two requests, because a driver keeps only the newest
PEEK_S = 6  # the page with the band scope says every 2 seconds that it is open
BACK_S = 300  # how long it tries to go back
GO_S = 14  # how long letting go waits for that: time for three tries
NOTE_S = 30
SEEN_S = 3600  # what the radio showed on its GPS pages
GATHER_S = 0.03
AGAIN_SOUND_S = 60  # the sound comes back by itself after the radio was away for a moment, but not more often than this
LOOK_SOUND_S = 2  # how often it looks which outputs there are
KNOWN_S = 5  # so long it waits until the radio says which one it is, if the driver cannot tell that it has answered
FAULT_S = 600  # the same fault stands in the log only so often
PAUSE_S = 2  # a shorter gap belongs to the same call


def part(name):
    """A file beside this one."""
    file = HERE / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plain = part("plain").plain
usb = part("usb")
aprs = part("radio-aprs")
pictures = part("radio-pictures")
sound = part("radio-sound")
afsk = part("radio-afsk")
net = part("radio-net")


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


class Follow:
    """One receiver goes along with a satellite: a list of times and frequencies, and the way back."""

    modes = FOLLOW_MODES
    left = "Somebody has tuned the radio, so it does not follow the satellite any more."
    waits = "The radio follows a satellite. {} has to wait."

    def __init__(self, receiver, name, steps, until, last=None):
        self.receiver, self.name, self.steps, self.until = receiver, name, steps, until  # steps on the clock of `now`
        self.before = last.before if last else None  # where the receiver was, from the first step on
        self.seen, self.asked = (last.seen, last.asked) if last else (None, None)
        self.sent, self.back = -math.inf, None

    def target(self, now):
        """Where the receiver should be now, or None before the first step."""
        if self.back is not None:
            return self.before
        due = [frequency for at, frequency in self.steps if at <= now]
        return ("frequency", due[-1]) if due else None

    def over(self, now):
        return now >= self.steps[-1][0]


class Peek(Follow):
    """One receiver hears a signal that somebody has tapped in the band scope, as long as that page is open. Then it goes back."""

    modes = None  # any
    left = "Somebody has tuned the radio, so it stays there."
    waits = "The receiver goes back to where it was first. Try again in a moment."

    def __init__(self, receiver, now):
        super().__init__(receiver, "", [], 0)
        self.frequency, self.open = None, now + PEEK_S  # no frequency while the scope measures

    def target(self, now):
        return self.before if self.back is not None else ("frequency", self.frequency) if self.frequency else None

    def over(self, now):
        return now >= self.open


def stands(one, place):
    """Is the receiver at this channel or frequency?"""
    if place is None:
        return False
    kind, value = place
    return one["channel"] == value if kind == "channel" else one["channel"] is None and abs(one["frequency"] - value) < SAME_HZ


class Unit:
    """Notices when this cable leads to another radio than before. The number of the radio itself is not kept, only a mark made of it."""

    def __init__(self, folder, alone=lambda: False):
        self.file, self.alone = folder / pictures.UNIT, alone

    def mark(self, unit, salt):
        return hashlib.sha256(salt.encode() + unit).hexdigest()

    def same(self, unit):
        """With a single radio there is nothing to mix up, so a new one is just taken."""
        try:
            stored = json.loads(self.file.read_text())
            if stored["mark"] == self.mark(unit, stored["salt"]):
                return True
            known = isinstance(stored["mark"], str)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            known = False
        if known and not self.alone():
            return False
        self.keep(unit)
        return True

    def keep(self, unit):
        salt = os.urandom(16).hex()
        with contextlib.suppress(OSError):  # a full card. The next start tries again
            new = self.file.with_name("new")
            new.write_text(json.dumps({"salt": salt, "mark": self.mark(unit, salt)}))
            new.replace(self.file)


class Refused(Exception):
    """This request is not on the list of the driver."""


class Desk:
    """Between the page and one driver. It knows no protocol: what a driver has to offer is written in DRIVERS.md."""

    def __init__(self, driver, write, tune=True, home=None, here=False, album=None, unit=None, speaker=None, pace=None):
        self.module, self.write, self.may_tune, self.home, self.here = driver, write, tune, home, here
        self.rough_km = ROUGH_KM
        self.near = None, []
        self.activity, self.minute, self.resting, self.zone = Activity(), Minute(), False, None
        self.state, self.driver = "unplugged", None
        self.follows, self.free, self.leaving, self.note = {}, -math.inf, None, ("", -math.inf)
        self.astray = set()  # receivers that could not go back before the radio was let go
        self.album, self.tried = album or pictures.Album(None), set()
        self.acars = False
        self.speaker, self.pace = speaker, pace or (lambda speed: None)
        self.ear = afsk.Ear()  # for a driver that gets the sound but no list of the APRS stations
        self.listens, self.again, self.resumed, self.looked = False, False, -math.inf, -math.inf  # off at every start, and nothing remembers it
        self.since = -math.inf  # when the radio began to answer
        self.raised = {}  # where the squelch may be one step higher, until somebody has looked: a receiver, or a channel with its level from before
        self.fault, self.faulted = "", -math.inf  # the last one in the log, and when
        self.unit, self.swapped = unit, None  # None: the radio has not said yet which one it is

    def send(self, kind, payload, number):
        """The one way to the radio, for every driver. What is not on its list does not get out."""
        allowed = self.module.ALLOWED.get(kind)
        if not allowed or not allowed(payload):
            raise Refused
        data, number = self.module.frame(kind, payload, number)
        self.write(data)
        return number

    def connect(self):
        self.swapped = None
        self.pace(self.module.BAUD)
        self.state, self.driver = "silent", self.module.Driver(self.send, self.activity.look, self.home)
        self.hear_air()
        if "listen" in self.module.CAN:
            self.driver.play, self.driver.pace = self.speaker.feed if self.speaker else lambda sound: None, self.pace
        if "aprs" in self.module.CAN:
            self.driver.ear = self.ear
        self.driver.wants = lambda key: not self.swapped and bool(self.album.folder) and key not in self.tried and not self.album.has(key)

    def experiment(self, acars):
        """ACARS is off until the owner switches it on. A driver without it has no `hear_air`."""
        self.acars = acars
        self.hear_air()

    def hear_air(self):
        if self.driver and "acars" in self.module.CAN:
            self.driver.hear_air(self.acars and not self.swapped)

    def stand(self, chosen, locator):
        """The place for a radio without a fix."""
        spot, self.rough_km = chosen or (locator, ROUGH_KM)
        if self.home != spot:
            self.home = spot
            if self.driver:
                self.driver.stand(self.home)

    def listen(self, on, now):
        """The sound of the receivers, on this computer. It changes nothing on the radio, so it is there for a radio that is only shown, too."""
        if on and not self.listens and (why := self.speaker.start(self.driver.can["listen"])):
            self.say(why, now)
            return
        if on:
            self.note = "", now
        self.listens = on
        if not on:
            self.speaker.stop()
        if self.driver and "listen" in self.driver.can:
            self.driver.listen(on)

    def attend(self, now):
        """Has the output gone, or the sound of the radio? After a short break of the connection, it goes on by itself."""
        if now - self.looked >= LOOK_SOUND_S:
            self.looked = now
            self.speaker.look()
        if not self.listens:
            return
        if why := self.speaker.trouble():
            self.listen(False, now)
            self.say(why, now)
        elif self.driver.state == "ready" and not self.driver.listens:
            if "listen" in self.driver.can and self.again:
                self.driver.listen(True)
                self.again = False
            else:
                self.listen(False, now)

    def sound_view(self):
        """For the page: is it on, does it really come, and which receiver is it."""
        if not self.speaker or not self.driver or "listen" not in self.driver.can:
            return None
        output = self.speaker.output
        return {"on": self.listens, "comes": self.listens and self.driver.sounds, "hears": self.driver.hears if self.listens else None, "volume": self.speaker.volume, "most": sound.LOUDEST,
                "output": output and output["id"], "outputs": [[one["id"], plain(one["name"], 28)] for one in self.speaker.found]}

    def lost(self, now, state):
        # only a connection that breaks for a moment gets its sound back. Pulled out, let go or changed, it stays quiet until somebody taps
        brief = self.listens and state == "silent" and self.driver and self.driver.state == "lost" and self.driver.fast and now - self.resumed > AGAIN_SOUND_S
        if brief:
            self.resumed, self.again = now, True
        elif self.listens:
            self.listen(False, now)
        self.interrupted(lost=True)
        self.activity.finish(now)
        self.minute = Minute()
        self.state, self.driver = state, None

    def turn(self, now):
        """A few times each second."""
        if self.driver and not self.resting:
            if self.driver.state != "lost":  # by a fault in `feed`
                self.careful(now, self.driver.turn, now)
            for number, one in self.driver.receivers.items():
                self.minute.look(number, one, now)
            self.interrupted()
            self.settled()
            if self.driver.state == "lost":
                self.lost(now, "silent")
                self.connect()
            self.recognise(now)
            if self.speaker:
                self.attend(now)
            if not self.swapped and not self.unsure(now):
                self.along(now)
                self.collect()
        if self.leaving is not None and (not self.follows and not self.holding() or now >= self.leaving):
            self.rest(True, now)

    def holding(self):
        """The driver holds a key of the radio, for the page about the squelch, or its band scope is open."""
        return bool(getattr(self.driver, "hold", None) or getattr(self.driver, "band", None))

    def recognise(self, now):
        """Another radio on this cable: nothing is tuned and stored until somebody says that this is right."""
        if self.unit and self.swapped is None and (unit := getattr(self.driver, "unit", None)):
            self.swapped = not self.unit.same(unit)
            if self.swapped:
                self.follows.clear()
                self.raised.clear()
                self.hear_air()
                if self.listens:
                    self.listen(False, now)

    def unsure(self, now):
        """With several radios, nothing is tuned before this one has answered which it is, also if it has no number to tell.
        A driver that does not say whether the answer has come, by `introduced`, gets some seconds."""
        if not self.driver or self.driver.state != "ready":
            self.since = now
        waits = not self.driver.introduced or self.driver.unit is not None if hasattr(self.driver, "introduced") else now - self.since < KNOWN_S  # a number that `recognise` has not seen yet does not count
        return bool(self.unit) and self.swapped is None and waits and not self.unit.alone()

    def interrupted(self, lost=False):
        """Asks the driver for a squelch that it could not take back. Of the same one, only the first is kept, because it has the level from before."""
        if found := getattr(self.driver, "raised", lambda lost: None)(lost):
            number, level, channel = found
            self.raised.setdefault(("receiver", number) if level is None else ("channel", channel), level)

    def settled(self):
        """Somebody has looked at the squelch that could be one step too high. A level that a channel keeps is seen on any receiver with that channel, and on no other."""
        seen = getattr(self.driver, "squelch", None)
        if self.raised and seen and seen["level"] is not None:
            if not seen["stored"]:  # a channel with a level of its own hides that of the receiver
                self.raised.pop(("receiver", seen["receiver"]), None)
            self.raised.pop(("channel", self.driver.receivers.get(seen["receiver"], {}).get("channel")), None)

    def collect(self):
        """New pictures of the driver go into the album. One that cannot be stored is not read again and again."""
        while found := getattr(self.driver, "pictures", None):
            picture, points = found.popleft()
            self.tried.add(picture["key"])
            self.album.add({**picture, "mode": plain(picture["mode"], 20)}, points, time.time())

    def feed(self, data, now):
        if self.driver and not self.resting:
            self.careful(now, self.driver.feed, data, now)

    def careful(self, now, does, *what):
        """A fault of the driver, or an answer that it did not expect, ends the connection and not the program. The next one begins with nothing of it."""
        try:
            does(*what)
        except Exception as fault:  # only its kind, no words of the radio in the log, and the same one not again and again
            kind = type(fault).__name__
            if kind != self.fault or now - self.faulted >= FAULT_S:
                self.fault, self.faulted = kind, now
                print(f"radio: {kind}", file=sys.stderr, flush=True)
            self.driver.state = "lost"

    def wish(self, asked, now, wall=None):
        """What somebody has tapped. Every part of it is checked here, and once more by the list of the driver."""
        can, do, on = self.driver.can if self.driver else self.module.CAN, asked.get("do"), asked.get("on")
        if do == "rest" and isinstance(on, bool) and can.get("rest"):
            if on and self.leaving is not None and now < self.leaving and self.driver and self.driver.state == "ready":
                return  # it is just going back, and a second tap must not cut that short
            self.leaving = None
            if on:
                self.home_all()
                if getattr(self.driver, "hold", None):
                    self.driver.leave_squelch(now)
                if getattr(self.driver, "band", None):
                    self.driver.leave_scope(now)
            if on and (self.holding() or any(plan.back is not None for plan in self.follows.values())) and self.driver and self.driver.state == "ready":
                self.leaving = now + GO_S  # first back to where the receiver was: the transmit key works again afterwards
                self.say("The receiver goes back to where it was first. One moment.", now)
            else:
                self.rest(on, now)
            return
        if do == "zone-list" and (asked.get("zone") is None or whole(asked["zone"], 0, 65535)):
            self.zone = asked.get("zone")
            return
        if do == "picture-delete" and whole(asked.get("id"), 1, 999_999):
            self.album.drop(asked["id"])
            return
        if do == "keep" and self.swapped and self.driver and self.driver.state == "ready":
            self.unit.keep(self.driver.unit)
            self.swapped = False
            self.hear_air()
            return
        if self.swapped:
            return
        if do in ("listen", "volume", "output"):
            self.hear(do, asked, now)
            return
        if do == "display":  # it only looks, so it is there for a radio that is only shown, too
            if on is True and can.get("display") and not self.resting and self.driver and self.driver.state == "ready":
                self.driver.watch(now)
            return
        receiver = asked.get("receiver")
        if do == "follow" and asked.get("steps") == [] and whole(receiver, 0, 7) and receiver in self.follows:
            self.home_all()  # also while the radio is away for a moment
            return
        if not self.may_tune or self.resting or not self.driver or self.driver.state != "ready" or not whole(receiver, 0, 7) or receiver not in self.driver.receivers:
            return
        if self.unsure(now):
            self.say("The radio has not said yet which one it is. Try again in a moment.", now)
            return
        if do == "follow":
            self.follow(receiver, asked.get("name"), asked.get("steps"), now, time.time() if wall is None else wall)
            return
        if do in ("use", "uses"):
            if (uses := can.get("use")) and receiver == uses["receiver"]:
                self.use(uses, do, asked, now)
            return
        if do == "dry":
            if can.get("dry") and on is True:  # there is no way to switch it off from here
                self.driver.dry_on(now)
            return
        if do == "on-aprs":
            if can.get("onAprs") and on is True:  # to this one frequency, and there is no way back from here
                self.driver.aprs_on(now)
            return
        if do == "open":
            self.open(can, receiver, asked.get("page"), now)
            return
        if do == "squelch":
            self.squelch(can, receiver, asked, now)
            return
        if do == "scope":
            self.scope(can.get("scope"), asked, now)
            return
        if not isinstance(do, str) or not can.get(do):
            return
        if do == "channel" and whole(asked.get("channel"), 0, 65535) and asked["channel"] not in self.driver.channels:
            self.say("The radio has no such channel." if self.driver.complete else "The channels are still being read. Try again in a moment.", now)
            return
        value = {"step": asked.get("by"), "zone": asked.get("by"), "scan": on, "mute": on, "off": on, "channel": asked.get("channel"), "frequency": asked.get("frequency"), "mode": asked.get("mode")}.get(do)
        reaches = can.get("frequency", [])
        if {"step": whole(value, -1, 1) and value != 0, "zone": whole(value, -1, 1) and value != 0, "scan": isinstance(value, bool), "mute": isinstance(value, bool), "off": isinstance(value, bool),
                "channel": whole(value, 0, 65535) and value in self.driver.channels, "frequency": any(whole(value, *reach) for reach in reaches),
                "mode": value in [name for name, _ in can.get("mode", [])] and any(whole(self.driver.receivers[receiver]["frequency"], *reach) for reach in reaches)}.get(do):
            if do != "mute":  # whoever tunes it has it: no way back
                self.follows.pop(receiver, None)
            self.free = now + BETWEEN_S
            self.driver.do(do, receiver, value, now)

    def hear(self, do, asked, now):
        """Listening, how loud, and where."""
        if not self.speaker or self.resting or not self.driver or self.driver.state != "ready" or "listen" not in self.driver.can:
            return
        if do == "listen" and isinstance(asked.get("on"), bool):
            self.listen(asked["on"], now)
        elif do == "volume" and whole(asked.get("to"), 0, sound.LOUDEST):
            self.speaker.louder(asked["to"])
        elif do == "output" and asked.get("to") in [one["id"] for one in self.speaker.found]:
            self.speaker.choose(asked["to"])
            if self.listens and (why := self.speaker.start(self.driver.can["listen"])):
                self.listen(False, now)
                self.say(why, now)

    def use(self, uses, do, asked, now):
        """What a receiver is used for. `uses` only looks. One after which the radio may transmit by itself needs a yes to the question of the page, and the PIN."""
        name = asked.get("use")
        if do == "uses":
            self.driver.look_uses()
        elif (pager := asked.get("pager")) is not None and (name != "Pager" or not any(whole(pager, *reach) for reach in uses.get("pagerFrom", []))):
            return
        elif isinstance(name, str) and name in uses["as"] and (name not in uses["asks"] or asked.get("sure") is True and asked.get("behind_pin") is True):
            known, shown = self.driver.uses, asked.get("shown")  # the yes is for what the page has shown, and the station can have asked the radio again since
            if name in uses["asks"] and known and not (isinstance(shown, dict) and all(key in shown and shown[key] == known.get(key) for key in ("sends", "off", "power"))):
                self.say("The APRS settings of the radio have changed. Look at them again.", now)
                return
            self.follows.pop(uses["receiver"], None)
            self.free = now + BETWEEN_S
            self.driver.use(name, now, **({"pager": pager} if pager else {}))

    def open(self, can, receiver, page, now):
        """A page of the radio itself, or its first one again. The driver knows which keys that takes."""
        if not isinstance(page, str) or page not in can.get("opens", []) or page == "ACARS" and not self.acars:
            return
        if self.follows:
            self.wait("That page", now)
        else:
            self.driver.open(page, receiver, now)

    def squelch(self, can, receiver, asked, now):
        """The page about the squelch says every 2 seconds that it is open. `level` is there when somebody has tapped one."""
        level, one = asked.get("level"), self.driver.receivers[receiver]
        if not can.get("squelch") or not isinstance(asked.get("on"), bool):
            return
        if not asked["on"]:
            self.driver.leave_squelch(now)
        elif self.follows:
            self.wait("The squelch", now)
        elif not (one["off"] or one["scans"]) and (level is None or whole(level, 0, can["squelch"] - 1)):
            self.driver.hold_squelch(receiver, level, now)

    def wait(self, what, now):
        self.say(next(iter(self.follows.values())).waits.format(what), now)

    def scope(self, can, asked, now):
        """The page with the band scope says every 2 seconds that it is open. When somebody has tapped, there are `centre` and `step`, both in Hz, to measure,
        or `hear`, a frequency. To hear it, the scope ends, because the radio cannot do both, and the receiver is tuned until the scope goes on or the page closes."""
        centre, step, hear, receiver = asked.get("centre"), asked.get("step"), asked.get("hear"), asked["receiver"]
        if not can or not isinstance(asked.get("on"), bool):
            return
        peek = next((plan for plan in self.follows.values() if isinstance(plan, Peek)), None)
        if not asked["on"]:
            self.driver.leave_scope(now)
            if peek:
                self.home_all()
        elif self.follows and not peek:
            self.wait("The scope", now)
        elif self.leaving is not None:
            return
        elif peek and peek.receiver != receiver:
            self.home_all()
            self.wait("", now)
        else:
            if peek:
                peek.open, peek.back = now + PEEK_S, None
            if hear is not None:
                self.peek(peek, receiver, hear, now)
            elif centre is None and step is None:
                self.driver.hold_scope(None, now)
            elif step in can["steps"] and whole(step, 1, 10 ** 6) and any(whole(centre, *reach) for reach in can["frequency"]):
                if peek:
                    peek.frequency = None
                self.driver.hold_scope((centre, step), now)

    def peek(self, peek, receiver, hear, now):
        if not any(whole(hear, *reach) for reach in self.driver.can.get("frequency") or []):
            return
        if why := self.busy(self.driver.receivers[receiver]):
            self.say(why, now)
            return
        if not peek:
            peek = self.follows[receiver] = Peek(receiver, now)
        if peek.frequency != hear:
            peek.frequency, self.note = hear, ("", now)
        self.driver.leave_scope(now)  # also when the receiver is there already

    def signs(self, scope):
        """The channels in the picture of the band scope, by their frequency. Of two with the same one, the first counts."""
        if not scope.get("bars") or scope.get("centre") is None:
            return []
        half, found = scope["step"] * scope["bars"] / 2, {}
        for _, (_, frequency, name) in sorted(self.driver.channels.items()):
            if abs(frequency - scope["centre"]) <= half and (name := plain(name, 16)):
                found.setdefault(frequency, name)
        return [list(one) for one in sorted(found.items())[:SIGNS]]

    def saved(self, number, one):
        """The channels on the frequency of a receiver that is tuned by frequency: how many, and the first ones. The same mode counts most, then the nearest.
        None while the list is not complete, because a better one can still come."""
        if one["channel"] is not None or one["use"] or one["scans"] or number in self.follows or not self.driver.complete:
            return None
        ways, places, home, found = getattr(self.driver, "ways", {}), self.driver.places, self.driver.place, {}
        for channel, (zone, frequency, name) in self.driver.channels.items():
            hears, sends, tone, mode = ways.get(channel, (frequency, None, "", ""))
            if abs(hears - one["frequency"]) >= SAME_HZ:
                continue
            at = aprs.sound(home) and aprs.sound(places.get(channel)) and aprs.steps(home, places[channel])
            rank = bool(mode) and mode != one["mode"], math.hypot(*at) if at else math.inf, channel
            same = name, sends, tone, mode  # one that stands in several zones counts once
            if same not in found or rank < found[same][0]:
                found[same] = rank, [channel, plain(name, 16), plain(self.driver.zones.get(zone, ""), 16), mode, sends, tone]
        return {"count": len(found), "channels": [row for _, row in sorted(found.values())[:SAVED]]} if found else None

    def rest(self, on, now):
        if on != self.resting and self.driver:
            self.lost(now, "silent")
            self.connect()
        self.astray = self.astray | {plan.receiver for plan in self.follows.values() if plan.asked is not None} if on else set()
        if on:
            self.follows.clear()
        self.resting, self.leaving = on, None
        self.note = "", now

    def say(self, text, now):
        self.note = text, now + NOTE_S

    def home_all(self, but=None):
        """Ends every plan. A receiver that has been tuned goes back, a plan that has not begun is just gone."""
        for receiver, plan in list(self.follows.items()):
            if receiver == but:
                continue
            if plan.before is None:
                del self.follows[receiver]
            elif plan.back is None:
                plan.back = math.inf  # the time to give up, set with the first try

    def follow(self, receiver, name, steps, now, wall):
        """A plan for a satellite that passes. The page may be closed afterwards. Only listening: it is tuning, a few times."""
        reaches = self.driver.can.get("frequency") or []
        if not isinstance(name, str) or not plain(name, 24) or not isinstance(steps, list) or not 2 <= len(steps) <= FOLLOW_STEPS or self.leaving is not None:
            return
        if not all(isinstance(step, list) and len(step) == 2 and whole(step[0], wall - FOLLOW_S, wall + FOLLOW_S) and whole(step[1], 0, 10 ** 11) for step in steps):
            return
        times, frequencies = [step[0] for step in steps], [step[1] for step in steps[:-1]]
        if steps[-1][1] != 0 or times[-1] <= wall or any(b <= a for a, b in zip(times, times[1:], strict=False)) or max(frequencies) - min(frequencies) > FOLLOW_WIDTH:
            return
        if not all(any(low <= frequency <= high for low, high in reaches) for frequency in frequencies):
            return
        if why := self.busy(self.driver.receivers[receiver]):
            self.say(why, now)
            return
        self.home_all(but=receiver)
        self.follows[receiver] = Follow(receiver, plain(name, 24), [(now + at - wall, frequency) for at, frequency in steps], times[-1], self.follows.get(receiver))
        self.note = "", now

    @staticmethod
    def busy(one):
        return "This receiver is used for something else." if one["locked"] else "This receiver is off." if one["off"] else "Stop the scan of this receiver first." if one["scans"] else ""

    def along(self, now):
        """Each plan: is its receiver where it should be? If not, one request, and again after some seconds."""
        for receiver, plan in list(self.follows.items()):
            if plan.back is None and plan.over(now):
                if plan.before is None:
                    del self.follows[receiver]
                    continue
                plan.back = math.inf
            if plan.back is not None and now > plan.back:
                del self.follows[receiver]
                self.say("The receiver could not go back to where it was.", now)
                continue
            if self.driver.state == "ready" and receiver in self.driver.receivers:
                self.guide(plan, self.driver.receivers[receiver], now)

    def guide(self, plan, one, now):
        target = plan.target(now)
        if target is None:
            return
        if why := self.busy(one):
            del self.follows[plan.receiver]
            if self.leaving is not None and plan.asked is not None and not stands(one, plan.before):
                self.astray.add(plan.receiver)
            self.say(why, now)
            return
        if plan.before is None:
            plan.before = plan.seen = ("frequency", one["frequency"]) if one["channel"] is None else ("channel", one["channel"])
        if plan.back is not None and plan.asked not in (None, target) and now - plan.sent < ARRIVE_S:
            return  # the last step can still be on its way, although the receiver has not moved yet
        if stands(one, target):
            plan.seen = target
            if plan.back is not None:
                del self.follows[plan.receiver]
            elif plan.modes and one["mode"] not in plan.modes:  # only now it is sure: a radio can change the mode with the band
                plan.back = math.inf
                self.say("The receiver is not on FM there. Set FM on the radio for this band first.", now)
            return
        if now - plan.sent < ARRIVE_S:
            return
        if not stands(one, plan.seen) and not stands(one, plan.asked):
            del self.follows[plan.receiver]
            self.say(plan.left, now)
            return
        if now >= self.free and (plan.asked != target or now - plan.sent >= TRY_S):
            plan.asked, plan.sent, self.free = target, now, now + BETWEEN_S
            if plan.back == math.inf:
                plan.back = now + BACK_S
            self.driver.do(*target[:1], plan.receiver, target[1], now)

    def repeaters(self):
        """The channels with a place, the nearest first. Worked out again only when the radio has moved 100 m or the list has grown."""
        home, places, channels = self.driver.place, self.driver.places, self.driver.channels
        key = round(home[0], 3), round(home[1], 3), len(places), len(channels)
        if self.near[0] != key:
            found = [(number, aprs.steps(home, place)) for number, place in places.items() if number in channels and aprs.sound(place)]
            near = sorted((math.hypot(*at), number, at) for number, at in found if at)[:PLACED]
            self.near = key, [[number, plain(channels[number][2], 16), channels[number][1], *at] for _, number, at in near]
        return self.near[1]

    def caller_view(self, now):
        """Who called last on DMR. The names were sent by somebody over the air, or come from a list in the radio."""
        one = getattr(self.driver, "caller", None)
        if not one or now - one["at"] > KEEP_S:
            return None
        return {"id": one["id"], "name": plain(one["name"], 32), "to": one["to"], "group": one["group"], "toName": plain(one["toName"], 16), "on": one["on"], "signal": one["signal"],
                "ageS": 0 if one["on"] else max(0, round(now - one["at"]))}

    def display_view(self, now):
        """What the radio shows, in memory only: 16 colours and half a byte for each point."""
        one = self.driver.display
        return one and {"width": one["width"], "height": one["height"], "palette": one["palette"], "points": base64.b64encode(one["points"]).decode(), "ageS": max(0, round(now - one["at"]))}

    def view(self, now):
        can = self.driver.can if self.driver else self.module.CAN
        plan = next((plan for plan in self.follows.values() if plan.back is None and not isinstance(plan, Peek)), None)
        peek = next((plan for plan in self.follows.values() if plan.back is None and isinstance(plan, Peek) and plan.frequency), None)
        found = {"state": "resting" if self.resting else self.state, "tune": self.may_tune, "can": {**can, "follow": self.may_tune and bool(can.get("frequency"))}, "heard": self.activity.view(now),
                 "about": "", "radio": {}, "receivers": [], "zones": [], "zone": self.zone, "channels": [], "complete": False, "message": "", "aprs": None, "messages": None, "pages": None, "map": None,
                 "pictures": self.album.view(), "receiving": False, "acars": None, "uses": None, "squelch": None, "scope": None, "page": None, "opening": False, "sound": None,
                 "caller": None, "display": None, "warning": "",
                 "hears": {"receiver": peek.receiver, "frequency": peek.frequency} if peek else None,
                 "follows": {"receiver": plan.receiver, "name": plan.name, "until": plan.until} if plan else None}
        if self.resting and self.astray:
            names = " and ".join(chr(65 + number) for number in sorted(self.astray))
            return {**found, "message": f"Look at the radio before you send: {names} may still be on another frequency."}
        if self.resting or not self.driver:
            return found
        if self.swapped and self.driver.state == "ready":
            return {**found, "state": "swapped"}
        zones, channels = self.driver.zones, self.driver.channels
        counts = collections.Counter(zone for zone, *_ in channels.values())
        stations = self.driver.stations
        found["aprs"] = None if stations is None else aprs.rows(stations, self.driver.place, now, plain, self.here)
        found["messages"] = None if self.driver.messages is None else aprs.letters(self.driver.messages, now, plain)
        if self.here and aprs.sound(self.driver.place):
            found["map"] = {"blurKm": self.rough_km if self.driver.rough else 0, "channels": self.repeaters()}
        if self.driver.pages is not None:
            fresh = [page for page in self.driver.pages if now - page["at"] < KEEP_S]
            found["pages"] = [{"number": page["number"], "text": plain(page["text"], 240), "ageS": max(0, round(now - page["at"]))} for page in fresh[:PAGES]]
            found["pagesGoOn"] = len(fresh) > PAGES or getattr(self.driver, "pages_go_on", False) and len(fresh) == len(self.driver.pages)  # there can be older ones of today
        if self.acars and "acars" in can:
            found["acars"] = aprs.air(self.driver.air, now, plain)
        if self.may_tune and can.get("use"):
            found["uses"] = self.driver.uses
        if self.may_tune and can.get("squelch"):
            found["squelch"] = self.driver.squelch and {**self.driver.squelch, "why": plain(self.driver.squelch["why"], 100)}
        if self.may_tune and can.get("scope"):
            found["scope"] = self.driver.scope and {**self.driver.scope, "why": plain(self.driver.scope["why"], 100), "names": self.signs(self.driver.scope)}
        found["sound"] = self.sound_view()
        if can.get("opens"):
            found["page"], found["opening"] = self.driver.page, bool(self.driver.way)
        if can.get("display"):
            found["display"] = self.display_view(now)
        found["caller"], found["warning"] = self.caller_view(now), plain(getattr(self.driver, "warning", ""), 120)
        message = self.driver.message or (self.note[0] if now < self.note[1] else "")
        if self.raised and not message and self.driver.state == "ready":
            (what, number), level = next(iter(self.raised.items()))
            name = plain(channels[number][2], 16) if what == "channel" and number in channels else ""
            message = "Squelch was interrupted. Look at the squelch of " + (
                f"{chr(65 + number)}, it may be a step higher." if what == "receiver" else f"channel {number + 1}{f' ({name})' if name else ''}: it was {level}.")
        along = getattr(self.driver, "on_air", lambda number, now: None)
        return {**found, "state": self.driver.state, "about": plain(self.driver.about, 16),
                "radio": {**self.driver.radio, "saves": getattr(self.driver, "saves", False), "weak": getattr(self.driver, "weak", bool)(), "saver": getattr(self.driver, "saver", None) or None},
                "complete": self.driver.complete, "message": plain(message, 100),
                "receiving": "pictures" in self.driver.can and self.driver.receiving(now),
                "receivers": [{**one, "number": number, "name": plain(one["name"], 16), "zoneName": plain(zones.get(one["zone"], ""), 16), "saved": self.saved(number, one),
                               "minute": self.minute.view(number), "air": (air := along(number, now)) and {**air, "text": plain(air["text"], 64)}} for number, one in sorted(self.driver.receivers.items())],
                "zones": [[number, plain(name, 16), counts[number]] for number, name in sorted(zones.items()) if counts[number]] + ([[None, "No zone", counts[None]]] if counts[None] else []),
                "channels": [[number, plain(name, 16), frequency] for number, (zone, frequency, name) in sorted(channels.items()) if zone == self.zone][:SHOWN]}


def whole(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def usb_itself(path):
    """Whether the device speaks USB itself. An adapter with a serial cable behind it is a ttyUSB, and there the two control lines can be the key of the transmitter."""
    return os.path.basename(os.path.realpath(path)).startswith("ttyACM")


def lines_down(port):
    """Some radios take these two lines as the key of the transmitter, and Linux raises them when a port is opened."""
    with contextlib.suppress(OSError):
        fcntl.ioctl(port, termios.TIOCMBIC, (termios.TIOCM_DTR | termios.TIOCM_RTS).to_bytes(4, "little"))


def lines_up(port):
    with contextlib.suppress(OSError):
        fcntl.ioctl(port, termios.TIOCMBIS, (termios.TIOCM_DTR | termios.TIOCM_RTS).to_bytes(4, "little"))


def open_port(path, baud=115200, lines=False):
    """Quiet at once: a terminal echoes at first, and what the radio says must not go back to it. `lines`: this driver needs the two control lines raised."""
    lines = lines and usb_itself(path)
    port = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        fcntl.ioctl(port, termios.TIOCEXCL)
        if not lines:
            lines_down(port)
        quiet = termios.tcgetattr(port)
        quiet[0] = quiet[1] = quiet[3] = 0
        quiet[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        quiet[4] = quiet[5] = getattr(termios, f"B{baud}")
        quiet[6][termios.VMIN], quiet[6][termios.VTIME] = 1, 0
        termios.tcsetattr(port, termios.TCSAFLUSH, quiet)
        if termios.tcgetattr(port)[3] & (termios.ECHO | termios.ECHONL | termios.ICANON):
            raise OSError("the port does not become quiet")
        (lines_up if lines else lines_down)(port)  # the new settings of the port can have changed them
        return port
    except BaseException:
        os.close(port)
        raise


def set_speed(port, baud):
    """What is still on its way out leaves at the old speed."""
    now = termios.tcgetattr(port)
    now[4] = now[5] = getattr(termios, f"B{baud}")
    termios.tcsetattr(port, termios.TCSADRAIN, now)


def called(name):
    """The name that stands at the top of the display."""
    return name if isinstance(name, str) and NAME.fullmatch(name) else f"Radio {NUMBER}".strip()


def alone():
    return len(list(ETC.glob("radio-[2-9].json"))) + (ETC / "radio.json").exists() < 2


def settings():
    try:
        stored = json.loads(SETTINGS.read_text())
        if usb.right(stored["device"]):
            if stored["driver"] in DRIVERS:
                locator = stored.get("locator") or ""
                if not locator or LOCATOR.fullmatch(locator):
                    return stored["device"], stored["driver"], stored.get("tune") is True, aprs.centre(locator) if locator else None, stored.get("here") is True, called(stored.get("name"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    raise SystemExit(f"{SETTINGS.name} is missing or wrong. Remove the radio and add it again.")


def chosen_place():
    """What somebody has chosen in the settings of the map, and how many km it can be off, or None. It is better than the locator of the installation, and the GPS is better than both."""
    try:
        told = json.loads(CHOSEN.read_text())
        spot = float(told["lat"]), float(told["lon"])
        return (spot, max(0, min(ROUGH_KM, float(told.get("blurKm", 0))))) if aprs.sound(spot) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def wants_acars():
    try:
        return json.loads(TRIAL.read_text())["acars"] is True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def tell_place(driver, told):
    """The place of the radio, for the street map of the station. In memory only, and not for the page. Returns what the file says."""
    known = driver and aprs.sound(driver.place)
    now = {"lat": round(driver.place[0], 3), "lon": round(driver.place[1], 3), "fixed": not driver.rough} if known else told
    if now != told:
        try:
            new = RUN / "place.new"
            new.write_text(json.dumps(now))
            new.replace(RUN / "place.json")
        except OSError:
            return told
    return now


def tell(view, name="radio"):
    with contextlib.suppress(OSError):  # no room. The next look tries again, and the page counts how old the numbers are
        new = RUN / f"{name}.new"
        new.write_text(json.dumps(view))
        new.replace(RUN / f"{name}.json")


def position(desk, now):
    """For the page GPS and the one about the middle of the map: does the radio answer, what does its GPS do, and which place does it tell, to 10 m.
    What the radio shows on its own GPS pages is in it, too, for an hour, each with its age.
    A place that it has only been told is left out."""
    driver, module = desk.driver, desk.module
    state = "resting" if desk.resting else driver.state if driver and desk.state == "silent" else desk.state
    found = {"state": state, "answeredS": None, "gps": None, "lat": None, "lon": None, "locator": "", "detail": None, "sky": None,
             "help": module.CAN.get("help", ""), "hint": module.CAN.get("gps", ""), "screen": module.CAN.get("screen", [])}
    if state != "ready":
        return found
    gps, answered = getattr(driver, "gps", None), getattr(driver, "answered", None)
    if answered is not None:
        found["answeredS"] = max(0, round(now - answered))
    if gps:
        found["gps"] = {"state": gps["state"], "used": gps["used"], "fix": gps["fix"], "from": gps["from"], "ageS": None if gps["at"] is None else max(0, round(now - gps["at"]))}
        if gps["from"] in ("gps", "stored") and aprs.sound(driver.place):
            found["lat"], found["lon"] = (round(degrees, 4) for degrees in driver.place)
            found["locator"] = aprs.square(driver.place)
    for name in ("detail", "sky"):
        one = getattr(driver, name, None)
        if one and now - one["at"] < SEEN_S:
            found[name] = {**{key: value for key, value in one.items() if key != "at"}, "ageS": round(now - one["at"])}
    return found


def wished():
    """The wish of the page, once. It is deleted before anything happens. What admin.py has let through after the PIN comes in a file of its own."""
    for file, behind_pin in ((RUN / "allowed.json", True), (RUN / "ask.json", False)):
        taken = file.with_suffix(".taken")
        try:
            file.replace(taken)  # first out of the way, or a wish that comes right now would be deleted unread
            about = taken.lstat()
            raw = taken.read_bytes()[:4096]
            taken.unlink()
            asked = json.loads(raw)
        except (OSError, ValueError, RecursionError):
            continue
        if time.time() - about.st_mtime < WISH_S and isinstance(asked, dict) and (not behind_pin or about.st_uid == Path(__file__).stat().st_uid):  # root, like this program
            return {**asked, "behind_pin": behind_pin}
    return None


def main():
    device, driver, tune, home, here, name = settings()
    driver = part(f"radio-{driver}")
    port = None

    def write(data):
        with contextlib.suppress(OSError):  # the reading side notices a pulled cable
            port.write(data) if isinstance(port, net.Wire) else os.write(port, data)

    def pace(speed):
        if isinstance(port, net.Wire):
            port.fresh()  # a new conversation, so nothing of the old one stays open
            return
        with contextlib.suppress(OSError, termios.error):
            set_speed(port, speed)

    looked, place = -math.inf, None
    desk, opened, told = Desk(driver, write, tune, home, here, pictures.Album(STATE), Unit(STATE, alone), sound.Speaker(STATE), pace), -math.inf, -math.inf
    ends = []  # systemd stops this program, for example for an update: first back to where the receivers were, and no key stays held
    signal.signal(signal.SIGTERM, lambda *_: ends.append(time.monotonic() + GO_S + 2))
    while True:
        now = time.monotonic()
        if ends and (port is None or desk.resting or now > ends[0] or not driver.CAN.get("rest")):  # without "rest", nothing is there to bring back
            return
        if ends and desk.leaving is None:
            desk.wish({"do": "rest", "on": True}, now)
        if now - looked >= CHOSEN_S:
            looked = now
            desk.stand(chosen_place(), home)
            desk.experiment(wants_acars())
            desk.album.again()
            place = tell_place(desk.driver, place) if here else None
        if port is None and now - opened >= (SOON_S if hasattr(driver, "Net") else AGAIN_S):
            opened = now
            try:
                if os.path.exists(usb.path(device)) and (wrong := usb.trouble(device)):  # not a word to a device that may be something else
                    desk.state = f"usb-{wrong}"
                elif hasattr(driver, "Net") and not os.path.exists(usb.path(device)) and (address := net.there()):  # the same radio, as a network adapter
                    port, desk.module = net.Wire(address), driver.Net
                    desk.connect()
                else:
                    desk.module = driver
                    port = open_port(usb.path(device), driver.BAUD, getattr(driver, "LINES", False))
                    desk.connect()
            except FileNotFoundError:
                desk.state = "unplugged"
            except (OSError, termios.error):
                desk.state = "failed"
        if (asked := wished()) and not ends:  # whoever taps now must not bring it out of the way back
            desk.wish(asked, now)
        if port is not None:
            desk.turn(now)
        if now - told >= TELL_S:
            tell({**desk.view(now), "name": name})
            tell(position(desk, now), "gps")
            told = now
        if port is None:
            time.sleep(0.2)
            continue
        if isinstance(port, net.Wire):
            if getattr(desk.driver, "sounds", False):  # it comes in many small pieces, and one look at several of them is enough
                time.sleep(GATHER_S)
            for piece in port.read(0.05):
                desk.feed(piece, time.monotonic())
            if not net.there():  # pulled out, or switched off
                port.fresh()
                port = None
                desk.lost(now, "unplugged")
            continue
        if select.select([port], [], [], 0.05)[0]:
            if desk.listens:  # sound comes in hundreds of small pieces a second, and one look at several of them is enough
                time.sleep(GATHER_S)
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
