"""What the radio hears, on a headphone or a speaker of this computer. Nothing is recorded: about half a second waits in memory, and then it is gone.

aplay of ALSA does the playing. It is a part of Raspberry Pi OS. It is started without a shell, with fixed words and the name of one output from the list of the kernel.
"""
import array
import contextlib
import fcntl
import json
import math
import os
import re
import subprocess
import threading
import time
from pathlib import Path

KEPT = "sound.json"  # the volume and the output, beside the pictures. Never whether it was on
CARDS = Path(os.environ.get("MESH_STATION_SOUND", "/proc/asound"))
PLAYER = "aplay"
CARD = re.compile(r"^ *(\d{1,2}) \[([A-Za-z0-9_-]{1,15}) *\]: (\S+) - (.+)$", re.M)
SILENCE = 0xFF  # in G.711 µ-law, the form in which the radio sends its sound
PIECE_S = 0.02
START_S = 0.2  # so much waits before a call begins, so that a late block does not cut it
MOST_S = 0.75  # what is older than this is left out, or the sound would lag behind more and more
CALL_S = 0.5  # after a longer gap, the next sound is a new call
AHEAD_S = 0.3  # an output that takes everything at once must not keep this computer busy
PIPE = 4096  # bytes between this program and the player, a sixth of a second
LOUDEST, FIRST = 10, 5
STEP_DB = 4  # between two levels


def linear(code):
    """One sample of G.711 µ-law as a number of 16 bits."""
    code = ~code & 0xFF
    size = (((code & 15) << 3) + 0x84 << (code >> 4 & 7)) - 0x84
    return -size if code & 0x80 else size


def table(volume):
    part = 10 ** ((volume - LOUDEST) * STEP_DB / 20) if volume else 0
    return [round(linear(code) * part) for code in range(256)]


def outputs(cards=CARDS):
    """What can play here: the name for the player, and one for the page. USB comes first, because somebody has plugged that in. Screens are left out."""
    found = []
    with contextlib.suppress(OSError):
        for number, name, kind, words in CARD.findall((cards / "cards").read_text(errors="replace")):
            device = min((int(one.name[3:-1]) for one in (cards / f"card{number}").glob("pcm*p") if one.name[3:-1].isdigit()), default=None)
            if device is None or "hdmi" in kind.lower():
                continue
            usb = kind == "USB-Audio"
            socket = "bcm2835" in kind
            found.append((not usb, {"id": name, "name": "Headphone socket" if socket else words.strip()[:28], "device": f"plughw:CARD={name},DEV={device}"}))
    return [one for _, one in sorted(found, key=lambda one: one[0])]


class Speaker:
    """One output at a time. `feed` takes the sound as it comes from the radio, and a thread hands it to the player."""

    def __init__(self, folder=None, cards=CARDS, player=PLAYER):
        self.file, self.cards, self.player = folder and folder / KEPT, cards, player
        self.lock, self.waiting, self.came, self.flows, self.rate = threading.Lock(), bytearray(), -math.inf, False, 12000
        self.process = self.thread = self.ended = None
        self.volume, self.wanted, self.found = FIRST, "", []
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            kept = json.loads(self.file.read_text()) if self.file else {}
            if type(kept["volume"]) is int and 0 <= kept["volume"] <= LOUDEST and isinstance(kept["output"], str):
                self.volume, self.wanted = kept["volume"], kept["output"]
        self.levels = table(self.volume)
        self.look()

    def look(self):
        self.found = outputs(self.cards)

    @property
    def output(self):
        """The chosen one, or the first one while that is not there."""
        return next((one for one in self.found if one["id"] == self.wanted), self.found[0] if self.found else None)

    def keep(self):
        if self.file:
            with contextlib.suppress(OSError):  # a full card. It counts until the next start
                new = self.file.with_name("sound.new")
                new.write_text(json.dumps({"volume": self.volume, "output": self.wanted}))
                new.replace(self.file)

    def louder(self, volume):
        self.volume, self.levels = volume, table(volume)
        self.keep()

    def choose(self, name):
        self.wanted = name
        self.keep()

    def start(self, rate):
        """Opens the output. Returns why it did not work, or nothing."""
        self.stop()
        self.look()
        if not self.output:
            return "There is no headphone and no speaker."
        self.rate = rate
        try:
            self.process = subprocess.Popen([self.player, "-q", "-D", self.output["device"], "-t", "raw", "-f", "S16_LE", "-r", str(rate), "-c", "1", "--buffer-time=200000", "-"],
                                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, bufsize=0)
        except OSError:
            return "The program aplay is missing on this computer."
        with contextlib.suppress(OSError):
            fcntl.fcntl(self.process.stdin, fcntl.F_SETPIPE_SZ, PIPE)
        self.ended = threading.Event()
        self.thread = threading.Thread(target=self.play, args=(self.process, self.ended), daemon=True)
        self.thread.start()
        return ""

    def stop(self):
        """Ends the player at once, so that nothing is heard after the tap."""
        if self.process:
            self.ended.set()
            self.process.kill()
            self.process.wait()
            self.thread.join(2)
            for end in (self.process.stdin, self.process.stderr):
                with contextlib.suppress(OSError):
                    end.close()
        self.process = self.thread = None
        with self.lock:
            self.waiting.clear()
            self.came, self.flows = -math.inf, False

    def trouble(self):
        """Why the player has ended by itself, or nothing."""
        if not self.process or self.process.poll() is None:
            return ""
        said = self.process.stderr.read(2000).decode("ascii", "ignore")
        self.stop()
        return "Something else is using this output." if "busy" in said else "The headphone or speaker does not answer."

    def feed(self, sound):
        with self.lock:
            now = time.monotonic()
            if now - self.came > CALL_S:
                self.flows = False
            self.waiting += sound
            self.came = now
            if len(self.waiting) > MOST_S * self.rate:
                del self.waiting[:len(self.waiting) - int(START_S * self.rate)]

    def take(self, count):
        """The next samples. Silence while nobody is heard, so that the output stays open and does not click."""
        with self.lock:
            # the end of a short call comes, too, although it never fills the start
            self.flows = self.flows or len(self.waiting) >= START_S * self.rate or bool(self.waiting) and time.monotonic() - self.came > START_S
            if not self.flows:
                return bytes([SILENCE]) * count
            piece = bytes(self.waiting[:count])
            del self.waiting[:count]
        return piece.ljust(count, bytes([SILENCE]))

    def play(self, process, ended):
        count, begun, played = int(PIECE_S * self.rate), time.monotonic(), 0
        while not ended.is_set():
            levels = self.levels
            try:
                process.stdin.write(array.array("h", [levels[code] for code in self.take(count)]).tobytes())
            except (OSError, ValueError):
                return
            played += PIECE_S
            early = begun + played - time.monotonic() - AHEAD_S
            if early > 0:
                ended.wait(early)
            elif early < -2 * AHEAD_S:  # this computer stood still for a moment
                begun, played = time.monotonic(), 0
