#!/usr/bin/env python3
"""Add-on of the mesh monitor station: reads the APRS packets that a radio hears, over its USB cable. It never sends.

The radio hands over each packet in a KISS frame. A frame in the other direction would go on air at once, so the way back
stays shut: the port is opened for reading only, the terminal does not echo, and systemd gives this program no right to write.
Written from the public descriptions of KISS, AX.25 and APRS 1.0.1. Every packet comes from a stranger.
"""
import collections
import contextlib
import fcntl
import importlib.util
import json
import math
import os
import re
import select
import termios
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETTINGS = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station")) / "aprs.json"
SERIAL = Path(os.environ.get("MESH_STATION_SERIAL", "/dev/serial/by-id"))
OUT = Path(os.environ.get("RUNTIME_DIRECTORY", "/run/mesh-station-aprs")) / "aprs.json"
USB_NAME = re.compile(r"usb-[A-Za-z0-9_.:+-]{1,200}")
LOCATOR = re.compile(r"[A-R]{2}[0-9]{2}[A-X]{2}")
FEND, FESC, TFEND, TFESC = 0xC0, 0xDB, 0xDC, 0xDD
LONGEST = 330  # bytes of one packet: ten addresses, two control bytes, 256 bytes of text
MOST = 200  # stations
KEEP_S = 24 * 3600
TWICE_S = 30  # the same packet again, from a digipeater
TELL_S = 5
TRY_AGAIN_S = 5
CALL = re.compile(r"[A-Z0-9]{1,6}")
ALIAS = re.compile(r"(WIDE|TRACE|RELAY|ECHO|GATE|TEMP|NOGATE|RFONLY|TCPIP|TCPXX|q[A-Z]{2})[0-9]?(-[0-9]+)?")  # in a path, but not a station
WINDS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
PICTURES = {"/>": "car", "/k": "truck", "/u": "truck", "/v": "car", "/j": "car", "/<": "motorbike", "/b": "bicycle", "/[": "on foot", "/-": "house", "/y": "house",
            "/Y": "boat", "/s": "boat", "/'": "aircraft", "/^": "aircraft", "/X": "aircraft", "/g": "aircraft", "/O": "balloon"}
ANY_TABLE = {"#": "digipeater", "&": "gateway", "_": "weather"}  # with these, the first sign is only a letter on the picture
WEATHER = re.compile(r"(?:c?[0-9. ]{3}[/s][0-9. ]{3})?(?:g[0-9. ]{3})?t([-0-9. ]{3})((?:[rpPLls][0-9. ]{3}|h[0-9. ]{2}|b[0-9. ]{5})*)")
EXTRAS = re.compile(r"^(?:[0-9. ]{3}/[0-9. ]{3}(?:/[0-9]{3}/[0-9]{3})?|PHG[0-9]{4,5}/?|RNG[0-9]{4}|DFS[0-9]{4})|/A=[0-9-]{6}|\|[!-{]{4,14}\||![!-{][ -{]{2}!")


def part(name):
    """A file of the station: beside the add-ons on the Raspberry Pi, or in the repository."""
    top = HERE.parent.parent
    file = next(p for p in (top / "current" / f"{name}.py", top / "station" / f"{name}.py") if p.exists())
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plain = part("plain").plain


class Frames:
    """Cuts the bytes from the radio into packets. Whatever is too long or broken is left out."""

    def __init__(self):
        self.frame, self.escaped, self.bad = bytearray(), False, True  # what comes before the first mark is half a frame

    def feed(self, data):
        found = []
        for byte in data:
            if byte == FEND:
                if self.frame and not self.bad and not self.escaped and self.frame[0] & 0x0F == 0:  # 0 is a packet, everything else is a setting
                    found.append(bytes(self.frame[1:]))
                self.frame, self.escaped, self.bad = bytearray(), False, False
                continue
            if self.escaped:
                self.bad = self.bad or byte not in (TFEND, TFESC)
                byte, self.escaped = {TFEND: FEND, TFESC: FESC}.get(byte, byte), False
            elif byte == FESC:
                self.escaped = True
                continue
            if len(self.frame) > LONGEST:
                self.bad = True
            else:
                self.frame.append(byte)
        return found


