"""RadioFoundry as a network adapter on USB: the same reading, the sound, and that nothing but the radio is within reach."""
import contextlib
import json
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from conftest import ROOT, load
from rfoundry_example import PALETTE, call, picture
from test_radios import SERVICE, pi  # noqa: F401
from test_usb import Bench  # noqa: F401

SERIAL = "0123456789abcdef01234567"
RADIO = "12.0.39.21"  # the address of a radio with the number 10005. privacy-guard: allow
HELLO = {"hello": 1, "proto": 1, "caps": ["status"], "control": False, "audio": True, "keys": [3, 7], "ptt": 7}


def bmp(points, width=160, height=128, bits=4):
    colours = b"".join(bytes([(c & 31) << 3, (c >> 5 & 63) << 2, c >> 11 << 3, 0]) for c in PALETTE)
    return b"BM" + struct.pack("<IIIIiiHHIIIIII", 118 + len(points), 0, 118, 40, width, -height, 1, bits, 0, len(points), 0, 0, 16, 0) + colours + points


def frame(kind, payload):
    return bytes([0x80 | kind]) + (bytes([len(payload)]) if len(payload) < 126 else b"\x7e" + struct.pack(">H", len(payload))) + payload


def sound(value=1000):
    return frame(2, b"A\0" + struct.pack("<160h", *[value] * 160))


class Pretend:
    """The web server of the radio, without a network."""

    def __init__(self):
        self.asked, self.words, self.silent, self.busy, self.hello, self.clock = [], [], False, False, dict(HELLO), 100.0
        self.views = {
            "core": {"view": 10, "state": "rx", "mode": "fm", "am": 0, "vfo": 0, "zone_index": 2, "zone_name": "Direct", "channel_number": 7, "channel_name": "Example", "rx_hz": 433_550_000, "rssi_dbm": -84,
                     "hotspot": 0},
            "channel": {"ch.rx_hz": 433_550_000, "ch.mode": "fm", "ch.bw": "12k5", "ch.rx_tone": "none:0", "ch.tx_tone": "ctcss:885"},
            "dmr_call": {**call("call"), **call("last", 16_777_001, 9, "Example"), "last.ms": 90_000}, "features": {"scan": "off", "battery": "ok", "battery_pct": 80}, "board": {"board.variant_mismatch": 0}}
        self.picture, self.open = bmp(picture()), False

    @staticmethod
    def good(body):
        return b"HTTP/1.0 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body

    def hear(self, data):
        """What comes back for the bytes of one request."""
        if not data.startswith(b"GET "):
            assert self.open and data[1] & 0x80 and data[2:6] == bytes(4) and len(data) == 6 + (data[1] & 127)
            self.words.append((data[0] & 15, data[6:]))
            if data[0] & 15 == 8:
                self.open = False
                return [("stream", frame(8, b"")), ("stream", b"")]
            return []
        path = data.split(b" ")[1].decode()
        assert data.endswith(b"\r\n\r\n") and b"\r\nHost: radio\r\n" in data
        self.asked.append(path)
        if self.silent:
            return []
        if path == "/ws":
            if self.busy:
                return [("stream", b"HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n"), ("stream", b"")]
            self.open = True
            said = b"HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n\r\n" + frame(1, json.dumps(self.hello).encode())
            return [("stream", said[:40]), ("stream", said[40:])]
        if path == "/status":
            return [("answer", self.good(json.dumps({"version": "1a2b3c4d", "uptime_s": int(self.clock)}).encode()))]
        if path == "/api/screen.bmp":
            return [("answer", self.good(self.picture))]
        name = re.fullmatch(r"/api/view\?section=(\w+)", path)[1]
        return [("answer", self.good(json.dumps({"section": name, **self.views[name]}).encode()))]


class Speaker:
    volume, output, found = 5, {"id": "Device"}, [{"id": "Device", "name": "Example"}]

    def __init__(self):
        self.heard, self.rate = b"", None

    def start(self, rate):
        self.rate = rate
        return ""

    def feed(self, data):
        self.heard += data

    def stop(self):
        self.rate = None

    def look(self):
        pass

    def trouble(self):
        return ""


