"""Driver: RadioFoundry on the radios of the MD-UV380 family (TYT MD-UV380 and MD-UV390, Retevis RT3S), debug link protocol 1.

It only reads: what the radio is on, how strong the signal is, who called last on DMR, and the picture on its display.
Written from the published description of the link, docs/spec/debuglink.md of https://github.com/RadioFoundry/RadioFoundry.
How a driver works stands in DRIVERS.md, beside the add-on Radio.
"""
import binascii
import contextlib
import math
import struct

NAME = "RadioFoundry, debug link protocol 1"
BAUD = 115200  # the cable is USB all the way, so the speed does not matter
LINES = True  # DTR and RTS stay raised. Without them, the radio takes the port for closed and loses the start of long answers
VERSION, VIEW, SCREENSHOT = 0x02, 0x09, 0x05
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

CAN = {"display": "Every look at it can hold the display of the radio for a moment.",
       "help": "Switch the radio on. It needs the RadioFoundry firmware, and no other program may use its cable."}

# Every request that may go to the radio. All three only read. Keys, the transmit key, tuning, settings and the memory have numbers of their own, and none of them is here.
ALLOWED = {
    VERSION: lambda p: p == b"",
    VIEW: lambda p: len(p) == 1 and p[0] in SECTIONS,
    SCREENSHOT: lambda p: len(p) == 5 and p[4] == PACKED and struct.unpack("<I", p[:4])[0] <= MOST,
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

    def __init__(self, send, changed, home=None):
        self.send, self.changed, self.can = send, changed, CAN
        self.state, self.about, self.message, self.complete, self.unit = "silent", "", "", True, None
        self.radio, self.receivers = {"active": 0, "sends": False, "low": False, "percent": None, "dry": False}, {}
        self.zones, self.channels, self.places = {}, {}, {}
        self.stations = self.messages = self.pages = self.place = None
        self.rough = False
        self.warning, self.caller, self.display = "", None, None
        self.waiting, self.number, self.frames = None, 0, Frames()
        self.due = {CORE: -math.inf, CALL: -math.inf, CHANNEL: -math.inf, FEATURES: -math.inf, BOARD: -math.inf}
        self.channel, self.scans = {}, False
        self.watched = self.shot_at = -math.inf
        self.shot, self.shots = None, 0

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
            self.request(VERSION, b"", self.welcome, now)
            return
        looks = now - self.watched < WATCHED_S
        if not looks:
            self.display = self.shot = None
        if self.shot:  # the rest of a picture comes first, because the radio waits with its drawing
            self.ask_shot(now)
            return
        for section, each in ((CORE, CORE_S), (CALL, CALL_S), (CHANNEL, CHANNEL_S), (FEATURES, FEATURES_S), (BOARD, BOARD_S)):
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
        key = frequency, number, told.get("mode"), told.get("channel_name")
        if self.channel.get("key") != key:  # what is known about the last one does not belong to this one
            self.channel = {"key": key}
            self.due[CHANNEL] = -math.inf
        opened = state == "rx"
        if opened != (0 in self.receivers and self.receivers[0]["open"]):
            self.due[CALL] = -math.inf
        self.radio["sends"] = state == "tx"
        self.receivers = {0: {"label": "A", "frequency": frequency, "mode": self.mode(told), "name": "" if own else told.get("channel_name", ""), "channel": None if number is None else number - 1, "zone": zone,
                              "signal": count(told, "rssi_dbm", -160, 20) if opened else None, "open": opened, "scans": self.scans, "muted": False, "off": False, "sends": state == "tx",
                              "use": "Hotspot" if told.get("hotspot") == "1" else "", "locked": "", "tone": self.channel.get("tone", "")}}
        self.changed(0, self.receivers[0], now)

    def mode(self, told):
        kind = told.get("mode", "")
        if kind == "fm":
            return "AM" if told.get("am") == "1" else "NFM" if self.channel.get("narrow") else "FM"
        return MODES.get(kind, "") + self.channel.get("slot", "")

    def read_channel(self, told, _clock, _now):
        if "key" not in self.channel or count(told, "ch.rx_hz", 1) != self.channel["key"][0] or told.get("ch.mode") != self.channel["key"][2]:
            self.due[CHANNEL] += 1 - CHANNEL_S  # somebody has just tuned it, so again in a second
            return
        colour, slot = count(told, "ch.color_code", 0, 15), count(told, "ch.timeslot", 1, 2)
        self.channel.update(narrow=told.get("ch.bw") == "12k5", tone=(read_tone(told.get("ch.rx_tone", "")) or read_tone(told.get("ch.tx_tone", ""))) if told.get("ch.mode") == "fm" else "",
                            slot=f", CC {colour}, TS {slot}" if told.get("ch.mode") == "dmr" and None not in (colour, slot) else "")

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
