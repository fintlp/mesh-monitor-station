"""The add-on APRS: packets from strangers, and the way to the radio, which must stay silent."""
import ast
import contextlib
import json
import math
import os
import pty
import random
import re
import select
import termios
import threading
import tty

import pytest
from aprs_example import LOCATOR, PACKETS, kiss, packet
from conftest import ROOT, load

ADDON = ROOT / "addons" / "aprs"


@pytest.fixture
def aprs():
    return load("addons/aprs/aprs.py", "addon_aprs")


def told(aprs, *packets, home=LOCATOR):
    heard = aprs.Heard(aprs.centre(home) if home else None)
    for raw in packets:
        heard.add(raw, 1000)
    return heard.view("listening", 1000)["stations"]


def example(aprs):
    heard, frames = aprs.Heard(aprs.centre(LOCATOR)), aprs.Frames()
    for before, raw in PACKETS:
        for one in frames.feed(kiss(raw)):
            heard.add(one, 100_000 - before)
    return heard.view("listening", 100_000)


# The way to the radio

def test_the_radio_never_gets_a_byte(aprs):
    """A radio puts a KISS frame on air. A terminal echoes at first, so an echo would send every packet again."""
    radio, port = pty.openpty()
    try:
        assert termios.tcgetattr(port)[3] & termios.ECHO
        os.write(radio, kiss(PACKETS[0][1])[:20])
        assert select.select([radio], [], [], 1)[0], "this terminal does not echo, so the test proves nothing"
        os.read(radio, 4096)
        reader = aprs.listen(os.ttyname(port))
        got, frames = [], aprs.Frames()
        for _, raw in PACKETS:
            os.write(radio, b"\x11\x13\r\n" + kiss(raw))
            while select.select([reader], [], [], 0.2)[0]:
                got += frames.feed(os.read(reader, 4096))
        assert got == [raw for _, raw in PACKETS]
        assert not select.select([radio], [], [], 0.2)[0]
        with pytest.raises(OSError):
            os.write(reader, b"x")
        os.close(reader)
    finally:
        os.close(radio)
        os.close(port)


def test_the_program_has_no_way_to_write_to_the_port(aprs):
    tree = ast.parse((ADDON / "aprs.py").read_text())
    calls = [ast.unparse(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)]
    assert calls.count("os.open") == 1 and "O_RDONLY" in (ADDON / "aprs.py").read_text()
    assert not {"os.write", "os.writev", "os.sendfile", "termios.tcsendbreak", "open", "os.fdopen"} & set(calls)
    assert [c for c in calls if c.endswith("write_text")] == ["new.write_text"]
    assert not re.search(r"O_WRONLY|O_RDWR|TIOCSTI|TIOCMBIS|TIOCMSET|TIOCSBRK", (ADDON / "aprs.py").read_text())


def test_systemd_allows_reading_only():
    unit = (ADDON / "mesh-station-aprs.service").read_text()
    assert re.findall(r"^DeviceAllow=(.*)$", unit, re.M) == ["char-ttyUSB r", "char-ttyACM r"]
    assert "DevicePolicy=closed" in unit and "PrivateNetwork=yes" in unit


def test_it_reads_until_the_cable_is_pulled_and_then_waits(aprs, tmp_path, monkeypatch):
    radio, port = pty.openpty()
    tty.setraw(port)
    device = "usb-Maker_Radio-if00"
    (tmp_path / device).symlink_to(os.ttyname(port))
    (tmp_path / "aprs.json").write_text(json.dumps({"device": device, "locator": LOCATOR}))
    monkeypatch.setattr(aprs, "SERIAL", tmp_path)
    monkeypatch.setattr(aprs, "SETTINGS", tmp_path / "aprs.json")
    monkeypatch.setattr(aprs, "OUT", tmp_path / "out" / "aprs.json")
    (tmp_path / "out").mkdir()
    views, steps = [], threading.Event()

    def tell(view):
        views.append(view)
        if view["state"] == "listening" and not view["stations"]:
            os.write(radio, kiss(PACKETS[-1][1]))
        elif view["stations"] and view["state"] == "listening":
            (tmp_path / device).unlink()
            os.close(radio)
        elif view["stations"]:
            steps.set()
            raise SystemExit

    monkeypatch.setattr(aprs, "tell", tell)
    monkeypatch.setattr(aprs, "TELL_S", 0.1)
    with contextlib.suppress(SystemExit):
        aprs.main()
    os.close(port)
    assert steps.is_set()
    assert [v["state"] for v in views][-1] == "waiting"
    assert views[-1]["stations"][0]["name"] == "N0CALL-1"