class Table:
    def __init__(self, tune=True):
        self.program, self.talk = load("station/radio.py", "addon_radio_rf_net"), load("station/radio-rfoundry1.py", "driver_rf_net")
        self.now, self.sent, self.pretend, self.speaker, self.fresh = 1000.0, [], Pretend(), Speaker(), 0
        self.radio = self.program.Desk(self.talk.Net, self.sent.append, tune, speaker=self.speaker, pace=self.begin)
        self.radio.connect()

    def begin(self, _speed):
        self.fresh += 1
        self.sent.clear()

    def run(self, seconds, *extra):
        for piece in extra:
            self.radio.feed(("stream", piece), self.now)
        for _ in range(int(seconds * 20)):
            self.now += 0.05
            self.pretend.clock += 0.05
            self.radio.turn(self.now)
            while self.sent:
                for piece in self.pretend.hear(self.sent.pop(0)):
                    self.radio.feed(piece, self.now)
        return self.radio.view(self.now)

    def listen(self, on=True):
        self.radio.wish({"do": "listen", "on": on}, self.now)
        return self.run(0.3)


@pytest.fixture
def table():
    return Table()


def test_only_these_requests_can_leave(table):
    net, seen = table.talk.Net, set()
    good = [(net_kind, payload) for net_kind in net.ALLOWED for payload in (b"", b"a1", b"a0", b"\x00", b"\x01", b"\x03", b"\x07", b"\x1c") if net.ALLOWED[net_kind](payload)]
    for kind, payload in good:
        data, _ = net.frame(kind, payload, 1)
        seen.add(data.split(b"\r\n")[0] if data.startswith(b"GET") else data[6:] if data[0] == 0x81 else data[:1])
    views = {b"GET /api/view?section=%s HTTP/1.1" % name for name in (b"core", b"channel", b"dmr_call", b"features", b"board")}
    assert seen == {b"GET /status HTTP/1.1", b"GET /api/screen.bmp HTTP/1.1", b"GET /ws HTTP/1.1", *views, b"a1", b"\x8a", b"\x88"}
    words = [b"d7", b"u7", b"d3", b"e1", b"e-1", b"s1", b"select?zone=1", b"step?channel=1", b"gps", b"status", b"O\x01", b"a1 ", b"a11", b"A1", b""]
    for kind, payload in [*((table.talk.WORD, word) for word in words), (table.talk.VIEW, b"\x02"), (table.talk.VIEW, b"\x00\x00"), (table.talk.STATUS, b"x"), (table.talk.SOUND, b"x"), (table.talk.BYE, b"x"),
                          (table.talk.PONG, bytes(126)), (0x07, b"\x01"), (0x06, b"\x01"), (0x0A, b"\x01"), (0x02, b"")]:
        with pytest.raises(table.program.Refused):
            table.radio.send(kind, payload, 1)


def test_the_same_page_as_over_the_serial_port(table):
    view = table.run(3)
    one = view["receivers"][0]
    assert (view["state"], view["about"], one["frequency"], one["mode"], one["name"], one["zoneName"], one["signal"], one["open"], one["tone"]) == (
        "ready", "1a2b3c4d", 433_550_000, "NFM", "Example", "Direct", -84, True, "88.5")
    assert view["caller"]["name"] == "Example" and view["caller"]["ageS"] == pytest.approx(13, abs=1) and view["radio"]["percent"] == 80
    assert not {"/ws", "/api/screen.bmp"} & set(table.pretend.asked), "nobody listens and nobody looks"


