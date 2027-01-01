"""APRS out of the sound of a radio on FM, for a radio that plays its sound to the station but does not tell which stations it has heard.

It only listens. First the tones (Bell 202: 1200 bits a second, 1200 and 2200 Hz), then the packets (AX.25), then what is in them (APRS 1.0.1).
Written from the public descriptions. Every packet comes from a stranger: one that is broken is dropped, and radio-aprs.py cleans all text for the page.
"""
import itertools
import math
import re

RATE, BLOCK = 8000, 160  # samples in a second. In a block there are 24 and 44 whole waves of the two tones, so the tables fit each block
BIT = 1200 / RATE  # bits in one sample
WIDTH = 7  # samples, about one bit: over so many a tone is looked for
LOW, HIGH = ([[math.cos(2 * math.pi * tone * at / RATE) for at in range(BLOCK)], [math.sin(2 * math.pi * tone * at / RATE) for at in range(BLOCK)]] for tone in (1200, 2200))
# Radios differ in how loud the high tone comes out. So the same sound is looked at in several ways, and the first good packet counts.
PLAIN, SHARP = (1.5, 7.0), (1.0,)  # how much the high tone counts, as it comes and with the low notes taken down
PULL = 0.3  # how fast the clock of the bits follows
SHORTEST, LONGEST = 17, 330  # bytes of a packet with its check
TWICE = RATE // 2  # samples: the same packet in less than that is the same one, found in two ways
MOST = 200  # stations, as in radio-aprs.py
KEEP_S = 24 * 3600
KNOT_KMH, FOOT_M = 1.852, 0.3048

CALL = re.compile(r"[A-Z0-9]{1,6}(-[0-9]{1,2})?")
PLAIN_PLACE = re.compile(r"(\d{2})([0-7 ][\d ])\.([\d ]{2})([NSns])(.)([01]\d{2})([0-7 ][\d ])\.([\d ]{2})([EWew])(.)", re.S)
SHORT_PLACE = re.compile(r"([/\\A-Za-j])([!-{]{4})([!-{]{4})(.)([ -{])([!-{])(.)", re.S)
HEIGHT = re.compile(r"/A=(-\d{5}|\d{6})")
MOVES = re.compile(r"(\d{3})/(\d{3})")


def check(data):
    """The sum of AX.25 (CRC-16, X.25) over a packet."""
    value = 0xFFFF
    for byte in data:
        value = value >> 8 ^ SUMS[(value ^ byte) & 0xFF]
    return value ^ 0xFFFF


def sums(value):
    for _ in range(8):
        value = value >> 1 ^ (0x8408 if value & 1 else 0)
    return value


SUMS = [sums(value) for value in range(256)]


class Bits:
    """One way to look at the sound: which tone it is, where each bit begins, and the packets between the flags."""

    def __init__(self):
        self.tone, self.last, self.clock, self.before = False, False, 0.0, 0.0
        self.ones, self.bits = 0, None  # None until a flag was there

    def hear(self, loud):
        """`loud` is above zero while the low tone is the louder one. Returns the packets that end here, with the sample."""
        found, tone, clock, before = [], self.tone, self.clock, self.before
        for at, value in enumerate(loud):
            clock += BIT
            if (value > 0) != tone:  # the tone changes between two bits, and there the clock has to stand at a half
                tone = not tone
                behind = value / (value - before) * BIT if value != before else 0
                clock -= (clock - behind - 0.5) * PULL
            if clock >= 1:
                clock -= 1
                if packet := self.bit(tone == self.last):
                    found.append((at, packet))
                self.last = tone
            before = value
        self.tone, self.clock, self.before = tone, clock, before
        return found

    def bit(self, one):
        bits = self.bits
        if one:
            self.ones += 1
            if self.ones > 6:
                self.bits = None  # nobody sends that within a packet
            elif bits is not None:
                bits.append(1)
            return None
        ones, self.ones = self.ones, 0
        if ones == 6:  # a flag
            self.bits = []
            return packet(bits[:-7]) if bits and len(bits) >= 8 * SHORTEST + 7 else None
        if ones != 5 and bits is not None:  # after five, the sender has put in this one
            bits.append(0)
            if len(bits) > 8 * LONGEST:
                self.bits = None
        return None


def packet(bits):
    if len(bits) % 8:
        return None
    data = bytes(sum(bit << place for place, bit in enumerate(bits[at:at + 8])) for at in range(0, len(bits), 8))
    return data[:-2] if check(data[:-2]) == int.from_bytes(data[-2:], "little") else None


