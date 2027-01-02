"""A pretend radio with the Ferrite firmware, and an invented evening for the tests and the pictures."""
import math
import struct

EMPTY = b"\xff\xff"
ZONES = {0: "Repeaters", 1: "Simplex", 2: "Air", 4: "Marine"}
CHANNELS = {0: (0, 14560000, "Hilltop"), 1: (0, 14572500, "Lakeside"), 2: (0, 43877500, "North Ridge"), 3: (0, 43910000, "Old Tower"), 5: (0, 14565000, "River Valley"),
            6: (0, 43920000, "East Gate"), 7: (0, 14577500, "Quarry"), 10: (1, 14550000, "Calling 2 m"), 11: (1, 43350000, "Calling 70 cm"), 12: (1, 14552500, "Simplex 1"),
            20: (2, 12150000, "Guard"), 21: (2, 11810000, "Tower"), 30: (4, 15680000, "Marine 16"), 40: (None, 14480000, "Data")}


PLACE = (51.500729, -0.124625)
# Minutes ago, times heard, position, km/h, path. Invented, with calls that nobody gets.
APRS = [("N0CALL-9", "/>", 2, 6, (51.53, -0.09), 54, "", "On the road, 145.500"), ("N0CALL-3", "/#", 5, 31, (51.71, -0.12), None, "", "Digipeater on the hill"),
        ("N0CALL-13", "/_", 9, 9, (51.35, -0.12), None, "N0CALL-3*,WIDE2-1", "090/000g005t072r000p000P000h65b10120Roof"), ("N0CALL-7", "/[", 12, 3, (51.50, -0.09), 4, "", "On foot"),
        ("N0CALL-10", "I&", 21, 22, (51.50, 0.42), None, "WIDE2*", "Gateway, only listens"), ("N0CALL-8", "/s", 60, 4, (51.44, -0.02), 13, "N0CALL-3*,WIDE2-1", "River boat"),
        ("N0CALL-5", "", 80, 1, None, None, "", "")]


def station(call, symbol="", minutes=0, times=1, place=None, speed=None, path="", comment=""):
    def word(value):
        raw = value.encode()
        return bytes([len(raw)]) + raw

    flags = (place is not None) | 2 * (speed is not None) | 4 * (speed is not None) | 8 * bool(symbol)
    return (bytes([flags]) + word(call) + b"\0" + symbol.encode() + struct.pack("<IH", minutes * 60, times) + (struct.pack("<ii", *(round(d * 1e7) for d in place)) if place else b"")
            + (struct.pack("<HHi", 45, speed, 120) if speed is not None else b"") + word(path) + word(comment))


def message(incoming, state, minutes, who, text, tries=0):
    """One APRS message. `minutes` None: the radio does not know when."""
    return struct.pack("<BBBI", incoming, state, tries, 0xFFFFFFFF if minutes is None else minutes * 60) + b"".join(bytes([len(raw)]) + raw for raw in (who.encode(), text.encode()))


MESSAGES = [(1, 0, 4, "N0CALL-9", "Back at seven, see you there"), (0, 3, 11, "N0CALL-9", "When are you home?"), (0, 4, 30, "N0CALL-7", "Good view up there?", 2),
            (1, 1, 190, "N0CALL-7", "On the way to the top"), (0, 5, None, "N0CALL-8", "Are you on the river today?")]
AMATEUR_PAGING = 43998750


def record(number, text, age=60, source=1, address=1234567, frequency=AMATEUR_PAGING, flags=0, place=b""):
    """One of the log of the radio: a page, or something that is not for the station."""
    return (struct.pack("<IIBBBIIHH", number, age, source, 2, flags | 2 * bool(place), frequency, address, 1200, 3) + place + b"\0" + bytes([len(text)]) + text.encode())


def air_message(label, craft, flight, text, seconds=60, flags=0, times=1):
    """One message of ACARS as the radio gives it: its fields, and its text."""
    return struct.pack("<IB2sBBBBBBI7s6s4sH", seconds, flags, label.encode(), 50, 21, 49, 1, times, 0, 13155000, craft.encode().rjust(7, b"."), flight.encode(), b"M01A", len(text)), text.encode()