def test_a_whole_evening_asks_nothing_else(table):
    for asked in ({"do": "step", "by": 1}, {"do": "zone", "by": 1}, {"do": "scan", "on": True}, {"do": "mute", "on": True}, {"do": "frequency", "frequency": 438_500_000}, {"do": "channel", "channel": 1},
                  {"do": "mode", "mode": "FM"}, {"do": "open", "page": "Home"}, {"do": "squelch", "on": True, "level": 1}, {"do": "use", "use": "APRS", "sure": True}, {"do": "listen", "on": True},
                  {"do": "listen", "on": "d7"}, {"do": "volume", "to": 99}, {"do": "display", "on": True}):
        table.run(1)
        table.radio.wish({"receiver": 0, "behind_pin": True, **asked}, table.now)
    table.run(2)
    assert set(table.pretend.words) == {(1, b"a1")} and "/ws" in table.pretend.asked


def test_the_display(table):
    table.run(2)
    for _ in range(3):
        table.radio.wish({"do": "display", "on": True}, table.now)
        view = table.run(1)
    import base64
    assert (view["display"]["width"], view["display"]["height"], view["display"]["palette"]) == (160, 128, list(PALETTE)) and base64.b64decode(view["display"]["points"]) == picture()
    assert table.run(8)["display"] is None
    for wrong in (b"", b"BM", table.pretend.picture[:-1], table.pretend.picture + b"x", bmp(picture(), bits=8), bmp(picture(), width=-160), bmp(picture(), height=-128), bmp(picture(), width=10 ** 9)):
        with pytest.raises(ValueError):
            table.talk.read_bmp(wrong)


def test_the_sound_comes_and_goes(table):
    table.run(2)
    view = table.listen()
    assert table.speaker.rate == 8000 and view["sound"]["on"] and view["sound"]["comes"] and view["sound"]["hears"] is None, "it is on, and the squelch is closed"
    whole = sound()
    view = table.run(0.1, whole[:1], whole[1:3], whole[3:200], whole[200:] + sound(-1000))
    linear = load("station/radio-sound.py", "sound_rf_net").linear
    assert view["sound"]["hears"] == 0 and len(table.speaker.heard) == 320
    assert linear(table.speaker.heard[0]) == pytest.approx(1000, rel=0.04) and linear(table.speaker.heard[-1]) == pytest.approx(-1000, rel=0.04)
    assert table.run(1)["sound"]["hears"] is None
    table.run(0.1, frame(9, b"hi"))
    assert (10, b"hi") in table.pretend.words
    view = table.listen(False)
    assert not view["sound"]["on"] and table.pretend.words[-1] == (8, b"") and not table.pretend.open and table.speaker.rate is None
    table.run(1, sound())
    assert len(table.speaker.heard) == 320 and table.listen()["sound"]["comes"]


def test_every_level_as_the_standard_has_it(table):
    linear = load("station/radio-sound.py", "sound_rf_law").linear
    for value in range(-32768, 32768, 7):
        got = linear(table.talk.LAW[(value & 0xFFFF) >> 2])
        assert abs(got - value) <= 8 + abs(value) / 32 or abs(value) > 32000, value


@pytest.mark.parametrize(("change", "why"), [
    (lambda p: setattr(p, "busy", True), "Another program listens to this radio already."),
    (lambda p: p.hello.update(audio=False), "This firmware sends no sound over USB."),
    (lambda p: p.hello.update(control=True), "The radio would take keys from the station, so the station does not listen."),
    (lambda p: p.hello.pop("control"), "The radio would take keys from the station, so the station does not listen."),
])
def test_why_there_is_no_sound(table, change, why):
    table.run(2)
    change(table.pretend)
    table.listen()
    view = table.run(0.5)
    assert view["message"] == why and not view["sound"]["on"] and view["state"] == "ready" and not table.pretend.open
    assert table.run(40)["message"] == ""


def test_a_sound_that_stops_answering(table):
    table.run(2)
    table.listen()
    view = table.run(13)
    assert view["message"] == "The radio sends no sound." and not view["sound"]["on"] and view["state"] == "ready"
    table.listen()
    assert table.run(1, b"")["message"] == "The radio has ended the sound."


