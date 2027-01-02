"""Driver: a radio with the Ferrite firmware on its programming cable, link protocol 1. Tried for the Radtel RT-950 Pro.

Written from the published description of the protocol. No code of Ferrite is in here.
The same connection can also key the transmitter. So only what stands in ALLOWED leaves the program. Nothing there transmits,
except that a radio whose receiver C is switched to APRS sends by itself what its own APRS settings say.
What a driver has to offer is written in addons/radio/DRIVERS.md.
"""
import binascii
import collections
import contextlib
import math
import re
import struct

NAME = "Ferrite, link protocol 1"
BAUD = 115200

HELLO, INFO, READ_MANY, SLOT, STATUS, TUNE, SUBSCRIBE, EVENT, HEARD, MSGS, LOG_READ, PHONE_POS, DATA_READ = 0x01, 0x02, 0x17, 0x16, 0x33, 0x35, 0x50, 0x51, 0x52, 0x53, 0x40, 0x37, 0x61
READ, WRITE, MORE, ACARS, KEY, LINE = 0x10, 0x11, 0x32, 0x39, 0x30, 0x31
SPEED, SOUND_ON, SOUND_DATA = 0x20, 0x56, 0x57
SCOPE = 0x3C
PROTOCOL = 1
UNIT = 12
OK, UNKNOWN, WRONG, BUSY, INVALID = 0, 2, 3, 7, 9
NONE16, NONE32 = 0xFFFF, 0x7FFFFFFF
CHANNELS, ZONES, PLACES = 2, 3, 7  # PLACES: where a channel stands, if the owner has stored that
MODES = {0: "FM", 1: "NFM", 2: "AM", 6: "WFM", 7: "NAM"}
TO_VFO, FREQUENCY, MODE = 32, 1, 2
WATCH_STATE = 16
BY_CHANNEL, BY_STEP, BY_ZONE, SCAN, SOUND = 1, 2, 3, 5, 6
STEP = 10  # Hz, the unit of a frequency on this link
LOWEST, HIGHEST = 18_000_00, 999_999_99  # the frequencies that a receiver takes, in steps
LONGEST = 260  # bytes of one frame, unpacked
ANSWER_S = 2
TRIES = 3
HELLO_S = 3
STAY_S = 4  # the radio forgets a listener after 10 seconds
LISTS = {ZONES: 512, CHANNELS: 4000, PLACES: 4000}
SAID_S = 8
BUSY_S = 1  # until a busy radio is asked again for its lists
LIST_TRIES = 10  # so often a part of a list is asked for that did not come as expected
HEARD_S = 20  # how often the list of the APRS stations is read
HEARD_MOST = 100  # the radio keeps 50
MESSAGES_MOST = 50  # the newest ones
MESSAGE_STATES = ("new", "read", "waiting", "received", "trying", "failed", "rejected", "stopped")
PAGER, FIRST, LATER = 1, 4, 8  # in the log of the radio: the source, and the parts of a long page
AMATEUR_PAGING = 438_02500, 439_98750  # in steps: DAPNET in Austria, and in most other countries
# Pages on any other frequency than these are not for us: they are dropped here, unread. This is the 70 cm band of the radio amateurs
# without 433.05 to 434.79 MHz, which is open to everybody's small transmitters, so there can be pagers of other people, too.
OUR_PAGES = (430_00000, 433_05000), (434_79000, 440_00000)
PAGES_S = 10
PAGES_LOOKS = 12  # answers for one look into the log
NEWEST = 0xFFFFFFFF
AIR_S = 3
AIR_MOST, AIR_TEXT = 16, 1760  # messages that the radio holds, and signs of the longest one
PLACE_S = 30  # the radio forgets a place after 2 minutes
FIX = 2
GPS = {0: "off", 1: "searching", FIX: "fix"}
GPS_S = 5
OUT_S = 10  # how often a receiver that is tuned by frequency is asked where it sends, because somebody can change that on the radio
GPS_RECORD = struct.pack("<BHHB", 14, 0, 0, 14)  # how good the fix is, and how old. Two settings are in the same answer, and are left alone
GPS_LOOK_S = 5  # how often it looks whether the radio shows its GPS
SCREEN_WORDS, SCREEN_DRAWN = b"\0", b"\3"  # a radio describes only its first page in words. Of all others it tells only what is drawn. The simulator and test builds tell more
SCREEN_MOST = 6000  # bytes of the text about one screen
DRAWN = re.compile(r'(?<!\S)(-?\d{1,4}),(-?\d{1,4}),(\d{1,4}),(\d{1,4}),([0-9a-f]{1,4})(?:,([0-9a-f]{4}))?(,o)?(?:,-)?(?:,"([^"]*)")?(?= |$)')
DIGIT = 40  # so high in dots is the large number on the squelch page at least
METRES = {"m": 1, "ft": 0.3048}
SPEEDS = {"km/h": 1, "mph": 1.609, "kn": 1.852}
SYSTEMS = ("GPS", "BeiDou")
SATELLITES = 12  # on that page
GIVEN = 4  # a phone or this program has told the radio where it is
# The two places in the memory for received pictures (SSTV). The radio fills them in turn, and always empties the older one.
PICTURES = (0x1AF000, 0x1D8000)
PICTURE_ROOM, PICTURE_HEAD, PICTURE_AT = 0x29000, 64, 0x1000  # bytes of one place, of its head, and where its points begin
PICTURE_WIDTH, PICTURE_LINES, COMING = 320, 256, 0xFFFF
PICTURE_MODES = {8: "Robot 36", 44: "Martin M1", 60: "Scottie S1", 95: "PD120", 99: "PD90"}
PICTURES_S = 3
PICTURE_LONGEST_S = 180
PIECE = 232  # bytes of one answer, the most that the radio gives
DAY_WITH_PICTURES = struct.pack("<HB", 24 * 60, 1)  # no older than this, in minutes, and with the symbol of each station
# What receiver C is used for stands in the settings of the radio, and only the whole record of them can be written. Where the
# four switches are in it was found by trying, so this counts only for the versions of the firmware that stand here, each with the length of its record.
SETTINGS, APRS_SETTINGS = 1, 5
SETTINGS_OF, PART = {"0.9.18": 482, "0.9.21": 484}, 200
APRS_ON, KISS_ON, PAGER_ON, TRACKER_ON = SWITCHES = 304, 375, 376, 418
PAGER_AT = 377
PAGER_BYTES = range(PAGER_AT, PAGER_AT + 4)
USES = {"Channel": None, "APRS": APRS_ON, "Pager": PAGER_ON}  # Tracker and KISS transmit always, or for an app, so they are not offered
USES_NOW = struct.pack("<BHHB", SETTINGS, 0, APRS_ON, TRACKER_ON + 1 - APRS_ON)
APRS_SENDS = struct.pack("<BHHB", APRS_SETTINGS, 0, 0, 73)  # up to the switch of the automatic reply
SETTINGS_PARTS = [struct.pack("<BHHB", SETTINGS, 0, at, PART) for at in range(0, 482, PART)]  # the same three for each of these versions
EVERY = (1, 2, 5, 10, 15, 20, 30, 60)  # minutes between two beacons
CHANGING = bytearray()  # the settings that the radio has just told, only while they are written back
# The level of the squelch is in nothing that the link can read or write. The radio shows and changes it only while its key SIDE1 is
# held and the knob is turned. The knob alone would tune the receiver.
SIDE1_DOWN, SIDE1_UP, KNOB = b"\0\1", b"\0\0", 0x81
MAKE_ACTIVE = 64  # the keys of the radio count for its active receiver
HELD = set()  # SIDE1, while the radio has confirmed that it is held
LEVELS = 10
PAGE_S = 6  # so long SIDE1 stays held after the last word of the page
HOLD_S = 25  # the radio itself lets go after 30 seconds, so it is pressed again before
LONG_S = 1  # let go earlier and without a turn of the knob, SIDE1 would switch the monitor on for good
LEVEL_S, SETTLE_S = 0.5, 0.2
CHANGE_MOST_S = 2  # from the look before a change of the settings until its last part. The radio itself does not refuse one while it transmits
ON_AIR_S, ON_AIR_OLD_S = 2, 8  # how often it asks what a broadcast station sends along, and how long that counts
# The sound of the receivers over the cable, only while somebody listens. It needs the double speed. The radio goes back to the
# slow one by itself if it hears nothing right after the change, or if a byte comes at the wrong speed.
FAST = 230400
SOUND_RATE, SOUND_HEAD, SOUND_BLOCK = 12000, 4, 192  # samples in a second, bytes before the sound in a block, and samples in it
HAS_SOUND = 2  # in what the radio says about itself at the beginning
CHANGE_S = 0.05  # the radio changes its speed after its answer has left
NO_SOUND_S = 3  # it says at least once a second that it is still there
NO_SOUND_MOST = 2
# Dry TX holds the drive of the transmitter at 0. This is the only line in words that an installed firmware takes, and it can only
# switch it on: no build of it lets a computer switch it off. It is off again when the radio is switched off.
DRY_ON = b"set 0 8 8 5 On"
DRY_S = 5  # until the radio has to say that it is on
# The band scope: the radio measures one frequency after the other and tells how strong each is. It only receives, but meanwhile it
# hears nothing else. It closes by itself when the station stops it, or says nothing for 10 seconds.
SCOPE_ON, SCOPE_OFF, SCOPE_NOW = 1, b"\0", b""
SCOPE_BARS, SCOPE_STEPS = 120, (500, 1250, 2500, 5000)  # so many frequencies for one sweep, and the steps between them
SCOPE_REACH = (LOWEST, 630_000_00), (756_000_00, HIGHEST)  # where the middle may be
NO_SWEEP = {"centre": None, "step": None, "bars": None, "levels": [], "noise": None, "count": 0, "listens": None, "why": ""}
SCOPE_HEAD, SCOPE_EVENT, SCOPE_RUNS, SCOPE_LISTENS, SCOPE_ZERO = 13, 10, 1, 2, 160  # SCOPE_ZERO: a level is told as dBm + 160
COUNTERS = {"audio", "decode", "restart"}  # what the radio counts, on every page once it has been on for a while: sound for a computer, packets, and starts after a fault
HOME_LINES = {"", "screen", "state", *COUNTERS, "bar", "card", "aprs_card", "aprs_sq", "bcast", "hints", "toast"}  # what its first page may show. With the quick menu over it, SIDE1 would switch the GPS

HOME_MODES = ("off", "strip", "fm")  # strip: the layout "Single + scope" shows a small spectrum there. fm: a receiver is on a broadcast station. In all others, the radio does something else

# Some pages of the radio can be opened from the station, with the same keys that somebody would press on it. The number of a key,
# then 2 for a short press or 3 for a long one. Each key belongs to one page, and goes out only right after the radio has said that
# it shows that page, because the same key means something else on the next one. MENU is also OK there, and # could start the repeater.
MENU, RIGHT, BACK, ZERO, TWO, THREE, SIX, SEVEN, EIGHT = (bytes(key) for key in ((6, 2), (5, 2), (9, 3), (17, 2), (11, 2), (12, 2), (16, 2), (18, 2), (19, 2)))
PRESSES = {"Home": (MENU,), "Quick": (ZERO,), "More": (THREE, SIX), "GPS menu": (TWO,), "Tools": (SEVEN, EIGHT), "GPS": (RIGHT, BACK), "Sky": (BACK,), "ACARS": (BACK,), "SSTV": (BACK,)}
TITLES = {("Home", ""): "Home", ("Quick", "Quick"): "Quick", ("More", "More"): "More", ("Group", "GPS"): "GPS menu", ("Group", "Tools"): "Tools",
          ("Gps", "GPS"): "GPS", ("Gps", "Sky"): "Sky", ("Acars", "ACARS"): "ACARS", ("Sstv", "SSTV"): "SSTV"}
WAYS = {"GPS": {"Home": (MENU, "Quick"), "Quick": (ZERO, "More"), "More": (SIX, "GPS menu"), "GPS menu": (TWO, "GPS")},
        "ACARS": {"Home": (MENU, "Quick"), "Quick": (ZERO, "More"), "More": (THREE, "Tools"), "Tools": (EIGHT, "ACARS")},
        "SSTV": {"Home": (MENU, "Quick"), "Quick": (ZERO, "More"), "More": (THREE, "Tools"), "Tools": (SEVEN, "SSTV")}}
WAYS["Sky"] = {**WAYS["GPS"], "GPS": (RIGHT, "Sky")}
SHOWS = []  # the page that the radio has just told, only while one key for it goes out
OPENING = "The radio is just opening a page. Try again."
WAY_S, REACT_S, FRESH_S = 15, 3, 1  # for a whole way, until a key has done something, and so old may be what the radio has told