# Invented. There is no airline ZZ, and no aircraft with these signs.
AIR = [("H1", "D-ZZZZ", "ZZ0123", "REQ GATE INFO\r\nETA 1840 FUEL 042", 20), ("RA", "D-ZZZZ", "", "GATE B12 CREW BUS READY", 75, 2), ("Q0", "OE-ZZZ", "", "", 140, 0, 3),
       ("H1", "OE-ZZZ", "ZZ0456", "EXAMPLE " * 60 + "END", 300), ("H1", "D-ZZZY", "ZZ0789", "#DFB 01 02 03", 900, 16), ("5Z", "D-ZZZX", "ZZ0321", "OUT 1755 0FF ?8", 1500, 1),
       ("SQ", "", "", "02XXEXAMPLE", 2400, 2)]


def name(text):
    return text.encode().ljust(16, b"\0")


# Where some of the channels stand. Invented, too. The last one has no channel.
PLACES = {0: (51.56, -0.13), 1: (51.56, -0.13), 2: (51.60, -0.02), 3: (51.42, -0.30), 6: (0, 0), 7: (40.0, -70.0), 99: (51.5, -0.1)}


def place_record(place):
    return struct.pack("<ii", *(round(d * 1e7) for d in place))


def zone_record(text):
    return name(text) + bytes(12)


# What some of the channels set: the offset in steps of 10 Hz (or where they send, if they are split), the tone that goes out, the mode, and whether they are split (2) or reversed (1).
SETS = {0: (-60000, 885, 1, 0), 2: (-760000, 1035, 1, 0), 3: (43200000, 0x8000 | 0o23, 0, 2)}


def channel_record(number, zone, frequency, text, squelch=10, offset=0, sent=0, mode=1, how=0):
    """`squelch`: 0 to 9, or 10 for that of the receiver."""
    return struct.pack("<HHI", number, 0xFFFF if zone is None else zone, frequency) + name(text) + struct.pack("<BBHHiBBBBBBB", mode, mode, 0, sent, offset, 0, 0, squelch, 0, how, 0, 0)


def slot(channel=None, frequency=14550000, signal=None, flags=0, mode=1):
    zone, text = 0xFFFF, ""
    if channel is not None:
        zone, frequency, text = CHANNELS[channel]
    return struct.pack("<BHHIBBh", flags | (channel is not None) | 4 * (signal is not None), 0xFFFF if channel is None else channel, zone, frequency, mode, 0,
                       -32768 if signal is None else signal) + name(text)


def radio(active=0, sends=False, percent=84, flags=0, gps=2, place=None):
    """With a place in it, which must not come out. Without a fix there is one only if it is stored in the radio."""
    place = PLACE if gps == 2 else place
    return struct.pack("<BBBBHBBii", 1, active, flags | sends, percent, 7900, gps, 9, *((round(place[0] * 1e7), round(place[1] * 1e7)) if place else (0x7FFFFFFF, 0x7FFFFFFF)))


# Number, system, used, signal, azimuth and height of the satellites on the GPS page. All invented.
SKY = [(3, "GPS", True, 42, 30, 70), (7, "GPS", True, 33, 200, 45), (9, "GPS", False, 15, 270, 20), (21, "BeiDou", True, 28, 120, 33), (22, "GPS", True, 25, 85, 10), (30, "BeiDou", False, 9, 80, 25)]
COUNTED = 'audio made=9 dropped=0\ndecode frames=2 missed=1\nrestart after=hang in_a_row=1\n'  # on every page of a radio that has been on for a while
HEAD = 'state frame=1 ago=5 dark=0 locked=0 active=A keyed=- remote=0 mode=off\n' + COUNTED + 'bar lock=0 call=""\n'