def test_after_a_short_break_the_sound_goes_on(table):
    table.run(2)
    table.listen()
    table.pretend.silent = True
    table.run(7)
    assert table.radio.driver.state != "ready"
    table.pretend.silent = False
    view = table.run(4)
    assert view["state"] == "ready" and view["sound"]["on"] and view["sound"]["comes"] and table.fresh > 1


@pytest.mark.parametrize("status", [
    b"HTTP/1.0 404 Not Found\r\nContent-Length: 2\r\n\r\n{}", b"HTTP/1.0 200 OK\r\n\r\n{}",
    b"HTTP/1.0 200 OK\r\nContent-Length: 9\r\n\r\n{}", b"rubbish", Pretend.good(b"[1]"), Pretend.good(b"[" * 5000)])
def test_another_web_server_is_left_alone(table, status):
    table.radio.turn(table.now)
    table.sent.clear()
    table.radio.feed(("answer", status), table.now)
    table.now += 1
    table.radio.turn(table.now)
    assert table.radio.driver.state == "other" and table.sent == []


def test_broken_bytes_never_stop_it(table):
    import random
    rng = random.Random(7)
    table.run(2)
    for _ in range(300):
        table.radio.wish({"do": "listen", "on": True}, table.now)
        table.run(0.1)
        good = rng.choice([sound(), frame(1, b'{"hello":1}'), frame(9, b"x")])
        at = rng.randrange(len(good))
        table.radio.feed(("stream", good[:at] + bytes([rng.randrange(256)]) + good[at + 1:]), table.now)
        table.radio.feed(("answer", rng.choice([b"", good, Pretend.good(b'{"section":"core","view":10,"rx_hz":"x"}')])), table.now)
    assert table.run(3)["state"] == "ready" and all(kind in (1, 8, 10) for kind, _ in table.pretend.words)
    assert {word for kind, word in table.pretend.words if kind == 1} == {b"a1"}


# The connections

@pytest.fixture
def server():
    with socket.create_server(("127.0.0.1", 0)) as end:
        yield end


def test_the_connections(server):
    net = load("station/radio-net.py", "radio_net")
    wire = net.Wire(*server.getsockname())
    read = lambda: next(found for found in iter(lambda: wire.read(1), None) if found)  # noqa: E731
    wire.write(b"a word before there is a connection")
    assert wire.read(0) == []
    wire.write(b"GET /status HTTP/1.1\r\n\r\n")
    wire.read(0.1)
    answer, _ = server.accept()
    assert answer.recv(100) == b"GET /status HTTP/1.1\r\n\r\n"
    wire.write(b"GET /ws HTTP/1.1\r\n\r\n")
    wire.read(0.1)
    stream, _ = server.accept()
    assert stream.recv(100).startswith(b"GET /ws ")
    answer.sendall(b"first ")
    assert wire.read(0.2) == []
    stream.sendall(b"sound")
    assert read() == [("stream", b"sound")]
    wire.write(b"word")
    wire.read(0.1)
    assert stream.recv(100) == b"word"
    answer.sendall(b"second")
    answer.close()
    assert read() == [("answer", b"first second")]
    stream.close()
    assert read() == [("stream", b"")] and wire.lines == {}
    wire.write(b"GET /status HTTP/1.1\r\n\r\n")
    wire.fresh()
    assert wire.lines == {} and wire.read(0) == []


def test_nobody_there_and_an_endless_answer(server):
    net = load("station/radio-net.py", "radio_net")
    with socket.create_server(("127.0.0.1", 0)) as gone:
        place = gone.getsockname()
    wire = net.Wire(*place)
    wire.write(b"GET /status HTTP/1.1\r\n\r\n")
    assert next(found for found in iter(lambda: wire.read(1), None) if found) == [("answer", b"")]
    wire = net.Wire(*server.getsockname())
    wire.write(b"GET /status HTTP/1.1\r\n\r\n")
    end, _ = server.accept()

    def talk():
        with contextlib.suppress(OSError):
            for _ in range(100):
                end.sendall(bytes(1000))
    threading.Thread(target=talk, daemon=True).start()
    name, data = next(found for found in iter(lambda: wire.read(1), None) if found)[0]
    assert name == "answer" and len(data) == net.MOST and wire.lines == {}
    end.close()