def unpack(packet):
    """AX.25: who, to whom, over which digipeaters, and the text. None if it is not an APRS packet."""
    calls, at = [], 0
    while True:
        field = packet[at:at + 7]
        if len(field) < 7 or len(calls) == 10:
            return None
        call = "".join(chr(b >> 1) for b in field[:6]).rstrip(" ")
        if not CALL.fullmatch(call) or any(b & 1 for b in field[:6]):
            return None
        number = field[6] >> 1 & 0x0F
        calls.append((f"{call}-{number}" if number else call, bool(field[6] & 0x80)))
        at += 7
        if field[6] & 1:
            break
    if len(calls) < 2 or packet[at:at + 2] not in (b"\x03\xf0", b"\x13\xf0"):
        return None
    return {"source": calls[1][0], "to": calls[0][0], "path": calls[2:], "text": packet[at + 2:]}


def words(raw):
    return raw.decode("utf-8", "ignore")


def degrees(text, most):
    """DDMM.mm or DDDMM.mm. Somebody who does not want to be exact replaces digits from the right with blanks, and the middle counts."""
    if not re.fullmatch(r"[0-9]{2,3}[0-9 ]{2}\.[0-9 ]{2}", text):
        return None
    whole, minutes = text[:-5], text[-5:]
    minutes = "30.00" if minutes[0] == " " else minutes[0] + "5.00" if minutes[1] == " " else minutes[:3] + "50" if minutes[3] == " " else minutes.replace(" ", "5")
    if " " in minutes or float(minutes) >= 60:
        return None
    value = int(whole) + float(minutes) / 60
    return value if value <= most else None


def written(text):
    """A position as text, or packed into 13 signs. Returns place, picture and the rest."""
    match = re.match(r"([0-9 ]{4}\.[0-9 ]{2})([NSns])([!-~])([0-9 ]{5}\.[0-9 ]{2})([EWew])([!-~])", text)
    if match:
        north, east = degrees(match[1], 90), degrees(match[4], 180)
        if north is None or east is None:
            return None
        return (-north if match[2] in "Ss" else north, -east if match[5] in "Ww" else east), match[3] + match[6], text[19:]
    if re.match(r"[/\\A-Za-j][!-{]{8}[!-~][ -{]{2}[!-~]", text):
        number = [sum((ord(c) - 33) * 91 ** (3 - i) for i, c in enumerate(text[start:start + 4])) for start in (1, 5)]
        place = 90 - number[0] / 380926, -180 + number[1] / 190463
        if abs(place[0]) <= 90 and abs(place[1]) <= 180:
            return place, text[0] + text[9], text[13:]
    return None


def packed(to, raw):
    """Mic-E: handhelds hide the latitude in the address that the packet goes to."""
    to = to.split("-")[0]
    if not re.fullmatch(r"[0-9A-LP-Z]{3}[0-9LP-Z]{3}", to) or len(raw) < 9:
        return None
    digits = "".join(c if c.isdigit() else " " if c in "KLZ" else str((ord(c) - ord("A" if c < "K" else "P")) % 10) for c in to)
    north = degrees(f"{digits[:4]}.{digits[4:]}", 90)
    east, minutes, hundredths = raw[1] - 28 + (100 if to[4] >= "P" else 0), raw[2] - 28, raw[3] - 28
    east -= 80 if 180 <= east <= 189 else 190 if 190 <= east <= 199 else 0
    minutes -= 60 if minutes >= 60 else 0
    if north is None or not 0 <= east < 180 or not 0 <= minutes < 60 or not 0 <= hundredths < 100:
        return None
    east += (minutes + hundredths / 100) / 60
    rest = words(raw[9:])
    kind, rest = (rest[0], rest[1:]) if rest[:1] and rest[0] in "`'>]" else ("", rest)  # the maker of the radio, before and after the text
    rest = re.sub(r"^[!-{]{3}\}", "", rest)
    rest = rest.rstrip()[:-2] if kind and kind in "`'" else rest.rstrip("=^&") if kind else rest
    return (north if to[3] >= "P" else -north, -east if to[5] >= "P" else east), chr(raw[8]) + chr(raw[7]), rest


def weather(text):
    """The measured values in the fixed order of APRS, and what is written behind them."""
    match = WEATHER.match(text)
    if not match:
        return None, text
    def number(pattern, where):
        found = re.search(pattern, where)
        return int(found[1]) if found else None
    warmth = int(match[1]) if re.fullmatch(r"-?[0-9]+", match[1]) else None
    humidity, pressure = number(r"h([0-9]{2})", match[2]), number(r"b([0-9]{5})", match[2])
    warmth = None if warmth is None else round((warmth - 32) * 5 / 9)
    found = {"warmth": warmth if warmth is not None and -90 <= warmth <= 60 else None, "humidity": 100 if humidity == 0 else humidity,
             "pressure": round(pressure / 10) if pressure and 3000 <= pressure <= 11000 else None}
    return (found if any(v is not None for v in found.values()) else None), text[match.end():]