def test_wrong_settings_open_nothing(aprs, tmp_path, monkeypatch):
    monkeypatch.setattr(aprs, "SETTINGS", tmp_path / "aprs.json")
    for wrong in ("", "[]", "{}", '{"device": "../../ttyS0"}', '{"device": "usb-a/../../x"}', '{"device": 5}', '{"device": "usb-a", "locator": "Hilltop"}'):
        (tmp_path / "aprs.json").write_text(wrong)
        with pytest.raises(SystemExit):
            aprs.settings()
    (tmp_path / "aprs.json").write_text('{"device": "usb-a"}')
    assert aprs.settings() == ("usb-a", None)


# What a packet says

def test_the_example(aprs):
    view = example(aprs)
    rows = {s["name"]: s for s in view["stations"]}
    assert [s["name"] for s in view["stations"]] == ["N0CALL-1", "N0CALL-9", "N0CALL-7", "N0CALL-13", "N0CALL-12", "CLUB DAY", "N0CALL-15", "N0CALL-8", "N0CALL-11"]
    assert view["packets1h"] == 6
    assert {name: s["kind"] for name, s in rows.items()} == {"N0CALL-1": "digipeater", "N0CALL-9": "car", "N0CALL-7": "on foot", "N0CALL-13": "weather", "N0CALL-12": None,
                                                              "CLUB DAY": "object", "N0CALL-15": "house", "N0CALL-8": "boat", "N0CALL-11": "balloon"}
    assert {name: s["via"] for name, s in rows.items()} == {"N0CALL-1": "direct", "N0CALL-9": "direct", "N0CALL-7": "N0CALL-1", "N0CALL-13": "N0CALL-1", "N0CALL-12": "N0CALL-1",
                                                             "CLUB DAY": "N0CALL-1", "N0CALL-15": "internet", "N0CALL-8": "direct", "N0CALL-11": "N0CALL-1"}
    assert rows["N0CALL-9"]["text"] == "Blue van 📡"
    assert rows["N0CALL-11"]["text"] == "Weather balloon, first flight"
    assert rows["N0CALL-1"]["text"] == "Hilltop digipeater"
    assert rows["N0CALL-7"]["text"] == "On the way to the hilltop"
    assert rows["N0CALL-13"]["weather"] == {"warmth": 5, "humidity": 78, "pressure": 1013} and rows["N0CALL-13"]["text"] == "Garden"
    assert rows["CLUB DAY"]["by"] == "N0CALL-2"
    assert all(s["km"] is not None for name, s in rows.items() if name != "N0CALL-12")


def test_no_coordinate_leaves_the_program(aprs):
    assert not re.search(r"\d\.\d{2,}|5[12]\d\d\.\d", json.dumps(example(aprs)))


def test_all_three_ways_to_write_a_position(aprs):
    place, picture, rest = aprs.written("4903.50N/07201.75W-Test")  # the example in the APRS standard
    assert (round(place[0], 4), round(place[1], 4), picture, rest) == (49.0583, -72.0292, "/-", "Test")
    place, picture, rest = aprs.written("/5L!!<*e7>7P[Test")  # packed: 49.5 north, 72.75 west
    assert (round(place[0], 1), round(place[1], 2), picture, rest) == (49.5, -72.75, "/>", "Test")
    place, picture, _ = aprs.packed("S32U6T", b'`(_f\x20\x1c\x4f>/')  # also from there: 33 degrees 25.64 north, 12 degrees 7.74 west
    assert (round(place[0], 4), round(place[1], 4), picture) == (33.4273, -12.129, "/>")


def test_a_place_that_is_not_exact_is_the_middle(aprs):
    assert aprs.degrees("4903.  ", 90) == 49 + 3.5 / 60
    assert aprs.degrees("490 .  ", 90) == 49 + 5 / 60
    assert aprs.degrees("49  .  ", 90) == 49.5
    for wrong in ("9903.50", "4963.50", "4 03.50", "49 3.50x", ""):
        assert aprs.degrees(wrong, 90) is None


def test_distance_and_direction(aprs):
    north, east = aprs.centre("IO91WM")
    assert 51.5 < north < 51.55 and -0.17 < east < -0.08
    assert aprs.away((50, 0), (51, 0)) == (111, "N")
    assert aprs.away((0, 179.5), (0, -179.5)) == (111, "E")
    assert told(aprs, packet("N0CALL", "!5128.50N/00002.10EY"), home=None)[0]["km"] is None
    assert told(aprs, packet("N0CALL", "!0000.00N/00000.00EY"))[0]["km"] is None