def screen_position(head="3D fix · 9/14 sats · ±7 m"):
    """As it is drawn. A radio does not describe this page in words."""
    return 'screen Gps "GPS position" title="GPS"\n' + HEAD + f"""hints "<>" "Sats"
t 8,21,175,17,0,9d15,-,"{head}" 0,40,240,1,2966 211,21,21,17,0,9d15,-,"2 s"
t 10,44,156,30,3,f79e,-,"51°30.044' N" 10,74,156,30,3,f79e,-,"0°07.478' W"
t 14,110,28,16,0,9d15,-,"Grid"
t 14,127,54,21,2,f79e,-,"IO91wm" 8,108,108,1,2966 8,148,108,1,2966
t 130,110,56,16,0,9d15,-,"Altitude"
t 130,127,36,21,2,f79e,-,"36 m" 124,108,108,1,2966 124,148,108,1,2966
t 14,155,35,16,0,9d15,-,"Speed"
t 14,172,54,21,2,f79e,-,"54 km/h" 8,153,108,1,2966 8,193,108,1,2966
t 130,155,42,16,0,9d15,-,"Course"
t 130,172,63,21,2,9d15,-,"SW 225°" 124,153,108,1,2966 124,193,108,1,2966
"""


def screen_squelch(level=4, is_open=False, noise=-121, signal="S1"):
    """The number is as high as on the real page, and so is the letter of the receiver."""
    floor = "" if noise is None else f't 8,216,140,17,0,9d15,-,"{"Floor" if is_open else "Noise floor"} {noise} dBm{", signal +9 dB" if is_open else ""}"\n'
    state = "Open: you hear it" if is_open else "Closed"
    return f'''screen Squelch "Squelch" title="Squelch"
{HEAD}hints "Knob" "Level" "SIDE1" "Release: done"
t 8,30,13,13,4d1f 11,31,7,11,1,0883,4d1f,"A" 28,28,140,17,0,9d15,-,"Squelch, active slot"
t 100,60,25,46,8,f79e,-,"{level}"
t 20,122,16,10,4d1f 40,122,16,10,2966
t 8,136,28,16,0,9d15,-,"open" 197,136,35,16,0,9d15,-,"tight" 0,170,240,1,2966
t 8,178,42,17,1,9d15,-,"{state}" 218,178,14,17,1,f79e,-,"{signal}"
{floor}t 8,241,154,17,0,5b0d,-,"Per band: MENU 0 9 9 1"
'''


def screen_sky(colours=("4d1f", "b4ff"), words=True):
    """The satellites as the radio draws them: a dot beside each number, but only for those that it uses, and bars below."""
    color, lines = dict(zip(("GPS", "BeiDou"), colours, strict=True)), []
    lines.append(f't 8,21,133,17,0,9d15,-,"{len(SKY)} in view · {sum(one[2] for one in SKY)} used" 204,21,28,17,0,9d15,-,"±7 m" 0,40,240,1,2966 50,117,141,1,2966')
    lines.append('t 120,47,1,141,2966 117,48,7,17,0,9d15,-,"N" 117,170,7,17,0,9d15,-,"S" 179,109,7,17,0,9d15,-,"E" 54,109,7,17,0,9d15,-,"W"')
    for at, (number, system, used, signal, azimuth, height) in enumerate(SKY):
        far, turn, width = 70 * (90 - height) / 90, math.radians(azimuth), 7 * len(str(number))
        x, y = round(120 + far * math.sin(turn)), round(117 - far * math.cos(turn))
        left = x + 6 + width > 178
        dot = f"{x - 4},{y - 4},9,9,{color[system]},o " if used else ""
        lines.append(f't {dot}{x - 6 - width if left else x + 6},{y - 9},{width},17,0,f79e,-,"{number}"')
        lines.append(f't {10 + 37 * at},{254 - signal},33,{signal},{color[system] if used else "5b0d"}')
        lines.append(f't {8 + 37 * at + (37 - width) // 2},257,{width},17,0,f79e,-,"{number}"')
    if words:
        lines.append('t 8,278,203,17,0,5b0d,-,"Used: blue GPS, violet BeiDou"')
    else:
        lines.append(f't 8,278,35,17,0,5b0d,-,"Used:" 51,282,9,9,{colours[0]},o 65,278,21,17,0,5b0d,-,"GPS" 100,282,9,9,{colours[1]},o 114,278,42,17,0,5b0d,-,"BeiDou"')
    return 'screen Gps "GPS satellites" title="Sky"\n' + HEAD + "\n".join(lines) + "\n"