# In its Low Power Mode, only the active receiver works, and only in short bursts. The state of the radio does not say so: the others just look
# quiet there. The words about what it is doing call them off, and then the name of its first page tells for sure.
SAVER_HOME = re.compile(r'screen LowPower ')
SAVER = "The radio is in its Low Power Mode. SIDE1 and SIDE2, held for a second, end it."
# It goes into it by itself below a level that the owner can choose, if Menu 0 7 7 is on Auto. Both stand right behind the switch of APRS.
SAVER_MODE, SAVER_LEVEL, SAVER_AUTO, SAVER_LEVELS = 306, 307, 2, (10, 20, 30, 40)
SAVER_S = 300  # how often that is read, and only while the battery is low enough for it to matter
WEAK, AHEAD = 30, 10  # percent: weak from here on, or so far ahead of the level
# The radio does not tell that it is charged. But what it shows goes up only then, by one percent and at most every two minutes. Faster is its first look after it was switched on.
RISE_LEAST_S = 60

# What the page may offer with this radio.
CAN = {"mode": [["FM", "wide, 25 kHz"], ["NFM", "narrow, 12.5 kHz"], ["AM", "wide"], ["NAM", "narrow, for the airband"]],
       "use": {"receiver": 2, "as": list(USES), "asks": ["APRS"], "pager": [[438_025_000, "DAPNET in Austria"], [439_987_500, "DAPNET in most other countries"]],
               "pagerFrom": [[lowest * STEP, highest * STEP] for lowest, highest in OUR_PAGES]},
       "squelch": LEVELS, "opens": [*WAYS, "Home"], "listen": SOUND_RATE, "dry": "Menu 0 8 8 5",
       "scope": {"steps": [step * STEP for step in SCOPE_STEPS], "bars": SCOPE_BARS, "frequency": [[lowest * STEP, highest * STEP] for lowest, highest in SCOPE_REACH]},
       "step": True, "zone": True, "channel": True, "scan": True, "mute": True, "off": True, "frequency": [[LOWEST * STEP, HIGHEST * STEP]],
       "pictures": "On the radio, open SSTV with Menu 0 3 7, on a receiver that is tuned to the pictures.",
       "acars": "On the radio, open ACARS with Menu 0 3 8. While it is open, the receivers A, B and C pause, and APRS, too.",
       "screen": ["Height, speed, direction: Menu 0 6 2", "Satellites: Menu 0 6 2, then right arrow"],
       "gps": "On the radio: Menu 0 6 1. On Auto, the GPS sleeps while the radio does not need it.",
       "rest": "The transmit key on the radio works again after 10 seconds.", "help": "Switch the radio on. It needs the Ferrite firmware, and KISS must not be on the cable."}

# What may be asked. Each line looks at the whole request, so that no byte more gets through.
# PHONE_POS is a place that the radio uses for itself while its GPS has none, for 2 minutes, and never on air. One byte more
# would let its beacons send it, so the length is exact.
# DATA_READ can look at the whole memory of the radio, with its messages and keys. Only the two places for received pictures are open.
# STATUS can also give what stands on the screen. That is asked only after the radio has said that it shows its GPS, and any other page is dropped.
# WRITE goes out only as the settings that the radio has just told, byte for byte, with nothing changed but what C is used for, and the
# frequency of the pager, which can only become one of OUR_PAGES. See `written_back`.
# KEY can press every key, the transmit key, too. Only SIDE1 down and up get through, the knob only while SIDE1 is held, and the few keys
# of PRESSES, each only on its own page. See `key`.
# SPEED takes two speeds of the cable, and SOUND_ON begins or ends listening. The way back, sound into the transmitter, does not exist in this protocol.
# SCOPE begins and ends the band scope, which only receives. Only the widths of SCOPE_STEPS, without the two words that would make the radio
# stay on one frequency, or measure it longer.
# LINE is a command in words, and some builds of the firmware take many of them, with ones that transmit. Only DRY_ON gets through, byte for byte.
# Left out on purpose: every other KEY, every other LINE, BEACON, MSG_SEND, FRAME, every other WRITE (DATA_WRITE, too), and subscribing to anything
# but the state: one bit there would hand the APRS transmitter to the station.
def ours(frequency):
    return any(lowest <= frequency <= highest for lowest, highest in OUR_PAGES)


def written_back(p):
    """One part of the settings. All of them, except the four switches and the frequency of the pager, have to be what the radio itself has just told."""
    if len(p) < 7 or len(CHANGING) not in SETTINGS_OF.values() or CHANGING[TRACKER_ON] > 1:
        return False
    what, index, at, whole = struct.unpack("<BHHH", p[:7])
    if (what, index, whole) != (SETTINGS, 0, len(CHANGING)) or at % PART or p[7:] == b"" or len(p) - 7 != min(PART, len(CHANGING) - at):
        return False
    new = {at + i: byte for i, byte in enumerate(p[7:])}
    pager = bytes(new.get(i, CHANGING[i]) for i in PAGER_BYTES)
    if pager != CHANGING[PAGER_AT:PAGER_AT + 4] and not ours(int.from_bytes(pager, "little")):
        return False
    return (all(byte == CHANGING[i] for i, byte in new.items() if i not in SWITCHES and i not in PAGER_BYTES) and new.get(KISS_ON, 0) == new.get(TRACKER_ON, 0) == 0
            and (new.get(APRS_ON, 0), new.get(PAGER_ON, 0)) in ((0, 0), (0, 1), (1, 0)))


def sweep(p):
    if len(p) != 8:
        return p in (SCOPE_NOW, SCOPE_OFF)
    on, centre, step, bars = struct.unpack("<BIHB", p)
    return on == SCOPE_ON and step in SCOPE_STEPS and bars == SCOPE_BARS and any(lowest <= centre <= highest for lowest, highest in SCOPE_REACH)


def key(p):
    if HELD:
        return p in (SIDE1_DOWN, SIDE1_UP) or len(p) == 2 and p[0] == KNOB and 0 < abs(int.from_bytes(p[1:], "little", signed=True)) < LEVELS
    return p in PRESSES.get(SHOWS[0], ()) if SHOWS else p in (SIDE1_DOWN, SIDE1_UP)


ALLOWED = {
    HELLO: lambda p: p[:9] == bytes([PROTOCOL]) + bytes(8) and p[9:].isalpha() and len(p) <= 24,
    SPEED: lambda p: p in (struct.pack("<I", BAUD), struct.pack("<I", FAST)),
    SOUND_ON: lambda p: p in (b"\0", b"\1"),
    INFO: lambda p: p == b"",  # what the radio is. It only reads
    STATUS: lambda p: p in (b"\x02", SCREEN_WORDS, SCREEN_DRAWN),  # what the radio is doing, and what its screen shows
    MORE: lambda p: p == b"",  # the rest of that text
    READ: lambda p: p in (GPS_RECORD, USES_NOW, APRS_SENDS, *SETTINGS_PARTS),
    WRITE: written_back,
    READ_MANY: lambda p: len(p) == 5 and p[0] in (CHANNELS, ZONES, PLACES),
    HEARD: lambda p: len(p) == 4 and p[0] < HEARD_MOST and p[1:] == DAY_WITH_PICTURES,
    MSGS: lambda p: len(p) == 2 and int.from_bytes(p, "little") < MESSAGES_MOST,  # reading marks nothing as read
    ACARS: lambda p: p == b"" or len(p) == 3 and p[0] < AIR_MOST and int.from_bytes(p[1:], "little") < AIR_TEXT,  # asked only while the owner has it switched on
    LOG_READ: lambda p: len(p) == 5 and p[4] == 0,
    PHONE_POS: lambda p: len(p) == 14 and abs(int.from_bytes(p[:4], "little", signed=True)) <= 900_000_000 and abs(int.from_bytes(p[4:8], "little", signed=True)) <= 1_800_000_000,
    DATA_READ: lambda p: len(p) == 6 and p[0] == 0 and p[5] > 0 and any(start <= int.from_bytes(p[1:5], "little") <= start + PICTURE_ROOM - p[5] for start in PICTURES),
    SUBSCRIBE: lambda p: len(p) == 3 and p[0] == WATCH_STATE and p[2] in (0, 1),
    # A mode goes only together with TO_VFO and the frequency. Alone, the radio would store it in the channel for good.
    KEY: key,
    LINE: lambda p: p == DRY_ON,
    SCOPE: sweep,
    SLOT: lambda p: (len(p) == 1 and p[0] < 3) or (len(p) == 2 and p[0] < 3 and p[1] == MAKE_ACTIVE) or len(p) in (6, 7) and p[0] < 3 and LOWEST <= int.from_bytes(p[2:6], "little") <= HIGHEST and (
        p[1] == TO_VFO | FREQUENCY if len(p) == 6 else p[1] == TO_VFO | FREQUENCY | MODE and p[6] in (0, 1, 2, 7)),
    TUNE: lambda p: (len(p) == 4 and p[0] < 3 and p[1] == BY_CHANNEL) or (len(p) == 3 and p[0] < 3 and (
        (p[1] in (BY_STEP, BY_ZONE) and p[2] in (1, 255)) or (p[1] == SCAN and p[2] in (0, 1)) or (p[1] == SOUND and p[2] in (0, 1, 2)))),
}


def checksum(data):
    """CRC-16 with the polynomial 0x1021, begun with FFFF. By Python itself, because sound comes in 62 frames a second."""
    return binascii.crc_hqx(data, 0xFFFF)


def pack(data):
    """COBS: no zero inside, so that a zero can end the frame. Short frames only."""
    return b"".join(bytes([len(part) + 1]) + part for part in data.split(b"\0"))


def unpack(data):
    found, at = bytearray(), 0
    while at < len(data):
        step = data[at]
        if step == 0 or at + step > len(data):
            return None
        found += data[at + 1:at + step]
        at += step
        if step < 255 and at < len(data):
            found.append(0)
    return bytes(found)


def frame(kind, payload, number):
    """One request, ready for the cable, and the number that its answer carries. radio.py calls it, after it has looked at ALLOWED.

    A radio in KISS mode puts on air what stands between two bytes C0. So the number is chosen in a way that neither it nor the
    checksum is C0, and the first request, before the radio has answered, has no such byte at all. Tuning and reading a picture,
    whose numbers can hold one, follow only after an answer in this language, and a port in KISS mode does not speak it.
    """
    for step in range(256):
        body = bytes([kind, (number + step) % 256]) + payload
        body += struct.pack("<H", checksum(body))
        if body.count(0xC0) == payload.count(0xC0):
            return b"\0" + pack(body) + b"\0", (number + step) % 256
    raise ValueError


class Frames:
    """Cuts the bytes from the radio into (type, number, payload). What is broken or too long is left out."""

    def __init__(self):
        self.rest, self.bad = bytearray(), False

    def feed(self, data):
        found = []
        for byte in data:
            if byte:
                self.bad = self.bad or len(self.rest) > LONGEST
                if not self.bad:
                    self.rest.append(byte)
                continue
            body = unpack(bytes(self.rest)) if self.rest and not self.bad else None
            self.rest, self.bad = bytearray(), False
            if body and len(body) >= 4 and struct.unpack("<H", body[-2:])[0] == checksum(body[:-2]):
                found.append((body[0], body[1], body[2:-2]))
        return found


def hello(name=b"station"):
    return HELLO, bytes([PROTOCOL]) + bytes(8) + name


def read_scope(payload):
    """What the scope is doing, and its levels if they are there. A sweep with many bars comes in two parts."""
    flags, centre, step, bars, _, listens = struct.unpack("<BIHBBI", payload[:SCOPE_HEAD])
    head = {"runs": bool(flags & SCOPE_RUNS), "centre": centre * STEP, "step": step * STEP, "bars": bars, "listens": listens * STEP if flags & SCOPE_LISTENS else None}
    rest = payload[SCOPE_HEAD:]
    if not rest:
        return head, None
    count, together, first = rest[:3]
    levels = [level - SCOPE_ZERO if level else None for level in rest[3:]]
    if together != 1 or not levels or first + len(levels) > bars:
        raise ValueError
    return head, (count, first, levels)


def read_uses(payload, whole):
    """What C is used for now, and the frequency of the pager. None if this is not the record that this program knows. `whole`: how long that is.

    From 0.9.20 on, Tracker keeps in its switch how the beacons were before, so there it can be more than 1."""
    length, part = struct.unpack("<H", payload[:2])[0], payload[2:]
    on = [part[i - APRS_ON] for i in SWITCHES] if len(part) == TRACKER_ON + 1 - APRS_ON else []
    if length != whole or not on or max(on[:3]) > 1 or on[3] > 1 and whole == SETTINGS_OF["0.9.18"]:
        return None
    pager = struct.unpack_from("<I", part, PAGER_AT - APRS_ON)[0]
    return {"now": next((name for name, switch in zip(("KISS", "Pager", "APRS", "Tracker"), (on[1], on[2], on[0], on[3]), strict=True) if switch), "Channel"),
            "pager": pager * STEP if LOWEST <= pager <= HIGHEST else None}