class Tones:
    """How loud each of the two tones is, at each sample."""

    def __init__(self):
        self.kept = [[0.0] * WIDTH for _ in range(4)]

    def loud(self, block):
        powers = []
        for at, wave in enumerate((*LOW, *HIGH)):
            every = self.kept[at] + [value * turn for value, turn in zip(block, wave, strict=True)]
            self.kept[at] = every[-WIDTH:]
            total = list(itertools.accumulate(every))
            powers.append([(new - old) ** 2 for old, new in zip(total, total[WIDTH:], strict=False)])
        return [[a + b for a, b in zip(powers[at], powers[at + 1], strict=True)] for at in (0, 2)]


class Ear:
    """Takes the sound in blocks and keeps the stations of the last day."""

    def __init__(self):
        self.every, self.packets = {}, 0
        self.hush()

    def hush(self):
        """The sound begins again, so what was half heard is over."""
        self.at, self.edge, self.seen = 0, 0, {}
        self.ways = [(Tones(), [(weight, Bits()) for weight in weights]) for weights in (PLAIN, SHARP)]

    def hear(self, block, now):
        """One block of samples of 16 bits."""
        if len(block) != BLOCK:
            return
        sharp = [new - old for old, new in zip((self.edge, *block), block, strict=False)]
        self.edge = block[-1]
        for (tones, ways), sound in zip(self.ways, (block, sharp), strict=True):
            low, high = tones.loud(sound)
            for weight, bits in ways:
                for at, data in bits.hear([a - weight * b for a, b in zip(low, high, strict=True)]):
                    if self.at + at - self.seen.get(data, -math.inf) >= TWICE:
                        self.seen[data] = self.at + at
                        self.take(data, now)
        self.at += BLOCK
        if len(self.seen) > 50:
            self.seen = {data: at for data, at in self.seen.items() if self.at - at < TWICE}

    def take(self, data, now):
        told = read(data)
        if not told:
            return
        self.packets += 1
        before = self.every.pop(told["name"], None)
        if told.pop("gone", False):
            return
        if before:  # a packet without a place does not take the last one away
            kept = {key: before[key] for key in ("place", "symbol", "speed", "course", "height")} if told["place"] is None else {}
            told = {**told, **kept, "times": before["times"] + 1, "text": told["text"] or before["text"]}
        self.every[told["name"]] = {"at": now, "times": 1, **told}
        if len(self.every) > MOST:
            del self.every[next(iter(self.every))]

    def stations(self, now):
        for name in [name for name, one in self.every.items() if now - one["at"] > KEEP_S]:
            del self.every[name]
        return list(reversed(self.every.values()))


# What is in a packet

def read(data):
    """The sender of a packet and what it says, or None if it is not APRS."""
    calls, at = [], 0
    while True:
        part = data[at:at + 7]
        if len(part) < 7 or len(calls) > 9:
            return None
        name, number = bytes(byte >> 1 for byte in part[:6]).decode("ascii").rstrip(), part[6] >> 1 & 15
        calls.append((f"{name}-{number}" if number else name, bool(part[6] & 0x80)))
        at += 7
        if part[6] & 1:
            break
    if len(calls) < 2 or data[at:at + 2] not in (b"\x03\xf0", b"\x13\xf0") or not CALL.fullmatch(calls[1][0]):
        return None
    passed = max((number for number, (_, used) in enumerate(calls[2:]) if used), default=-1)
    path = ",".join(name + "*" * (number <= passed) for number, (name, _) in enumerate(calls[2:]))
    return say(calls[1][0], calls[0][0], path, data[at + 2:])


def say(name, to, path, raw, deep=False):
    told = {"name": name, "symbol": "", "place": None, "speed": None, "course": None, "height": None, "path": path, "text": ""}
    text = raw.decode("utf-8", "replace")
    kind, rest = text[:1], text[1:]
    if kind == "}" and not deep:  # a gateway repeats what it has from elsewhere
        inner = re.match(rb"}([A-Z0-9-]{1,9})>([A-Z0-9-]{1,9})[^:]{0,100}:", raw)
        return say(inner[1].decode(), inner[2].decode(), name + "*", raw[inner.end():], True) if inner and CALL.fullmatch(inner[1].decode()) else None
    if kind and kind in "`'\x1c\x1d":
        return {**told, **squeezed(to, raw)}
    if kind and kind in "/@":
        rest = rest[7:]  # the time. The station has one of its own
    if kind and kind in "!=/@":
        return {**told, **placed(rest)}
    if kind == ";" and len(rest) >= 17 and rest[9] in "*_":  # an object
        return {**told, "name": rest[:9].strip() or name, "gone": rest[9] == "_", **placed(rest[17:])}
    if kind == ")" and (item := re.match(r"([ -~]{3,9}?)([!_])", rest)):
        return {**told, "name": item[1].strip() or name, "gone": item[2] == "_", **placed(rest[item.end():])}
    if kind == ">":
        return {**told, "text": re.sub(r"^\d{6}z", "", rest)}
    if kind == "_":  # only the weather
        return {**told, "symbol": "/_", "text": rest[8:]}
    return told  # it was heard, and nothing else. Messages to other people stay out