def understand(packet, inside=False):
    """What one packet says about a station: name, place, picture, text, weather. Unknown things stay away."""
    raw, name = packet["text"], packet["source"]
    kind, text = raw[:1], words(raw)
    told = {"name": name, "by": name, "path": packet["path"], "internet": inside and any(call.startswith(("TCPIP", "TCPXX")) for call, _ in packet["path"])}
    place = None
    if kind in (b"!", b"="):
        place = written(text[1:])
    elif kind in (b"/", b"@"):
        place = written(text[8:])
    elif kind in (b"`", b"'", b"\x1c", b"\x1d"):
        place = packed(packet["to"], raw)
    elif kind == b";" and len(text) > 18 and text[10] in "*_":
        told.update(name=text[1:10].strip(), object=True, gone=text[10] == "_")
        place = written(text[18:])
    elif kind == b")" and (match := re.match(r"\)([^!_]{3,9})([!_])", text)):
        told.update(name=match[1].strip(), object=True, gone=match[2] == "_")
        place = written(text[match.end():])
    elif kind == b">":
        told["text"] = re.sub(r"^[0-9]{6}z", "", text[1:])
    elif kind == b"_":
        told["weather"], _ = weather(text[9:])
    elif kind == b"}" and not inside:  # a gateway passes on a packet of somebody else
        match = re.match(r"\}([A-Z0-9]{1,6}(?:-[0-9]{1,2})?)>([A-Z0-9-]{1,9})((?:,[A-Za-z0-9*-]{1,10}){0,10}):", text)
        if not match:
            return None
        path = [(call.rstrip("*"), True) for call in match[3].split(",") if call]
        found = understand({"source": match[1], "to": match[2], "path": path, "text": raw[match.end():]}, inside=True)
        return found and {**found, "path": packet["path"], "gateway": name}
    if place:
        told["place"], told["picture"], rest = place
        if told["picture"][1] == "_":
            told["weather"], rest = weather(rest)
        told["text"] = EXTRAS.sub("", rest)
        if abs(told["place"][0]) < 0.01 and abs(told["place"][1]) < 0.01:
            del told["place"]  # a radio that does not know where it is
    return told if plain(told["name"]) else None


def centre(locator):
    """The middle of a square like IO91WM, about 5 km wide."""
    a, b, c, d, e, f = locator
    return ((ord(b) - 65) * 10 + int(d) + (ord(f) - 65 + 0.5) / 24 - 90, (ord(a) - 65) * 20 + int(c) * 2 + (ord(e) - 65 + 0.5) / 12 - 180)


def away(home, place):
    """Whole km, and one of eight directions."""
    (n1, e1), (n2, e2) = [tuple(map(math.radians, p)) for p in (home, place)]
    half = math.sin((n2 - n1) / 2) ** 2 + math.cos(n1) * math.cos(n2) * math.sin((e2 - e1) / 2) ** 2
    angle = math.degrees(math.atan2(math.sin(e2 - e1) * math.cos(n2), math.cos(n1) * math.sin(n2) - math.sin(n1) * math.cos(n2) * math.cos(e2 - e1)))
    return round(12742 * math.asin(math.sqrt(min(1, half)))), WINDS[round(angle % 360 / 45) % 8]


def way(told):
    """Heard from the station itself, or the last digipeater that has passed it on."""
    if told["internet"]:
        return "internet"
    used = [call for call, done in told["path"] if done]
    if "gateway" in told:
        return told["gateway"]
    return next((call for call in reversed(used) if not ALIAS.fullmatch(call)), "relayed") if used else "direct"