def read_saver(payload, whole):
    """Below which percent of the battery the radio goes into its Low Power Mode by itself. 0 if it does not, or if this is not the record that this program knows."""
    length, part = struct.unpack("<H", payload[:2])[0], payload[2:]
    if length != whole or len(part) != TRACKER_ON + 1 - APRS_ON or part[SAVER_MODE - APRS_ON] != SAVER_AUTO:
        return 0
    level = part[SAVER_LEVEL - APRS_ON]
    return level if level in SAVER_LEVELS else 0


def read_sends(payload):
    """What the radio transmits by itself in APRS, in words, and what of it is off."""
    part = payload[2:]
    if len(part) != 73:
        raise ValueError
    mode, after, sends, off = part[2], part[6], ["A receipt for each message to you"], []
    if mode & 0x80 or mode < 2:
        off.append("beacons")
    else:
        sends.insert(0, "Beacons with your position, " + (f"every {EVERY[mode - 2]} min" if mode < 10 else "more often while you move"))
    if after:
        sends.append("Your position each time you have talked")
    for name, on in (("Digipeater, it repeats what others send", part[5] & 1), ("Automatic reply to messages", part[72] & 1)):
        if on:
            sends.append(name)
        else:
            off.append(name.split(",")[0].split(" to ")[0].lower())
    return {"sends": sends, "off": off, "power": {0: "low", 1: "middle", 2: "high"}.get(part[3], "")}


def many(what, first):
    return READ_MANY, struct.pack("<BHH", what, first, 0xFFFF - first)


def stations(first):
    return HEARD, bytes([first]) + DAY_WITH_PICTURES


def messages(first):
    return MSGS, struct.pack("<H", first)


def log(before):
    return LOG_READ, struct.pack("<IB", before, 0)


def air(index, at):
    return ACARS, struct.pack("<BH", index, at)


def memory(address, length):
    return DATA_READ, struct.pack("<BIB", 0, address, length)


def is_at(place):
    """Height unknown, exact to 5 km, just now."""
    return PHONE_POS, struct.pack("<iihHH", round(place[0] * 1e7), round(place[1] * 1e7), 0x7FFF, 5000, 0)


def watch(again=False):
    return SUBSCRIBE, bytes([WATCH_STATE, 3, 1 if again else 0])