def degrees(whole, minutes, parts, side):
    """Signs that the sender has left out on purpose are filled up with the middle."""
    if " " in minutes + parts:
        minutes, parts = {0: ("30", "00"), 1: (minutes[0] + "5", "00")}.get((minutes + parts).index(" "), (minutes, parts.replace(" ", "5", 1).replace(" ", "0")))
    value = int(whole) + (int(minutes) + int(parts) / 100) / 60
    return -value if side in "SWsw" else value


def on_earth(north, east):
    return (north, east) if abs(north) <= 90 and abs(east) <= 180 else None


def placed(text):
    """The place at the start of a text, and what follows."""
    if match := PLAIN_PLACE.match(text):
        north, east = degrees(*match.groups()[:4]), degrees(*match.groups()[5:9])
        symbol, rest, found = match[5] + match[10], text[match.end():], {}
        if symbol[1] != "_" and (moves := MOVES.match(rest)):
            rest = rest[7:]
            if int(moves[1]) <= 360:
                found = {"course": int(moves[1]), "speed": round(int(moves[2]) * KNOT_KMH)}
    elif match := SHORT_PLACE.match(text):
        number = [0, 0]
        for which in (0, 1):
            for sign in match[2 + which]:
                number[which] = number[which] * 91 + ord(sign) - 33
        north, east = 90 - number[0] / 380926, number[1] / 190463 - 180
        symbol, rest, found = match[1] + match[4], text[match.end():], {}
        first, second, form = ord(match[5]) - 33, ord(match[6]) - 33, ord(match[7]) - 33
        if first >= 0 and form & 0x18 == 0x10:
            found = {"height": round(1.002 ** (first * 91 + second) * FOOT_M)}
        elif 0 <= first < 90 and symbol[1] != "_":
            found = {"course": first * 4 or 360, "speed": round((1.08 ** second - 1) * KNOT_KMH)}
    else:
        return {"text": text}
    if symbol[1] != "_" and (height := HEIGHT.search(rest)):
        found["height"] = round(int(height[1]) * FOOT_M)
        rest = rest[:height.start()] + rest[height.end():]
    return {"place": on_earth(north, east), "symbol": symbol, **found, "text": rest.strip()}


def squeezed(to, raw):
    """Mic-E: half of the place is in the name of the receiver."""
    to, raw = to.partition("-")[0], raw[1:]
    if len(to) != 6 or len(raw) < 8 or not re.fullmatch(r"[0-9A-LP-Z]{3}[0-9LP-Z]{3}", to):
        return {}
    signs = "".join(" " if sign in "KLZ" else sign if sign.isdigit() else chr(ord(sign) - (17 if sign <= "J" else 32)) for sign in to)
    north = degrees(signs[:2], signs[2:4], signs[4:], "N" if to[3] >= "P" else "S") if " " not in signs[:2] else None
    whole, minutes, parts, tens, both, units = (byte - 28 for byte in raw[:6])
    whole += 100 if to[4] >= "P" else 0
    whole -= 80 if 180 <= whole <= 189 else 190 if 190 <= whole <= 199 else 0
    minutes -= 60 if minutes >= 60 else 0
    if north is None or not 0 <= whole <= 179 or not 0 <= minutes < 60 or not 0 <= parts < 100 or min(tens, both, units) < 0:
        return {}
    east = whole + (minutes + parts / 100) / 60
    speed, course = tens * 10 + both // 10, both % 10 * 100 + units
    speed, course = speed - (800 if speed >= 800 else 0), course - (400 if course >= 400 else 0)
    symbol, rest = raw[6:8].decode("ascii", "replace"), raw[8:].decode("utf-8", "replace")
    found = {"place": on_earth(north, -east if to[5] >= "P" else east), "symbol": symbol[1:] + symbol[:1], "speed": round(speed * KNOT_KMH), "course": course if course <= 360 else None}
    if height := re.match(r"[`'>\]]?([!-{]{3})}", rest):
        value = 0
        for sign in height[1]:
            value = value * 91 + ord(sign) - 33
        found["height"], rest = value - 10000, rest[height.end():]
    return {**found, "text": rest.lstrip("`'>]").strip()}
