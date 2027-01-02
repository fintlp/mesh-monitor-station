"""A pretend radio with the RadioFoundry firmware, written from docs/spec/debuglink.md of that project. Everything in it is invented."""
import binascii
import struct

PALETTE = [0x0000, 0xFFFF, 0xF800, 0x07E0, 0x001F, 0xFFE0, *[0] * 10]
WIDTH, HEIGHT = 160, 128


def picture(shift=0):
    """A display with some stripes, 16 colours, half a byte for each point."""
    return b"".join(bytes([0x11 * ((y // 16 + shift) % 6)]) * (WIDTH // 2) if y % 16 else bytes(range(WIDTH // 2)) for y in range(HEIGHT))


def pack(data):
    """A small LZ4 encoder: runs of one byte become matches, the rest stays as it is."""
    def long(value):
        return b"" if value < 15 else b"\xff" * ((value - 15) // 255) + bytes([(value - 15) % 255])

    out, plain, at = bytearray(), bytearray(), 0
    while at < len(data):
        run = 1
        while at + run < len(data) - 5 and data[at + run] == data[at]:
            run += 1
        plain.append(data[at])
        at += 1
        if run > 8 and at + run < len(data) - 12:
            same = run - 1
            out += bytes([min(15, len(plain)) << 4 | min(15, same - 4)]) + long(len(plain)) + plain + b"\x01\x00" + long(same - 4)
            plain.clear()
            at += same
    return bytes(out + bytes([min(15, len(plain)) << 4]) + long(len(plain)) + plain)


def answer(kind, number, payload):
    body = struct.pack("<BBH", kind, number, len(payload)) + payload
    return b"\xa5\x5a" + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF))


def call(part, source=0, to=0, name="", to_name="", group=1):
    return {f"{part}.src": source, f"{part}.dst": to, f"{part}.group": group, f"{part}.src_name": name, f"{part}.dst_name": to_name, f"{part}.gps_valid": 1, f"{part}.gps_lat": "51.5007290",
            f"{part}.gps_lon": "-0.1246250"}


class Pretend:
    def __init__(self):
        self.heard, self.clock, self.busy, self.silent = [], 100_000, 0, False
        self.version = {"proto": 1, "view": 10, "git": "1a2b3c4d", "board": "MD-UV380", "display": "160x128x4"}
        self.core = {"view": 10, "state": "idle", "mode": "dmr", "am": 0, "vfo": 0, "zone_index": 2, "zone_name": "Repeaters", "channel_number": 7, "channel_name": "Hilltop", "rx_hz": 438_500_000,
                     "tx_hz": 430_900_000, "rssi_dbm": -127, "hotspot": 0}
        self.channel = {"ch.rx_hz": 438_500_000, "ch.mode": "dmr", "ch.bw": "12k5", "ch.rx_tone": "none:0", "ch.tx_tone": "none:0", "ch.color_code": 1, "ch.timeslot": 2}
        self.call = {**call("call"), **call("last"), "last.ms": 0}
        self.features = {"scan": "off", "battery": "ok", "battery_pct": 80}
        self.board = {"board.name": "MD-UV380", "board.variant_mismatch": 0}
        self.core["txlim"], self.refuses, self.deaf, self.order = "off", set(), False, []  # operations that it refuses, and whether it takes them without doing them
        self.shown, self.drawn, self.flags, self.draws = picture(), 1, 0, 0

    def tune(self, **core):
        self.core.update(core)
        self.channel.update({"ch.rx_hz": self.core["rx_hz"], "ch.mode": self.core["mode"]})

    def feed(self, raw):
        """One request, as the bytes on the cable, and what comes back."""
        assert raw[:2] == b"\xa5\x5a" and struct.unpack("<H", raw[-2:])[0] == binascii.crc_hqx(raw[2:-2], 0xFFFF)
        kind, number, length = struct.unpack("<BBH", raw[2:6])
        payload = raw[6:-2]
        assert len(payload) == length <= 64
        self.heard.append((kind, payload))
        if self.silent:
            return b""
        if self.busy:
            self.busy -= 1
            return answer(kind | 0x80, number, b"\x03")
        return answer(kind | 0x80, number, self.reply(kind, payload))

    @staticmethod
    def lines(found):
        return "".join(f"{key}={value}\n" for key, value in found.items()).encode()

    def reply(self, kind, payload):
        if kind == 0x02:
            return b"\0" + self.lines(self.version)
        if kind == 0x09:
            name, found = {0: ("core", self.core), 1: ("channel", self.channel), 3: ("dmr_call", self.call), 7: ("features", self.features), 28: ("board", self.board)}[payload[0]]
            return b"\0" + struct.pack("<IB", self.clock, payload[0] + 1) + self.lines({"section": name, **found})
        if kind == 0x05:
            offset, stream = struct.unpack("<I", payload[:4])[0], pack(self.shown)
            if offset > len(stream):
                return b"\x02"
            if self.draws:  # it draws between the parts
                self.draws -= 1
                self.drawn += 1
            return (b"\0" + struct.pack("<HHBBBBBBIIIIB", WIDTH, HEIGHT, 4, 3, 1, 0, 2, 0, len(stream), offset, len(self.shown), self.drawn, self.flags) + struct.pack("<16H", *PALETTE)
                    + stream[offset:offset + 1024 - 60])
        if kind == 0x0A:
            return self.change(payload[0], payload[1:])
        return b"\x01"

    def change(self, operation, what):
        """Only what the station may ask for. The silence comes at once, the rest as the radio does it."""
        self.order.append(operation)
        if operation in self.refuses:
            return b"\x04"
        if self.deaf:
            return b"\0"
        if operation == 35:
            self.core["txlim"] = {b"\x01\0": "block"}[what]
        elif operation == 4:
            self.core.update(vfo=what[0])
        elif operation == 31:
            self.tune(mode={0: "fm"}[what[0]])
        elif operation == 5:
            self.tune(rx_hz=struct.unpack("<I", what)[0])
        elif operation not in (9, 10, 25):
            raise AssertionError(operation)
        return b"\0"
