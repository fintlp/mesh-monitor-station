"""Driver: RadioFoundry on the radios of the MD-UV380 family (TYT MD-UV380 and MD-UV390, Retevis RT3S), debug link protocol 1.

It reads what the radio is on, how strong the signal is, who called last on DMR, and the picture on its display.
It changes one thing, after a tap: it forbids the radio to send, looks whether that holds, and only then tunes it to 144.800 MHz for APRS.
The radio can be one of two things on USB: a serial port, or a network adapter, and only as that it hands out its sound. `Net` below is the second way.
Written from the published descriptions, docs/spec/debuglink.md and docs/spec/tcp-services.md of https://github.com/RadioFoundry/RadioFoundry.
How a driver works stands in DRIVERS.md, beside the add-on Radio.
"""
import binascii
import contextlib
import json
import math
import re
import struct

NAME = "RadioFoundry, debug link protocol 1"
BAUD = 115200  # the cable is USB all the way, so the speed does not matter
LINES = True  # DTR and RTS stay raised. Without them, the radio takes the port for closed and loses the start of long answers
VERSION, VIEW, SCREENSHOT, RADIO = 0x02, 0x09, 0x05, 0x0A
ANSWER, ERROR = 0x80, 0xFF
OK, BUSY = 0, 3
CORE, CHANNEL, CALL, FEATURES, BOARD = 0, 1, 3, 7, 28  # sections of the view
SECTIONS = {CORE: "core", CHANNEL: "channel", CALL: "dmr_call", FEATURES: "features", BOARD: "board"}
VIEWS = range(6, 11)  # in these versions of the view, everything that is read here means the same
PACKED = 3
LONGEST = 1024  # of an answer
MOST = 65535  # bytes of a packed picture

ANSWER_S = 1.0
TRIES = 3
AGAIN_S = 0.1  # after "busy"
CORE_S, CALL_S, CHANNEL_S, FEATURES_S, BOARD_S = 0.4, 0.8, 5, 3, 60
DISPLAY_S = 1.0  # from one picture of the display to the next. The radio does not draw while one is read
WATCHED_S = 5  # without a word from the page, the display is not read any more
SHOTS = 4  # tries for one picture, because the radio can draw a new one meanwhile

APRS_ON = 144_800_000  # the one frequency that the radio can be tuned to from here
SILENCE = bytes([35, 1, 0])  # the radio refuses every transmission, whatever wants it: its key, APRS, a beacon. Only a restart of the radio ends it
TUNE = bytes([4, 1]), bytes([31, 0, 0xFF, 0]), bytes([9, 1]), bytes([10, 3, 0, 0, 0]), bytes([5]) + struct.pack("<I", APRS_ON)  # by frequency, FM, 25 kHz, no tone, 144.800 MHz
TO_NETWORK = bytes([25, 1])  # a network adapter until the radio restarts, because only as that it hands out its sound
THERE_S = 2  # until the radio has to be where it was tuned to
NOTE_S = 30

CAN = {"onAprs": APRS_ON, "display": "Every look at it can hold the display of the radio for a moment.",
       "help": "Switch the radio on. It needs the RadioFoundry firmware, and no other program may use its cable."}

# Every request that may go to the radio. Three only read. Of RADIO, exactly these seven may go out, and `Driver.go_on` gives their order. Keys, the transmit key, other frequencies,
# the end of the silence, settings that stay and the memory are not here.
ALLOWED = {
    VERSION: lambda p: p == b"",
    VIEW: lambda p: len(p) == 1 and p[0] in SECTIONS,
    SCREENSHOT: lambda p: len(p) == 5 and p[4] == PACKED and struct.unpack("<I", p[:4])[0] <= MOST,
    RADIO: lambda p: p in (SILENCE, *TUNE, TO_NETWORK),
}

MODES = {"dmr": "DMR", "p25": "P25", "nxdn": "NXDN", "ysf": "YSF"}


