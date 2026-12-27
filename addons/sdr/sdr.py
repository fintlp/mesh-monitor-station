#!/usr/bin/env python3
"""Add-on of the mesh monitor station: the pages of the radio amateurs' network DAPNET, received with an RTL-SDR stick.

Two programs from Debian do the radio work, each as a process of its own: rtl_fm reads the stick, multimon-ng finds the pages.
The sound passes through here. A cheap stick is some 10 kHz beside its frequency, and that shows as a sound that is not in the
middle. This program moves it there, measures how far off the stick is, and tunes it right.
It can only receive, only on the frequencies in CHANNELS, and it stores no page.
"""
import array
import collections
import contextlib
import importlib.util
import json
import operator
import os
import re
import select
import statistics
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETTINGS = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station")) / "sdr.json"
RUN = Path(os.environ.get("RUNTIME_DIRECTORY", "/run/mesh-station-sdr"))
STATE = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/mesh-station-sdr"))
CHANNELS = (438_025_000, 439_987_500)  # DAPNET in Austria, and in most other countries. Nothing else can be chosen
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,15}")
RATE = 22050  # samples a second, what multimon-ng wants
BLOCK = RATE // 10  # samples
PI = 16384  # a sample of rtl_fm for the largest frequency that it can hear beside the middle, half of its width
NARROW, WIDE = RATE, RATE * 4  # Hz. Wide finds a stick that is up to 35 kHz off, narrow hears weaker stations
HISS = {NARROW: 7500, WIDE: 4000}  # how much the samples jump: noise alone gives 11000 and 5300, a station that can be read stays below this
MIDDLE = 16000  # so that no sample gets too big when it is moved
FURTHEST = 60_000  # Hz, a stick is not further off
MOVED = 1500  # Hz beside the middle, then it is tuned again
MOVE_S = 300
AGAIN_S = 10
SILENT_S = 10  # the stick sends all the time, also when no station does
TELL_S = 0.5
WISH_S = 5
PAGES = 50
KEEP_S = 24 * 3600
TWICE_S = 120  # several transmitters send the same page one after the other
LONGEST = 4000  # bytes of one line
PAGE = re.compile(r"POCSAG1200: Address: +(\d{1,7}) +Function: [0-3] +Alpha: +(.*)", re.S)
SIGN = re.compile(r"<[A-Z0-9]{2,3}>")  # how multimon-ng writes a control sign


def part(name):
    """A file of the station: on the Raspberry Pi, or in the repository."""
    top = HERE.parent.parent
    file = next(p for p in (top / "current" / f"{name}.py", top / "station" / f"{name}.py") if p.exists())
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plain = part("plain").plain


class Ear:
    """Listens to the sound, a tenth of a second at a time: is there a station, and how far beside the middle?"""

    def __init__(self, width):
        self.width, self.hears, self.last = width, False, collections.deque(maxlen=15)
        self.beside = None  # Hz, of this transmission or the last one

    def turn(self, raw):
        """Gives the sound back with the station in its middle."""
        sound = array.array("h", raw)
        jumps = sum(map(abs, map(operator.sub, sound[1:], sound))) / max(1, len(sound) - 1)
        hears = jumps < HISS[self.width]
        if hears and not self.hears:
            self.last.clear()
        self.hears = hears
        if not hears:
            return raw
        self.last.append(sum(sound) / len(sound))
        middle = round(statistics.median(self.last))
        self.beside = middle / PI * self.width / 2
        middle = max(-MIDDLE, min(MIDDLE, middle))
        return array.array("h", [one - middle for one in sound]).tobytes()


class Pages:
    """The last pages, newest first, only in memory."""

    def __init__(self):
        self.all = collections.deque(maxlen=PAGES)

    def read(self, line, now):
        """One line of multimon-ng. True if it was a page."""
        found = PAGE.fullmatch(line)
        if not found:
            return False
        number, text = int(found[1]), plain(SIGN.sub(" ", found[2]), 240)
        if text and not any(one["number"] == number and one["text"] == text and now - one["at"] < TWICE_S for one in self.all):
            self.all.appendleft({"number": number, "text": text, "at": now})
        return True

    def view(self, now):
        return [{"number": one["number"], "text": one["text"], "ageS": round(now - one["at"])} for one in self.all if now - one["at"] < KEEP_S]