NO_SKY = 'screen Gps "GPS satellites" title="Sky"\n' + HEAD + 't 60,150,120,17,0,9d15,-,"No satellites in view"\n'

# What the radio calls its pages, and which key leads from one to the next. The numbers of the keys, and how they are pressed.
PAGES = {"Home": ("Home", ""), "Quick": ("Quick", "Quick"), "More": ("More", "More"), "GPS menu": ("Group", "GPS"), "Tools": ("Group", "Tools"), "ACARS": ("Acars", "ACARS"), "SSTV": ("Sstv", "SSTV"),
         "Heard": ("Heard", "APRS heard"), "GPS": ("Gps", "GPS"), "Sky": ("Gps", "Sky")}
LEADS = {("Home", 6, 2): "Quick", ("Quick", 17, 2): "More", ("More", 16, 2): "GPS menu", ("More", 12, 2): "Tools", ("GPS menu", 11, 2): "GPS", ("Tools", 18, 2): "SSTV", ("Tools", 19, 2): "ACARS",
         ("GPS", 5, 2): "Sky"}


def screen_other(page, active=0, state="locked=0", keyed="-", menu=True, over="", mode="off", hint="", along='"Do not say" stereo=0'):  # `along`: the line about a broadcast station
    """A page that is of no use for the station. What stands on it must not come out."""
    scr, title = PAGES[page]
    keys = f'hints "Hold ABC" "Edit" {hint or f'"OK" "{"Quick" if menu else "Heard"}"'} "<>" "Band"\n' if page == "Home" else ""
    head = f'state frame=1 ago=5 dark=0 {state} active={"ABC"[active]} keyed={keyed} remote=0 mode={mode if page == "Home" else "off"}'
    air = f'bcast C {along}\n' if mode == "fm" and page == "Home" else ""
    return f'screen {scr} "Page" title="{title}"\n{head}\n{COUNTED}bar lock=0 call="Do not say"\n{over}card A name="Do not read this"\n{air}{keys}'


def event(parts):
    """{0..2: slot, "radio": radio}"""
    mask = ("radio" in parts) | sum(2 << n for n in range(3) if n in parts)
    return b"\x06" + bytes([mask]) + parts.get("radio", b"") + b"".join(parts[n] for n in range(3) if n in parts)


def picture(number, lines=256, whole=True, code=8, at=1_800_000_000, frequency=43755000, kind=1, width=320):
    """One place for a received picture: its head, and its points, which are different in every line."""
    head = struct.pack("<4sBBBBHHII16sI", b"SSTV", 1, kind, code, 0xFE if whole else 0xFF, width, lines, at, frequency, b"", number)
    points = b"".join(bytes([number % 256, line]) * 320 for line in range(256))
    return (head.ljust(0x1000, b"\xff") + points).ljust(0x29000, b"\xff")


NO_PICTURE = b"\xff" * 0x29000


def settings(use="APRS", saver=(2, 20)):
    """The whole settings of the radio. Only the four switches, the Low Power Mode (Auto, below 20 %) and the frequency of the pager mean something here."""
    whole = bytearray(i * 7 % 251 for i in range(482))
    for at, name in ((304, "APRS"), (375, "KISS"), (376, "Pager"), (418, "Tracker")):
        whole[at] = name == use
    whole[306:308] = saver
    whole[377:381] = struct.pack("<I", 43802500)
    return bytes(whole)


def aprs_settings(beacon=5, power=0, digipeater=0, voice=0, reply=0):
    whole = bytearray(129)
    whole[2], whole[3], whole[5], whole[6], whole[72] = beacon, power, digipeater, voice, reply
    whole[25:35] = b"Do not say"  # the comment of the owner
    return bytes(whole)