def frame(kind, payload, number):
    number &= 0xFF
    body = struct.pack("<BBH", kind, number, len(payload)) + payload
    return b"\xa5\x5a" + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF)), number


class Frames:
    """Finds the answers among the bytes. Whatever is no answer is skipped."""

    def __init__(self):
        self.data = bytearray()

    def feed(self, data):
        self.data += data
        while True:
            start = self.data.find(b"\xa5\x5a")
            if start < 0:
                del self.data[:len(self.data) - self.data.endswith(b"\xa5")]
                return
            del self.data[:start]
            if len(self.data) < 6:
                return
            kind, number, length = struct.unpack("<BBH", self.data[2:6])
            if length > LONGEST or not kind & ANSWER:
                del self.data[:2]
                continue
            if len(self.data) < length + 8:
                return
            body, check = bytes(self.data[2:6 + length]), struct.unpack("<H", self.data[6 + length:8 + length])[0]
            if binascii.crc_hqx(body, 0xFFFF) != check:
                del self.data[:2]
                continue
            del self.data[:length + 8]
            yield kind, number, body[4:]


def words(raw):
    """Lines of key=value. The first one of a name counts, so nothing behind it can replace it."""
    found = {}
    for line in raw.decode("ascii", "replace").split("\n"):
        key, equals, value = line.partition("=")
        if equals:
            found.setdefault(key, value)
    return found


def count(found, key, low=0, high=0xFFFFFFFF):
    """A whole number, or None if it is missing or cannot be right."""
    with contextlib.suppress(KeyError, ValueError):
        value = int(found[key][:12])
        if low <= value <= high:
            return value
    return None


def read_tone(told):
    kind, _, value = told.partition(":")
    if not value.isascii() or not value.isdigit() or not 0 < int(value[:6]) < 10_000:
        return ""
    return f"{int(value) / 10:.1f}" if kind == "ctcss" else f"D{int(value):03o}{'I' if kind == 'dcs_inv' else 'N'}" if kind in ("dcs", "dcs_inv") else ""