class Heard:
    """All stations of the last day. Only in memory."""

    def __init__(self, home=None):
        self.home, self.stations, self.before, self.times = home, {}, collections.OrderedDict(), collections.deque(maxlen=20_000)

    def add(self, raw, now):
        packet = unpack(raw)
        told = packet and understand(packet)
        if not told:
            return
        key = packet["source"], packet["to"], packet["text"].rstrip()
        again = now - self.before.pop(key, -math.inf) < TWICE_S
        self.before[key] = now
        while len(self.before) > MOST:
            self.before.popitem(last=False)
        if not again:
            self.times.append(now)
        name = plain(told["name"], 12), told.get("object") is True  # an object can carry the call of a station, and must not hide it
        if told.get("gone"):
            if self.stations.get(name, {}).get("by") == told["by"]:
                del self.stations[name]
            return
        old = self.stations.pop(name, {})
        if old.get("by") != told["by"]:
            old = {}  # a stranger has used the same name for an object
        via = way(told)
        new = {**old, "by": told["by"], "at": now, "via": old["via"] if again and "via" in old and via != "direct" else via}
        if "picture" in told:
            new["kind"] = ANY_TABLE.get(told["picture"][1]) or PICTURES.get(told["picture"])
        if "place" in told and self.home:
            new["away"] = away(self.home, told["place"])
        if told.get("text"):
            new["text"] = plain(told["text"], 80)
        if told.get("weather"):
            new["weather"], new["kind"] = told["weather"], "weather"
        self.stations[name] = new
        while len(self.stations) > MOST:
            del self.stations[next(iter(self.stations))]

    def view(self, state, now):
        for name in [name for name, s in self.stations.items() if now - s["at"] > KEEP_S]:
            del self.stations[name]
        rows = [{"name": name, "kind": s.get("kind") or ("object" if thing else None), "ageS": max(0, round(now - s["at"])), "via": s["via"],
                 "km": s["away"][0] if "away" in s else None, "wind": s["away"][1] if "away" in s else None, "text": s.get("text", ""), "weather": s.get("weather"),
                 "by": s["by"] if thing else None} for (name, thing), s in reversed(self.stations.items())]
        return {"state": state, "place": self.home is not None, "packets1h": sum(now - at < 3600 for at in self.times), "stations": rows}


def listen(path):
    """Opens the port for reading only. A terminal echoes at first, and an echo of a packet would go on air, so that ends before anything is read."""
    port = os.open(path, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        fcntl.ioctl(port, termios.TIOCEXCL)  # nobody else opens it by mistake, for example as a node of a mesh
        quiet = termios.tcgetattr(port)
        quiet[0] = quiet[1] = quiet[3] = 0  # no signs to stop and go, no changes, no echo
        quiet[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        quiet[4] = quiet[5] = termios.B115200
        quiet[6][termios.VMIN], quiet[6][termios.VTIME] = 1, 0
        termios.tcsetattr(port, termios.TCSAFLUSH, quiet)
        now = termios.tcgetattr(port)
        if now[0] & (termios.IXON | termios.IXOFF) or now[3] & (termios.ECHO | termios.ECHONL | termios.ICANON):
            raise OSError("the port does not become quiet")
        with contextlib.suppress(OSError):  # some radios take these two lines as the key of the transmitter
            fcntl.ioctl(port, termios.TIOCMBIC, (termios.TIOCM_DTR | termios.TIOCM_RTS).to_bytes(4, "little"))
        return port
    except BaseException:
        os.close(port)
        raise


def settings():
    try:
        stored = json.loads(SETTINGS.read_text())
        device, locator = stored["device"], stored.get("locator") or ""
        if USB_NAME.fullmatch(device) and (not locator or LOCATOR.fullmatch(locator)):
            return device, centre(locator) if locator else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    raise SystemExit("aprs.json is missing or wrong. Run install.sh of the add-on again.")


def tell(view):
    new = OUT.with_suffix(".new")
    new.write_text(json.dumps(view))
    new.replace(OUT)


def main():
    device, home = settings()
    heard, port, frames, state, opened, told = Heard(home), None, None, "waiting", -math.inf, -math.inf
    while True:
        now = time.monotonic()
        if port is None and now - opened >= TRY_AGAIN_S:
            opened = now
            try:
                port, frames, state = listen(SERIAL / device), Frames(), "listening"
            except FileNotFoundError:
                state = "waiting"
            except (OSError, termios.error):
                state = "failed"
        if now - told >= TELL_S:
            tell(heard.view(state, now))
            told = now
        if port is None:
            time.sleep(1)
            continue
        if select.select([port], [], [], 1)[0]:
            try:
                data = os.read(port, 4096)
            except BlockingIOError:
                continue
            except OSError:
                data = b""
            if not data:  # pulled out
                os.close(port)
                port, state, told = None, "waiting", -math.inf
                continue
            for packet in frames.feed(data):
                heard.add(packet, time.monotonic())


if __name__ == "__main__":
    main()