class Pretend:
    """Answers frames like the radio. `heard` keeps every request, `fault` is an answer in place of the right one."""

    def __init__(self, talk):
        self.talk, self.frames = talk, talk.Frames()
        self.heard, self.wire = [], b""
        self.stations = [station(*one) for one in APRS]
        self.messages = [message(*one) for one in MESSAGES]
        self.log, self.place = [], None  # newest first
        self.screen, self.rest = None, b""  # "GPS" or "Sky": what somebody has opened on the radio
        self.no_sky = False  # the page about the satellites is still empty
        self.fix = 3, 4  # 3D, 4 seconds old. None: a firmware without this record
        self.zones, self.channels, self.sets = ZONES, CHANNELS, SETS
        self.at_hz, self.out = {}, {}  # by receiver: where it is, and (offset, split) in steps of 10 Hz
        self.memory, self.writes = None, False  # from the first place for pictures on. None: a firmware without them
        self.air, self.air_version, self.listens = [air_message(*one) for one in AIR], 7, True  # None: a firmware without ACARS on the cable
        self.settings, self.aprs_settings, self.coming, self.written = settings(), aprs_settings(), b"", []  # `written`: each record that has arrived whole
        self.level, self.held, self.active, self.noise, self.keys = [4, 4, 2], False, 0, -121, []  # the squelch of A, B and C, and SIDE1
        self.on_channel = {}  # the number of the channel, by receiver
        self.squelch_page, self.own = False, {}  # `own`: the channels with a squelch of their own, by number
        self.mode_c, self.over, self.state, self.keyed, self.before_key = "", "", "locked=0", "-", lambda payload: None  # for the pages of the radio
        self.along = '"Do not say" stereo=0'  # what the line about a broadcast station says
        self.mode, self.hint = "off", ""  # what else the first page does, and what stands there in place of `"OK" "Quick"`
        self.unit = bytes(range(1, 13))  # the number of its processor. None: a firmware that does not tell it
        self.dry = False  # Dry TX
        self.version, self.sweep, self.no_scope, self.sweeps = b"v0.9.18", None, b"", 0  # `sweep`: middle, step and bars of the band scope while it is open. `no_scope`: why not
        self.saves = False  # its Low Power Mode: only the active receiver works
        self.broken = []  # the lists for which the next request arrives broken, each once
        self.abilities, self.speed, self.next_speed, self.listened, self.blocks = 6, 115200, None, False, 0  # 2 of the abilities is sound
        self.status, self.tuned, self.silent, self.open, self.protocol = "st scr=Home act=A keyed=- remote=0 xb=0", (0, b""), False, 1, 1

    def pack(self, kind, number, payload):
        body = bytes([kind, number]) + payload
        return self.talk.pack(body + struct.pack("<H", self.talk.checksum(body))) + b"\0"

    def tell(self, parts):
        self.on_channel.update({n: struct.unpack("<H", parts[n][1:3])[0] for n in range(3) if n in parts})
        self.at_hz.update({n: parts[n][5:9] for n in range(3) if n in parts})
        return self.pack(0x51, 0, event(parts))

    def sound(self, receiver=None, flags=1, code=0x90):
        """One block of sound, 16 ms long, or only the word that nobody is heard."""
        self.blocks += 1
        return self.pack(0x57, 0, struct.pack("<HBB", self.blocks % 65536, 255 if receiver is None else receiver, 0 if receiver is None else flags) + (b"" if receiver is None else bytes([code]) * 192))

    def scope_head(self, listens=0):
        """What it is doing. Closed, it still tells what was last."""
        return struct.pack("<BIHBBI", 0 if not self.sweep else 9 | 2 * bool(listens), *(self.sweep or (14550000, 2500, 60)), 100, listens)

    def swept(self, levels, part=223):
        """One sweep, in as many events as it takes."""
        self.sweeps = (self.sweeps + 1) % 256
        return b"".join(self.pack(0x51, 0, b"\x0a" + self.scope_head() + bytes([self.sweeps, 1, at]) + bytes(level + 160 if level is not None else 0 for level in levels[at:at + part]))
                        for at in range(0, len(levels), part))

    def feed(self, data):
        self.wire += data
        answer = b""
        for kind, number, payload in self.frames.feed(data):
            self.heard.append((kind, payload))
            status, back = (0, b"") if self.silent is True else self.answer(kind, payload)
            if not self.silent:
                answer += self.pack(kind | 0x80, number, bytes([status]) + back)
        return answer

    def now_level(self):
        return self.own.get(self.on_channel.get(self.active), self.level[self.active])

    def set_level(self, level):
        if (channel := self.on_channel.get(self.active)) in self.own:
            self.own[channel] = level
        else:
            self.level[self.active] = level

    def answer(self, kind, payload):
        if kind == 0x17 and payload[0] in self.broken:
            self.broken.remove(payload[0])
            return 1, b""
        if kind == 0x01:
            self.listened, self.sweep = False, None  # a new session
            return 0, bytes([self.protocol, 240, self.open, 7]) + self.version + bytes([1, self.abilities]) + bytes(9)
        if kind == 0x20:
            self.next_speed = struct.unpack("<I", payload)[0]
            return 0, b""
        if kind == 0x56:
            self.listened = payload == b"\1"
            return 0, struct.pack("<HH", 12000, 192) if self.listened else b""
        if kind == 0x02 and self.unit:
            return 0, b"\x07" + self.version + struct.pack("<HBBHB", 4, 2, 0, 300, 1) + b"\x06N0CALL" + b"\x07" + self.unit + bytes(2)
        if kind == 0x33:
            if payload == b"\x02" and self.squelch_page:
                return 0, b"\x00" + self.status.replace("scr=Home", "scr=Squelch").encode()
            if self.saves and not self.screen:
                if payload == b"\x02":
                    rest = " ".join(f"{letter}={'RX/11' if n == self.active else 'off/2'}" for n, letter in enumerate("ABC"))
                    return 0, b"\x00" + f"{self.status.replace(' xb=0', '')} {rest} xb=0".encode()
                self.rest = f'screen LowPower "Home" title=""\nstate frame=1 locked=0 active={"ABC"[self.active]} keyed=- mode=off\ntoast "Low Power Mode" "hold SIDE1+2: off"\n'.encode()
                return 0, b"\x00" + self.rest
            if payload == b"\x02":
                return 0, b"\x00" + self.status.replace("scr=Home", f"scr={PAGES[self.screen or 'Home'][0]}").encode()
            text = {"GPS": screen_position(), "Sky": NO_SKY if self.no_sky else screen_sky()}.get(self.screen) or screen_other(
                self.screen or "Home", self.active, self.state, self.keyed, not (self.active == 2 and self.mode_c), self.over, self.mode, self.hint, self.along)
            if self.squelch_page:
                text = screen_squelch(self.now_level(), not self.now_level(), self.noise if self.now_level() else None)
            if payload == b"\0":  # only the first page is described in words
                text = "".join(line for line in text.splitlines(keepends=True) if not line.startswith("t "))
            self.rest = text.encode()
        if kind in (0x32, 0x33):
            now, self.rest = self.rest[:230], self.rest[230:]
            return 0, bytes([bool(self.rest)]) + now
        if kind == 0x10 and payload[0] in (1, 5):
            at, length = struct.unpack("<HB", payload[3:])
            whole = {1: self.settings, 5: self.aprs_settings}[payload[0]]
            return 0, struct.pack("<H", len(whole)) + whole[at:at + length]
        if kind == 0x11:
            what, _, at, length = struct.unpack("<BHHH", payload[:7])
            if what != 1 or length != len(self.settings) or at not in (0, len(self.coming)):
                return 3, b""
            self.coming = self.coming[:at] + payload[7:]
            if len(self.coming) == length:
                self.settings, self.coming = self.coming, b""
                self.written.append(self.settings)
            return 0, b""
        if kind == 0x10 and self.fix:
            return 0, struct.pack("<HBBBBiiH", 14, 1, 1, self.fix[0], 0, *(round(degrees * 1e7) for degrees in PLACE), self.fix[1])
        if kind == 0x3C and self.version != b"v0.9.18":
            if payload and payload[0] and self.no_scope:
                return 9, self.no_scope
            self.sweep = None if payload == b"\0" else struct.unpack("<IHB", payload[1:]) if payload else self.sweep
            return 0, self.scope_head()
        if kind == 0x31:  # an installed firmware takes one line only
            self.dry = self.dry or payload == b"set 0 8 8 5 On"
            return (0, b"\x000 8 8 5 Dry TX: On\n") if payload == b"set 0 8 8 5 On" else (9, b"Line commands: not in this build.")
        if kind == 0x50:
            return 0, payload[:1] + b"\x01"
        if kind == 0x16 and len(payload) == 1:
            n = payload[0]
            tones = (0, 0) if self.on_channel.get(n) == 0xFFFF else ((885, 0), (0, 0), (0, 0x8000 | 0o23))[n]  # none without a channel
            return 0, payload + bytes(3) + self.at_hz.get(n, bytes(4)) + bytes(2) + struct.pack("<HHiB", *tones, *self.out.get(n, (0, 0)))
        if kind == 0x30:
            self.before_key(payload)
            self.keys.append(payload)
            if payload[0] not in (0, 0x81):
                if payload == b"\x09\x03":
                    self.screen, self.listens = None, False
                else:
                    self.screen = "Heard" if (self.active == 2 and self.mode_c and not self.screen) else LEADS.get((self.screen or "Home", *payload), self.screen)
                    self.listens = self.listens or self.screen == "ACARS"
                return 0, b""
            if payload in (b"\0\1", b"\0\0"):
                self.held = payload == b"\0\1"
                self.squelch_page = self.squelch_page and self.held
                return 0, b""
            if self.held:  # without SIDE1, the knob tunes
                self.squelch_page = True
                self.set_level(max(0, min(9, self.now_level() + struct.unpack("b", payload[1:])[0])))
            return 0, b""
        if kind == 0x16 and len(payload) == 2:
            self.active = payload[0]
            return 0, payload[:1] + bytes(18)
        if kind in (0x16, 0x35):
            return self.tuned
        if kind == 0x37 and len(payload) == 14:
            self.place = struct.unpack("<ii", payload[:8])
            return 0, b""
        if kind == 0x61 and self.memory is not None:
            at = int.from_bytes(payload[1:5], "little") - 0x1AF000
            return (7, b"") if self.writes else (0, bytes(self.memory[at:at + payload[5]]))
        if kind == 0x39 and self.air is not None:
            head = struct.pack("<BIBI", self.listens, 13155000, len(self.air), self.air_version)
            if not payload:
                return 0, head
            index, at = struct.unpack("<BH", payload)
            if index >= len(self.air):
                return 4, b""
            fields, text = self.air[index]
            return 0, head + fields + text[at:at + 194]
        if kind == 0x40:
            older = [one for one in self.log if int.from_bytes(one[:4], "little") < int.from_bytes(payload[:4], "little")][:2]
            return 0, struct.pack("<IHB", 1000, len(self.log), len(older)) + b"".join(older)
        if kind == 0x52 and self.stations is not None:
            back = b""
            for one in self.stations[payload[0]:]:
                if len(back) + len(one) > 230:
                    break
                back += one
            return 0, bytes([len(self.stations)]) + back
        if kind == 0x53 and self.messages is not None:
            back = b""
            for one in self.messages[int.from_bytes(payload, "little"):]:
                if len(back) + len(one) > 230:
                    break
                back += one
            return 0, struct.pack("<H", len(self.messages)) + back
        if kind == 0x17:
            what, first, _ = struct.unpack("<BHH", payload)
            table = {3: {n: zone_record(text) for n, text in self.zones.items()},
                     2: {n: channel_record(n, *c, self.own.get(n, 10), *self.sets.get(n, ())) for n, c in self.channels.items()}, 7: {n: place_record(at) for n, at in PLACES.items()}}[what]
            back, following = b"", EMPTY
            for number, record in sorted(table.items()):
                if number < first:
                    continue
                if len(back) + len(record) + 3 > 230:
                    following = struct.pack("<H", number)
                    break
                back += struct.pack("<HB", number, len(record)) + record
            return 0, following + back
        return 2, b""