def unpack(data, size):
    """One LZ4 block that must become exactly `size` bytes. Anything else is a ValueError."""
    out, at = bytearray(), 0

    def long(value):
        nonlocal at
        if value == 15:
            more = 255
            while more == 255:
                more = data[at]
                at += 1
                value += more
        return value
    try:
        while True:
            token = data[at]
            at += 1
            plain = long(token >> 4)
            if plain > len(data) - at or plain > size - len(out):
                raise ValueError("too long")
            out += data[at:at + plain]
            at += plain
            if at == len(data):
                break
            back = data[at] | data[at + 1] << 8
            at += 2
            same = long(token & 15) + 4
            if not 0 < back <= len(out) or same > size - len(out):
                raise ValueError("points outside")
            start = len(out) - back
            piece = bytes(out[start:start + same])
            out += (piece * (same // len(piece) + 1))[:same]
    except IndexError:
        raise ValueError("cut off") from None
    if len(out) != size:
        raise ValueError("too short")
    return bytes(out)


def read_shot(raw):
    """The head of one part of a picture, and its bytes."""
    if len(raw) < 27:
        raise ValueError("too short")
    width, height, bits, form, top, bottom, left, right, length, offset, size, drawn, flags = struct.unpack("<HHBBBBBBIIIIB", raw[:27])
    if form != PACKED or bits != 4 or not 0 < width <= 320 or not 0 < height <= 240 or len(raw) < 59:
        raise ValueError("another kind of display")
    if flags & 2:  # only the part inside the edges
        width, height = width - left - right, height - top - bottom
    if width <= 0 or height <= 0 or size != (width + 1) // 2 * height or not 0 < length <= MOST:
        raise ValueError("another size")
    return {"width": width, "height": height, "length": length, "offset": offset, "size": size, "drawn": drawn, "drawing": bool(flags & 1),
            "palette": list(struct.unpack("<16H", raw[27:59]))}, raw[59:]


class Driver:
    """One conversation: a request, its answer, the next request. The radio says nothing on its own."""

    FIRST, CAN = VERSION, CAN  # the first request, and what the page may offer

    def __init__(self, send, changed, home=None):
        self.send, self.changed, self.can = send, changed, self.CAN
        self.state, self.about, self.message, self.complete, self.unit = "silent", "", "", True, None
        self.radio, self.receivers = {"active": 0, "sends": False, "low": False, "percent": None, "dry": False, "silenced": False}, {}
        self.zones, self.channels, self.places = {}, {}, {}
        self.stations = self.messages = self.pages = self.place = None
        self.rough = False
        self.warning, self.caller, self.display = "", None, None
        self.waiting, self.number, self.frames = None, 0, Frames()
        self.due = {CORE: -math.inf, CALL: -math.inf, CHANNEL: -math.inf, FEATURES: -math.inf, BOARD: -math.inf}
        self.channel, self.scans = {}, False
        self.watched = self.shot_at = -math.inf
        self.shot, self.shots = None, 0
        self.steps, self.until, self.told = [], -math.inf, -math.inf

    def stand(self, home):
        """This radio gets no place."""

    def do(self, wish, receiver, value, now):
        """It cannot be tuned from here, so there is nothing to do."""

    def weak(self):
        """The radio says by itself that its battery is low."""
        return self.radio["low"]

    def watch(self, now):
        """Somebody looks at the page with the display."""
        self.watched = now

    def request(self, kind, payload, then, now, tries=1):
        self.number = self.send(kind, payload, self.number + 1)
        self.waiting = {"kind": kind, "payload": payload, "number": self.number, "then": then, "until": now + ANSWER_S, "tries": tries, "busy": False}

    def turn(self, now):
        if self.message and now - self.told > NOTE_S:
            self.message = ""
        if self.waiting:
            if now < self.waiting["until"]:
                return
            again, self.waiting = self.waiting, None
            if self.state != "ready" or again["tries"] >= TRIES and not again["busy"]:
                self.state = "lost"
                return
            self.request(again["kind"], again["payload"], again["then"], now, again["tries"] + (not again["busy"]))
            return
        if self.state in ("other", "lost"):
            return
        if self.state != "ready":
            self.request(self.FIRST, b"", self.welcome, now)
            return
        if self.steps:
            self.go_on(now)
            return
        looks = now - self.watched < WATCHED_S
        if not looks:
            self.display = self.shot = None
        if self.shot:  # the rest of a picture comes first, because the radio waits with its drawing
            self.ask_shot(now)
            return
        for section, each in ((CORE, CORE_S), (CHANNEL, CHANNEL_S), (CALL, CALL_S), (FEATURES, FEATURES_S), (BOARD, BOARD_S)):
            if now - self.due[section] >= each:
                self.due[section] = now
                self.request(VIEW, bytes([section]), self.look(section), now)
                return
        if looks and now - self.shot_at >= DISPLAY_S:
            self.shot_at, self.shots = now, 1
            self.shot = {"head": None, "data": bytearray()}
            self.ask_shot(now)

    def feed(self, data, now):
        for kind, number, payload in self.frames.feed(data):
            asked = self.waiting
            if not asked or number != asked["number"] or not payload or kind not in (asked["kind"] | ANSWER, ERROR):
                continue
            if payload[0] == BUSY and kind != ERROR:
                asked["until"], asked["busy"] = now + AGAIN_S, True
                continue
            self.waiting = None
            asked["then"](payload[0] if kind != ERROR else None, payload[1:], now)

    # To APRS. Each step waits for the answer to the one before, and the first one that is not as expected is the last

    def aprs_on(self, now):
        if self.state == "ready" and not self.steps:
            self.message, self.steps = "", [self.free, self.still, SILENCE, self.silent, *TUNE, self.there, TO_NETWORK]

    def go_on(self, now):
        step = self.steps[0]
        if isinstance(step, bytes):
            self.request(RADIO, step, self.taken, now)
        else:
            section = FEATURES if step == self.still else CORE
            self.due[section] = now
            self.request(VIEW, bytes([section]), self.checked, now)

    def halt(self, why, now):
        self.steps, self.message, self.told = [], why, now

    def taken(self, status, _raw, now):
        """What the radio says to a step that changes something."""
        step = self.steps.pop(0)
        if status != OK:
            self.halt("This firmware cannot be kept from sending, so the station does not tune it." if step == SILENCE
                      else "The radio is on 144.800 MHz and cannot send, but it does not become a network adapter." if step == TO_NETWORK
                      else "The radio did not take the frequency. It cannot send until it restarts.", now)
        elif step == TUNE[-1]:
            self.until = now + THERE_S
        elif step == TO_NETWORK:
            self.message, self.told = "The radio becomes a network adapter now. One moment.", now

    def checked(self, status, raw, now):
        """Every look at the radio between the steps. It goes on only if the answer is there and right."""
        look, section = self.steps[0], FEATURES if self.steps[0] == self.still else CORE
        self.look(section)(status, raw, now)
        told = words(raw[5:]) if status == OK and len(raw) > 5 else {}
        why = look(told) if told.get("section") == SECTIONS[section] else "The radio did not answer as expected. Look at it before you go on."
        if not why:
            self.steps.pop(0)
        elif look != self.there or told.get("txlim") != "block" or now >= self.until:  # it takes a moment to tune
            self.halt(why, now)

    @staticmethod
    def free(told):
        return "" if told.get("state") in ("idle", "rx") and told.get("hotspot", "0") == "0" else "The radio is busy. Try again when it does not transmit."

    @staticmethod
    def still(told):
        return "" if told.get("scan") == "off" else "The radio scans. Stop that on the radio first."

    @staticmethod
    def silent(told):
        if told.get("state") == "tx":  # one that had begun before goes on until its end
            return "The radio is transmitting, so the station does not tune it."
        return "" if told.get("txlim") == "block" else "The radio does not say that it cannot send, so the station does not tune it."

    @staticmethod
    def there(told):
        if told.get("txlim") != "block":
            return "The radio could send again. Choose another channel on the radio."
        there = told.get("vfo") == "1" and told.get("mode") == "fm" and count(told, "rx_hz") == APRS_ON
        return "" if there else "The radio did not take the frequency. It cannot send until it restarts."

    # What the radio says

    def welcome(self, status, raw, now):
        told = words(raw) if status == OK else {}
        self.about = told.get("release") or told.get("git", "")
        self.state = "ready" if told.get("proto") == "1" and count(told, "view") in VIEWS else "other"

    def look(self, section):
        take = {CORE: self.read_core, CHANNEL: self.read_channel, CALL: self.read_call, FEATURES: self.read_features, BOARD: self.read_board}[section]

        def then(status, raw, now):
            told = words(raw[5:]) if status == OK and len(raw) > 5 else {}
            if told.get("section") == SECTIONS[section]:
                take(told, struct.unpack("<I", raw[:4])[0], now)
        return then

    def read_core(self, told, _clock, now):
        frequency = count(told, "rx_hz", 1)
        if count(told, "view") not in VIEWS or frequency is None:
            self.receivers = {}
            return
        state, own = told.get("state"), told.get("vfo") == "1"
        number = None if own else count(told, "channel_number", 1, 65535)
        zone = None if number is None else count(told, "zone_index", 0, 65535)
        self.zones = {} if zone is None else {zone: told.get("zone_name", "")}
        key = frequency, number, told.get("mode"), told.get("channel_name"), told.get("am")
        if self.channel.get("key") != key:  # what is known about the last one does not belong to this one
            self.channel = {"key": key}
            self.due[CHANNEL] = -math.inf
        opened = state == "rx"
        if opened != (0 in self.receivers and self.receivers[0]["open"]):
            self.due[CALL] = -math.inf
        self.radio["sends"], self.radio["silenced"] = state == "tx", told.get("txlim") == "block"
        self.receivers = {0: {"label": "A", "frequency": frequency, "mode": self.mode(told), "name": "" if own else told.get("channel_name", ""), "channel": None if number is None else number - 1, "zone": zone,
                              "signal": count(told, "rssi_dbm", -160, 20) if opened else None, "open": opened, "scans": self.scans, "muted": False, "off": False, "sends": state == "tx",
                              "use": "Hotspot" if told.get("hotspot") == "1" else "", "locked": "", "tone": self.channel.get("tone", "")}}
        self.changed(0, self.receivers[0], now)

    def mode(self, told):
        kind = told.get("mode", "")
        if kind == "fm":
            return "AM" if told.get("am") == "1" else "NFM" if self.channel.get("narrow") else "FM"
        return MODES.get(kind, "") + self.channel.get("slot", "")

    def read_channel(self, told, _clock, now):
        if "key" not in self.channel or count(told, "ch.rx_hz", 1) != self.channel["key"][0] or told.get("ch.mode") != self.channel["key"][2]:
            self.due[CHANNEL] += 1 - CHANNEL_S  # somebody has just tuned it, so again in a second
            return
        colour, slot = count(told, "ch.color_code", 0, 15), count(told, "ch.timeslot", 1, 2)
        self.channel.update(narrow=told.get("ch.bw") == "12k5", tone=(read_tone(told.get("ch.rx_tone", "")) or read_tone(told.get("ch.tx_tone", ""))) if told.get("ch.mode") == "fm" else "",
                            slot=f", CC {colour}, TS {slot}" if told.get("ch.mode") == "dmr" and None not in (colour, slot) else "")
        if 0 in self.receivers:  # at once, and not only when the radio is asked again where it is
            self.receivers[0].update(mode=self.mode({"mode": self.channel["key"][2], "am": self.channel["key"][4]}), tone=self.channel["tone"])
            self.changed(0, self.receivers[0], now)

    def read_call(self, told, clock, now):
        """The call that is going on, or else the last one. The radio also tells where a caller is, and that is left out."""
        for part in ("call", "last"):
            source = count(told, f"{part}.src", 1, 0xFFFFFF)
            if source is None:
                continue
            on, before = part == "call", self.caller
            to = count(told, f"{part}.dst", 0, 0xFFFFFF)
            same = before and (before["id"], before["to"]) == (source, to)
            signal = count(told, "call.rssi_dbm", -160, -1) if on else None
            ended = count(told, "last.ms")
            self.caller = {"id": source, "name": told.get(f"{part}.src_name") or on and told.get("call.alias") or (before["name"] if same else ""), "to": to, "group": told.get(f"{part}.group") == "1",
                           "toName": told.get(f"{part}.dst_name", ""), "on": on, "signal": signal if signal is not None or not same else before["signal"],
                           "at": now if on or ended is None else now - (clock - ended) % 2 ** 32 / 1000}
            return
        self.caller = None

    def read_features(self, told, _clock, _now):
        self.scans = told.get("scan") in ("zone", "vfo")
        level = told.get("battery")
        self.radio["percent"] = count(told, "battery_pct", 0, 100) if level in ("ok", "low", "critical") else None
        self.radio["low"] = level in ("low", "critical")

    def read_board(self, told, _clock, _now):
        self.warning = "The radio says that this firmware may be for its other version, 5 W or 10 W. Compare it with the label." if told.get("board.variant_mismatch") == "1" else ""

    # The display

    def ask_shot(self, now):
        self.request(SCREENSHOT, struct.pack("<IB", len(self.shot["data"]), PACKED), self.shown, now)

    def again(self):
        """The radio has drawn meanwhile. The parts do not belong together, so from the start."""
        self.shots += 1
        self.shot = {"head": None, "data": bytearray()} if self.shots <= SHOTS else None

    def shown(self, status, raw, now):
        if not self.shot:
            return
        if status != OK:
            if self.shot["data"]:
                self.again()
            else:
                self.shot = self.display = None
            return
        try:
            head, data = read_shot(raw)
            first = self.shot["head"] or head
            if head["offset"] != len(self.shot["data"]) or not data or any(head[key] != first[key] for key in ("length", "drawn", "size", "palette")) or head["drawing"]:
                self.again()
                return
            self.shot["head"] = first
            self.shot["data"] += data
            if len(self.shot["data"]) < first["length"]:
                return
            points = unpack(bytes(self.shot["data"][:first["length"]]), first["size"])
            self.display = {"width": first["width"], "height": first["height"], "palette": first["palette"], "points": points, "at": now}
            self.shot = None
        except ValueError:
            self.shot = self.display = None


# The same radio as a network adapter on USB: questions as a browser asks them, and one connection that stays while somebody listens

STATUS, SOUND, WORD, PONG, BYE = 0x100, 0x101, 0x102, 0x103, 0x104
RATE, BLOCK = 8000, 160  # samples in a second, and in one piece of sound
STREAM_S = 3  # until the sound must be open
SILENT_S = 12  # the radio says something every 5 seconds
QUIET_S = 0.5  # without sound for so long, the squelch is closed
APRS_AGAIN_S = 60  # after the radio gave no sound for APRS
APRS_HZ = {144_390_000, 144_575_000, 144_640_000, 144_660_000, 144_800_000, 145_175_000}  # the frequencies of the regions, as in the menu of the firmware
LONGEST_FRAME = 4096
KEY, ACCEPTS = b"dGhlIHNhbXBsZSBub25jZQ==", b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo="  # the pair of the standard, RFC 6455. It proves nothing here, the cable is private
WS_TEXT, WS_BINARY, WS_BYE, WS_PING, WS_PONG = 1, 2, 8, 9, 10


def ask(path, more=b""):
    return b"GET " + path + b" HTTP/1.1\r\nHost: radio\r\n" + more + b"\r\n"


def said(kind, payload):
    """One frame to the radio. The standard wants a mask, and one of zeros leaves the bytes readable."""
    return bytes([0x80 | kind, 0x80 | len(payload)]) + bytes(4) + payload


def web_frame(kind, payload, number):
    return {VIEW: lambda: ask(b"/api/view?section=" + SECTIONS[payload[0]].encode()), SCREENSHOT: lambda: ask(b"/api/screen.bmp"), STATUS: lambda: ask(b"/status"),
            SOUND: lambda: ask(b"/ws", b"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + KEY + b"\r\n"),
            WORD: lambda: said(WS_TEXT, payload), PONG: lambda: said(WS_PONG, payload), BYE: lambda: said(WS_BYE, payload)}[kind](), number


def answered(raw):
    """What is in a complete good answer, or None."""
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.split(b"\r\n")
    length = next((line.partition(b":")[2].strip() for line in lines[1:] if line.lower().startswith(b"content-length:")), b"")
    return body if re.fullmatch(rb"HTTP/1\.[01] 200( .*)?", lines[0]) and length.isdigit() and int(length[:8]) == len(body) else None


def table(raw):
    """A flat list of names and values, all as text, as they come over the serial port."""
    try:
        found = json.loads(raw or b"{}")
    except (ValueError, RecursionError):
        return {}
    return {key: str(value) for key, value in found.items() if type(value) in (str, int)} if isinstance(found, dict) else {}


def read_bmp(raw):
    """The picture of the display: 16 colours, the first row on top."""
    if len(raw) < 118 or raw[:2] != b"BM":
        raise ValueError("no picture")
    start, _, width, height, _, bits, packed = struct.unpack("<IIiiHHI", raw[10:34])
    row, wide = (width + 7) // 8 * 4, (width + 1) // 2
    if bits != 4 or packed or start != 118 or not 0 < width <= 320 or not 0 < -height <= 240 or len(raw) != start - height * row:
        raise ValueError("another kind of display")
    return {"width": width, "height": -height, "palette": [red >> 3 << 11 | green >> 2 << 5 | blue >> 3 for blue, green, red, _ in struct.iter_unpack("4B", raw[54:118])],
            "points": b"".join(raw[at:at + wide] for at in range(start, len(raw), row))}


def mu_law(value):
    """One sample of 16 bits as G.711 µ-law."""
    size = min(abs(value), 32635) + 0x84
    part = size.bit_length() - 8
    return ~((0x80 if value < 0 else 0) | part << 4 | size >> part + 3 & 15) & 0xFF


LAW = bytes(mu_law((at if at < 8192 else at - 16384) * 4) for at in range(16384))  # µ-law has 14 bits, so the last two do not matter


class NetDriver(Driver):
    """The questions and their meaning are the ones of the serial port. What differs is how they are asked, and the sound."""

    FIRST = STATUS
    CAN = {**{name: what for name, what in CAN.items() if name != "onAprs"}, "listen": RATE,
           "aprs": "The station decodes APRS from the sound of the radio. The squelch has to open, and the volume knob must not be at zero."}

    def __init__(self, send, changed, home=None):
        super().__init__(send, changed, home)
        self.started = 0  # when the clock of the radio began
        self.listens, self.sounds, self.fast, self.hears = False, False, False, None
        self.pace, self.play = lambda speed: None, lambda sound: None
        self.stream, self.came, self.heard, self.opened = None, bytearray(), -math.inf, -math.inf  # None, asked or open
        self.again_at = -math.inf
        self.ear, self.place = None, home  # the ear comes from radio.py, and keeps what it has heard when the radio is away for a moment

    def stand(self, home):
        """Only for the distance to the APRS stations. The radio is not told."""
        self.place = home

    def decodes(self):
        """Whether the radio stands on a frequency of APRS, on FM. On every other one, nothing is decoded."""
        one = self.receivers.get(0)
        return bool(self.ear and one and one["frequency"] in APRS_HZ and one["mode"] in ("FM", "NFM"))

    def read_core(self, told, clock, now):
        super().read_core(told, clock, now)
        here = self.decodes()
        if here:
            self.receivers[0]["use"] = self.receivers[0]["use"] or "APRS"
        self.stations = self.ear.stations(now) if self.ear and (here or self.ear.every) else None

    def turn(self, now):
        if self.state == "silent" and self.waiting and now >= self.waiting["until"]:
            self.waiting = None  # nobody has answered yet, so from the first question
        super().turn(now)
        self.sound(now)

    def feed(self, piece, now):
        kind, data = piece
        if kind == "stream":
            self.streamed(data, now)
        elif self.waiting and data:  # without an answer, the question is asked again after its time
            asked, self.waiting = self.waiting, None
            asked["then"](OK, data, now)

    def welcome(self, _status, raw, now):
        """Which version it is, stands in the list of what the radio is on."""
        told = table(answered(raw))
        up = count(told, "uptime_s")
        if up is None:
            self.state = "other"
            return
        self.about, self.started = told.get("version", ""), now - up
        self.request(VIEW, bytes([CORE]), self.known, now)

    def known(self, _status, raw, now):
        self.state = "ready" if count(table(answered(raw)), "view") in VIEWS else "other"

    def look(self, section):
        take = {CORE: self.read_core, CHANNEL: self.read_channel, CALL: self.read_call, FEATURES: self.read_features, BOARD: self.read_board}[section]

        def then(_status, raw, now):
            told = table(answered(raw))
            if told.get("section") == SECTIONS[section]:
                take(told, int((now - self.started) * 1000) % 2 ** 32, now)
        return then

    def ask_shot(self, now):
        self.request(SCREENSHOT, b"", self.shown, now)

    def shown(self, _status, raw, now):
        self.shot = self.display = None
        with contextlib.suppress(ValueError):
            self.display = {**read_bmp(answered(raw) or b""), "at": now}

    # The sound

    def listen(self, on):
        self.listens = on
        if on:
            self.message = ""

    def no_sound(self, why, now):
        self.listens, self.message, self.told, self.again_at = False, why, now, now + APRS_AGAIN_S

    def sound(self, now):
        wanted = self.listens or self.decodes() and now >= self.again_at
        if self.stream and not wanted:
            if self.stream == "open":
                self.send(BYE, b"", 0)
            self.closed()
        elif wanted and not self.stream and self.state == "ready":
            self.stream, self.opened, self.heard = "asked", now, -math.inf
            self.came.clear()
            if self.ear:
                self.ear.hush()
            self.send(SOUND, b"", 0)
        elif self.stream and now - self.opened > (STREAM_S if self.stream == "asked" else SILENT_S):
            self.closed()
            self.no_sound("The radio sends no sound.", now)
        self.hears = 0 if self.sounds and now - self.heard < QUIET_S else None

    def closed(self):
        self.stream, self.sounds, self.fast = None, False, False

    def streamed(self, data, now):
        """Everything on the connection that stays."""
        if not self.stream:
            return
        if not data:
            self.closed()
            self.no_sound("The radio has ended the sound.", now)
            return
        self.came += data
        if self.stream == "asked":
            head, end, rest = bytes(self.came).partition(b"\r\n\r\n")
            if not end and len(head) < 1024:
                return
            if not head.startswith(b"HTTP/1.1 101 ") or ACCEPTS not in head:
                self.closed()
                self.no_sound("Another program listens to this radio already." if b" 503 " in head[:20] else "The radio sends no sound.", now)
                return
            self.stream, self.came, self.sounds, self.fast = "open", bytearray(rest), True, True
            self.send(WORD, b"a1", 0)
        self.opened = now
        while self.stream and len(self.came) >= 2:
            kind, length, start = self.came[0], self.came[1], 2
            if length == 126:
                if len(self.came) < 4:
                    return
                length, start = struct.unpack(">H", self.came[2:4])[0], 4
            if not kind & 0x80 or length > LONGEST_FRAME or self.came[1] > 126:  # the radio sends whole and short frames only
                self.closed()
                self.no_sound("The radio sends no sound.", now)
                return
            if len(self.came) < start + length:
                return
            payload = bytes(self.came[start:start + length])
            del self.came[:start + length]
            self.told_one(kind & 15, payload, now)

    def told_one(self, kind, payload, now):
        if kind == WS_BINARY and len(payload) == 2 + 2 * BLOCK and payload[:1] == b"A":
            if self.ear and now - self.heard > QUIET_S:
                self.ear.hush()
            self.heard = now
            if self.decodes():
                self.ear.hear(struct.unpack(f"<{BLOCK}h", payload[2:]), now)
            if self.listens:
                self.play(bytes(LAW[value >> 2] for value in struct.unpack(f"<{BLOCK}H", payload[2:])))
        elif kind == WS_PING and len(payload) <= 125:
            self.send(PONG, payload, 0)
        elif kind == WS_BYE:
            self.closed()
            self.no_sound("The radio has ended the sound.", now)
        elif kind == WS_TEXT and payload.startswith(b'{"hello":'):
            about = payload.replace(b" ", b"")
            if b'"control":false' not in about:  # this connection could press the transmit key. It never does, and it must not be able to either
                self.send(BYE, b"", 0)
                self.closed()
                self.no_sound("The radio would take keys from the station, so the station does not listen.", now)
            elif b'"audio":true' not in about:
                self.no_sound("This firmware sends no sound over USB.", now)


class Net:
    """What radio.py uses in place of this file while the radio is a network adapter."""

    NAME, BAUD, CAN, Driver = "RadioFoundry, web server of the radio", BAUD, NetDriver.CAN, NetDriver
    frame = staticmethod(web_frame)
    # All that may go to the radio here. Keys, the transmit key, the knob, tuning and a new firmware go over the connection of the sound as other words, and none of them is here.
    ALLOWED = {
        STATUS: lambda p: p == b"",
        VIEW: lambda p: len(p) == 1 and p[0] in SECTIONS,
        SCREENSHOT: lambda p: p == b"",
        SOUND: lambda p: p == b"",
        WORD: lambda p: p == b"a1",
        PONG: lambda p: len(p) <= 125,
        BYE: lambda p: p == b"",
    }