WAYS = "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
ONE = "radio0\t1527000C\t00000000\t0005\t0\t0\t0\tFFFFFFFF\t0\t0\t0\n"


@pytest.mark.parametrize("ways,address", [("", None), (WAYS, None), (WAYS + ONE, RADIO), (WAYS + ONE + ONE, None), (WAYS + ONE.replace("radio0", "radio01"), None),
                                          (WAYS + ONE.replace("FFFFFFFF", "000000FF"), None), (WAYS + "radio0\tx\n", None), (WAYS + ONE.replace("1527000C", "zz"), None)])
def test_one_place_only(tmp_path, monkeypatch, ways, address):
    net, link = load("station/radio-net.py", "radio_net"), load("station/radio-link.py", "radio_link")
    assert net.NAME == link.NAME and not link.MINE.startswith(("12.", "13.", "225."))
    monkeypatch.setattr(net, "WAYS", tmp_path / "route")
    assert net.there() is None
    (tmp_path / "route").write_text(ways)
    assert net.there() == address


# The way of the adapter into the room of the program

def adapter(folder, name, kind="0096", serial=SERIAL):
    device = folder / "devices" / name
    (device / "if").mkdir(parents=True)
    for file, what in (("idVendor", "1fc9"), ("idProduct", kind), ("serial", serial)):
        (device / file).write_text(what + "\n")
    (folder / "net" / name).mkdir(parents=True)
    (folder / "net" / name / "device").symlink_to(device / "if")


@pytest.fixture
def link(tmp_path, monkeypatch):
    """The helper on a pretend computer: `where` is the room of each adapter, and run() does what ip would do."""
    module = load("station/radio-link.py", "radio_link")
    for name, place in (("ETC", tmp_path), ("NET", tmp_path / "net"), ("ROOMS", tmp_path / "rooms")):
        monkeypatch.setattr(module, name, place)
    module.said, module.where, module.ways, module.closed, module.told = [], {}, set(), [], RADIO

    def run(*words):
        line = " ".join(words)
        module.said.append(line)
        if words[:3] == ("ip", "netns", "add"):
            (tmp_path / "rooms" / words[3]).touch()
        elif words[:4] == ("ip", "link", "set", "dev") and words[5] == "netns":
            if any(line.split()[6].endswith(room) for room in module.closed):
                raise subprocess.CalledProcessError(2, words)
            (tmp_path / "net" / words[4]).rename(tmp_path / "gone")
            shutil.rmtree(tmp_path / "gone")
            module.where[words[8]] = Path(words[6]).name
        elif words[0] == "nsenter":
            room = Path(words[1].partition("=")[2]).name
            if words[2:4] == ("cat", "/proc/net/dev"):
                return "\n".join(["Inter-|", " face |", "    lo: 0 0", *(f"{name}: 0 0" for name, place in module.where.items() if place == room)])
            if words[-1] == "ask":
                return module.told
            if "show" in words:
                return f"{RADIO} scope link" if room in module.ways else ""
            if "route" in words:
                module.ways.add(room)
        return ""
    monkeypatch.setattr(module, "run", run)
    (tmp_path / "net/lo").mkdir(parents=True)
    (tmp_path / "rooms").mkdir()
    (tmp_path / "radio.json").write_text(json.dumps({"driver": "ferrite1", "device": f"usb-Example_{SERIAL}-if00"}))
    (tmp_path / "radio-2.json").write_text(json.dumps({"driver": "rfoundry1", "device": f"usb-Example_{SERIAL}-if00"}))
    assert module.rooms() == 0 and module.rooms() == 0
    assert module.said == [f"ip netns add {SERVICE}-{number}" for number in range(4)], "a room that is there stays as it is"
    module.said.clear()
    return module