def test_a_message_to_somebody_is_not_shown(aprs):
    row = told(aprs, packet("N0CALL-5", ":N0CALL-9 :Meet me at six{12"))[0]
    assert row["name"] == "N0CALL-5" and "six" not in json.dumps(row)


def test_the_same_packet_over_a_digipeater_counts_once_and_direct_wins(aprs):
    heard = aprs.Heard()
    heard.add(packet("N0CALL-5", ">Hello", ("WIDE1-1",)), 1000)
    heard.add(packet("N0CALL-5", ">Hello", ("N0CALL-1*", "WIDE1*")), 1002)
    view = heard.view("listening", 1003)
    assert view["packets1h"] == 1 and view["stations"][0]["via"] == "direct"
    heard.add(packet("N0CALL-5", ">Hello", ("N0CALL-1*", "WIDE1*")), 1100)
    view = heard.view("listening", 1100)
    assert view["packets1h"] == 2 and view["stations"][0]["via"] == "N0CALL-1"
    assert told(aprs, packet("N0CALL-5", ">Hello", ("WIDE1-1*",)))[0]["via"] == "relayed"


def test_objects_end_only_by_their_sender_and_hide_no_station(aprs):
    begin, end = ";CLUB DAY *251200z5134.80N/00012.40Wh", ";CLUB DAY _251200z5134.80N/00012.40Wh"
    assert told(aprs, packet("N0CALL-2", begin), packet("N0CALL-3", end))[0]["name"] == "CLUB DAY"
    assert told(aprs, packet("N0CALL-2", begin), packet("N0CALL-2", end)) == []
    rows = told(aprs, packet("N0CALL-2", ">I am real"), packet("N0CALL-3", ")N0CALL-2!5134.80N/00012.40Wh"))
    assert [(s["name"], s["by"]) for s in rows] == [("N0CALL-2", "N0CALL-3"), ("N0CALL-2", None)]


def test_stations_are_forgotten_and_never_too_many(aprs):
    heard = aprs.Heard()
    for i in range(3000):
        heard.add(packet(f"N0{i:04}", ">x"), i)
    view = heard.view("listening", 3000)
    assert len(view["stations"]) == aprs.MOST and view["stations"][0]["name"] == "N02999"
    assert heard.view("listening", 3000 + aprs.KEEP_S)["stations"] == []


# Strangers

def test_text_is_cleaned(aprs):
    row = told(aprs, packet("N0CALL-5", ">\u202eevil\x07\x1b[2J<img src=x>" + "y" * 200))[0]
    assert "\u202e" not in row["text"] and row["text"].isprintable() and len(row["text"]) <= 80
    assert "innerHTML" not in (ADDON / "addon.js").read_text()


def test_frames_are_cut_right(aprs):
    raw = packet("N0CALL", b">\xc0\xdb\xdc\xdd")
    stream = b"half a frame" + kiss(raw) + kiss(raw, kind=6) + kiss(raw, kind=0xFF) + b"\xc0\xc0" + kiss(raw)
    assert aprs.Frames().feed(stream) == [raw, raw]
    slowly = aprs.Frames()
    assert [one for byte in stream for one in slowly.feed(bytes([byte]))] == [raw, raw]
    assert aprs.Frames().feed(b"\xc0\x00" + b"x" * 1_000_000 + b"\xc0" + kiss(raw)) == [raw]
    assert aprs.Frames().feed(b"\xc0\x00abc\xdbx\xc0" + kiss(raw)) == [raw]


def test_nonsense_never_stops_the_program(aprs):
    dice, heard, frames = random.Random(7), aprs.Heard(aprs.centre(LOCATOR)), aprs.Frames()
    good = [raw for _, raw in PACKETS]
    for i in range(20_000):
        raw = bytearray(dice.choice(good))
        for _ in range(dice.randrange(1, 6)):
            raw[dice.randrange(14 if i % 2 else 0, len(raw))] = dice.randrange(256)
        raw = raw[:dice.randrange(len(raw) + 1)] if i % 3 == 0 else raw
        for one in frames.feed(kiss(bytes(raw))):
            heard.add(one, i)
    for start in range(256):
        heard.add(packet("N0CALL", bytes([start]) + dice.randbytes(60)), 20_000)
    for row in heard.view("listening", 20_000)["stations"]:
        assert len(row["name"]) <= 12 and len(row["text"]) <= 80
        assert row["km"] is None or (0 <= row["km"] <= 20_100 and math.isfinite(row["km"]))
    json.dumps(heard.view("listening", 20_000), allow_nan=False)
