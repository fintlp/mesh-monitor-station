"""A pretend radio with the Ferrite firmware, and an invented evening for the tests and the pictures."""
import struct

EMPTY = b"\xff\xff"
ZONES = {0: "Repeaters", 1: "Simplex", 2: "Air", 4: "Marine"}
CHANNELS = {0: (0, 14560000, "Hilltop"), 1: (0, 14572500, "Lakeside"), 2: (0, 43877500, "North Ridge"), 3: (0, 43910000, "Old Tower"), 5: (0, 14565000, "River Valley"),
            6: (0, 43920000, "East Gate"), 7: (0, 14577500, "Quarry"), 10: (1, 14550000, "Calling 2 m"), 11: (1, 43350000, "Calling 70 cm"), 12: (1, 14552500, "Simplex 1"),
            20: (2, 12150000, "Guard"), 21: (2, 11810000, "Tower"), 30: (4, 15680000, "Marine 16"), 40: (None, 14480000, "Data")}


def name(text):
    return text.encode().ljust(16, b"\0")


def zone_record(text):
    return name(text) + bytes(12)


def channel_record(number, zone, frequency, text):
    return struct.pack("<HHI", number, 0xFFFF if zone is None else zone, frequency) + name(text) + bytes(17)


def slot(channel=None, frequency=14550000, signal=None, flags=0, mode=1):
    zone, text = 0xFFFF, ""
    if channel is not None:
        zone, frequency, text = CHANNELS[channel]
    return struct.pack("<BHHIBBh", flags | (channel is not None) | 4 * (signal is not None), 0xFFFF if channel is None else channel, zone, frequency, mode, 0,
                       -32768 if signal is None else signal) + name(text)


def radio(active=0, sends=False, percent=84, flags=0):
    """With a place in it, which must not come out."""
    return struct.pack("<BBBBHBBii", 1, active, flags | sends, percent, 7900, 1, 9, 515007290, -1246250)


def event(parts):
    """{0..2: slot, "radio": radio}"""
    mask = ("radio" in parts) | sum(2 << n for n in range(3) if n in parts)
    return b"\x06" + bytes([mask]) + parts.get("radio", b"") + b"".join(parts[n] for n in range(3) if n in parts)


class Pretend:
    """Answers frames like the radio. `heard` keeps every request, `fault` is an answer in place of the right one."""

    def __init__(self, talk):
        self.talk, self.frames = talk, talk.Frames()
        self.heard, self.wire = [], b""
        self.status, self.tuned, self.silent, self.open, self.protocol = "st scr=Home act=A keyed=- remote=0 xb=0", (0, b""), False, 1, 1

    def pack(self, kind, number, payload):
        body = bytes([kind, number]) + payload
        return self.talk.pack(body + struct.pack("<H", self.talk.checksum(body))) + b"\0"

    def tell(self, parts):
        return self.pack(0x51, 0, event(parts))

    def feed(self, data):
        self.wire += data
        answer = b""
        for kind, number, payload in self.frames.feed(data):
            self.heard.append((kind, payload))
            if not self.silent:
                status, back = self.answer(kind, payload)
                answer += self.pack(kind | 0x80, number, bytes([status]) + back)
        return answer

    def answer(self, kind, payload):
        if kind == 0x01:
            return 0, bytes([self.protocol, 240, self.open, 7]) + b"v0.9.18" + b"\x01" + bytes(10)
        if kind == 0x33:
            return 0, b"\x00" + self.status.encode()
        if kind == 0x50:
            return 0, payload[:1] + b"\x01"
        if kind in (0x16, 0x35):
            return self.tuned
        if kind == 0x17:
            what, first, _ = struct.unpack("<BHH", payload)
            table = {n: zone_record(text) for n, text in ZONES.items()} if what == 3 else {n: channel_record(n, *c) for n, c in CHANNELS.items()}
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