def test_it_goes_into_its_room_first_and_then_gets_its_address(link, tmp_path):
    adapter(tmp_path, "usb0")
    adapter(tmp_path, "usb1", kind="0094")
    room = tmp_path / "rooms" / f"{SERVICE}-2"
    assert link.caught("usb0") == link.caught("usb1") == link.caught("lo") == link.caught("gone") == 0
    assert link.said == [f"ip link set dev usb0 netns {room} name radio0", f"systemctl --no-block restart {SERVICE}-link.service"], "nothing comes before the move"
    link.said.clear()
    assert link.main() == 0
    inside = f"nsenter --net={room}"
    assert [line for line in link.said if "cat" not in line and "show" not in line] == [
        f"{inside} sh -c if [ -d /proc/sys/net/ipv6 ]; then echo 1 > /proc/sys/net/ipv6/conf/radio0/disable_ipv6; fi", f"{inside} ip address replace 192.0.2.1/32 dev radio0",
        f"{inside} ip link set dev radio0 multicast off up", f"{inside} {sys.executable} -I {link.__file__} ask",
        f"{inside} ip route replace {RADIO}/32 dev radio0 src 192.0.2.1"]
    link.said.clear()
    assert link.main() == 0 and not any("set" in line or "ask" in line for line in link.said), "a radio that is connected is left alone"


def test_an_adapter_that_was_there_before_is_caught_too(link, tmp_path):
    adapter(tmp_path, "usb0")
    assert link.main() == 0 and link.where == {"radio0": f"{SERVICE}-2"} and link.ways == {f"{SERVICE}-2"}


@pytest.mark.parametrize("serial", ["ffffffffffffffffffffffff", "", "0123", "usb-Example_", "../x"])
def test_an_unknown_radio_goes_into_the_closed_room(link, tmp_path, serial):
    adapter(tmp_path, "usb0", serial=serial)
    assert link.main() == 0 and list(link.where.values()) == [f"{SERVICE}-0"]
    assert link.ways == set() and not any(" up" in line for line in link.said)


def test_if_its_room_is_shut_it_goes_into_the_closed_one(link, tmp_path):
    adapter(tmp_path, "usb0")
    link.closed = [f"{SERVICE}-2"]
    assert link.catch("usb0") == 0 and list(link.where.values()) == [f"{SERVICE}-0"]
    assert [line.split()[6] for line in link.said] == [str(tmp_path / f"rooms/{SERVICE}-2"), f"/proc/1/root{tmp_path}/rooms/{SERVICE}-2", str(tmp_path / f"rooms/{SERVICE}-0")]


def test_if_all_rooms_are_shut_there_is_no_adapter(link, tmp_path, capsys):
    adapter(tmp_path, "usb0")
    link.closed = [f"{SERVICE}-2", f"{SERVICE}-0"]
    driver = tmp_path / "devices/usb0/if/driver"
    assert link.caught("usb0") == 1 and "still is" not in capsys.readouterr().err
    driver.mkdir()
    assert link.caught("usb0") == 1 and (driver / "unbind").read_text() == "if"
    assert "no network adapter now" in capsys.readouterr().err


def test_the_lock_is_needed_as_long_as_there_is_such_an_adapter(link, tmp_path):
    assert link.empty() == 0
    adapter(tmp_path, "usb0")
    assert link.empty() == 1, "not in a room yet"
    assert link.main() == 0
    (tmp_path / "radio-2.json").unlink()
    link.said.clear()
    assert link.empty() == 1 and f"nsenter --net={tmp_path}/rooms/{SERVICE}-2 ip link set dev radio0 down" in link.said
    link.where.clear()
    assert link.empty() == 0