def tuned(slot, frequency):
    """The VFO of a receiver on a frequency."""
    return SLOT, struct.pack("<BBI", slot, TO_VFO | FREQUENCY, frequency // STEP)


def heard_as(slot, frequency, mode):
    """The same in another mode. The channel that the receiver was on stays as it is."""
    return SLOT, struct.pack("<BBIB", slot, TO_VFO | FREQUENCY | MODE, frequency // STEP, next(number for number, name in MODES.items() if name == mode))


def asked_tone(slot):
    """Only a look: without a mask, nothing changes."""
    return SLOT, bytes([slot])


def to_channel(slot, number):
    return TUNE, struct.pack("<BBH", slot, BY_CHANNEL, number)


def turned(slot, op, value):
    return TUNE, bytes([slot, op, value % 256])


def active(slot):
    return SLOT, bytes([slot, MAKE_ACTIVE])


def read_squelch(text):
    """The level, whether the squelch is open, the signal in words, and the noise in dBm, from the squelch page of the radio. None on any other page, or if not all of it is there."""
    words = [(height, word) for _, _, _, height, _, _, word in drawing(text) if word] if text.startswith("screen Squelch ") else []
    levels = [int(word) for height, word in words if height >= DIGIT and re.fullmatch(r"[0-9]", word)]
    states = [word for _, word in words if word in ("Closed", "Open: you hear it")]
    signal = next((word for _, word in words if re.fullmatch(r"S\d(\+\d\d)?", word)), "")
    noise = next((found for _, word in words if (found := re.match(r"(?:Noise f|F)loor (-\d{2,3}) dBm", word))), None)
    return {"level": levels[0], "open": states[0] != "Closed", "signal": signal, "noise": int(noise[1]) if noise else None} if len(levels) == len(states) == 1 else None


# Signs of a broadcast station beyond ASCII, from 0x80 on, as in the standard for RDS (EN 50067, annex E)
RDS = ("áàéèíìóòúùÑÇŞß¡Ĳ" "âäêëîïôöûüñçşğıĳ" "ªα©‰Ğěňőπ€£$←↑→↓" "º¹²³±İńűµ¿÷°¼½¾§" "ÁÀÉÈÍÌÓÒÚÙŘČŠŽÐĿ" "ÂÄÊËÎÏÔÖÛÜřčšžđŀ" "ÃÅÆŒŷÝÕØÞŊŔĆŚŹŦð" "ãåæœŵýõøþŋŕćśźŧ ")


def sent_along(raw):
    """What a broadcast station sends as text. Most use the table above, and some UTF-8."""
    try:
        return raw.decode()
    except UnicodeDecodeError:
        return "".join(chr(one) if one < 128 else RDS[one - 128] for one in raw)


def read_broadcast(raw):
    """The receiver that plays a broadcast station, the text that comes along, stereo, and the signal in dBµV and above the noise in dB. None if the first page of the radio does not tell it."""
    found = re.search(rb'^bcast ([ABC]) "((?:[^"\\\n]|\\.)*)" stereo=([01]) dbuv=(\d{1,3}) snr=(\d{1,3})$', raw, re.M) if raw.startswith(b"screen Home ") else None
    words = found and re.sub(rb"\\(.)", rb"\1", found[2])
    if not found or not (int(found[4]) or int(found[5])) or re.fullmatch(rb"Broadcast plays on [ABC]", words):  # it is silent, or it is another receiver that plays
        return None
    return {"receiver": b"ABC".index(found[1]), "text": sent_along(words[:64]), "stereo": found[3] == b"1", "signal": int(found[4]), "ratio": int(found[5])}


def text(raw):
    return raw.split(b"\0")[0].decode("ascii", "ignore")


def read_tone(payload):
    """The tone that a station must send to be heard, or else the one that opens a repeater."""
    heard, sent = struct.unpack("<HH", payload[10:14])
    return tone_name(heard or sent)


def read_out(payload):
    """Where a receiver sends, and the tone that goes out with it: {"frequency", "tone"}."""
    frequency, sent, offset, flags = *struct.unpack("<I", payload[4:8]), *struct.unpack("<HiB", payload[12:19])
    return {"frequency": max(0, offset if flags & 1 else frequency + offset) * STEP, "tone": tone_name(sent)}


def read_way(record):
    """What a channel sets besides its name, or None: where it hears, where it sends, the tone that goes out, and the mode."""
    if len(record) < 39:
        return None
    hears = struct.unpack("<I", record[4:8])[0]
    mode, _, heard, sent, offset = struct.unpack("<BBHHi", record[24:34])
    sends = max(0, offset if record[38] & 2 else hears + offset)
    if record[38] & 1:  # reversed: it listens where the others send
        hears, sends, sent = sends, hears, heard
    return hears * STEP, sends * STEP, tone_name(sent), MODES.get(mode, "")


def tone_name(tone):
    if not tone:
        return ""
    return f"D{tone & 0x3FFF:03o}{'I' if tone & 0x4000 else 'N'}" if tone & 0x8000 else f"{tone / 10:.1f}"


def read_hello(payload):
    """The protocol, whether the radio goes on without its PIN, the firmware, and whether it can send its sound over this cable."""
    length = payload[3]
    more = payload[5 + length:6 + length]
    return {"protocol": payload[0], "open": payload[2] == 1, "firmware": text(payload[4:4 + length]), "sound": bool(more and more[0] & HAS_SOUND)}


def rests(words):
    """The receivers that the radio calls off in its words about what it is doing."""
    return {number for number, letter in enumerate("ABC") if words.get(letter, "").split("/")[0] == "off"}


def read_status(payload):
    """The line with what the radio is doing: `scr=Home keyed=- xb=0` and more."""
    words = payload[1:].decode("ascii", "ignore").split()
    return dict(word.split("=", 1) for word in words if "=" in word)


def read_radio(part):
    """The radio's part of the state. Its place is in there, too, and stays there. `dry`: its setting Dry TX is on, which holds the drive of the transmitter at 0."""
    holds = "Pager" if part[2] & 16 else "KISS" if part[2] & 32 else "APRS"
    return {"active": part[1] if part[1] < 3 else None, "sends": bool(part[2] & 1), "dry": bool(part[2] & 2), "low": bool(part[2] & 8), "percent": part[3] if part[3] <= 100 else None, "holds": holds}


def read_place(part):
    """Only for the distance to the APRS stations. radio.py does not hand it on."""
    north, east = struct.unpack("<ii", part[8:16])
    return None if NONE32 in (north, east) else (north / 1e7, east / 1e7)


def read_fix(payload):
    """What the radio says about its position: 2D or 3D (or GIVEN, or 0 for none), and its age in seconds."""
    length, _, _, kind, _, _, _, age = struct.unpack("<HBBBBiiH", payload[:16])
    if length < 14:
        raise ValueError
    return kind, None if age == NONE16 else age


# The two GPS pages of the radio, from the text that the firmware gives about its screen. The link itself has only the position,
# the age of the fix and the number of satellites. Height, speed, course and the sky are nowhere but on the screen, so they come
# only while somebody has opened these pages on the radio. Every other page is dropped here, unread.

def bare_home(text):
    """The first page of the radio, and nothing over it that gives its keys another meaning."""
    return bool(re.match(r'screen Home "[^"]*" title=""\nstate [^\n]*\bmode=(off|strip|fm)\b', text)) and {line.split(" ", 1)[0] for line in text.splitlines()} <= HOME_LINES


def read_own_level(payload, channel):
    """The squelch that a channel keeps for itself, 0 to 9, or None if it uses that of the receiver."""
    record = payload[5:46]
    if payload[2:5] != struct.pack("<HB", channel, 41) or len(record) != 41 or record[:2] != payload[2:4]:
        return None
    return record[36] if record[36] < LEVELS else None


def screen_page(text):
    """`GPS` for the page with the position, `Sky` for the one with the satellites, or None."""
    found = re.match(r'screen Gps "[^"]*" title="(GPS|Sky)"', text)
    return found and found[1]


def named(words):
    """What the radio reports, for the page: short words of small letters and nothing else."""
    return ", ".join(word for word in sorted(words) if re.fullmatch(r"[a-z_]{1,12}", word)) or "something new"


def read_page(text):
    """Which of the pages in TITLES the radio shows, its state in words, and whether MENU opens the menu there. Nothing else of the text is used here. Only read_broadcast takes more."""
    found = re.match(r'screen (\w+) "[^"]*" title="([^"]*)"\nstate ([^\n]*)', text)
    if not found:
        return None, {}, False
    words = {line.split(" ", 1)[0] for line in text.splitlines()}
    # Nothing lies over the page, and OK has no other meaning. With room for three hints, a pause for the spectrum or a busy receiver can take the place of the one about OK, which still opens the menu.
    line = re.search(r'^hints((?: "[^"]*" "[^"]*")*)', text, re.M)
    hints = re.findall(r'"([^"]*)" "([^"]*)"', line[1] if line else "")
    ok = {word for key, word in hints if key == "OK"}
    menu = words <= HOME_LINES - {"toast"} and (ok == {"Quick"} or not ok and any(hint in hints for hint in (("#", "Pause"), ("#", "Scope"))))
    return TITLES.get((found[1], found[2])), dict(word.split("=", 1) for word in found[3].split() if "=" in word), menu


def amount(text, units):
    found = re.fullmatch(r"(-?\d{1,6}) ([a-z/]+)", text or "")
    return round(int(found[1]) * units[found[2]]) if found and found[2] in units else None


def counted(pattern, text):
    found = re.search(pattern, text)
    return int(found[1]) if found else None


def read_position(text):
    words = [one[6] for one in drawing(text) if one[6]]
    head = next((word for word in words if re.search(r"\d sats\b|\d in view\b", word)), None)
    rows = dict(zip(words, words[1:], strict=False))  # each value stands after its name
    if not head:
        return None
    course = re.fullmatch(r"[NESW]{1,3} (\d{1,3})°", rows.get("Course", ""))
    return {"seen": counted(r"\d+/(\d{1,2}) sats", head) if "sats" in head else counted(r"(\d{1,2}) in view", head), "accuracy": counted(r"±(\d{1,4}) m", head),
            "height": amount(rows.get("Altitude"), METRES), "speed": amount(rows.get("Speed"), SPEEDS), "course": int(course[1]) % 360 if course else None, "still": rows.get("Course") == "stopped"}


def drawing(text):
    """The boxes and the words of the drawing, as (x, y, width, height, colour, round, word)."""
    found = []
    for line in re.findall(r"^t (.*)$", text, re.M):
        for x, y, width, height, one, two, dot, word in DRAWN.findall(line):
            found.append((int(x), int(y), int(width), int(height), two or one, bool(dot), word))
    return found


def tint(color):
    """Blue is a GPS satellite and violet one of BeiDou, as the page itself says in words. Empty for any other colour: some themes have neither."""
    red, green, blue = int(color, 16) >> 11 << 3, (int(color, 16) >> 5 & 63) << 2, (int(color, 16) & 31) << 3
    return "" if blue <= max(red, green) else "GPS" if green > red else "BeiDou"


def read_sky(text):
    """The satellites: number, system (empty while the radio does not use it), signal in dB-Hz, and azimuth and height in degrees or None.

    What a colour means stands on the page itself, beside dots or in words, because it changes with the theme of the radio.
    """
    found = drawing(text)
    seen, used, accuracy = counted(r'"(\d{1,2}) in view', text), counted(r"in view · (\d{1,2}) used", text), counted(r'"±(\d{1,4}) m"', text)
    names = {}
    for at, one in enumerate(found[:-1]):
        if one[5] and found[at + 1][6] in SYSTEMS:
            names[one[4]] = found[at + 1][6]
    if '"Used: blue GPS, violet BeiDou"' in text:
        names = {one[4]: tint(one[4]) for one in found if one[5]}
    known = all(names.values()) if '"Used: ' in text else len(names) == len(SYSTEMS)
    upright = next((one for one in found if one[2] == 1 and one[3] > 60), None)
    if upright is None or not known:  # not the whole page, or another drawing
        return None if seen != 0 and "No satellites in view" not in text else {"seen": 0, "used": 0, "accuracy": None, "satellites": []}
    radius = upright[3] // 2
    middle, level = upright[0], upright[1] + radius
    labels = [one for one in found if one[6].isdigit()]
    sky, bars = [one for one in labels if one[1] < level + radius], [one for one in labels if one[1] >= level + radius]
    floor = max((one[1] + one[3] for one in found if not one[5] and not one[6] and 2 < one[2] < 230 and one[1] > level + radius), default=0)
    columns = [one for one in found if not one[5] and not one[6] and 2 < one[2] < 230 and one[1] > level + radius and one[1] + one[3] == floor]
    dots = [one for one in found if one[5] and one[1] < level + radius and one[4] in names]

    def direction(x, y):
        east, north = x - middle, level - y
        far = math.hypot(east, north)
        return (round(math.degrees(math.atan2(east, north))) % 360, max(0, round(90 - 90 * far / radius))) if far <= radius + 2 else (None, None)

    places = {}
    for x, y, width, _, _, _, word in sky:
        beside = next((dot for dot in dots if dot[1] == y + 5 and dot[0] in (x - 10, x + width + 2)), None)
        if beside:
            places[int(word), names[beside[4]]] = direction(beside[0] + 4, beside[1] + 4)
        else:  # the ring of one that is not used is not in the text. It is left of its number, or right of it near the edge
            spots = [(x - 6, y + 9)] + ([(x + width + 6, y + 9)] if x + 2 * width + 12 > middle + radius - 12 else [])
            spots = [spot for spot in map(lambda spot: direction(*spot), spots) if spot[0] is not None]
            places[int(word), ""] = spots[0] if len(spots) == 1 else (None, None)  # both can be: then nobody knows
    satellites = []
    for x, _, width, _, _, _, word in bars[:SATELLITES]:
        column = min(columns, key=lambda one: abs(one[0] + one[2] / 2 - x - width / 2), default=None)
        if column:
            system = names.get(column[4], "")
            satellites.append([int(word), system, min(column[3], 99), *places.get((int(word), system), (None, None))])
    return {"seen": seen, "used": used, "accuracy": accuracy, "satellites": satellites}


def read_slot(part):
    name = part[13:29].split(b"\0")[0]
    flags, channel, zone, frequency, mode, _, signal = struct.unpack("<BHHIBBh", part[:13])
    heard, use = bool(flags & 4), "APRS" if flags & 16 else "Broadcast" if flags & 32 else ""
    return {"scans": bool(flags & 2), "open": heard, "sends": bool(flags & 8), "use": use, "locked": "The radio holds this receiver for APRS." if flags & 16 else "",
            "muted": bool(flags & 64), "off": bool(flags & 128), "channel": None if channel == NONE16 else channel, "zone": zone if zone < LISTS[ZONES] else None,
            "frequency": frequency * STEP, "mode": MODES.get(mode, ""), "signal": signal if heard and -160 <= signal <= 20 else None, "name": sent_along(name) if flags & 32 else text(name)}


RADIO_PART, SLOT_PART = 16, 29


def read_parts(payload):
    """An event with the state: which parts, then the parts. Returns ((radio, its place, its GPS, the satellites that it uses) or None, {slot: ...})."""
    mask, at, radio, slots = payload[0], 1, None, {}
    if mask & 1:
        part = payload[at:at + RADIO_PART]
        radio, at = (read_radio(part), read_place(part), GPS.get(part[6], ""), part[7]), at + RADIO_PART
    for slot in range(3):
        if mask & 2 << slot:
            slots[slot], at = read_slot(payload[at:at + SLOT_PART]), at + SLOT_PART
    if at != len(payload):
        raise ValueError
    return radio, slots


def read_list(what, payload):
    """Where to go on, and the records: channels as (number, zone, frequency, name, what `read_way` finds), zones as (number, name), places as (number, place)."""
    following, at, found = struct.unpack("<H", payload[:2])[0], 2, []
    while at < len(payload):
        number, length = struct.unpack("<HB", payload[at:at + 3])
        record, at = payload[at + 3:at + 3 + length], at + 3 + length
        if at > len(payload):
            raise ValueError
        if what == CHANNELS:
            number, zone, frequency = struct.unpack("<HHI", record[:8])
            found.append((number, None if zone == NONE16 else zone, frequency * STEP, text(record[8:24]), read_way(record)))
        elif what == PLACES:
            found.append((number, tuple(degrees / 1e7 for degrees in struct.unpack("<ii", record))))
        else:
            found.append((number, text(record[:16])))
    return following, found


def read_unit(payload):
    """The number that the maker of the processor has given to it, 12 bytes, or None. The call sign before it is skipped.
    It counts only if the answer ends where it should, so that nothing else is taken for it when the firmware changes."""
    for zones in (1, 2):  # bytes for the number of zones, by the version of the firmware
        at = 1 + payload[0] + 2 + zones + 1 + 2 + 1
        at += 1 + payload[at] + 1 if at < len(payload) else 0
        unit = payload[at:at + UNIT]
        if len(payload) - at in (UNIT, UNIT + 2) and len(set(unit)) > 1:
            return unit
    return None


def read_stations(payload, now):
    """How many there are, and the APRS stations of this answer, newest first."""
    at, found = 1, []

    def take(form):
        nonlocal at
        values = struct.unpack_from(form, payload, at)
        at += struct.calcsize(form)
        return values

    def word():
        length, = take("<B")
        raw, = take(f"<{length}s")
        return raw.decode("utf-8", "ignore")

    while at < len(payload):
        flags, = take("<B")
        name, _ = word(), take("<B")
        symbol = take("<2s")[0].decode("ascii", "ignore") if flags & 8 else ""
        age, times = take("<IH")
        north, east = take("<ii") if flags & 1 else (None, None)
        course, speed = take("<HH") if flags & 2 else (None, None)
        height, = take("<i") if flags & 4 else (None,)
        found.append({"name": name, "symbol": symbol, "at": now - age, "times": times, "place": None if north is None else (north / 1e7, east / 1e7), "speed": speed,
                      "course": course, "height": height, "path": word(), "text": word()})
    return payload[0], found


def read_messages(payload, now):
    """How many there are, and the APRS messages of this answer, newest first."""
    count, at, found = int.from_bytes(payload[:2], "little"), 2, []
    while at < len(payload):
        incoming, state, tries, age = struct.unpack_from("<BBBI", payload, at)
        at, words = at + 7, []
        for _ in range(2):  # who, and the text
            length = payload[at]
            words.append(payload[at + 1:at + 1 + length].decode("utf-8", "ignore"))
            at += 1 + length
        if at > len(payload):
            raise ValueError
        found.append({"incoming": incoming == 1, "state": MESSAGE_STATES[state] if state < len(MESSAGE_STATES) else "",
                      "tries": tries, "at": None if age == NEWEST else now - age, "name": words[0], "text": words[1]})
    return count, found


def read_log(payload, now):
    """The pages of the radio amateurs in this answer, and where to go on. Everything else in the log is passed over."""
    at, found, oldest = 7, [], None
    for _record in range(payload[6]):
        number, age, source, _, flags, frequency, address, _, _ = struct.unpack_from("<IIBBBIIHH", payload, at)
        at += 23 + (8 if flags & 2 else 0)
        for _ in range(2):  # a name, and the text
            length = payload[at]
            words, at = payload[at + 1:at + 1 + length], at + 1 + length
        if at > len(payload):
            raise ValueError
        oldest = number
        if source == PAGER and ours(frequency) and age != NEWEST:
            found.append({"log": number, "at": now - age, "number": address, "later": flags >> 4 & 3 if flags & LATER else 0, "text": words.decode("ascii", "ignore")})
    return oldest, found


def read_air(payload):
    """The first part of every answer about ACARS: does the radio listen, where, how many messages it holds, and the version of its list."""
    flags, frequency, count, version = struct.unpack("<BIBI", payload[:10])
    return {"listens": bool(flags & 1), "frequency": frequency * STEP or None}, min(count, AIR_MOST), version


def read_air_message(payload, now):
    """One message of an aircraft or its ground station, how long its text is, and the piece of it that is in this answer."""
    age, flags, label, _, _, _, _, times, _, frequency, craft, flight, _, length = struct.unpack("<IB2sBBBBBBI7s6s4sH", payload[:36])
    plain = [part.decode("ascii", "ignore") for part in (label, craft, flight)]
    return {"at": now - age, "broken": bool(flags & 1), "ground": bool(flags & 2), "short": bool(flags & 12), "data": bool(flags & 16), "label": plain[0], "times": times,
            "frequency": frequency * STEP, "craft": plain[1].strip(". \0"), "flight": plain[2].strip(" \0")}, min(length, AIR_TEXT), payload[36:].decode("ascii", "ignore")


def read_picture(head):
    """What stands at the beginning of a place for pictures. None if there is no received picture, and `lines` is None while one comes in."""
    magic, form, kind, code, flags, width, lines, at, frequency, _, number = struct.unpack("<4sBBBBHHII16sI", head[:40])
    if magic != b"SSTV" or form != 1 or kind != 1 or width != PICTURE_WIDTH or not (0 < lines <= PICTURE_LINES or lines == COMING):
        return None
    return {"key": f"{number}-{at}-{frequency}", "mode": PICTURE_MODES.get(code, ""), "lines": None if lines == COMING else lines, "whole": not flags & 1,
            "frequency": frequency * STEP, "at": at}


def whole_pages(records):
    """Newest first. A long page lies in the log in up to four parts, the first one first."""
    pages = []
    for one in sorted(records, key=lambda r: r["log"]):
        if not one["later"]:
            pages.append({"number": one["number"], "at": one["at"], "text": one["text"]})
        elif start := next((page for page in reversed(pages) if page["number"] == one["number"]), None):
            start["text"] += one["text"]
    return pages[::-1]


class Driver:
    """One conversation: a request, its answer, the next request. The radio tells on its own when something changes."""

    def __init__(self, send, changed, home=None):
        self.send, self.changed, self.can, self.home = send, changed, CAN, home
        self.state, self.about, self.radio, self.receivers = "silent", "", {}, {}
        self.zones, self.channels, self.places, self.complete = {}, {}, {}, False
        self.ways, self.out, self.out_read = {}, {}, -math.inf  # what each channel sets, by its number, and where each receiver sends now
        self.later = collections.deque()  # requests that the radio was too busy for, each with its time
        self.waiting, self.queue, self.frames, self.number = None, collections.deque(), Frames(), 0
        self.begun = -math.inf  # the look before the settings are changed
        self.left = None  # a squelch that the page could not take back
        self.introduced = False  # the radio has answered what it is, with or without its number
        self.sent, self.tap = -math.inf, None  # when the last request went out, and what somebody has tapped last
        self.stations, self.messages, self.place, self.tones, self.pages = None, None, home, {}, None
        self.pages_go_on = False  # the log of the radio holds more than was read
        self.paged = self.placed = -math.inf
        self.fixed = self.rough = False
        self.gps, self.fix, self.looked_up, self.answered = None, (None, None), -math.inf, None
        self.told, self.detail, self.sky, self.peeked = ("", None, None), None, None, -math.inf
        self.acars, self.air, self.listened, self.air_version = False, None, -math.inf, None  # radio.py says whether the owner wants ACARS
        self.broadcast, self.tuned_in = None, -math.inf
        self.wants, self.pictures = lambda key: True, collections.deque()  # radio.py says which pictures it has, and takes the new ones
        self.looked_in, self.place_now, self.picture, self.got, self.coming = -math.inf, 1, None, bytearray(), None
        self.asked = self.stayed = self.said = self.read = -math.inf
        self.message, self.unit = "", None
        self.uses, self.changing = None, False  # what C is used for, once somebody has asked
        self.dry_until = None  # by then, the radio has to say that Dry TX is on
        self.squelch, self.hold, self.after, self.barred = None, None, None, False  # for the page about the squelch, while it is open
        self.scope, self.band, self.long = None, None, None  # the same for the band scope, and how long the settings of this version are
        self.saves = False  # the radio is in its Low Power Mode
        self.saver, self.saver_read = None, -math.inf  # below which percent it goes into it: 0 if it does not, or if nobody knows. None: not read yet
        self.battery, self.moved_at, self.charges = None, -math.inf, False  # its percent, when that changed, and whether it is being charged
        self.page, self.way, self.moved = None, None, None  # the page that can be left from here, the way to one, and the receivers before and since
        self.listens, self.sounds, self.fast, self.shift = False, False, False, None  # wanted, on, the speed of the cable, and a change of it
        self.hears, self.sounded, self.quiet = None, -math.inf, 0  # the receiver that is heard, when the last word about sound came, and how often none came
        self.pace, self.play = lambda speed: None, lambda sound: None  # radio.py changes the speed of the port, and takes the sound
        CHANGING.clear()
        HELD.clear()
        SHOWS.clear()

    def request(self, request, then, now, tries=1):
        self.number, self.sent = self.send(*request, self.number + 1), now
        self.waiting = {"kind": request[0], "number": self.number, "then": then, "until": now + ANSWER_S, "request": request, "tries": tries}

    def turn(self, now):
        if self.message and now - self.said > SAID_S:
            self.message = ""
        if self.dry_until and (self.radio.get("dry") or now > self.dry_until):
            self.dry_until = None
            if not self.radio.get("dry"):
                self.say("The radio does not say that Dry TX is on. Look at it.", now)
        if self.waiting:
            if now < self.waiting["until"]:
                return
            again, self.waiting = self.waiting, None
            if self.state != "ready" or again["tries"] >= TRIES:
                self.state = "lost"
                return
            if again["kind"] == WRITE:  # the radio takes the parts in order, once
                self.unchanged("The radio did not answer. Look what C is used for now.", now)
                return
            if again["then"] == self.dried and not self.dry_until:  # the page has said already that it did not work
                return
            if self.way and again["kind"] in (KEY, SLOT):
                self.stop("The radio did not answer. Look which page it shows.", now)
                return
            if again["kind"] == KEY and again["request"][1] != SIDE1_UP or again["kind"] == SLOT and len(again["request"][1]) == 2:
                self.broken("The radio did not answer. Look at its squelch.", now)
                return
            if again["kind"] not in (SLOT, TUNE) or len(again["request"][1]) == 1:
                self.request(again["request"], again["then"], now, again["tries"] + 1)
                return
            self.say("The radio did not answer. Try again.", now)  # it may have done it, and a second step would be another channel
        if self.state != "ready":
            if now - self.asked >= HELLO_S:
                self.asked = now
                self.request(hello(), self.welcome, now)
        elif self.shift:  # first of all, because the radio waits 3 seconds for it
            if now >= self.shift["at"]:
                self.request(hello(), self.shifted, now, TRIES - 1)
        elif now - self.stayed >= STAY_S:
            self.request(watch(again=self.stayed > -math.inf), None, now)
            self.stayed = now
        elif self.queue and self.queue[0][0][0] == MORE:  # the rest of a text comes first, or its end would be taken for that of the next one
            request, then = self.queue.popleft()
            self.request(request, then, now)
        elif self.hold and now >= self.hold["next"]:
            self.look_level(now)
        elif self.way and now >= self.way["next"]:
            self.look_page(now)
        elif self.band and not self.band["ends"] and now > self.band["until"]:
            self.leave_scope(now)
        elif self.later and now >= self.later[0][0]:
            self.request(*self.later.popleft()[1], now)
        elif self.queue:
            request, then = self.queue.popleft()
            if request[0] == KEY and request[1][0] == KNOB and now - self.hold["down"] > HOLD_S + 2:  # the radio lets go of SIDE1 by itself, and then the knob tunes
                self.hold["raised"] = self.hold["raised"] and not self.hold["opening"]  # the first step has not gone out
                self.broken("The radio was too slow. Look at its squelch.", now)
            elif request == (KEY, SIDE1_DOWN) and now - self.hold["looked"] > FRESH_S:  # somebody could have opened a menu, where it means something else
                if self.hold["looks"] < TRIES:
                    self.look_over(now)
                else:
                    self.broken("The radio is too slow for its squelch page.", now)
            elif request[0] == WRITE and now - self.begun > CHANGE_MOST_S:  # what was read can be old, and would take back what somebody has changed since
                self.unchanged("The radio was too slow, so nothing was changed. Try again.", now)
            elif then == self.dried and not self.dry_until:  # the page has said already that it did not work
                pass
            elif then == self.done and now - self.tap["seen"] > FRESH_S:  # the radio can be doing something else by now
                if self.tap["looks"] < TRIES:
                    self.request(*self.look_first(), now)
                else:
                    self.say("The radio was too slow, so nothing was tuned. Try again.", now)
            else:
                self.request(request, then, now)
        elif not (self.hold or self.way or self.changing or self.band) and self.sound(now):  # a new speed begins the conversation again, so nothing else may be open
            pass
        elif now - self.read >= HEARD_S:
            self.read = now
            self.request(stations(0), self.heard([]), now)
            self.queue.append((messages(0), self.written([])))
        elif self.radio.get("holds") == "Pager" and now - self.paged >= PAGES_S:
            self.paged = now
            self.request(log(NEWEST), self.logged([], 1), now)
        elif self.acars and now - self.listened >= AIR_S:
            self.listened = now
            self.request((ACARS, b""), self.aired, now)
        elif now - self.tuned_in >= ON_AIR_S and any(one["use"] == "Broadcast" and not one["off"] for one in self.receivers.values()):
            self.tuned_in = now
            self.request((STATUS, SCREEN_WORDS), self.shown(self.comes_along, b"", bytes), now)
        elif self.home and self.radio and not self.fixed and now - self.placed >= PLACE_S:
            self.placed = now
            self.request(is_at(self.home), None, now)
        elif self.long and self.battery is not None and self.battery <= max(SAVER_LEVELS) + AHEAD and now - self.saver_read >= SAVER_S and not (self.hold or self.way or self.changing):
            self.saver_read = now
            self.request((READ, USES_NOW), self.saver_told, now)
        elif self.radio and now - self.looked_up >= GPS_S:
            self.looked_up = now
            self.request((READ, GPS_RECORD), self.located, now)
        elif now - self.out_read >= OUT_S and not (self.hold or self.way or self.changing or self.band) and (free := self.free()):
            self.out_read = now
            self.queue.extend((asked_tone(number), self.toned(number, self.tones[number][0])) for number in free)
        elif (self.told[0] in ("searching", "fix") or self.can.get("opens")) and now - self.peeked >= GPS_LOOK_S:
            self.peeked = now
            self.request((STATUS, b"\x02"), self.peek, now)
        elif self.picture and now >= self.looked_in:
            self.fetch(now)
        elif now - self.looked_in >= PICTURES_S:
            self.looked_in, self.place_now = now, 1 - self.place_now
            self.request(memory(PICTURES[self.place_now], PICTURE_HEAD), self.pictured, now)

    def listen(self, on):
        """Somebody wants to hear the receivers, or not any more."""
        self.listens, self.quiet = on and "listen" in self.can, 0

    def sound(self, now):
        """One step to what is wanted: first the speed, then the sound, and back in the other order. False if there is nothing to do."""
        if self.sounds and now - self.sounded > NO_SOUND_S:
            self.sounds, self.hears, self.quiet = False, None, self.quiet + 1
            if self.quiet >= NO_SOUND_MOST and self.listens:
                self.no_sound(now)
        if self.listens != self.sounds and (self.sounds or self.fast):
            self.request((SOUND_ON, bytes([self.listens])), self.sound_set(self.listens), now)
        elif self.listens != self.fast:
            speed = FAST if self.listens else BAUD
            self.request((SPEED, struct.pack("<I", speed)), self.agreed(speed), now)
        else:
            return False
        return True

    def no_sound(self, now):
        self.listens = False
        self.say("The radio sends no sound.", now)

    def agreed(self, speed):
        def then(status, _payload, now):
            if status == OK:
                self.pace(speed)
                self.shift = {"speed": speed, "at": now + CHANGE_S}
            elif self.listens:
                self.no_sound(now)
            else:
                self.state = "lost"
        return then

    def shifted(self, status, payload, _now):
        """The radio has answered at the new speed. It has forgotten its listener with that, so it is told again."""
        about = read_hello(payload)
        if status != OK or about["protocol"] != PROTOCOL or not about["open"]:
            self.state = "lost"
            return
        self.fast, self.shift, self.sounds, self.stayed = self.shift["speed"] == FAST, None, False, -math.inf

    def sound_set(self, on):
        def then(status, payload, now):
            if status != OK or on and struct.unpack("<HH", payload[:4]) != (SOUND_RATE, SOUND_BLOCK):
                self.sounds = False
                if on:
                    self.no_sound(now)
            else:
                self.sounds, self.sounded, self.hears = on, now, None
        return then

    def sound_came(self, payload, now):
        """A block with the receiver that is heard, or only a word that nobody is."""
        if not self.sounds or len(payload) not in (SOUND_HEAD, SOUND_HEAD + SOUND_BLOCK):
            return
        self.sounded, self.quiet = now, 0
        self.hears = payload[2] if len(payload) > SOUND_HEAD and payload[2] < 3 else None
        if len(payload) > SOUND_HEAD and self.listens:
            self.play(payload[SOUND_HEAD:])

    def hear_air(self, on):
        """The owner has switched ACARS on or off. Off, nothing of it is asked, and what was there is gone."""
        if on != self.acars:
            self.acars, self.air, self.listened, self.air_version = on, None, -math.inf, None

    def aired(self, status, payload, now):
        """Only the head. The messages are read when the list has changed."""
        if not self.acars:
            return
        if status != OK:
            if status != BUSY:
                self.air, self.listened = {"old": True}, math.inf  # the firmware does not know this
            return
        head, count, version = read_air(payload)
        self.air = {**head, "old": False, "messages": (self.air or {}).get("messages", [])}
        if version != self.air_version:
            if count:
                self.queue.append((air(0, 0), self.airing(version, [], None, "")))
            else:
                self.air_version, self.air["messages"] = version, []

    def airing(self, version, before, one, text):
        """One message after the other, a long one in pieces. A list that has changed meanwhile is read again from its beginning, with the next look."""
        def then(status, payload, now):
            if status != OK or not self.acars or not self.air:
                return
            _, count, still = read_air(payload)
            message, length, piece = read_air_message(payload[10:], now)
            if still != version:
                self.listened = -math.inf
                return
            whole = text + piece
            if piece and len(whole) < length:
                self.queue.append((air(len(before), len(whole)), self.airing(version, before, message, whole)))
                return
            every = [*before, {**(one or message), "text": whole}]
            if len(every) < count:
                self.queue.append((air(len(every), 0), self.airing(version, every, None, "")))
            else:
                self.air["messages"], self.air_version = every, version
        return then

    def located(self, status, payload, now):
        if status == OK:
            kind, age = read_fix(payload)
            self.fix = kind, None if age is None else now - age
            self.know()
        elif status != BUSY:
            self.looked_up = math.inf  # an older firmware does not know this

    def peek(self, status, payload, _now):
        words = read_status(payload) if status == OK else {}
        shows = words.get("scr")
        if shows == "Home":
            if any(number in self.receivers and not self.receivers[number]["off"] for number in rests(words)):
                self.queue.append(((STATUS, SCREEN_WORDS), self.shown(self.saving, b"")))
            else:
                self.saves = False
        if status == OK and not self.way:
            self.page = {"Gps": self.page if self.page in ("GPS", "Sky") else "GPS", "Acars": "ACARS", "Sstv": "SSTV"}.get(shows)
            self.moved = self.page and self.moved
        if shows == "Gps":
            self.queue.append(((STATUS, SCREEN_DRAWN), self.shown(self.drawn, b"")))

    def saver_told(self, status, payload, now):
        if status == BUSY:
            self.saver_read = now - SAVER_S + BUSY_S
        else:
            self.saver = read_saver(payload, self.long) if status == OK and len(payload) > 2 else 0

    def charged(self, percent, now):
        """Finds out from its percent whether the battery is being charged: the last step was one up."""
        if percent is not None and percent != self.battery:
            self.charges = self.battery is not None and percent == self.battery + 1 and now - self.moved_at >= RISE_LEAST_S
            self.battery, self.moved_at = percent, now

    def weak(self):
        """The battery should be charged soon, and nobody does it yet."""
        if self.charges or self.battery is None or self.long and self.saver is None:
            return False
        return self.radio.get("low", False) or self.battery <= (self.saver + AHEAD if self.saver else WEAK)

    def saving(self, text, _now):
        self.saves = bool(SAVER_HOME.match(text))

    def comes_along(self, raw, now):
        found = read_broadcast(raw)
        one = found and self.receivers.get(found["receiver"])
        if one and one["use"] == "Broadcast":
            name = one["name"].strip()
            self.broadcast = {**found, "text": "" if found["text"].strip() == name else found["text"], "frequency": one["frequency"], "at": now}

    def on_air(self, number, now):
        """What comes along with the broadcast station on this receiver, as long as it is fresh and of the same station. It is not kept."""
        found, one = self.broadcast, self.receivers.get(number)
        if not found or not one or found["receiver"] != number or one["use"] != "Broadcast" or one["off"] or one["frequency"] != found["frequency"] or now - found["at"] > ON_AIR_OLD_S:
            return None
        return {key: found[key] for key in ("text", "stereo", "signal", "ratio")}

    def shown(self, then, before, kind=str):
        """Collects the text about the screen, which comes in pieces."""
        def got(status, payload, now):
            text = before + payload[1:]
            if status != OK or len(text) > SCREEN_MOST or (payload[0] and not payload[1:]):
                return
            if payload[0]:
                self.queue.appendleft(((MORE, b""), self.shown(then, text, kind)))
            else:
                then(text if kind is bytes else text.decode("utf-8", "ignore"), now)
        return got

    def drawn(self, text, now):
        page = screen_page(text)
        if page and not self.way:
            self.page = page
        if page == "GPS" and (found := read_position(text)):
            self.detail = {**found, "at": now}
        elif page == "Sky" and (found := read_sky(text)) and (found["seen"] or not self.fixed):  # just opened, the page is still empty, although the radio has a fix
            self.sky = {**found, "at": now}

    def know(self):
        """What the page may know of the GPS. Without a fix, the radio still tells a place if one is stored in it, or if it has been told one."""
        state, used, place = self.told
        kind, at = self.fix
        told = kind == GIVEN or bool(place and self.home) and all(abs(a - b) < 1e-6 for a, b in zip(place, self.home, strict=True))
        self.gps = {"state": state, "used": used, "fix": f"{kind}D" if self.fixed and kind in (2, 3) else "", "at": at if self.fixed else None,
                    "from": "" if not place else "gps" if self.fixed else "given" if told else "stored"}

    def pictured(self, status, payload, now):
        """The head of one place for pictures."""
        if status != OK:
            self.looked_in = now + 1 if status == BUSY else math.inf  # an older firmware does not know this
            return
        found = read_picture(payload)
        if self.picture:  # all its points are here. Is it still the same one?
            if found == self.picture:
                self.pictures.append((found, bytes(self.got)))
            self.picture = None
        elif found and found["lines"] is None:
            if not self.coming or self.coming[0] != found["key"]:
                self.coming = found["key"], self.place_now, now
        else:
            if self.coming and self.coming[1] == self.place_now:
                self.coming = None
            if found and self.wants(found["key"]):
                self.picture, self.got = found, bytearray()

    def receiving(self, now):
        """A picture is coming in. If the radio was switched off in the middle, it stays unfinished in the memory, so not for ever."""
        return self.coming is not None and now - self.coming[2] < PICTURE_LONGEST_S

    def fetch(self, now):
        """The next piece of the picture. Everything else goes first, so that a tap does not have to wait for it."""
        missing = self.picture["lines"] * PICTURE_WIDTH * 2 - len(self.got)
        if missing:
            self.request(memory(PICTURES[self.place_now] + PICTURE_AT + len(self.got), min(missing, PIECE)), self.fetched(min(missing, PIECE)), now)
        else:
            self.request(memory(PICTURES[self.place_now], PICTURE_HEAD), self.pictured, now)

    def fetched(self, length):
        def then(status, payload, now):
            if status == OK and len(payload) == length:
                self.got += payload
            elif status == BUSY:
                self.looked_in = now + 1  # it is writing
            else:
                self.picture, self.looked_in = None, now
        return then

    def say(self, message, now):
        self.message, self.said = message, now

    def stand(self, home):
        """Another place for a radio without a fix. It hears of it at once."""
        self.home, self.placed = home, -math.inf
        if not self.fixed:
            self.place = home

    def feed(self, data, now):
        for kind, number, payload in self.frames.feed(data):
            self.answered = now
            with contextlib.suppress(ValueError, IndexError, struct.error):  # half an answer is no answer
                if kind == SOUND_DATA:
                    self.sound_came(payload, now)
                elif kind == EVENT:
                    if self.state == "ready" and payload[0] == 6:
                        self.news(*read_parts(payload[1:]), now)
                    elif self.band and payload[0] == SCOPE_EVENT:
                        self.swept(*read_scope(payload[1:]))
                elif self.waiting and kind == self.waiting["kind"] | 0x80 and number == self.waiting["number"]:
                    then, self.waiting = self.waiting["then"], None
                    if then:
                        then(payload[0], payload[1:], now)

    def news(self, radio, slots, now):
        if radio:
            self.radio, place, state, used = radio
            self.charged(self.radio["percent"], now)
            self.fixed = state == GPS[FIX]
            self.told = state, used, place
            self.know()
            self.place, self.rough = place or self.home, not self.fixed and self.home is not None
            if self.radio["holds"] != "Pager":
                self.pages = None
        for number, slot in slots.items():
            if slot["use"] == "APRS":  # it is held, and the radio says for what
                holder = self.radio.get("holds", "APRS")
                slot = {**slot, "use": holder, "locked": f"The radio holds this receiver for {holder}."}
            tuned_to = slot["channel"], slot["frequency"]
            if self.tones.get(number, (None,))[0] != tuned_to and not slot["scans"]:
                self.tones[number], self.out[number] = (tuned_to, ""), None
                self.queue = collections.deque(entry for entry in self.queue if entry[0] != asked_tone(number))  # only the newest counts
                self.queue.append((asked_tone(number), self.toned(number, tuned_to)))
            self.receivers[number] = {"label": "ABC"[number], **slot, "tone": "" if slot["scans"] else self.tones[number][1], "out": None if slot["scans"] else self.out.get(number)}
            self.changed(number, self.receivers[number], now)

    def free(self):
        """The receivers that are tuned by frequency and not used for something else."""
        return [number for number, one in self.receivers.items() if one["channel"] is None and not one["use"] and not one["scans"]]

    def toned(self, number, tuned_to):
        def then(status, payload, _now):
            if status == OK and self.tones[number][0] == tuned_to:
                self.tones[number], self.out[number] = (tuned_to, read_tone(payload)), read_out(payload)
                self.receivers[number].update(tone=self.tones[number][1], out=self.out[number])
        return then

    def welcome(self, status, payload, _now):
        about = read_hello(payload)
        if status != OK or about["protocol"] != PROTOCOL:
            self.state = "other"
        elif about["open"]:
            self.state, self.about = "ready", about["firmware"]
            self.long = SETTINGS_OF.get(self.about.lstrip("v"))
            self.can = {name: what for name, what in CAN.items() if name != "scope" and (self.long or name not in ("use", "squelch", "opens"))}
            if not about["sound"]:
                del self.can["listen"]
            self.queue.append(((INFO, b""), self.known))
            self.queue.append(((SCOPE, SCOPE_NOW), self.has_scope))
            self.queue.append((many(ZONES, 0), self.listed(ZONES, 0)))
            self.queue.append((many(CHANNELS, 0), self.listed(CHANNELS, 0)))
            self.queue.append((many(PLACES, 0), self.listed(PLACES, 0)))

    def has_scope(self, status, _payload, _now):
        """A firmware before 0.9.19 does not know this request."""
        if status == OK:
            self.can = {**self.can, "scope": CAN["scope"]}

    def known(self, status, payload, now):
        if status == BUSY:  # that is no answer yet
            self.later.append((now + BUSY_S, ((INFO, b""), self.known)))
            return
        self.introduced = True
        if status == OK:
            self.unit = read_unit(payload)

    def listed(self, what, first, tries=1):
        found, most = {CHANNELS: self.channels, ZONES: self.zones, PLACES: self.places}[what], LISTS[what]

        def then(status, payload, now):
            following, records = NONE16, []  # an older firmware does not know this list
            if first or status not in (UNKNOWN, WRONG):
                try:
                    if status != OK:
                        raise ValueError
                    following, records = read_list(what, payload)
                except (ValueError, struct.error):  # busy, or something was lost on the way. That is not the end of the list
                    if status == BUSY or tries < LIST_TRIES:
                        self.later.append((now + BUSY_S, (many(what, first), self.listed(what, first, tries + (status != BUSY)))))
                    return
            for number, *rest in records:
                if number < most:
                    found[number] = rest[:3] if what == CHANNELS else rest[0]
                    if what == CHANNELS and rest[3]:
                        self.ways[number] = rest[3]
            if first < following < most:
                self.queue.append((many(what, following), self.listed(what, following)))
            elif what == CHANNELS:
                self.complete = True
        return then

    def heard(self, before):
        """One look at the whole list, in a few answers. The page gets it when it is complete."""
        def then(status, payload, now):
            if status != OK:
                if status != BUSY:  # then the next look is in some seconds, as always
                    self.read = math.inf  # an older firmware does not know this
                return
            count, more = read_stations(payload, now)
            every = before + more
            if more and len(every) < min(count, HEARD_MOST):
                self.queue.append((stations(len(every)), self.heard(every)))
            else:
                self.stations = list({s["name"]: s for s in reversed(every)}.values())  # somebody heard meanwhile moves the others down
        return then

    def written(self, before):
        """The same for the messages. Only a look: a message stays new until somebody opens it on the radio."""
        def then(status, payload, now):
            if status != OK:
                return
            count, more = read_messages(payload, now)
            every = before + more
            if more and len(every) < min(count, MESSAGES_MOST):
                self.queue.append((messages(len(every)), self.written(every)))
            else:
                self.messages = every[:MESSAGES_MOST]
        return then

    def logged(self, before, looks):
        def then(status, payload, now):
            if status != OK or self.radio.get("holds") != "Pager":
                return
            oldest, more = read_log(payload, now)
            every = before + more
            if oldest and looks < PAGES_LOOKS:
                self.queue.append((log(oldest), self.logged(every, looks + 1)))
            else:
                self.pages, self.pages_go_on = whole_pages(every), bool(oldest)
        return then

    def do(self, wish, receiver, value, now):
        """One wish that radio.py has checked. Before it, a look at what the radio is doing."""
        if self.way:
            self.say(OPENING, now)
            return
        if self.hold and wish != "mute":  # first let go of SIDE1
            self.finish_first(lambda later: self.do(wish, receiver, value, later), now)
            return
        if self.band:
            self.leave_scope(now, lambda later: self.do(wish, receiver, value, later))
            return
        if wish == "mode" and not LOWEST <= self.receivers[receiver]["frequency"] // STEP <= HIGHEST:  # it can have changed since radio.py has looked
            self.say("The receiver is on a frequency that cannot be set from here.", now)
            return
        request = {"channel": lambda: to_channel(receiver, value), "frequency": lambda: tuned(receiver, value),
                   "mode": lambda: heard_as(receiver, self.receivers[receiver]["frequency"], value),
                   "step": lambda: turned(receiver, BY_STEP, value), "zone": lambda: turned(receiver, BY_ZONE, value),
                   "scan": lambda: turned(receiver, SCAN, int(value)), "mute": lambda: turned(receiver, SOUND, int(value)), "off": lambda: turned(receiver, SOUND, 2 if value else 0)}[wish]()
        before, self.tap = self.tap, {"request": request, "pages": ["Squelch"] if wish == "mute" else [], "seen": -math.inf, "looks": 0, "look": None}
        # The newest tap counts. But the page about the squelch waits for the answer to its own look, so that one stays
        self.queue = collections.deque(entry for entry in self.queue if entry[0][0] not in ((MORE,) if self.hold else (STATUS, MORE)) and entry[1] != self.done and not (before and entry[1] is before["look"]))
        self.queue.appendleft(self.look_first())

    def look_first(self):
        """A look at what the radio is doing, and then the newest tap. If that has to wait, the look gets old, so `turn` looks again before it lets the tap go."""
        tap = self.tap

        def ready():
            if self.tap is tap:
                tap["seen"] = self.sent  # what the answer tells is no older than its question
                self.queue.appendleft((tap["request"], self.done))
        tap["looks"] += 1
        tap["look"] = self.looked(ready, *tap["pages"])
        return (STATUS, b"\x02"), tap["look"]

    def looked(self, then_do, *also):
        """The radio could be repeating what it hears, or somebody holds it and is in a menu. Then nothing is tuned."""
        def then(status, payload, now):
            doing = read_status(payload) if status == OK else {}
            if doing.get("keyed") != "-":
                self.say("The radio is transmitting. Tune it afterwards.", now)
            elif doing.get("xb") != "0":
                self.say("The radio works as a repeater. Tuning would change where it transmits.", now)
            elif doing.get("scr") not in ("Home", "Scan", *also):
                self.say("The radio shows another page. Go back to its first page.", now)
            else:
                then_do()
        return then

    def dry_on(self, now):
        """Switches Dry TX on. The way back is only on the radio. Whether it is on, the page learns from the state of the radio and not from the answer."""
        if self.way or self.changing:
            self.say("The radio is busy. Try again.", now)
        elif self.hold:
            self.finish_first(self.dry_on, now)
        elif self.band:
            self.leave_scope(now, self.dry_on)
        elif self.radio.get("sends"):
            self.say("The radio is transmitting. Try again afterwards.", now)
        elif not self.radio.get("dry") and not self.dry_until:
            self.message, self.dry_until = "", now + DRY_S
            self.queue.insert(int(bool(self.queue) and self.queue[0][0][0] == MORE), ((LINE, DRY_ON), self.dried))  # first of all, but not into the middle of a text

    def dried(self, status, _payload, now):
        if status != OK:
            self.dry_until = None
            self.say("The radio is busy. Try again." if status == BUSY else f"This firmware does not take that from here. On the radio: {CAN['dry']}.", now)

    def look_uses(self):
        """For the page that asks what C is used for. Nothing changes."""
        def switches(status, payload, _now):
            self.uses = read_uses(payload, self.long) if status == OK else None
            if self.uses:
                self.queue.appendleft(((READ, APRS_SENDS), sends))

        def sends(status, payload, _now):
            self.uses = {**self.uses, **read_sends(payload)} if status == OK and self.uses else None

        if not self.changing:
            self.queue.appendleft(((READ, USES_NOW), switches))

    def use(self, name, now, pager=None, shown=None):
        """C as a channel, for APRS or as a pager, and this one on another frequency if `pager` has one. APRS only if the radio would transmit just what the page has shown before the question.

        `shown` is that, when the squelch or the scope had to end first, because the page can have asked the radio again meanwhile."""
        shown = shown or self.uses
        if self.changing or self.way:
            return
        if not shown or "sends" not in shown:
            self.say("The radio has not told yet what C is used for. Try again.", now)
            return
        if self.hold:
            self.finish_first(lambda later: self.use(name, later, pager, shown), now)
            return
        if self.band:
            self.leave_scope(now, lambda later: self.use(name, later, pager, shown))
            return
        self.queue = collections.deque(entry for entry in self.queue if entry[0][0] not in (STATUS, MORE))
        self.queue.appendleft(((STATUS, b"\x02"), self.looked(lambda: self.begin(name, shown, pager))))

    def begin(self, name, shown, pager):
        def still(status, payload, now):
            if status != OK or any(shown[key] != value for key, value in read_sends(payload).items()):
                self.unchanged("The APRS settings of the radio have changed. Look at them again.", now)
            else:
                self.queue.appendleft(((READ, SETTINGS_PARTS[0]), self.gathered(name, pager, b"")))
        self.changing, self.begun = True, self.sent
        self.queue.appendleft(((READ, APRS_SENDS), still))

    def unchanged(self, why, now):
        CHANGING.clear()
        self.changing, self.uses = False, None
        self.say(why, now)

    def gathered(self, name, pager, before):
        """The settings as they are right now, so that nothing that somebody has just changed on the radio is lost."""
        def then(status, payload, now):
            whole = before + payload[2:]
            if status != OK or payload[:2] != struct.pack("<H", self.long) or len(whole) != min(len(before) + PART, self.long):
                self.unchanged("The radio is busy. Try again." if status == BUSY else "The settings of the radio are not as expected, so nothing was changed.", now)
            elif len(whole) < self.long:
                self.queue.appendleft(((READ, SETTINGS_PARTS[len(whole) // PART]), self.gathered(name, pager, whole)))
            elif whole[TRACKER_ON] > 1 and self.long != SETTINGS_OF["0.9.18"]:
                self.unchanged("Switch Tracker off on the radio first. Only there it gives its beacons back.", now)
            elif max(whole[i] for i in SWITCHES) > 1:
                self.unchanged("The settings of the radio are not as expected, so nothing was changed.", now)
            else:
                CHANGING[:] = whole
                new = bytearray(whole)
                for i in SWITCHES:
                    new[i] = int(i == USES[name])
                if pager:
                    struct.pack_into("<I", new, PAGER_AT, pager // STEP)
                self.write([*SWITCHES, *(PAGER_BYTES if pager else ())], bytes(new), 0)
        return then

    def write(self, meant, new, at):
        def then(status, payload, now):
            if status != OK:
                self.unchanged("The radio is busy. Try again." if status == BUSY else payload.decode("ascii", "ignore") if status == INVALID and payload else "The radio has refused this.", now)
            elif at + PART < self.long:
                self.write(meant, new, at + PART)
            else:
                CHANGING.clear()
                self.queue.appendleft(((READ, SETTINGS_PARTS[0]), self.compared(meant, new, b"")))
        self.queue.appendleft(((WRITE, struct.pack("<BHHH", SETTINGS, 0, at, self.long) + new[at:at + PART]), then))

    def compared(self, meant, new, before):
        """Reads all of it back. Each byte has to be the one that was sent. `meant` are those that this was about."""
        def then(status, payload, now):
            whole = before + payload[2:]
            if status != OK or payload[:2] != struct.pack("<H", self.long) or len(whole) != min(len(before) + PART, self.long):
                self.unchanged("The radio does not say what it has kept. Look at its settings.", now)
            elif len(whole) < self.long:
                self.queue.appendleft(((READ, SETTINGS_PARTS[len(whole) // PART]), self.compared(meant, new, whole)))
            elif any(whole[i] != new[i] for i in meant):
                self.unchanged("The radio has not taken this. Look what C is used for now.", now)
            else:
                different = sum(a != b for a, b in zip(whole, new, strict=True))
                self.unchanged(f"Something else in the settings of the radio is different now, too ({different} bytes). Look at them." if different else "", now)
        return then

    def hold_squelch(self, receiver, level, now):
        """The page about the squelch is open, and says so every 2 seconds. With a level, somebody has tapped it."""
        if self.hold:
            if self.hold["receiver"] != receiver:
                self.hold["over"] = True
            elif not self.hold["over"]:
                self.hold["until"] = now + PAGE_S
                if level is not None and self.squelch and self.squelch["level"] is not None:
                    self.hold.update(want=level, sure=True)
                    if not self.hold["opening"]:  # while SIDE1 is pressed again, there is no page to look at
                        self.hold["next"] = min(self.hold["next"], now + SETTLE_S)
        elif self.band:
            self.leave_scope(now, lambda later: self.hold_squelch(receiver, level, later))
        elif self.saves:
            self.squelch = {"receiver": receiver, "level": None, "why": SAVER}
        elif not self.changing and not self.barred and not self.way:
            self.hold = {"receiver": receiver, "until": now + PAGE_S, "next": math.inf, "want": None, "last": None, "opening": True, "sure": True, "own": None, "over": False,
                         "letting": False, "down": None, "turned": False, "steps": 0, "waits": 0, "before": self.radio.get("active"), "raised": False, "channel": None, "looked": -math.inf, "looks": 0}
            self.queue = collections.deque(entry for entry in self.queue if entry[0][0] not in (STATUS, MORE))
            self.queue.appendleft(((STATUS, b"\x02"), self.mine(self.at_home)))

    def open(self, goal, receiver, now):
        """Opens a page on the radio, or goes back to its first one. SSTV listens to the active receiver, so `receiver` becomes that."""
        if self.way or self.changing:
            self.say(OPENING, now)
        elif self.saves:
            self.say(SAVER, now)
        elif self.hold:
            self.finish_first(lambda later: self.open(goal, receiver, later), now)
        elif self.band:
            self.leave_scope(now, lambda later: self.open(goal, receiver, later))
        else:
            self.message = ""
            self.way = {"goal": goal, "receiver": receiver, "until": now + WAY_S, "next": math.inf, "asked": now, "from": None, "due": None, "late": now, "been": set()}
            self.queue = collections.deque(entry for entry in self.queue if entry[0][0] not in (STATUS, MORE))
            self.queue.appendleft(((STATUS, b"\x02"), self.may_open))

    def may_open(self, status, payload, now):
        ready = []
        self.looked(lambda: ready.append(True), "Gps", "Acars", "Sstv")(status, payload, now)
        if ready and self.way:
            self.way["next"] = now
        else:
            self.way = None

    def look_page(self, now):
        self.way.update(asked=now, next=now + REACT_S)  # should this look get lost
        if now > self.way["until"]:
            self.stop("The radio has not opened the page. Look at it.", now)
        else:
            self.request((STATUS, SCREEN_WORDS), self.shown(self.page_seen, b""), now)

    def page_seen(self, text, now):
        """One step of the way. Whenever the radio shows something else than expected, it ends here, and no more key goes out."""
        way, (page, state, menu) = self.way, read_page(text)
        lines = {line.split(" ", 1)[0] for line in text.splitlines()}
        if not way:
            return
        if now - way["asked"] > FRESH_S:  # somebody could have pressed a key meanwhile
            way["next"] = now
        elif state.get("keyed") != "-" or state.get("locked") != "0":
            self.stop("The keys of the radio are locked." if state.get("keyed") == "-" else "The radio is transmitting. Try again afterwards.", now)
        elif way["due"] and page == way["from"]:
            if now < way["late"]:
                way["next"] = now + SETTLE_S
            else:
                self.stop("The radio has not taken a key. Look at it.", now)
        elif page is None or way["due"] and page != way["due"]:
            self.stop("The radio shows another page than expected. Look at it.", now)
        elif page == way["goal"]:
            self.arrived(page, state, now)
        elif page in way["been"]:
            self.stop("The radio shows another page than expected. Look at it.", now)
        elif page in WAYS and not (page, way["goal"]) == ("GPS", "Sky"):
            self.press_on(page, BACK, "Home", now)
        elif way["goal"] == "Home":
            self.stop("The radio shows another page than expected. Look at it.", now)
        elif page != "Home":
            self.press_on(page, *WAYS[way["goal"]][page], now)
        elif state.get("mode") not in HOME_MODES:
            self.stop(f"The radio is busy with something else ({named({state.get('mode', '')})}). Go back to its first page.", now)
        elif (use := self.usable(way["receiver"], "ABC".find(state.get("active", "-")))) is None:
            self.stop("The radio has no receiver for this. Switch A or B on.", now)
        elif "ABC"[use] != state.get("active"):
            before = self.moved[0] if self.moved else "ABC".find(state.get("active", "-"))
            self.moved = before, use
            way["next"] = math.inf
            self.queue.appendleft((active(use), self.stepped))
        elif menu:
            self.press_on(page, *WAYS[way["goal"]][page], now)
        elif now < way["late"] + 2 * REACT_S:  # a word of the radio lies over its page for a moment
            way["next"] = now + SETTLE_S
        else:
            self.stop(f"The radio shows something over its first page ({named(lines - HOME_LINES | (lines & {'toast'}) or {'hints'})}). Look at it.", now)

    def usable(self, wanted, now_active):
        """With a receiver that the radio holds for APRS, MENU opens the list of the stations. For the pictures, the chosen receiver is the one that listens."""
        free = [number for number, one in sorted(self.receivers.items()) if not one["use"] and not one["off"]]
        order = [wanted, now_active] if self.way["goal"] == "SSTV" else [now_active]
        return next((number for number in [*order, *free] if number in free), None)

    def press_on(self, page, pressed, due, now):
        self.way["been"].add(page)
        self.way.update({"from": page, "due": due, "late": now + REACT_S, "next": math.inf})
        SHOWS[:] = [page]
        try:
            self.request((KEY, pressed), self.stepped, now)
        finally:
            SHOWS.clear()

    def stepped(self, status, payload, now):
        if not self.way:
            return
        if status == OK:
            self.way["next"] = now
        else:
            self.stop("The radio is busy. Try again." if status == BUSY else payload.decode("ascii", "ignore") or "The radio has refused this.", now)

    def arrived(self, page, state, now):
        self.way, self.page = None, page if page != "Home" else None
        self.peeked = self.listened = -math.inf
        if page == "Home" and self.moved:
            (before, since), self.moved = self.moved, None
            if state.get("active") == "ABC"[since] and before in self.receivers:  # not if somebody has chosen another one
                self.queue.appendleft((active(before), None))

    def stop(self, why, now):
        """No more key. The menu of the radio closes by itself after 30 seconds."""
        if self.moved and not self.way["been"]:  # nothing has been pressed yet
            if self.moved[0] in self.receivers:  # the radio can name no active one
                self.queue.appendleft((active(self.moved[0]), None))
            self.moved = None
        self.way = None
        self.peeked = -math.inf
        self.say(why, now)

    def raised(self, lost):
        """For radio.py, after each turn and when the connection is `lost`: the receiver whose squelch may be one step higher now, because the step that opens the page
        was not taken back, the level from before if its channel keeps one, or None, and the number of that channel. Told once. Otherwise None."""
        if lost:
            self.remember_step()
        left, self.left = self.left, None
        return left

    def remember_step(self):
        if self.hold and self.hold["raised"]:
            self.left = self.hold["receiver"], self.hold["own"], self.hold["channel"]

    def leave_squelch(self, _now):
        self.barred = False
        if self.hold:
            self.hold["over"] = True
        else:
            self.squelch = None

    def finish_first(self, then, now):
        self.after, self.hold["over"] = then, True
        self.leave_squelch(now)

    def at_home(self, status, payload, now):
        """Only on its first page SIDE1 and the knob mean the squelch, and nothing is done while the radio transmits."""
        ready = []
        self.looked(lambda: ready.append(True))(status, payload, now)
        if not ready or read_status(payload).get("scr") != "Home":
            self.squelch = {"receiver": self.hold["receiver"], "level": None, "why": self.message or "The radio scans. Stop that first."}
            self.finish(now)
        else:  # also if it seems to be the active one already: what the radio has told can be a moment old
            self.queue.appendleft((active(self.hold["receiver"]), self.sure(self.look_over)))

    def look_over(self, now):
        """What lies over the first page, and whether the channel keeps a level of its own. Turning the knob would then change the stored channel."""
        def seen(text, now):
            channel = self.receivers.get(self.hold["receiver"], {}).get("channel")
            if channel != self.hold["channel"]:  # a level that was meant for the channel before must not go into this one
                self.hold.update(channel=channel, own=None, want=None)
            if not bare_home(text):
                state = read_page(text)[1]
                if SAVER_HOME.match(text):
                    self.saves = True
                    self.broken(SAVER, now)
                    return
                over = named({line.split(" ", 1)[0] for line in text.splitlines()} - HOME_LINES or {state.get("mode", "")})
                self.broken(f"The radio shows something over its first page ({over}). Look at it, then go back and try again.", now)
            elif channel is None:
                self.press(now)
            else:
                self.queue.appendleft(((READ_MANY, struct.pack("<BHH", CHANNELS, channel, 1)), self.mine(kept(channel))))

        def kept(channel):
            def then(status, payload, now):
                if status == OK:
                    self.hold["own"] = read_own_level(payload, channel)
                    self.press(now)
                else:
                    self.broken("The radio is busy. Go back and try again.", now)
            return then
        self.hold.update(next=now + 3, looked=now, looks=self.hold["looks"] + 1)  # should this look get lost
        self.queue.appendleft(((STATUS, SCREEN_WORDS), self.shown(self.mine(seen), b"")))

    def mine(self, then):
        """An answer counts only as long as the squelch page that has asked for it is open. It can be late."""
        hold = self.hold

        def got(*answer):
            if self.hold is hold and not hold["letting"]:
                then(*answer)
        return got

    def sure(self, then):
        """Goes on only if the radio has done it. What it refuses, it has not done."""
        def got(status, payload, now):
            if status == OK:
                then(now)
            else:
                self.broken("The radio is busy. Go back and try again." if status == BUSY else payload.decode("ascii", "ignore") or "The radio has refused this.", now)
        return self.mine(got)

    def press(self, _now):
        """SIDE1 down, and one step up, because the radio opens its squelch page only with a step. It is taken back at once."""
        def held(now):
            HELD.add(SIDE1_DOWN)
            self.hold.update(down=now, raised=True)
            self.turn_knob(1)
        self.hold.update(opening=True, last=None, turned=False, next=math.inf)
        self.queue.appendleft(((KEY, SIDE1_DOWN), self.sure(held)))

    def turn_knob(self, steps):
        def turned(now):
            self.hold.update(turned=True, next=now)

        def told(status, payload, now):
            if status != OK and self.hold["opening"]:  # there was no step
                self.hold["raised"] = False
            self.sure(turned)(status, payload, now)
        self.hold["next"] = math.inf
        self.queue.appendleft(((KEY, struct.pack("<Bb", KNOB, steps)), self.mine(told)))

    def look_level(self, now):
        if self.hold["letting"]:
            self.let_go(now)
        else:
            self.hold["next"] = now + 3 * LEVEL_S  # should this look get lost
            self.request((STATUS, SCREEN_DRAWN), self.shown(self.mine(self.level_seen), b""), now)

    def level_seen(self, text, now):
        hold, found = self.hold, read_squelch(text)
        if not found:  # somebody has pressed a key of the radio, or SIDE1 means something else now
            self.broken("The radio has left its squelch page. Look at its squelch and its frequency.", now)
            return
        level = found["level"]
        if hold["opening"]:
            if level != hold["last"]:  # only what it says twice counts
                hold.update(last=level, next=now + SETTLE_S)
                return
            hold["opening"] = False
            if hold["own"] is not None and level != min(hold["own"] + 1, LEVELS - 1):  # it has left that channel meanwhile
                hold["own"] = None
            if hold["want"] is None and hold["own"] is not None:
                hold["want"] = hold["own"]
            elif hold["want"] is None:  # one step back. From the highest level, there was perhaps no step
                hold.update(want=max(0, level - 1) if level < LEVELS - 1 else level, sure=level < LEVELS - 1)
        if hold["want"] not in (None, level):
            if hold["waits"]:
                hold.update(waits=hold["waits"] - 1, next=now + SETTLE_S)
                return
            if hold["steps"] < 2:
                hold.update(steps=hold["steps"] + 1, waits=4)
                self.turn_knob(hold["want"] - level)
                return
            self.say("The radio has not taken this level.", now)
        hold.update(want=None, steps=0, waits=0, next=now + LEVEL_S, raised=hold["want"] not in (None, level))
        self.squelch = {"receiver": hold["receiver"], "why": "", "sure": hold["sure"], "stored": hold["own"] is not None, **found}
        if hold["over"] or now > hold["until"]:
            self.let_go(now)
        elif now - hold["down"] > HOLD_S:
            hold["want"] = level
            HELD.clear()
            hold["next"] = math.inf
            hold.update(opening=True, looks=0)
            self.queue.appendleft(((KEY, SIDE1_UP), self.sure(self.look_over)))

    def let_go(self, now):
        """SIDE1 up, and the receiver that was the active one before is it again."""
        hold = self.hold
        hold["letting"] = True
        self.queue = collections.deque(entry for entry in self.queue if entry[0][0] != KEY)  # a key that still waits must not follow
        if hold["down"] is not None and not hold["turned"] and now - hold["down"] < LONG_S:
            hold["next"] = hold["down"] + LONG_S
            return

        def up(_status, _payload, now):
            if hold["before"] not in (None, hold["receiver"]) and self.radio.get("active") in (hold["before"], hold["receiver"]):  # not if somebody has chosen a third one
                self.queue.appendleft((active(hold["before"]), lambda _status, _payload, now: self.finish(now)))
            else:
                self.finish(now)
        hold["next"] = math.inf
        HELD.clear()
        self.queue.appendleft(((KEY, SIDE1_UP), up))

    def broken(self, why, now):
        """Not again by itself: each try turns the knob by a step. Whoever leaves the page and comes back tries again."""
        if not self.hold or self.hold["letting"]:
            self.finish(now)
            return
        self.barred = not self.hold["over"]
        self.squelch = {"receiver": self.hold["receiver"], "level": None, "why": why}
        self.let_go(now)

    def finish(self, now):
        over, then = self.hold and self.hold["over"], self.after
        self.remember_step()
        self.hold = self.after = None
        HELD.clear()
        if over or self.squelch and self.squelch["level"] is not None:
            self.squelch = None
        if then:
            then(now)

    def hold_scope(self, aim, now):
        """The page with the band scope is open, and says so every 2 seconds. With an aim, the middle and the step in Hz, somebody has tapped one.

        Without, the scope stays where it is, because somebody can also turn it at the radio."""
        if self.band and self.band["ends"]:
            return
        if self.band:
            self.band["until"] = now + PAGE_S
        if aim is None or self.band and self.band["runs"] and self.band["aim"] == aim:
            return
        if self.way or self.changing:
            self.scope = {**NO_SWEEP, "why": OPENING}
        elif self.hold:
            self.finish_first(lambda later: self.hold_scope(aim, later), now)
        else:
            self.message, self.scope = "", {**NO_SWEEP}
            band = self.band = {"aim": aim, "until": now + PAGE_S, "runs": True, "ends": False, "then": None, "part": None}
            self.drop_sweeps()
            self.queue.appendleft(((SCOPE, struct.pack("<BIHB", SCOPE_ON, aim[0] // STEP, aim[1] // STEP, SCOPE_BARS)), self.sweeping(band)))

    def drop_sweeps(self):
        self.queue = collections.deque(entry for entry in self.queue if entry[0][0] != SCOPE)

    def sweeping(self, band):
        def then(status, payload, _now):
            if self.band is not band or band["ends"]:  # somebody has tapped again meanwhile
                return
            if status == OK:
                self.swept(read_scope(payload)[0], None)
            else:  # it says why, for example that it transmits, or that a scan is running
                said = re.sub(r" \([A-Z]+-[0-9.]+\)$", "", payload.decode("ascii", "ignore"))  # without the number of a paragraph in its manual
                self.no_sweep("The radio is busy. Try again." if status == BUSY else f"The radio says: {said}" if status == INVALID and said else "The radio has refused this.")
        return then

    def swept(self, head, part):
        """One sweep, or only a word that something has changed. It counts when all of it is here."""
        if self.band["ends"] or not self.band["runs"]:
            return
        if not head["runs"]:
            self.no_sweep("The scope was closed on the radio.")
            return
        same = all(self.scope[key] == head[key] for key in ("centre", "step", "bars"))
        self.scope = {**(self.scope if same else NO_SWEEP), **{key: head[key] for key in ("centre", "step", "bars", "listens")}}
        if not part:
            return
        count, first, levels = part
        before = self.band["part"]
        whole = levels if first == 0 else before[1] + levels if before and before[0] == (count, head["centre"], head["step"]) and len(before[1]) == first else None
        self.band["part"] = whole and ((count, head["centre"], head["step"]), whole)
        if whole and len(whole) == head["bars"]:
            heard = sorted(level for level in whole if level is not None)
            self.scope.update(levels=whole, noise=heard[len(heard) // 2] if heard else None, count=self.scope["count"] + 1)

    def no_sweep(self, why):
        """Not again by itself. Whoever taps the key for it tries again."""
        self.band["runs"] = False
        self.scope = {**NO_SWEEP, "why": why}

    def leave_scope(self, now, then=None):
        """Back to the receivers, and only afterwards something else."""
        if not self.band:
            self.scope = None
            if then:
                then(now)
            return
        self.band["then"] = then or self.band["then"]
        if self.band["ends"]:
            return
        self.band["ends"], self.scope = True, None
        self.drop_sweeps()
        if self.band["runs"]:
            self.queue.appendleft(((SCOPE, SCOPE_OFF), self.unswept))
        else:
            self.unswept(OK, b"", now)

    def unswept(self, _status, _payload, now):
        then, self.band = self.band["then"], None
        if then:
            then(now)

    def done(self, status, payload, now):
        self.say("" if status == OK else payload.decode("ascii", "ignore") if status == INVALID and payload else "The radio has refused this.", now)