class Stick:
    """One run of the two programs. The words for rtl_fm are made here and nowhere else."""

    def __init__(self, frequency, width):
        self.errors = open(RUN / "rtl_fm.log", "w+b")  # noqa: SIM115
        self.radio = self.reader = None
        try:
            less = ["-r", str(RATE)] if width != RATE else []
            self.radio = subprocess.Popen(["rtl_fm", "-M", "fm", "-f", str(frequency), "-s", str(width), *less, "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=self.errors)
            self.reader = subprocess.Popen(["multimon-ng", "-q", "-t", "raw", "-a", "POCSAG1200", "-f", "alpha", "-e", "-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            os.set_blocking(self.radio.stdout.fileno(), False)
            os.set_blocking(self.reader.stdout.fileno(), False)
        except BaseException:
            self.close()
            raise
        self.sound, self.lines = bytearray(), b""

    def listen(self, wait):
        """The next blocks of sound. None when a program has ended."""
        ready, _, _ = select.select([self.radio.stdout], [], [], wait)
        if ready:
            new = os.read(self.radio.stdout.fileno(), 65536)
            if not new:
                return None
            self.sound += new
        blocks = []
        while len(self.sound) >= BLOCK * 2:
            blocks.append(bytes(self.sound[:BLOCK * 2]))
            del self.sound[:BLOCK * 2]
        return blocks

    def decode(self, sound):
        self.reader.stdin.write(sound)
        self.reader.stdin.flush()

    def said(self):
        """Complete lines of multimon-ng. A page can hold a line break, so a line without its first word belongs to the one before."""
        with contextlib.suppress(BlockingIOError):
            self.lines += os.read(self.reader.stdout.fileno(), 65536)
        *whole, self.lines = self.lines.split(b"\n")
        self.lines = self.lines[-LONGEST:]
        return [line[:LONGEST].decode("ascii", "ignore") for line in whole]

    def why(self):
        """What went wrong, from what rtl_fm has written."""
        self.errors.seek(0)
        text = self.errors.read(5000)
        return "unplugged" if b"No supported devices" in text else "failed"

    def close(self):
        for one in (self.radio, self.reader):
            if one:
                one.terminate()  # so that rtl_fm lets go of the stick properly
                try:
                    one.wait(3)
                except subprocess.TimeoutExpired:
                    one.kill()
                    one.wait()
                for pipe in (one.stdin, one.stdout):
                    with contextlib.suppress(OSError):  # what was not written yet
                        if pipe:
                            pipe.close()
        self.errors.close()


class Desk:
    """What the stick does now, and how far off it is."""

    def __init__(self, frequency, name, folder):
        self.frequency, self.name, self.file = frequency, name, folder / "offset.json"
        self.pages, self.state, self.ear, self.moved = Pages(), "starting", None, -MOVE_S
        self.offset = self.stored()  # Hz. None: not known yet, so it looks for it
        self.wide = self.offset is None

    def stored(self):
        try:
            told = json.loads(self.file.read_text())
            if told["frequency"] == self.frequency and type(told["offset"]) is int and abs(told["offset"]) <= FURTHEST:
                return told["offset"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def begin(self):
        """Where to tune, and how wide."""
        self.ear = Ear(WIDE if self.wide else NARROW)
        return self.frequency + (self.offset or 0), self.ear.width

    def heard(self, lines, now):
        """True if the stick has to be tuned again. Only a page that could be read says that this was the right station."""
        found = [self.pages.read(line, now) for line in lines]
        if not any(found) or self.ear.beside is None:
            return False
        if not self.wide and (abs(self.ear.beside) < MOVED or now - self.moved < MOVE_S):
            return False
        offset = round((self.offset or 0) + self.ear.beside)
        if abs(offset) > FURTHEST:
            return False
        self.offset, self.wide, self.moved = offset, False, now
        with contextlib.suppress(OSError):  # a full card. After a restart it looks again
            new = self.file.with_name("offset.new")
            new.write_text(json.dumps({"frequency": self.frequency, "offset": offset}))
            new.replace(self.file)
        return True

    def wish(self, asked):
        """The only wish: look for the offset again. True if the stick has to be tuned again."""
        if asked.get("do") != "search" or self.wide:
            return False
        self.offset, self.wide = None, True
        self.file.unlink(missing_ok=True)
        return True

    def view(self, now):
        listens = self.state == "listening"
        return {"name": self.name, "state": self.state, "frequency": self.frequency, "searching": self.wide, "offset": self.offset, "hears": listens and self.ear.hears, "pages": self.pages.view(now)}


def settings():
    try:
        stored = json.loads(SETTINGS.read_text())
        name = stored.get("name") or "Pager"
        if stored["frequency"] in CHANNELS and isinstance(name, str) and NAME.fullmatch(name):
            return stored["frequency"], name
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    raise SystemExit("sdr.json is missing or wrong. Run install.sh of the add-on again.")


def tell(view):
    new = RUN / "sdr.new"
    new.write_text(json.dumps(view))
    new.replace(RUN / "sdr.json")


def wished():
    """The wish of the page, once."""
    file = RUN / "ask.json"
    try:
        fresh = time.time() - file.stat().st_mtime < WISH_S
        raw = file.read_bytes()[:4096]
        file.unlink()
        asked = json.loads(raw)
        return asked if fresh and isinstance(asked, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def listen(desk, stick, told):
    """Until the stick is gone, or has to be tuned again. Returns whether that is because of an error."""
    heard = time.monotonic()
    while True:
        now = time.monotonic()
        blocks = stick.listen(TELL_S / 2)
        if blocks is None or now - heard > SILENT_S:
            return True
        for block in blocks:
            heard, desk.state = now, "listening"
            try:
                stick.decode(desk.ear.turn(block))
            except OSError:
                return True
        again = desk.heard(stick.said(), now)
        again = desk.wish(wished()) or again
        told(now)
        if again:
            return False


def main():
    desk, last = Desk(*settings(), STATE), 0

    def told(now):
        nonlocal last
        if now - last >= TELL_S:
            tell(desk.view(now))
            last = now

    while True:
        stick, failed = None, True
        try:
            stick = Stick(*desk.begin())
            failed = listen(desk, stick, told)
        except OSError:
            pass  # one of the two programs is missing
        finally:
            if stick:
                if failed:
                    desk.state = stick.why()
                stick.close()
            else:
                desk.state = "failed"
        until = time.monotonic() + (AGAIN_S if failed else 0)
        while time.monotonic() < until:
            desk.wish(wished())
            told(time.monotonic())
            time.sleep(TELL_S)


if __name__ == "__main__":
    main()