def test_what_the_installer_adds_for_such_a_radio_only(pi):  # noqa: F811
    rules, units = pi.top / "etc/udev/rules.d/91-mesh-station-radio.rules", [pi.units / f"{SERVICE}-{name}.service" for name in ("room", "link")]
    calls = pi.top / "calls"
    for tty, place in (("ttyUSB0", "1.2"), ("ttyUSB1", "1.4")):
        pi.bench.plug(tty, place)
    assert pi.install(pi.bench.name("1.2"))[0] == 0
    plain = (pi.units / f"{SERVICE}.service").read_text()
    assert not rules.exists() and not any(unit.exists() for unit in units) and "udevadm" not in calls.read_text() and "AF_INET" not in plain
    calls.unlink()
    assert pi.install(pi.bench.name("1.4"), "number", "2", "driver", "rfoundry1")[0] == 0
    other = (pi.units / f"{SERVICE}-2.service").read_text().splitlines()
    assert rules.exists() and all(unit.exists() for unit in units) and (pi.units / f"{SERVICE}.service").read_text() == plain
    at = other.index(f"NetworkNamespacePath=/run/netns/{SERVICE}-2")
    assert other[at + 1:at + 4] == ["IPAddressDeny=any", "IPAddressAllow=12.0.0.0/8", "RestrictAddressFamilies=AF_UNIX AF_INET"]  # privacy-guard: allow
    assert "PrivateNetwork=yes" not in other and f"Requires={SERVICE}-room.service" in other
    assert [line for line in other if line.startswith("After=") and f"{SERVICE}-room.service" in line]
    said = calls.read_text().splitlines()
    order = [said.index(line) for line in (f"start {SERVICE}-room.service", "udevadm control --reload", f"restart {SERVICE}-link.service", f"restart {SERVICE}-2.service")]
    assert order == sorted(order), "the lock comes before the programs"
    assert pi.install("remove", "2")[0] == 0
    assert not rules.exists() and not any(unit.exists() for unit in units) and (pi.units / f"{SERVICE}.service").exists()


@pytest.mark.parametrize("both", [True, False])
def test_the_lock_stays_as_long_as_the_radio_is_an_adapter(pi, tmp_path, both):  # noqa: F811
    rules, program = pi.top / "etc/udev/rules.d/91-mesh-station-radio.rules", pi.top / "opt/mesh-station/addons/radio"
    for tty, place in (("ttyUSB0", "1.2"), ("ttyUSB1", "1.4")):
        pi.bench.plug(tty, place)
    if both:
        assert pi.install(pi.bench.name("1.2"))[0] == 0
    assert pi.install(pi.bench.name("1.4"), "number", "2", "driver", "rfoundry1")[0] == 0
    adapter(tmp_path, "usb0")
    pi.bench.env["MESH_STATION_NET"] = str(tmp_path / "net")
    code, said = pi.install("remove", "2")
    assert code == 0 and "the lock around it stays" in said and not (pi.etc / "radio-2.json").exists() and not (pi.units / f"{SERVICE}-2.service").exists()
    assert rules.exists() and (pi.units / f"{SERVICE}-room.service").exists() and (program / "radio-link.py").exists() and (program / "radio.py").exists() is both
    assert pi.install("refresh")[0] == 0 and rules.exists()
    shutil.rmtree(tmp_path / "net/usb0")
    assert pi.install("refresh")[0] == 0 and not rules.exists() and not (pi.units / f"{SERVICE}-room.service").exists() and program.exists() is both


def test_the_rule_and_the_helper():
    rule = [line for line in (ROOT / "station/radio-link.rules").read_text().splitlines() if not line.startswith("#")]
    radio = 'SUBSYSTEM=="net", ACTION!="remove", ATTRS{idVendor}=="1fc9", ATTRS{idProduct}=="0096", '
    # Two lines: if the program fails, udev leaves out the rest of its line.
    assert rule == [radio + 'ENV{NM_UNMANAGED}="1"', radio + 'PROGRAM=="/usr/bin/python3 -I -S /opt/mesh-station/addons/radio/radio-link.py catch %k"']
    source = (ROOT / "station/radio-link.py").read_text()
    assert "shell=True" not in source and source.count("subprocess.run(") == 1
    room = (ROOT / "station/radio-room.service").read_text()
    assert "Before=systemd-udevd.service" in room and "DefaultDependencies=no" in room and "RemainAfterExit=yes" in room and "WantedBy=sysinit.target" in room


# The radio tells its address

MAC, NUMBER = bytes.fromhex("020000000001"), 0x01020304


def answer(radio=RADIO, gives="13.0.39.21", kind=2, number=NUMBER, mac=MAC, port=67):  # privacy-guard: allow
    told = struct.pack(">BBBBI8x", 2, 1, 6, 0, number) + socket.inet_aton(gives) + socket.inet_aton(radio) + bytes(4) + mac + bytes(202) + b"\x63\x82\x53\x63"
    told += bytes([53, 1, kind, 0, 54, 4]) + socket.inet_aton(radio) + bytes([51, 4, 0, 0, 2, 88, 255])
    datagram = struct.pack(">HHHH", port, 68, 8 + len(told), 0) + told
    return b"\xff" * 6 + bytes(6) + b"\x08\0" + struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(datagram), 0, 0, 64, 17, 0, socket.inet_aton(radio), b"\xff" * 4) + datagram


def test_the_question_for_the_address():
    module = load("station/radio-link.py", "radio_link")
    asks = module.question(MAC, NUMBER)
    assert asks[:14] == b"\xff" * 6 + MAC + b"\x08\0" and module.total(asks[14:34]) == 0
    assert asks[26:34] == bytes(4) + b"\xff" * 4 and asks[34:38] == struct.pack(">HH", 68, 67)  # from nobody, to everybody on the cable
    assert len(asks) == 14 + 20 + 8 + 300 and struct.unpack(">H", asks[16:18])[0] == len(asks) - 14 and asks[70:76] == MAC and asks[278:286] == b"\x63\x82\x53\x63\x35\x01\x01\xff"


def test_only_the_address_of_the_radio_is_taken():
    module = load("station/radio-link.py", "radio_link")
    assert module.offered(answer(), MAC, NUMBER) == RADIO
    for wrong in ({"number": 1}, {"mac": bytes(6)}, {"kind": 5}, {"port": 68}, {"gives": "13.0.39.22"}, {"radio": "192.0.2.7", "gives": "192.0.2.8"},  # privacy-guard: allow
                  {"radio": "12.255.255.254", "gives": "13.255.255.254"}, {"radio": "12.0.0.0", "gives": "13.0.0.0"}):  # privacy-guard: allow
        assert module.offered(answer(**wrong), MAC, NUMBER) is None, wrong
    good = answer()
    for at in range(len(good)):
        assert module.offered(good[:at], MAC, NUMBER) in (None, RADIO)
        for value in (0, 1, 255):
            assert module.offered(good[:at] + bytes([value]) + good[at + 1:], MAC, NUMBER) in (None, RADIO)


@pytest.mark.parametrize("told", ["", "12.0.39", "12.0.39.21\n12.0.39.22", "192.0.2.7", "default"])  # privacy-guard: allow
def test_without_its_address_there_is_no_way(link, tmp_path, told):
    adapter(tmp_path, "usb0")
    link.told = told
    assert link.main() == 1 and link.ways == set() and link.where == {"radio0": f"{SERVICE}-2"}


def test_the_mode_is_whole_from_the_first_moment(table):
    """The state says only FM. How wide it is stands in the list of the channel, which is asked next."""
    shown = [view["receivers"][0]["mode"] for view in (table.run(0.05) for _ in range(20)) if view["receivers"]]
    assert set(shown[2:]) == {"NFM"} and set(shown[:2]) <= {"FM", "NFM"}
    table.pretend.views["core"].update(rx_hz=145_500_000)
    table.pretend.views["channel"].update({"ch.rx_hz": 145_500_000, "ch.bw": "25k"})
    assert table.run(2)["receivers"][0]["mode"] == "FM"
