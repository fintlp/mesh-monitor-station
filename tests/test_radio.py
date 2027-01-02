"""The add-on Radio: it may tune the radio, and it must never be able to make it transmit."""
import ast
import json
import math
import os
import pty
import random
import re
import select
import struct
import termios
import time

import pytest
from conftest import ROOT, load
from ferrite_example import (
    AIR, APRS, CHANNELS, NO_PICTURE, PLACE, SKY, Pretend, air_message, aprs_settings, event, message, picture, radio, record,
    screen_position, screen_sky, screen_squelch, settings, slot, station,
)

ADDON = ROOT / "station"
KEY, CMD, REBOOT, BEACON, FRAME, MSG_SEND, BAUD, MSG_DELETE, MSG_READ = 0x30, 0x31, 0x21, 0x36, 0x3B, 0x54, 0x55, 0x59, 0x5A
A, B, C = 0, 1, 2


DRIVERS = sorted([*ADDON.glob("radio-ferrite*.py"), *ADDON.glob("radio-rfoundry*.py")])


@pytest.fixture
def program():
    return load("station/radio.py", "addon_radio")


@pytest.fixture
def talk():
    return load("station/radio-ferrite1.py", "driver_ferrite1")


class Table:
    """The program and a pretend radio, connected without a cable, with a clock of their own."""

    def __init__(self, program, talk, tune=True, connect=True, home=None, here=False):
        self.now, self.sent = 1000.0, []
        self.pretend = Pretend(talk)
        self.radio = program.Desk(talk, self.sent.append, tune, home, here)
        self.radio.connect()
        if connect:
            self.run(3)
            self.tell({"radio": radio(), A: slot(0), B: slot(11), C: slot(30)})

    def run(self, seconds):
        for _ in range(int(seconds * 10)):
            self.now += 0.1
            self.radio.turn(self.now)
            while self.sent:
                self.radio.feed(self.pretend.feed(self.sent.pop(0)), self.now)

    def tell(self, parts):
        self.radio.feed(self.pretend.tell(parts), self.now)

    def wish(self, **asked):
        """What the radio was asked because of it."""
        before, uses = len(self.pretend.heard), self.view["uses"]
        shown = {"shown": {key: uses[key] for key in ("sends", "off", "power")}} if "sure" in asked and uses else {}  # as the page does it
        self.radio.wish({"behind_pin": "sure" in asked, **shown, **asked}, self.now)
        self.run(1)
        return [one for one in self.pretend.heard[before:] if one[0] in (0x16, 0x35) and len(one[1]) > 1]

    @property
    def view(self):
        return self.radio.view(self.now)


@pytest.fixture
def table(program, talk):
    return Table(program, talk)


def sweep(centre, step=12_500, bars=120):
    """The request that begins the band scope."""
    return struct.pack("<BIHB", 1, centre // 10, step // 10, bars)


# It never transmits

@pytest.mark.parametrize("path", DRIVERS, ids=lambda path: path.stem)
def test_only_the_list_leaves_the_program(program, path):
    """All 256 kinds of request, with everything that could be in them. For every driver."""
    driver, dice, sent = load(path.relative_to(ROOT), path.stem), random.Random(5), []
    desk = program.Desk(driver, sent.append)
    payloads = [bytes(n) for n in range(12)] + [bytes([a, b, c]) for a in range(4) for b in range(8) for c in (0, 1, 2, 16, 255)] + [dice.randbytes(dice.randrange(12)) for _ in range(300)]
    for kind in range(256):
        for payload in payloads:
            before = len(sent)
            try:
                desk.send(kind, payload, 1)
                assert kind in driver.ALLOWED
            except program.Refused:
                assert len(sent) == before


def test_ferrite_can_not_be_asked_to_transmit(program, talk):
    assert set(talk.ALLOWED) == {0x01, 0x02, 0x10, 0x11, 0x16, 0x17, 0x20, 0x30, 0x31, 0x32, 0x33, 0x35, 0x37, 0x39, 0x3C, 0x40, 0x50, 0x52, 0x53, 0x56, 0x61}
    assert not set(talk.ALLOWED) & {REBOOT, BEACON, FRAME, MSG_SEND, BAUD, MSG_DELETE, MSG_READ}
    sent = []
    desk = program.Desk(talk, sent.append)
    whole = struct.pack("<I", 14550000)
    for kind, payload in (
        (talk.SUBSCRIBE, bytes([128, 3, 0])), (talk.SUBSCRIBE, bytes([16 | 128, 3, 0])), (talk.SUBSCRIBE, bytes([255, 3, 0])),  # 128 hands the APRS transmitter over
        (talk.SLOT, bytes([0, 0x3F]) + whole), (talk.SLOT, bytes([0, 0x29]) + whole), (talk.SLOT, bytes([0, 0x21]) + whole + b"\x01"), (talk.SLOT, bytes([3, 0x21]) + whole),
        (talk.SLOT, bytes([0, 0x21]) + bytes(4)), (talk.SLOT, bytes([0, 0x21]) + b"\xff" * 4), (talk.SLOT, b""), (talk.SLOT, b"\x03"), (talk.SLOT, bytes(2)),
        (talk.SLOT, bytes([0, 2, 1])), (talk.SLOT, bytes([0, 3]) + whole + b"\x01"), (talk.SLOT, bytes([0, 0x22, 1])), (talk.SLOT, bytes([0, 0x23]) + whole), (talk.SLOT, bytes([0, 0x23]) + whole + b"\x06"),
        (talk.SLOT, bytes([0, 0x23]) + whole + b"\x01\x00"), (talk.SLOT, bytes([0, 0x23]) + bytes(5)), (talk.SLOT, bytes([0, 0x25]) + whole + b"\x01"), (talk.SLOT, bytes([3, 0x23]) + whole + b"\x01"),
        (talk.TUNE, bytes([0, 7, 1])), (talk.TUNE, bytes([0, 0, 1])), (talk.TUNE, bytes([0, 2, 100])), (talk.TUNE, bytes([0, 5, 2])), (talk.TUNE, bytes([0, 6, 3])), (talk.TUNE, bytes([3, 2, 1])),
        (talk.STATUS, b""), (talk.STATUS, b"\x01"), (talk.STATUS, b"\x02\x00"),
        (talk.HELLO, bytes([1]) + bytes(8) + b"KEY 1"), (talk.HELLO, bytes([1, 1]) + bytes(7) + b"station"), (talk.READ_MANY, struct.pack("<BHH", 5, 0, 9)),
        (talk.INFO, b"\x00"),
        (talk.SPEED, struct.pack("<I", 921600)), (talk.SPEED, b""), (talk.SPEED, struct.pack("<I", 230400) + b"\x00"), (talk.SOUND_ON, b"\x02"), (talk.SOUND_ON, b""), (talk.SOUND_ON, b"\x01\x00"),
        (0x57, bytes(196)),
        *((CMD, line) for line in (b"", b"set 0 8 8 5 Off", b"set 0 8 8 5 on", b"set 0 8 8 5 On ", b" set 0 8 8 5 On", b"set 0 8 8 5 On\x00",
                                 b"set 0 8 8 5 On\nhelp", b"set 0 8 8 5", b"set 0 8 8 4 On", b"get 0 8 8 5", b"xb start", b"txtest", b"help")),
        *((talk.SCOPE, one) for one in (b"\1", b"\2", bytes(2), sweep(145_500_000, 10_000), sweep(17_000_000), sweep(700_000_000), sweep(1_000_000_000), sweep(145_500_000, bars=240),
                                        b"\0" + sweep(145_500_000)[1:],
                                        b"\2" + sweep(145_500_000)[1:], sweep(145_500_000)[:-1], sweep(145_500_000) + b"\x64", sweep(145_500_000) + b"\x64" + whole)),
        (talk.PHONE_POS, bytes(15)), (talk.PHONE_POS, bytes(14) + b"\x01"), (talk.PHONE_POS, bytes(13)), (talk.PHONE_POS, struct.pack("<iihHH", 900_000_001, 0, 0, 0, 0)),  # byte 15 puts it on air
        (talk.ACARS, b"\x00"), (talk.ACARS, bytes(2)), (talk.ACARS, bytes(4)), (talk.ACARS, bytes([16, 0, 0])), (talk.ACARS, struct.pack("<BH", 0, 1760)), (talk.SUBSCRIBE, bytes([64, 3, 0])),
        (talk.LOG_READ, b""), (talk.LOG_READ, bytes(6)), (talk.LOG_READ, bytes([255, 255, 255, 255, 1])),
        *((talk.DATA_READ, struct.pack("<BIB", *one)) for one in ((1, 0x1AF000, 64), (0, 0x1AF000, 0), (0, 0x1AEFFF, 64), (0, 0x201000 - 63, 64), (0, 0, 64), (0, 0x15D000, 64), (0, 0xFFFFFFFF, 1))),
        (talk.MORE, b"\x00"), (talk.READ, b""), (talk.READ, struct.pack("<BHHB", 1, 0, 0, 14)), (talk.READ, struct.pack("<BHHB", 5, 0, 0, 129)),
        (talk.WRITE, struct.pack("<BHHH", 1, 0, 0, 482) + bytes(200)), (talk.READ, struct.pack("<BHHB", 14, 0, 0, 14) + b"\x00"), (0x11, struct.pack("<BHB", 14, 0, 1)),
        (talk.MSGS, b""), (talk.MSGS, b"\x00"), (talk.MSGS, b"\x00\x00\x00"), (talk.MSGS, b"\x32\x00"),
        (talk.DATA_READ, struct.pack("<BIB", 0, 0x1AF000, 64) + b"\x00"), (talk.DATA_READ, struct.pack("<BII", 1, 0x1AF000, 64)), (0x62, struct.pack("<BI", 0, 0x1AF000)),
        (talk.HEARD, b""), (talk.HEARD, b"\x00"), (talk.HEARD, bytes([192]) + talk.DAY_WITH_PICTURES), (talk.HEARD, bytes([0]) + talk.DAY_WITH_PICTURES + b"\x01"),
    ):
        with pytest.raises(program.Refused):
            desk.send(kind, payload, 1)
    assert sent == []


def test_one_place_writes_to_the_port():
    def calls(path):
        return [ast.unparse(node.func) for node in ast.walk(ast.parse(path.read_text())) if isinstance(node, ast.Call)]

    common, source = calls(ADDON / "radio.py"), (ADDON / "radio.py").read_text()
    assert common.count("os.write") == 1 and common.count("self.write") == 1 and common.count("self.module.frame") == 1
    assert not {"os.writev", "os.sendfile", "os.fdopen", "termios.tcsendbreak", "open"} & set(common)
    assert not re.search(r"TIOCSTI|TIOCMSET|TIOCSBRK", source) and source.count("TIOCMBIS") == 1
    for path in DRIVERS:
        imports = {name.name for node in ast.walk(ast.parse(path.read_text())) if isinstance(node, (ast.Import, ast.ImportFrom)) for name in node.names}
        assert imports <= {"binascii", "collections", "contextlib", "json", "math", "re", "struct"}, "a driver talks to the radio only through send"
        assert not {"frame", "open", "eval", "exec", "__import__"} & set(calls(path))


def test_a_radio_in_kiss_mode_gets_nothing_that_it_could_send(program, talk):
    """What stands between two bytes C0 goes on air there. Before the radio has answered, there is no such byte at all."""
    for number in range(256):
        for request in (talk.hello(), talk.watch(), talk.watch(again=True), talk.stations(0), talk.stations(talk.HEARD_MOST - 1), talk.messages(0), talk.messages(talk.MESSAGES_MOST - 1),
                        (talk.STATUS, b"\x02"), talk.turned(0, talk.BY_STEP, -1)):
            assert b"\xc0" not in talk.frame(*request, number)[0]
    table = Table(program, talk, connect=False)
    table.pretend.silent = True
    table.radio.wish({"do": "frequency", "receiver": 0, "frequency": 126322560}, table.now)
    table.run(60)
    assert {kind for kind, _ in table.pretend.heard} == {talk.HELLO} and b"\xc0" not in table.pretend.wire


def test_the_list_is_asked_even_when_a_driver_is_wrong(program, talk):
    table = Table(program, talk)
    table.pretend.heard.clear()
    with pytest.raises(program.Refused):
        table.radio.driver.request((KEY, b"\x01"), None, table.now)
    assert table.pretend.heard == [] and table.sent == []


def test_strange_wishes_do_nothing(table):
    whole = {"do": "frequency", "receiver": 0, "frequency": 145500000}
    step, mine = {"do": "step", "receiver": 0, "by": 1}, {"do": "channel", "receiver": 0, "channel": 1}
    for asked in ({}, {"do": "key", "receiver": 0, "on": True}, {"do": "help", "receiver": 0}, {"do": ["step"], "receiver": 0, "by": 1},
                  {**step, "by": 0}, {**step, "by": 5}, {**step, "by": True}, {**step, "by": [1]}, {**step, "receiver": 3}, {**step, "receiver": "0"}, {**step, "receiver": True},
                  {**mine, "channel": 8}, {**mine, "channel": [1]}, {**mine, "channel": {}}, {**mine, "channel": True}, {**whole, "frequency": 1.5}, {**whole, "frequency": 17_999_990},
                  {**whole, "frequency": 1_000_000_000}, {**whole, "frequency": "KEY"}, {"do": "mode", "receiver": 0}, {"do": "mode", "receiver": 0, "mode": "WFM"},
                  {"do": "mode", "receiver": 0, "mode": ["FM"]},
                  {"do": "scan", "receiver": 0, "on": 1}, {"do": "mute", "receiver": 0}, {"do": "off", "receiver": 0, "on": 2},
                  {"do": "rest", "on": 1},
                  {"do": "zone-list", "zone": 70000}, {"do": "zone-list", "zone": {}}):
        assert table.wish(**asked) == [], asked
    assert table.view["state"] == "ready"


@pytest.mark.parametrize("status, why", [
    ("st scr=Home keyed=A xb=0", "transmitting"), ("st scr=Home keyed=- xb=1", "repeater"), ("st scr=Menu keyed=- xb=0", "another page"), ("st scr=Home xb=0", "transmitting"), ("", "transmitting")])
def test_it_looks_before_it_tunes(table, status, why):
    table.pretend.status = status
    assert table.wish(do="step", receiver=0, by=1) == []
    assert why in table.view["message"]


def test_showing_only(program, talk):
    table = Table(program, talk, tune=False)
    assert table.view["state"] == "ready" and table.view["tune"] is False
    assert table.wish(do="step", receiver=0, by=1) == [] and table.wish(do="frequency", receiver=0, frequency=145500000) == []


# What it does

def test_it_reads_the_radio(table):
    view = table.view
    assert (view["state"], view["about"], view["complete"]) == ("ready", "v0.9.18", True)
    assert [(s["name"], s["zoneName"], s["frequency"]) for s in view["receivers"]] == [("Hilltop", "Repeaters", 145600000), ("Calling 70 cm", "Simplex", 433500000), ("Marine 16", "Marine", 156800000)]
    assert view["zones"] == [[0, "Repeaters", 7], [1, "Simplex", 3], [2, "Air", 2], [4, "Marine", 1], [None, "No zone", 1]]
    table.wish(do="zone-list", zone=2)
    assert table.view["channels"] == [[20, "Guard", 121500000], [21, "Tower", 118100000]]
    assert len(table.radio.driver.channels) == len(CHANNELS)


def test_the_place_of_the_radio_stays_inside(table):
    assert not re.search(r"515007|124625|51\.5|0\.1246", json.dumps(table.view))


def test_it_tunes(table):
    assert table.wish(do="step", receiver=0, by=1) == [(0x35, bytes([0, 2, 1]))]
    assert table.wish(do="step", receiver=2, by=-1) == [(0x35, bytes([2, 2, 255]))]
    assert table.wish(do="zone", receiver=1, by=1) == [(0x35, bytes([1, 3, 1]))]
    assert table.wish(do="channel", receiver=1, channel=21) == [(0x35, bytes([1, 1, 21, 0]))]
    assert table.wish(do="scan", receiver=0, on=True) == [(0x35, bytes([0, 5, 1]))]
    assert table.wish(do="off", receiver=1, on=True) == [(0x35, bytes([1, 6, 2]))]
    assert table.wish(do="off", receiver=1, on=False) == [(0x35, bytes([1, 6, 0]))]
    assert table.wish(do="mute", receiver=0, on=False) == [(0x35, bytes([0, 6, 0]))]
    assert table.wish(do="mode", receiver=1, mode="NAM") == [(0x16, bytes([1, 0x23]) + struct.pack("<IB", 43350000, 7))], "never the mode alone"
    assert table.wish(do="frequency", receiver=0, frequency=145500000) == [(0x16, bytes([0, 0x21]) + struct.pack("<I", 14550000))]


def test_the_radio_says_why_not(table):
    table.pretend.tuned = (9, b"this zone is empty\x1b[2J\xe2\x80\xae")
    table.wish(do="zone", receiver=0, by=1)
    assert table.view["message"].startswith("this zone is empty") and table.view["message"].isprintable()
    table.run(9)
    assert table.view["message"] == ""
    table.pretend.tuned = (4, b"")
    table.wish(do="zone", receiver=0, by=1)
    assert table.view["message"] == "The radio has refused this."


def test_letting_go_is_silent_until_somebody_connects_again(table):
    """The radio's own transmit key works again only when nobody has talked to it for 10 seconds."""
    table.wish(do="rest", on=True)
    heard = len(table.pretend.heard)
    table.run(60)
    assert len(table.pretend.heard) == heard and table.view["state"] == "resting"
    assert table.wish(do="step", receiver=0, by=1) == []
    table.wish(do="rest", on=False)
    table.run(3)
    assert table.view["state"] == "ready"


def test_the_tone_of_a_receiver(table):
    """It is asked for once with each channel, and only looked at."""
    table.run(1)
    assert [r["tone"] for r in table.view["receivers"]] == ["88.5", "", "D023N"]
    table.pretend.heard.clear()
    table.run(30)
    assert 0x16 not in {kind for kind, _ in table.pretend.heard}
    table.tell({A: slot(1)})
    assert table.view["receivers"][0]["tone"] == ""  # not the one of the channel before
    table.run(1)
    assert [one for one in table.pretend.heard if one[0] == 0x16] == [(0x16, b"\x00")] and table.view["receivers"][0]["tone"] == "88.5"
    table.tell({A: slot(1, flags=2)})
    assert table.view["receivers"][0]["tone"] == ""


def test_the_saved_name_of_a_frequency(table):
    """A receiver that is tuned by frequency stays without a name, and the page gets what is saved there, with what a channel would change."""
    assert table.view["receivers"][0]["saved"] is None, "its channel is loaded"
    table.tell({A: slot(None, 14560000)})
    table.run(1)
    a = table.view["receivers"][0]
    assert a["name"] == "" and a["channel"] is None
    assert a["saved"] == {"count": 1, "channels": [[0, "Hilltop", "Repeaters", "NFM", 145_000_000, "88.5"]]}
    assert a["out"] == {"frequency": 145_600_000, "tone": ""}
    assert table.wish(do="channel", receiver=0, channel=0) == [(0x35, b"\0\1\0\0")], "one tap loads it, with a request that is allowed already"
    table.tell({A: slot(None, 14561000)})
    assert table.view["receivers"][0]["saved"] is None, "10 kHz beside it is something else"


def test_what_a_channel_sets(table):
    """Split: it sends on a frequency of its own. Reversed: it listens where the others send."""
    table.pretend.sets = {**table.pretend.sets, 1: (-60000, 885, 1, 1)}
    table.radio.connect()
    table.run(3)
    for frequency, row in ((43910000, [3, "Old Tower", "Repeaters", "FM", 432_000_000, "D023N"]), (43877500, [2, "North Ridge", "Repeaters", "NFM", 431_175_000, "103.5"]),
                           (14512500, [1, "Lakeside", "Repeaters", "NFM", 145_725_000, ""]), (14480000, [40, "Data", "", "NFM", 144_800_000, ""])):
        table.tell({A: slot(None, frequency)})
        assert table.view["receivers"][0]["saved"] == {"count": 1, "channels": [row]}


def test_several_channels_on_one_frequency(program, talk):
    """The same mode counts most, then the nearest. One that stands in two zones counts once."""
    table = Table(program, talk, connect=False)
    table.pretend.zones = {0: "Home", 1: "Far"}
    table.pretend.channels = {0: (1, 14560000, "Near"), 1: (0, 14560000, "Near"), 2: (1, 14560000, "Wide"), 3: (1, 14560000, "Farther"), 4: (1, 14560000, "No place"), 5: (1, 14562500, "Beside")}
    table.pretend.sets = {2: (0, 0, 0, 0)}
    table.run(3)
    table.tell({"radio": radio(), A: slot(None, 14560000), B: slot(None, 14562500), C: slot(None, 14560000, flags=16)})
    a, b, c = table.view["receivers"]
    assert a["saved"]["count"] == 4 and [row[1] for row in a["saved"]["channels"]] == ["Near", "Farther", "No place", "Wide"]
    assert b["saved"]["channels"][0][:2] == [5, "Beside"] and c["saved"] is None, "C is used for APRS"
    table.tell({A: slot(None, 14560000, flags=2)})
    assert table.view["receivers"][0]["saved"] is None, "it scans"
    table.radio.driver.complete = False
    assert table.view["receivers"][1]["saved"] is None, "a better one can still come"


def test_where_a_receiver_sends_is_looked_at_again(table):
    """Somebody can set an offset on the radio itself. That is no news of the radio, so the station looks."""
    table.tell({A: slot(None, 14560000)})
    table.run(1)
    table.pretend.out[0] = -60000, 0
    table.run(12)
    assert table.view["receivers"][0]["out"]["frequency"] == 145_000_000
    table.pretend.out[0] = 14510000, 1
    table.run(12)
    assert table.view["receivers"][0]["out"]["frequency"] == 145_100_000
    asked = [one for one in table.pretend.heard if one[0] == 0x16]
    assert asked and all(len(payload) == 1 for _, payload in asked), "only looks"


def test_the_last_minute(table):
    table.run(60)
    assert table.view["receivers"][0]["minute"] == [None] * 60
    table.tell({A: slot(0, signal=-95)})
    table.run(4)
    table.tell({A: slot(0, signal=-80)})
    table.run(4)
    table.tell({A: slot(0)})
    table.run(5)
    minute = table.view["receivers"][0]["minute"]
    assert len(minute) == 60 and 8 <= sum(level is not None for level in minute) <= 10 and minute[-4:] == [None] * 4
    assert [level for level in minute if level is not None][0] == -95 and max(level for level in minute if level is not None) == -80
    table.run(61)
    assert table.view["receivers"][0]["minute"] == [None] * 60


@pytest.mark.parametrize("flags, holder", [(0, "APRS"), (16, "Pager"), (32, "KISS")])
def test_what_the_radio_holds_a_receiver_for(table, flags, holder):
    table.tell({"radio": radio(flags=flags), C: slot(None, 14480000, flags=16)})
    one = table.view["receivers"][2]
    assert one["use"] == holder and holder in one["locked"]


def test_a_silent_radio_is_asked_again(table):
    table.pretend.silent = True
    table.run(20)
    assert table.view["state"] == "silent" and table.view["receivers"] == []
    table.pretend.silent = False
    table.run(5)
    assert table.view["state"] == "ready"


def test_a_lost_tuning_is_not_repeated(table):
    """A step that comes twice would be another channel."""
    asked = []
    table.pretend.answer = lambda kind, payload, real=table.pretend.answer: asked.append(kind) or real(kind, payload)
    table.radio.wish({"do": "step", "receiver": 0, "by": 1}, table.now)
    table.radio.turn(table.now)
    table.radio.feed(table.pretend.feed(table.sent.pop()), table.now)
    table.pretend.silent = True
    table.run(1)
    table.pretend.silent = False
    table.run(4)
    assert [kind for kind, _ in table.pretend.heard if kind == 0x35] == [0x35]
    assert "did not answer" in table.view["message"]


@pytest.mark.parametrize("change, state", [({"protocol": 2}, "other"), ({"open": 0}, "silent")])
def test_another_version_or_a_locked_radio(program, talk, change, state):
    table = Table(program, talk, connect=False)
    vars(table.pretend).update(change)
    table.run(10)
    assert table.view["state"] == state
    assert {kind for kind, _ in table.pretend.heard} == {0x01}


def test_who_was_heard(table):
    table.tell({A: slot(0, signal=-95)})
    table.run(4)
    table.tell({A: slot(0, signal=-80)})
    table.run(4)
    table.tell({A: slot(0)})
    table.run(1)
    table.tell({A: slot(0, signal=-90)})  # a short gap belongs to the same call
    table.run(2)
    assert table.view["heard"][0]["on"] is True
    table.tell({A: slot(1, signal=-100)})  # another channel is another call
    table.run(5)
    table.tell({A: slot(1), B: slot(11, signal=-70, flags=32)})  # a broadcast is not a call
    calls = table.view["heard"]
    assert [(c["name"], c["signal"], c["on"]) for c in calls] == [("Lakeside", -100, False), ("Hilltop", -80, False)]
    assert 10 < calls[1]["lastS"] < 12
    table.run(1)
    table.now += 25 * 3600
    assert table.view["heard"] == []


def test_the_list_never_grows_too_long(program, talk):
    activity = program.Activity()
    for i in range(2000):
        view = {"label": "A", **talk.read_slot(slot(None, 14500000 + i, signal=-90))}
        activity.look(0, view, i * 5)
    assert len(activity.view(10_000)) <= program.KEPT + 1


# APRS

def test_the_aprs_stations(table):
    found = table.view["aprs"]
    assert found["place"] is True and [s["name"] for s in found["stations"]] == [one[0] for one in APRS]
    shown = {s["name"]: s for s in found["stations"]}
    assert [shown[n]["kind"] for n in ("N0CALL-9", "N0CALL-3", "N0CALL-7", "N0CALL-10", "N0CALL-5")] == ["car", "digipeater", "on foot", "gateway", None]
    assert [shown[n]["via"] for n in ("N0CALL-9", "N0CALL-13", "N0CALL-10")] == ["direct", "N0CALL-3", "relayed"]
    assert (shown["N0CALL-3"]["km"], shown["N0CALL-3"]["wind"], shown["N0CALL-10"]["wind"], shown["N0CALL-5"]["km"]) == (23, "N", "E", None)
    assert shown["N0CALL-13"]["weather"] == {"warmth": 22, "humidity": 65, "pressure": 1012, "windSpeed": 0, "gust": 8, "windFrom": "E", "rain": 0} and shown["N0CALL-13"]["text"] == "Roof"
    assert (shown["N0CALL-9"]["course"], shown["N0CALL-9"]["height"], shown["N0CALL-3"]["course"], shown["N0CALL-3"]["height"]) == ("NE", 120, None, None)
    assert shown["N0CALL-9"]["speed"] == 54 and 120 <= shown["N0CALL-9"]["ageS"] < 130


def test_the_weather_of_a_station(program):
    wind = {"windSpeed": 32, "gust": 48, "windFrom": "SW", "rain": 2.5}
    assert program.aprs.weather("220/020g030t050r010p020P015h50b10050Hut") == ({"warmth": 10, "humidity": 50, "pressure": 1005, **wind}, "Hut")
    assert program.aprs.weather(".../...g...t050")[0] == {"warmth": 10, "humidity": None, "pressure": None, "windSpeed": None, "gust": None, "windFrom": None, "rain": None}
    assert program.aprs.compass(360) == "N" and program.aprs.compass(0) is None and program.aprs.compass(999) is None


def test_the_aprs_messages(table):
    found = table.view["messages"]
    assert [(m["name"], m["incoming"], m["state"]) for m in found] == [
        ("N0CALL-9", True, "new"), ("N0CALL-9", False, "received"), ("N0CALL-7", False, "trying"), ("N0CALL-7", True, "read"), ("N0CALL-8", False, "failed")]
    assert found[0]["text"] == "Back at seven, see you there" and 240 <= found[0]["ageS"] < 250 and found[2]["tries"] == 2 and found[4]["ageS"] is None
    table.pretend.messages = [message(1, 0, i, f"N0CALL-{i}", "x" * 60) for i in range(80)]
    table.run(60)
    assert [m["name"] for m in table.view["messages"]] == [f"N0CALL-{i}" for i in range(50)]
    assert {kind for kind, _ in table.pretend.heard} <= {0x01, 0x02, 0x10, 0x16, 0x17, 0x33, 0x3C, 0x50, 0x52, 0x53, 0x61}  # it reads, and marks nothing as read


def test_strange_aprs_messages(table):
    table.pretend.messages = [message(1, 99, 1, "<b>\x1b[2J", "t\x07\u202e" + "x" * 120), message(7, 0, 1, "", "")]
    table.run(25)
    first, second = table.view["messages"]
    assert (first["name"] + first["text"]).isprintable() and len(first["text"]) <= 80 and first["state"] == "" and second["incoming"] is False
    table.pretend.messages = [message(1, 0, 1, "N0CALL", "cut off")[:-3]]
    table.run(25)
    assert len(table.view["messages"]) == 2 and table.view["state"] == "ready"


def test_a_radio_without_the_list_of_messages(program, talk):
    table = Table(program, talk, connect=False)
    table.pretend.messages = None
    table.run(30)
    assert table.view["state"] == "ready" and table.view["messages"] is None and table.view["aprs"]["stations"]


def test_the_places_of_the_aprs_stations_stay_inside(table):
    assert not re.search(r"51\.[0-9]|-0\.|515[0-9]{5}", json.dumps(table.view["aprs"]))


def test_a_long_list_comes_in_parts_and_is_read_again(table):
    table.pretend.stations = [station(f"N0CALL-{i}", "/>", i, 1, (51.6, -0.1), 50, "WIDE1*", "x" * 40) for i in range(50)]
    table.pretend.heard.clear()
    table.run(30)
    assert len(table.view["aprs"]["stations"]) == 50
    asked = [payload[0] for kind, payload in table.pretend.heard if kind == 0x52]
    assert asked[0] == 0 and len(asked) > 5 and asked == sorted(asked)
    table.pretend.stations = []
    table.run(25)
    assert table.view["aprs"]["stations"] == []


def test_without_a_place_there_is_no_distance(table):
    table.tell({"radio": radio()[:8] + struct.pack("<ii", 0x7FFFFFFF, 0x7FFFFFFF)})
    assert table.view["aprs"]["place"] is False and all(s["km"] is None for s in table.view["aprs"]["stations"])


def test_an_older_firmware_without_the_list(program, talk):
    table = Table(program, talk, connect=False)
    table.pretend.stations = None
    table.run(60)
    assert table.view["state"] == "ready" and table.view["aprs"] is None
    assert [kind for kind, _ in table.pretend.heard].count(0x52) == 1


def test_strange_aprs_stations(table):
    dice, good = random.Random(4), b"".join(station(*one) for one in APRS[:4])
    table.pretend.stations = [station("<b>\x1b[2J\u202e", "/_", 1, 1, (200.0, 10.0), 9, "*,,*", "t\x07" + "\u0301" * 15)]
    table.run(25)
    one, = table.view["aprs"]["stations"]
    assert one["name"].isprintable() and one["text"].isprintable() and one["km"] is None
    driver = table.radio.driver
    for i in range(3000):
        raw = bytearray(good)
        for _ in range(dice.randrange(1, 6)):
            raw[dice.randrange(len(raw))] = dice.randrange(256)
        driver.waiting = {"kind": 0x52, "number": 1, "then": driver.heard([]), "until": 0, "request": None, "tries": 1}
        table.radio.feed(table.pretend.pack(0xD2, 1, b"\0" + bytes([dice.randrange(9)]) + bytes(raw)[:dice.randrange(230)]), table.now)
        driver.queue.clear()
        if i % 100 == 0:
            json.dumps(table.view, allow_nan=False)


# Pages of the radio amateurs' network

def test_only_the_pages_of_the_radio_amateurs(table):
    """Everything else that the radio has in its log stays out of the station."""
    assert table.view["pages"] is None and 0x40 not in {kind for kind, _ in table.pretend.heard}  # not before the radio is a pager
    table.pretend.log = [
        record(9, "newest\x1b[2J", 5), record(8, "SECRET fire brigade", frequency=17000000), record(7, "SECRET of somebody", source=0), record(6, "SECRET without an age", age=0xFFFFFFFF),
        record(5, "c", 100, address=8, flags=8 | 2 << 4), record(4, "bb", 100, address=8, flags=8 | 1 << 4), record(3, "aaa", 100, address=8, flags=4, place=bytes(8)),
        record(2, "SECRET old", 25 * 3600), record(1, "first", 200)]
    table.tell({"radio": radio(flags=16), C: slot(None, 43998750, flags=16)})
    table.run(5)
    assert [(p["number"], p["text"]) for p in table.view["pages"]] == [(1234567, "newest [2J"), (8, "aaabbc"), (1234567, "first")]
    assert "SECRET" not in json.dumps(table.view) and "SECRET" not in str([p for p in table.radio.driver.pages if p["at"] > table.now - 86000])
    table.tell({"radio": radio()})
    assert table.view["pages"] is None


def test_only_pages_in_the_band_of_the_radio_amateurs(table):
    """Other people can have pagers right below and above it, and in the part that is open to everybody's small transmitters."""
    secret = (42999999, 43305001, 43392000, 43478999, 44000001, 46623000, 14800000)
    table.pretend.log = [record(20 - n, f"SECRET {frequency}", frequency=frequency) for n, frequency in enumerate(secret)]
    table.pretend.log += [record(3, "austria", frequency=43802500), record(2, "others", frequency=43998750), record(1, "typed", frequency=43212500)]
    table.tell({"radio": radio(flags=16), C: slot(None, 43802500, flags=16)})
    table.run(5)
    assert [p["text"] for p in table.view["pages"]] == ["austria", "others", "typed"]
    assert "SECRET" not in json.dumps(table.view)


def test_a_long_log_is_not_read_to_the_end(table):
    table.pretend.log = [record(n, "x") for n in range(900, 0, -1)]
    table.tell({"radio": radio(flags=16), C: slot(None, 43998750, flags=16)})
    table.pretend.heard.clear()
    table.run(9)
    assert 5 < sum(kind == 0x40 for kind, _ in table.pretend.heard) <= table.radio.module.PAGES_LOOKS
    assert len(table.view["pages"]) == 2 * table.radio.module.PAGES_LOOKS
    assert table.view["pagesGoOn"] is True, "so the page does not say that these are all of a day"
    table.pretend.log = [record(1, "x")]
    table.run(12)
    assert len(table.view["pages"]) == 1 and table.view["pagesGoOn"] is False


def test_a_long_log_with_pages_of_yesterday_holds_all_of_today(table):
    count = 2 * table.radio.module.PAGES_LOOKS + 10
    table.pretend.log = [record(n, "x", 60 if n > count - 5 else 25 * 3600) for n in range(count, 0, -1)]
    table.tell({"radio": radio(flags=16), C: slot(None, 43998750, flags=16)})
    table.run(9)
    assert len(table.view["pages"]) == 5 and table.view["pagesGoOn"] is False


def test_a_strange_log(table):
    dice, good = random.Random(8), struct.pack("<IHB", 9, 3, 3) + b"".join(record(n, "text") for n in (3, 2, 1))
    table.tell({"radio": radio(flags=16)})
    driver = table.radio.driver
    for _ in range(3000):
        raw = bytearray(good)
        for _ in range(dice.randrange(1, 6)):
            raw[dice.randrange(len(raw))] = dice.randrange(256)
        driver.waiting = {"kind": 0x40, "number": 1, "then": driver.logged([], 1), "until": 0, "request": None, "tries": 1}
        table.radio.feed(table.pretend.pack(0xC0, 1, b"\0" + bytes(raw)[:dice.randrange(1, len(raw) + 1)]), table.now)
        driver.queue.clear()
    json.dumps(table.view, allow_nan=False)


# A place for a radio whose GPS hears nothing

def test_a_place_for_the_radio(program, talk):
    home = program.aprs.centre("IO91WM")
    assert abs(home[0] - 51.52) < 0.02 and abs(home[1] + 0.125) < 0.05
    table = Table(program, talk, home=home)
    table.run(5)
    assert table.pretend.place is None  # its GPS has one
    table.tell({"radio": radio(gps=1)})
    table.pretend.heard.clear()
    table.run(65)
    assert table.pretend.place == (round(home[0] * 1e7), round(home[1] * 1e7))
    asked = [payload for kind, payload in table.pretend.heard if kind == 0x37]
    assert 2 <= len(asked) <= 4 and {len(payload) for payload in asked} == {14}
    assert table.view["aprs"]["place"] is True and "IO91" not in json.dumps(table.view) and not re.search(r"51\.[0-9]", json.dumps(table.view))


def test_without_a_locator_the_radio_gets_no_place(table):
    table.tell({"radio": radio(gps=1)})
    table.run(65)
    assert table.pretend.place is None and 0x37 not in {kind for kind, _ in table.pretend.heard}


@pytest.mark.parametrize("locator, right", [("", True), ("IO91WM", True), ("io91wm", False), ("IO91", False), ("IO91WM\n", False), (7, False)])
def test_the_settings(program, tmp_path, monkeypatch, locator, right):
    monkeypatch.setattr(program, "SETTINGS", tmp_path / "radio.json")
    program.SETTINGS.write_text(json.dumps({"device": "usb-Radio", "driver": "ferrite1", "tune": True, "locator": locator}))
    if right:
        assert program.settings()[:3] == ("usb-Radio", "ferrite1", True) and (program.settings()[3] is not None) == bool(locator)
    else:
        with pytest.raises(SystemExit):
            program.settings()


# The map

def test_nothing_goes_on_the_map_before_the_owner_says_where_the_radio_stands(table):
    table.run(5)
    assert table.view["map"] is None and "at" not in table.view["aprs"]["stations"][0]


def test_aprs_and_channels_for_the_map(program, talk):
    table = Table(program, talk, here=True)
    table.run(5)
    seen = table.view["map"]
    assert seen["blurKm"] == 0
    assert [(number, name) for number, name, *_ in seen["channels"]] == [(0, "Hilltop"), (1, "Lakeside"), (2, "North Ridge"), (3, "Old Tower")]  # not 0/0, not beyond the sea, not without a channel
    assert seen["channels"][0][2:] == [145600000, -0.4, 6.6]
    stations = {s["name"]: s["at"] for s in table.view["aprs"]["stations"]}
    assert stations["N0CALL-9"] == (2.4, 3.2) and stations["N0CALL-5"] is None
    assert not re.search(r"51\.[0-9]|515[0-9]{5}", json.dumps([seen, stations]))
    table.tell({"radio": radio(gps=1)})
    assert table.view["map"] is None  # no place, no marks


def test_a_place_from_a_locator_is_rough(program, talk):
    table = Table(program, talk, home=program.aprs.centre("IO91WM"), here=True)
    table.tell({"radio": radio(gps=1)})
    assert table.view["map"]["blurKm"] == 5
    table.tell({"radio": radio()})
    assert table.view["map"]["blurKm"] == 0


def test_a_chosen_place_counts_more_than_the_locator_and_less_than_the_gps(program, talk, tmp_path, monkeypatch):
    monkeypatch.setattr(program, "CHOSEN", tmp_path / "chosen.json")
    monkeypatch.setattr(program, "RUN", tmp_path)
    locator = program.aprs.centre("IO91WM")
    table = Table(program, talk, home=locator, here=True)
    table.tell({"radio": radio(gps=1)})
    for odd in ("", "[]", '{"lat": "x", "lon": 1}', '{"lat": 0, "lon": 0}', '{"lat": NaN, "lon": 1}'):
        program.CHOSEN.write_text(odd)
        assert program.chosen_place() is None
    program.CHOSEN.write_text('{"lat": 51.5, "lon": -0.12, "blurKm": 2}')
    table.radio.stand(program.chosen_place(), locator)
    table.run(1)
    assert table.radio.driver.place == (51.5, -0.12) and table.view["map"]["blurKm"] == 2
    assert table.pretend.place == (515_000_000, -1_200_000)  # the radio hears of it at once
    told = program.tell_place(table.radio.driver, None)
    assert json.loads((tmp_path / "place.json").read_text()) == told == {"lat": 51.5, "lon": -0.12, "fixed": False}
    assert "51." not in json.dumps(table.view)
    table.tell({"radio": radio()})
    assert table.view["map"]["blurKm"] == 0 and program.tell_place(table.radio.driver, told)["fixed"] is True
    table.tell({"radio": radio(gps=1)})
    table.radio.stand(None, locator)
    assert table.radio.driver.place == locator and table.view["map"]["blurKm"] == 5


def test_what_the_radio_says_about_its_gps(program, talk):
    """For the page about the middle of the map: the connection, the reception and the place, one by one."""
    table = Table(program, talk, home=program.aprs.centre("IO91WM"), here=True)
    table.run(6)
    seen = program.position(table.radio, table.now)
    assert seen["state"] == "ready" and seen["answeredS"] <= 4 and (seen["lat"], seen["lon"]) == (round(PLACE[0], 4), round(PLACE[1], 4))
    assert seen["gps"] == {"state": "fix", "used": 9, "fix": "3D", "from": "gps", "ageS": seen["gps"]["ageS"]} and 4 <= seen["gps"]["ageS"] <= 10
    table.tell({"radio": radio(gps=1)})
    seen = program.position(table.radio, table.now)
    assert seen["gps"] == {"state": "searching", "used": 9, "fix": "", "from": "", "ageS": None} and seen["lat"] is None
    table.pretend.fix = 0, 0xFFFF
    table.tell({"radio": radio(gps=0, place=(51.4, -0.2))})
    table.run(6)
    seen = program.position(table.radio, table.now)
    assert (seen["gps"]["state"], seen["gps"]["from"], seen["lat"], seen["lon"]) == ("off", "stored", 51.4, -0.2) and "Menu 0 6 1" in seen["hint"]


def test_a_place_that_the_radio_was_told_is_not_its_own(program, talk):
    home = program.aprs.centre("IO91WM")
    table = Table(program, talk, home=home, here=True)
    table.tell({"radio": radio(gps=1, place=home)})  # it gives back what this program has told it
    seen = program.position(table.radio, table.now)
    assert seen["gps"]["from"] == "given" and seen["lat"] is None
    table.pretend.fix = 4, 20  # a phone
    table.tell({"radio": radio(gps=1, place=(51.4, -0.2))})
    table.run(6)
    assert program.position(table.radio, table.now)["gps"]["from"] == "given"


def test_the_connection_in_plain_steps(program, talk):
    table = Table(program, talk, here=True)
    table.run(5)
    table.pretend.silent = True
    table.run(20)
    assert program.position(table.radio, table.now)["state"] == "silent" and program.position(table.radio, table.now)["gps"] is None
    table.radio.lost(table.now, "unplugged")
    assert program.position(table.radio, table.now)["state"] == "unplugged"


def test_an_older_firmware_without_the_age_of_the_fix(program, talk):
    table = Table(program, talk, here=True)
    table.pretend.fix = None
    table.run(30)
    assert [kind for kind, _ in table.pretend.heard].count(0x10) == 1
    seen = program.position(table.radio, table.now)
    assert seen["gps"]["state"] == "fix" and seen["gps"]["fix"] == "" and seen["gps"]["ageS"] is None and seen["lat"] is not None


def test_the_gps_pages_of_the_radio(program, talk):
    """They come while somebody has opened them on the radio, one after the other, and what has been read stays with its age."""
    table = Table(program, talk)
    table.run(20)
    asked = table.pretend.heard
    assert {payload for kind, payload in asked if kind == 0x33} == {b"\x02"} and 0x32 not in {kind for kind, _ in asked}  # no word of any other page
    table.pretend.screen = "GPS"
    table.run(8)
    seen = program.position(table.radio, table.now)
    assert seen["detail"] == {"seen": 14, "accuracy": 7, "height": 36, "speed": 54, "course": 225, "still": False, "ageS": seen["detail"]["ageS"]} and seen["sky"] is None
    table.pretend.screen = "Sky"
    table.run(8)
    table.pretend.screen = None
    table.run(60)
    seen = program.position(table.radio, table.now)
    assert seen["sky"]["seen"] == 6 and seen["sky"]["used"] == 4 and seen["sky"]["accuracy"] == 7 and 55 <= seen["sky"]["ageS"] <= 70 < seen["detail"]["ageS"] + 5
    assert seen["locator"] == "IO91WM" and "Do not read" not in json.dumps(seen)
    table.run(3600)
    seen = program.position(table.radio, table.now)
    assert seen["detail"] is seen["sky"] is None


def test_the_sky_from_the_drawing(talk):
    for colours, words in ((("4d1f", "b4ff"), True), (("02b8", "69fa"), True), (("07e0", "f800"), False)):  # other themes of the radio
        found = {one[0]: one[1:] for one in talk.read_sky(screen_sky(colours, words))["satellites"]}
        for number, system, used, signal, azimuth, height in SKY:
            assert found[number][:2] == [system if used else "", signal]
            if found[number][2] is not None:
                assert abs(found[number][2] - azimuth) <= 4 and abs(found[number][3] - height) <= 3
        assert found[9][2] is not None and found[30][2:] == [None, None]  # near the edge, the number can be on either side of a ring that is not told
    assert talk.read_sky(screen_sky().split('"Used:')[0]) is None  # half a drawing
    assert talk.read_sky(screen_sky(("f800", "f800"))) is None and talk.read_sky(screen_sky(("4d1f", "ffe0"))) is None  # a theme without blue or violet
    for wrong in ("", "screen Gps", screen_position(), "t 1,2,3", screen_sky().replace("1", "9")):
        talk.read_sky(wrong)
    assert talk.read_position("") is None and talk.read_position(screen_position("Searching · 4 in view"))["seen"] == 4
    assert talk.read_position(screen_position().replace("36 m", "118 ft").replace("54 km/h", "30 kn").replace("SW 225°", "stopped")) == {
        "seen": 14, "accuracy": 7, "height": 36, "speed": 56, "course": None, "still": True}


def test_a_tap_goes_before_the_screen_of_the_radio(program, talk):
    table = Table(program, talk)
    table.pretend.screen = "Sky"
    table.run(6)
    table.pretend.screen = None
    assert table.wish(do="step", receiver=0, by=1)
    table.pretend.screen = "Sky"
    table.run(8)
    assert program.position(table.radio, table.now)["sky"]["seen"] == 6


def test_the_page_about_the_satellites_is_empty_at_first(program, table):
    table.pretend.screen, table.pretend.no_sky = "Sky", True
    table.run(8)
    assert program.position(table.radio, table.now)["sky"] is None, "the radio uses satellites for its place, so there are some"
    table.pretend.no_sky = False
    table.run(8)
    assert program.position(table.radio, table.now)["sky"]["seen"] == 6
    table.pretend.no_sky = True
    table.tell({"radio": radio(gps=1)})
    table.run(8)
    assert program.position(table.radio, table.now)["sky"]["seen"] == 0


def test_the_locator_of_a_place(program):
    for locator in ("IO91WM", "JN57QG", "FN25DK", "AA00AA", "RR99XX"):
        assert program.aprs.square(program.aprs.centre(locator)) == locator
    assert program.aprs.square((90, 180)) == "RR99XX"


def test_a_full_radio_stays_quick(program, talk):
    table = Table(program, talk, here=True)
    driver = table.radio.driver
    driver.channels.update({n: (0, 14500000, f"Repeater {n}") for n in range(4000)})
    driver.places.update({n: (51 + n / 4000, n / 4000) for n in range(4000)})
    first = table.view["map"]["channels"]
    assert len(first) == program.PLACED and table.view["map"]["channels"] is first


# Along with a satellite

WALL = 1_800_000_000


class Pass:
    """The pretend radio does what it is told, and the clock on the wall runs with the one of the program."""

    def __init__(self, table):
        self.table, self.start, self.at = table, table.now, {A: slot(0), B: slot(11), C: slot(30)}
        self.works, answer = True, table.pretend.answer

        def told(kind, payload):
            if self.works and kind == 0x16 and len(payload) > 1:
                self.at[payload[0]] = slot(None, int.from_bytes(payload[2:6], "little"), mode=0)
            if self.works and kind == 0x35:
                self.at[payload[0]] = slot(int.from_bytes(payload[2:4], "little"))
            return answer(kind, payload)
        table.pretend.answer = told

    def ask(self, steps, receiver=B, name="Example 1", **more):
        self.table.radio.wish({"do": "follow", "receiver": receiver, "name": name, "steps": steps, **more}, self.table.now, WALL + self.table.now - self.start)

    def run(self, seconds):
        """What the radio was told, as receiver and frequency in Hz, or receiver and channel."""
        before = len(self.table.pretend.heard)
        for _ in range(seconds):
            self.table.run(1)
            self.table.tell({"radio": radio(), **self.at})
        return [(p[0], int.from_bytes(p[2:6], "little") * 10) if kind == 0x16 else (p[0], int.from_bytes(p[2:4], "little"))
                for kind, p in self.table.pretend.heard[before:] if kind in (0x16, 0x35) and len(p) > 1]


STEPS = [[WALL + 10, 437_810_000], [WALL + 60, 437_800_000], [WALL + 120, 437_790_000], [WALL + 180, 0]]


@pytest.fixture
def flight(table):
    return Pass(table)


def test_it_follows_a_satellite_and_goes_back(table, flight):
    assert table.view["can"]["follow"] is True and table.view["follows"] is None
    flight.ask(STEPS)
    assert table.view["follows"] == {"receiver": B, "name": "Example 1", "until": WALL + 180}
    assert flight.run(8) == []
    assert flight.run(170) == [(B, 437_810_000), (B, 437_800_000), (B, 437_790_000)]
    assert table.view["receivers"][B]["frequency"] == 437_790_000
    assert flight.run(20) == [(B, 11)] and table.view["follows"] is None and table.radio.follows == {}
    assert flight.run(600) == [] and table.view["receivers"][B]["channel"] == 11


def test_a_receiver_without_a_channel_goes_back_to_its_frequency(table, flight):
    flight.at[A] = slot(None, 14500000, mode=0)
    flight.run(1)
    flight.ask(STEPS, A)
    assert flight.run(200)[-1] == (A, 145_000_000)


def test_stopping_goes_back_and_before_the_first_step_nothing_happens(table, flight):
    flight.ask(STEPS)
    flight.ask([])
    assert table.view["follows"] is None and flight.run(30) == []
    flight.ask([[WALL + 20, 437_810_000], [WALL + 300, 0]])
    assert flight.run(5) == [(B, 437_810_000)]
    flight.ask([])
    assert table.view["follows"] is None and flight.run(10) == [(B, 11)]


@pytest.mark.parametrize("steps", [None, 5, "x", {}, [[WALL + 10, 0]], [[WALL + 10, 437_800_000]], [[WALL + 10, 437_800_000], [WALL + 5, 0]], [[WALL + 10, 437_800_000], [WALL + 10, 0]],
                                   [[WALL + 10, 437_800_000], [WALL + 20, 437_900_000], [WALL + 30, 0]], [[WALL + 10, 437_800_000], [WALL + 9000, 0]], [[WALL - 90, 437_800_000], [WALL - 5, 0]],
                                   [[WALL + 10, 0], [WALL + 20, 0]], [[WALL + 10, 10_000], [WALL + 20, 0]], [[WALL + 10, True], [WALL + 20, 0]], [[WALL + 10.5, 437_800_000], [WALL + 20, 0]],
                                   [[WALL + 10, 437_800_000, 1], [WALL + 20, 0]], [[WALL + 10 + i, 437_800_000] for i in range(40)] + [[WALL + 90, 0]]])
def test_a_wrong_plan_is_dropped(table, flight, steps):
    flight.ask(steps)
    assert table.view["follows"] is None and flight.run(30) == []


def test_names_and_receivers_are_checked(program, talk, table, flight):
    for more in ({"name": ""}, {"name": 7}, {"name": None}, {"receiver": 5}, {"receiver": True}, {"receiver": "1"}, {"receiver": [1]}):
        flight.ask(STEPS, **{"receiver": more.get("receiver", B), "name": more.get("name", "x")})
        assert table.view["follows"] is None
    flight.ask(STEPS, name="<b>\x1b[2J" + "x" * 90)
    assert table.view["follows"]["name"].isprintable() and len(table.view["follows"]["name"]) <= 24
    fixed = Table(program, talk, tune=False)
    Pass(fixed).ask(STEPS)
    assert fixed.view["follows"] is None and fixed.view["can"]["follow"] is False


@pytest.mark.parametrize(("flags", "why"), [(2, "scan"), (128, "off")])
def test_it_leaves_a_busy_receiver_alone(table, flight, flags, why):
    flight.at[B] = slot(11, flags=flags)
    flight.run(1)
    flight.ask(STEPS)
    assert table.view["follows"] is None and why in table.view["message"]


def test_a_tap_wins_but_sound_does_not_count(table, flight):
    flight.ask([[WALL, 437_810_000], [WALL + 600, 0]])
    flight.run(4)
    table.radio.wish({"do": "mute", "receiver": B, "on": True}, table.now)
    table.radio.wish({"do": "step", "receiver": A, "by": 1}, table.now)
    assert table.view["follows"]
    flight.works = False
    table.radio.wish({"do": "channel", "receiver": B, "channel": 10}, table.now)
    assert table.view["follows"] is None and flight.run(30) == [(B, 10)]


def test_somebody_at_the_radio_wins(table, flight):
    flight.ask([[WALL, 437_810_000], [WALL + 60, 437_800_000], [WALL + 600, 0]])
    flight.run(4)
    flight.at[B] = slot(12)
    assert flight.run(100) == [] and table.view["follows"] is None and table.radio.follows == {}


def test_a_receiver_that_is_not_on_fm_goes_back(table, flight):
    flight.ask([[WALL, 437_810_000], [WALL + 600, 0]])
    flight.works = False
    flight.run(1)
    flight.at[B], flight.works = slot(None, 43781000, mode=2), True
    assert flight.run(5)[-1] == (B, 11) and table.view["follows"] is None and "FM" in table.view["message"]


def test_a_refused_step_is_sent_again(table, flight):
    flight.ask([[WALL, 437_810_000], [WALL + 600, 0]])
    table.pretend.status = table.pretend.status.replace("keyed=-", "keyed=B")
    assert flight.run(12) == [] and table.view["follows"]
    table.pretend.status = table.pretend.status.replace("keyed=B", "keyed=-")
    assert flight.run(8) == [(B, 437_810_000)] and flight.run(30) == []


def test_it_goes_on_after_a_short_loss(table, flight):
    flight.ask([[WALL, 437_810_000], [WALL + 30, 437_805_000], [WALL + 60, 437_800_000], [WALL + 100, 0]])
    flight.run(5)
    table.radio.lost(table.now, "unplugged")
    table.run(60)
    assert table.view["follows"]["receiver"] == B
    table.radio.connect()
    table.run(3)
    assert flight.run(5) == [(B, 437_800_000)]
    assert flight.run(60) == [(B, 11)]


def test_only_one_receiver_follows(table, flight):
    flight.ask([[WALL, 437_810_000], [WALL + 600, 0]])
    flight.run(4)
    flight.ask([[WALL, 145_800_000], [WALL + 600, 0]], A, "Example 2")
    assert table.view["follows"]["receiver"] == A and sorted(flight.run(8)) == [(A, 145_800_000), (B, 11)]
    flight.ask([[WALL, 145_900_000], [WALL + 600, 0]], A, "Example 3")
    assert flight.run(6) == [(A, 145_900_000)]
    flight.ask([], A)
    assert flight.run(6) == [(A, 0)]


def test_letting_go_brings_it_back_first(table, flight):
    """The transmit key works again after that, and must not be on the frequency of a satellite."""
    flight.ask([[WALL, 437_810_000], [WALL + 600, 0]])
    flight.run(4)
    table.radio.wish({"do": "rest", "on": True}, table.now)
    assert table.view["state"] == "ready" and flight.run(3) == [(B, 11)]
    assert table.view["state"] == "resting" and flight.run(20) == []
    table.radio.wish({"do": "rest", "on": False}, table.now)
    flight.run(4)
    flight.ask([[WALL, 437_810_000], [WALL + 600, 0]])
    flight.run(4)
    flight.works = False
    table.radio.wish({"do": "rest", "on": True}, table.now)
    assert "goes back" in table.view["message"]
    assert flight.run(10) == [(B, 11)] * 2 and table.view["state"] == "ready"
    table.radio.wish({"do": "rest", "on": True}, table.now)  # a second tap changes nothing
    flight.run(6)
    assert table.view["state"] == "resting" and table.radio.follows == {} and "B may still be" in table.view["message"]
    table.radio.wish({"do": "rest", "on": False}, table.now)
    table.run(3)
    assert table.view["message"] == "" and table.view["state"] == "ready"


def test_letting_go_works_with_the_second_try(table, flight):
    flight.ask([[WALL, 437_810_000], [WALL + 600, 0]])
    flight.run(4)
    flight.works = False
    table.radio.wish({"do": "rest", "on": True}, table.now)
    flight.run(4)
    flight.works = True
    flight.run(8)
    assert flight.at[B] == slot(11) and table.view["state"] == "resting" and table.view["message"] == ""


@pytest.mark.parametrize("state", [{"on": False}, None])
def test_letting_go_says_when_a_receiver_could_not_go_back(table, flight, state):
    flight.ask([[WALL, 437_810_000], [WALL + 600, 0]])
    flight.run(4)
    if state is None:  # the radio does not answer in this moment
        table.radio.driver.state = "silent"
    else:
        flight.at[B] = slot(None, 43_781_000, mode=0, flags=128)  # switched off on the radio
        flight.works = False
    table.radio.wish({"do": "rest", "on": True}, table.now)
    if state is not None:
        flight.run(3)
    assert table.view["state"] == "resting" and "B may still be" in table.view["message"]


def test_letting_go_before_the_first_step_says_nothing(table, flight):
    flight.ask(STEPS)
    table.radio.wish({"do": "rest", "on": True}, table.now)
    table.run(1)
    assert table.view["state"] == "resting" and table.view["message"] == ""


# Other radios

class Other:
    """A small radio of another kind: one receiver, no zones, no channels, no scan. Its language is one letter and a number."""
    NAME, BAUD = "Test", 38400
    ALLOWED = {"F": lambda p: p.isdigit()}
    CAN = {"frequency": [[50_000_000, 76_000_000], [108_000_000, 600_000_000]], "step": True, "rest": "", "help": "Switch it on."}

    @staticmethod
    def frame(kind, payload, number):
        return f"{kind}{payload}\n".encode(), number

    class Driver:
        def __init__(self, send, changed, home=None):
            self.send, self.changed, self.state, self.about, self.message, self.complete = send, changed, "ready", "", "", True
            self.can, self.stations, self.messages, self.pages, self.place, self.places, self.rough = Other.CAN, None, None, None, None, {}, False
            self.radio, self.zones, self.channels = {"active": 0, "sends": False, "low": False, "percent": None}, {}, {}
            self.receivers = {0: {"label": "RX", "scans": False, "open": False, "sends": False, "use": "", "locked": "", "muted": False, "off": False, "channel": None, "zone": None,
                                  "frequency": 145500000, "mode": "FM", "signal": None, "name": ""}}

        def turn(self, now):
            pass

        def feed(self, data, now):
            self.receivers[0].update(open=data == b"open")
            self.changed(0, self.receivers[0], now)

        def do(self, wish, receiver, value, now):
            self.receivers[receiver]["frequency"] = value if wish == "frequency" else self.receivers[receiver]["frequency"] + value * 12500
            self.send("F", str(self.receivers[receiver]["frequency"]), 0)


def test_another_kind_of_radio_needs_only_a_driver(program):
    sent = []
    desk = program.Desk(Other, sent.append)
    desk.connect()
    desk.wish({"do": "frequency", "receiver": 0, "frequency": 433500000}, 1)
    desk.wish({"do": "step", "receiver": 0, "by": 1}, 1)
    for asked in ({"do": "scan", "receiver": 0, "on": True}, {"do": "mute", "receiver": 0, "on": True}, {"do": "zone", "receiver": 0, "by": 1}, {"do": "frequency", "receiver": 0, "frequency": 90_000_000},
                  {"do": "step", "receiver": 1, "by": 1}, {"do": "rest", "on": True}, {"do": "help", "receiver": 0}):
        desk.wish(asked, 1)
    assert sent == [b"F433500000\n", b"F433512500\n"]
    desk.feed(b"open", 2)
    desk.feed(b"", 5)
    view = desk.view(6)
    assert view["state"] == "ready" and [(c["label"], c["lastS"]) for c in view["heard"]] == [("RX", 3)]


@pytest.mark.parametrize("path", DRIVERS, ids=lambda path: path.stem)
def test_every_driver_offers_what_the_page_needs(program, path):
    assert set(program.DRIVERS) == {p.stem.removeprefix("radio-") for p in DRIVERS}
    driver = load(path.relative_to(ROOT), path.stem)
    assert driver.NAME and driver.ALLOWED and hasattr(termios, f"B{driver.BAUD}")
    assert set(driver.CAN) <= {"mode", "step", "zone", "channel", "scan", "mute", "off", "frequency", "rest", "help", "pictures", "gps", "screen", "acars", "use", "squelch", "opens", "listen",
                               "dry", "scope", "display", "aprs", "onAprs"}
    one = driver.Driver(lambda *_: 0, lambda *_: None)
    assert all(hasattr(one, name) for name in ("can", "state", "about", "message", "radio", "receivers", "zones", "channels", "complete", "stations", "messages", "pages",
                                             "place", "places", "rough", "unit", "stand", "turn", "feed", "do"))


# The band scope

@pytest.fixture
def scope_table(program, talk):
    """A radio with 0.9.21, where the scope came and the settings are two bytes longer."""
    table = Table(program, talk, connect=False)
    table.pretend.version = b"v0.9.21"
    table.pretend.settings += bytes(2)
    table.run(3)
    table.tell({"radio": radio(), A: slot(0), B: slot(11), C: slot(30)})
    return table


def at_scope(table, *aim, seconds=2):
    """The page is open. It says so every 2 seconds."""
    for i in range(seconds // 2):
        table.wish(do="scope", receiver=A, on=True, **(dict(zip(("centre", "step"), aim, strict=True)) if aim and not i else {}))
        table.run(1)
    return table.view["scope"]


def scopes(table):
    return [payload for kind, payload in table.pretend.heard if kind == 0x3C]


def falls(table, levels, **how):
    table.radio.feed(table.pretend.swept(levels, **how), table.now)
    return table.view["scope"]


def test_the_scope_shows_how_strong_everything_is(scope_table):
    assert scope_table.view["can"]["scope"] == {"steps": [5000, 12500, 25000, 50000], "bars": 120, "frequency": [[18_000_000, 630_000_000], [756_000_000, 999_999_990]]}
    assert scope_table.view["scope"] is None and scopes(scope_table) == [b""]
    now = at_scope(scope_table, 145_500_000, 12_500, seconds=6)
    assert (now["centre"], now["step"], now["bars"], now["levels"], now["why"]) == (145_500_000, 12_500, 120, [], "")
    assert scopes(scope_table) == [b"", sweep(145_500_000)], "once, however long the page is open"
    now = falls(scope_table, [None] + [-120] * 100 + [-61] * 19)
    assert (now["levels"][:2], now["levels"][-1], now["noise"], now["count"]) == ([None, -120], -61, -120, 1)
    assert falls(scope_table, [-121] * 120)["count"] == 2
    at_scope(scope_table, 434_000_000, 50_000)
    assert scopes(scope_table)[-1] == sweep(434_000_000, 50_000) and scope_table.view["scope"]["levels"] == []
    scope_table.wish(do="scope", receiver=A, on=False)
    assert scope_table.view["scope"] is None and scopes(scope_table)[-1] == b"\0" and scope_table.pretend.sweep is None


def test_the_scope_names_the_channels_in_the_picture(scope_table):
    scope_table.radio.driver.channels.update({900: (1, 145_600_000, "Again"), 901: (1, 145_612_500, ""), 902: (1, 145_650_000, "A\x07<b>B")})
    now = at_scope(scope_table, 145_500_000, 12_500, seconds=6)
    names = dict(now["names"])
    assert list(names) == sorted(names) and names.keys() >= {145_500_000, 145_600_000, 145_650_000, 145_725_000} and 145_612_500 not in names
    assert (names[145_500_000], names[145_600_000], names[145_725_000]) == ("Calling 2 m", "Hilltop", "Lakeside"), "of two on one frequency, the first"
    assert "\x07" not in names[145_650_000]
    assert at_scope(scope_table, 120_000_000, 5_000, seconds=6)["names"] == []
    scope_table.radio.driver.channels = {i: (1, 145_000_000 + i * 5_000, f"C{i}") for i in range(300)}
    assert len(at_scope(scope_table, 145_500_000, 50_000, seconds=6)["names"]) == 200


@pytest.fixture
def ear(scope_table):
    return Pass(scope_table)


def page(table, ear, seconds, **asked):
    """The page with the scope says every 2 seconds that it is open. What the radio was told to tune, and whether a scope runs at the end."""
    tuned = []
    for i in range(seconds // 2):
        table.radio.wish({"do": "scope", "receiver": A, "on": True, **(asked if not i else {})}, table.now)
        tuned += ear.run(2)
    return tuned, table.pretend.sweep is not None


def test_a_signal_is_heard_while_the_scope_pauses(scope_table, ear):
    assert page(scope_table, ear, 4, centre=145_500_000, step=12_500) == ([], True)
    assert page(scope_table, ear, 20, hear=145_725_000) == ([(A, 145_725_000)], False), "the scope ends first, and the receiver is tuned once"
    assert scope_table.view["hears"] == {"receiver": A, "frequency": 145_725_000} and scope_table.view["scope"] is None and scope_table.view["follows"] is None
    assert page(scope_table, ear, 6, hear=145_600_000) == ([(A, 145_600_000)], False), "another one"
    assert page(scope_table, ear, 20, centre=145_500_000, step=12_500) == ([], True), "the receiver waits where it is while the scope measures"
    assert scope_table.view["hears"] is None
    assert page(scope_table, ear, 4, hear=145_600_000) == ([], False), "it is there already, and the scope ends all the same"
    assert page(scope_table, ear, 4, centre=145_500_000, step=12_500) == ([], True)
    scope_table.wish(do="scope", receiver=A, on=False)
    ear.run(5)
    assert scope_table.radio.follows == {} and scope_table.view["receivers"][0]["channel"] == 0 and scope_table.pretend.sweep is None


def test_the_receiver_goes_back_when_the_page_says_nothing_more(scope_table, ear):
    page(scope_table, ear, 4, centre=145_500_000, step=12_500)
    page(scope_table, ear, 6, hear=145_725_000)
    assert ear.run(15) == [(A, 0)] and scope_table.radio.follows == {} and scope_table.view["hears"] is None


@pytest.mark.parametrize("seed", range(60))
def test_quick_taps_never_leave_the_receiver_behind(scope_table, ear, seed):
    """In any order and at any speed, also before the radio has told of the last step."""
    dice, taps = random.Random(seed), ({"centre": 145_500_000, "step": 12_500}, {"hear": 145_725_000}, {"hear": 145_600_000}, {"on": False}, {})

    def go(seconds):
        for _ in range(int(seconds * 10)):
            scope_table.run(0.1)
            if dice.random() < 0.4:
                scope_table.tell({"radio": radio(), **ear.at})
    for _ in range(dice.randrange(2, 9)):
        scope_table.radio.wish({"do": "scope", "receiver": A, "on": True, **dice.choice(taps)}, scope_table.now)
        go(dice.choice([0.1, 0.3, 1, 2, 4]))
    go(30)
    assert scope_table.view["receivers"][0]["channel"] == 0 and scope_table.radio.follows == {} and scope_table.pretend.sweep is None and scope_table.view["message"] == ""


def test_let_go_waits_until_the_receiver_is_back(scope_table, ear):
    page(scope_table, ear, 6, hear=145_725_000)
    scope_table.radio.wish({"do": "rest", "on": True}, scope_table.now)
    assert ear.run(8) == [(A, 0)] and scope_table.view["state"] == "resting" and scope_table.view["message"] == ""


def test_whoever_tunes_keeps_the_receiver(scope_table, ear):
    page(scope_table, ear, 6, hear=145_725_000)
    scope_table.radio.wish({"do": "frequency", "receiver": A, "frequency": 145_725_000}, scope_table.now)
    ear.run(1)
    scope_table.radio.wish({"do": "scope", "receiver": A, "on": False}, scope_table.now)
    assert ear.run(15) == [] and scope_table.view["receivers"][0]["frequency"] == 145_725_000, "Tune A: no way back"
    page(scope_table, ear, 6, hear=145_600_000)
    ear.at[A] = slot(None, 14_550_000)  # somebody turns the radio itself
    assert page(scope_table, ear, 10) == ([], False) and scope_table.view["hears"] is None and "stays there" in scope_table.view["message"]


@pytest.mark.parametrize("hear", ["145500000", True, 145_500_000.0, 10 ** 10, [145_500_000], 0, -1])
def test_a_strange_wish_tunes_nothing(scope_table, ear, hear):
    assert page(scope_table, ear, 4, hear=hear) == ([], False) and scope_table.radio.follows == {}


def test_a_receiver_that_scans_is_not_tuned_by_the_scope(scope_table, ear):
    ear.at[A] = slot(0, flags=2)
    ear.run(1)
    assert scope_table.view["receivers"][0]["scans"]
    assert page(scope_table, ear, 4, hear=145_725_000) == ([], False) and "scan" in scope_table.view["message"]


def test_a_satellite_comes_first(scope_table, ear):
    ear.ask(STEPS)
    page(scope_table, ear, 4, hear=145_725_000)
    assert list(scope_table.radio.follows) == [B] and "satellite" in scope_table.view["message"] and scope_table.view["hears"] is None


def test_an_older_firmware_has_no_scope(table):
    assert "scope" not in table.view["can"] and {"use", "squelch", "opens"} <= set(table.view["can"])
    table.wish(do="scope", receiver=A, on=True, centre=145_500_000, step=12_500)
    assert table.view["scope"] is None and scopes(table) == [b""]


def test_a_scope_that_is_only_shown_cannot_be_opened(program, talk):
    table = Table(program, talk, tune=False, connect=False)
    table.pretend.version = b"v0.9.21"
    table.run(3)
    table.tell({"radio": radio(), A: slot(0)})
    table.wish(do="scope", receiver=A, on=True, centre=145_500_000, step=12_500)
    assert table.view["scope"] is None and scopes(table) == [b""]


@pytest.mark.parametrize("aim", [{"centre": 17_000_000, "step": 12_500}, {"centre": 145_500_000, "step": 10_000}, {"centre": "145500000", "step": 12_500}, {"centre": 145_500_000}, {"step": 12_500},
                                 {"centre": 145_500_000, "step": True}, {"centre": 145_500_000, "step": [12_500]}, {"centre": 145_500_000.0, "step": 12_500}, {"centre": 700_000_000, "step": 12_500}])
def test_a_strange_wish_opens_no_scope(scope_table, aim):
    scope_table.wish(do="scope", receiver=A, on=True, **aim)
    assert scope_table.view["scope"] is None and scopes(scope_table) == [b""]


def test_the_scope_ends_when_the_page_says_nothing_more(scope_table):
    at_scope(scope_table, 145_500_000, 12_500)
    scope_table.run(7)
    assert scope_table.view["scope"] is None and scopes(scope_table)[-1] == b"\0"
    scope_table.wish(do="scope", receiver=A, on=True)
    assert scopes(scope_table)[-1] == b"\0", "only a tap with a frequency begins it"


def test_the_radio_says_why_it_has_no_scope(scope_table):
    scope_table.pretend.no_scope = b"a scan is running: stop the scan first"
    now = at_scope(scope_table, 145_500_000, 12_500, seconds=6)
    assert now["why"] == "The radio says: a scan is running: stop the scan first" and now["levels"] == []
    assert len(scopes(scope_table)) == 2, "not again by itself"
    scope_table.pretend.no_scope = b"Low Power Mode: no scope (PWR-24.4)"
    assert at_scope(scope_table, 145_500_000, 12_500)["why"] == "The radio says: Low Power Mode: no scope", "without the number of its manual"
    scope_table.pretend.no_scope = b""
    assert at_scope(scope_table, 145_500_000, 12_500)["why"] == "", "but with the next tap"


def test_somebody_ends_or_turns_the_scope_on_the_radio(scope_table):
    at_scope(scope_table, 145_500_000, 12_500)
    scope_table.pretend.sweep = (14_560_000, 1250, 120)
    assert falls(scope_table, [-120] * 120)["centre"] == 145_600_000
    assert at_scope(scope_table, seconds=4)["centre"] == 145_600_000 and len(scopes(scope_table)) == 2, "the radio is not turned back"
    scope_table.pretend.sweep = None
    scope_table.radio.feed(scope_table.pretend.pack(0x51, 0, b"\x0a" + scope_table.pretend.scope_head()), scope_table.now)
    assert at_scope(scope_table, seconds=4)["why"] == "The scope was closed on the radio." and len(scopes(scope_table)) == 2
    scope_table.wish(do="scope", receiver=A, on=False)
    assert scope_table.view["scope"] is None and len(scopes(scope_table)) == 2, "there is nothing to end"


def test_a_wide_sweep_comes_in_two_parts(scope_table):
    at_scope(scope_table, 145_500_000, 12_500)
    scope_table.pretend.sweep = (14_550_000, 1250, 240)
    levels = [-120 + i % 40 for i in range(240)]
    assert falls(scope_table, levels)["levels"] == levels
    first, second = (part + b"\0" for part in scope_table.pretend.swept([-90] * 240).split(b"\0")[:2])
    for part in (second, first):  # one that got lost makes no picture
        scope_table.radio.feed(part, scope_table.now)
    assert scope_table.view["scope"]["levels"] == levels


@pytest.mark.parametrize("wish, then", [({"do": "frequency", "frequency": 145_650_000}, 0x16), ({"do": "channel", "channel": 11}, 0x35), ({"do": "dry", "on": True}, 0x31), ({"do": "open", "page": "GPS"}, 0x30),
                                        ({"do": "squelch", "on": True}, 0x30)], ids=["frequency", "channel", "dry", "open", "squelch"])
def test_first_the_scope_ends(scope_table, wish, then):
    at_scope(scope_table, 145_500_000, 12_500)
    before = len(scope_table.pretend.heard)
    scope_table.wish(receiver=A, **wish)
    scope_table.run(1)
    after = [kind for kind, _ in scope_table.pretend.heard[before:]]
    assert scopes(scope_table)[-1] == b"\0" and after.index(0x3C) < after.index(then) and scope_table.view["scope"] is None


def test_let_go_ends_the_scope_first(scope_table):
    at_scope(scope_table, 145_500_000, 12_500)
    scope_table.wish(do="rest", on=True)
    assert scopes(scope_table)[-1] == b"\0" and scope_table.view["state"] == "resting"


def test_no_new_speed_while_the_scope_is_open(scope_table):
    """A new speed begins the conversation again, and that would close it."""
    at_scope(scope_table, 145_500_000, 12_500)
    scope_table.radio.driver.listen(True)
    scope_table.run(2)
    assert 0x20 not in {kind for kind, _ in scope_table.pretend.heard}


@pytest.mark.parametrize("data", [b"", b"\x09", bytes(12), struct.pack("<BIHBBI", 9, 14_550_000, 1250, 120, 100, 0) + b"\1", struct.pack("<BIHBBI", 9, 14_550_000, 1250, 120, 100, 0) + b"\1\1\0" + bytes(121),
                                  struct.pack("<BIHBBI", 9, 14_550_000, 1250, 120, 100, 0) + b"\1\2\0" + bytes(60)])
def test_half_a_sweep_is_no_sweep(scope_table, data):
    at_scope(scope_table, 145_500_000, 12_500)
    scope_table.radio.feed(scope_table.pretend.pack(0x51, 0, b"\x0a" + data), scope_table.now)
    assert scope_table.view["scope"]["levels"] == []


def test_the_settings_of_the_newer_firmware(scope_table):
    """Two bytes more, and they come back as they were."""
    scope_table.pretend.settings = scope_table.pretend.settings[:-2] + b"\x05\x01"
    scope_table.wish(do="uses", receiver=C)
    assert used(scope_table, "Pager") and len(scope_table.pretend.settings) == 484 and scope_table.pretend.settings[-2:] == b"\x05\x01" and scope_table.pretend.settings[376] == 1


def test_tracker_is_switched_off_only_on_the_radio(scope_table):
    """From 0.9.20 on, its switch also keeps how the beacons were before. Only the radio itself gives them back."""
    whole = bytearray(scope_table.pretend.settings)
    whole[304], whole[418] = 0, 3
    scope_table.pretend.settings = bytes(whole)
    scope_table.wish(do="uses", receiver=C)
    assert scope_table.view["uses"]["now"] == "Tracker"
    assert used(scope_table, "Channel") == [] and scope_table.view["message"].startswith("Switch Tracker off on the radio first.") and scope_table.pretend.settings == bytes(whole)


# Its Low Power Mode

def test_the_low_power_mode_is_shown(table):
    """B and C look only quiet in the state of the radio, although they are off."""
    table.run(6)
    assert table.view["radio"]["saves"] is False
    table.pretend.saves = True
    table.run(6)
    assert table.view["radio"]["saves"] is True and not table.view["receivers"][1]["off"]
    table.pretend.saves = False
    table.run(6)
    assert table.view["radio"]["saves"] is False


def test_a_receiver_that_is_off_is_no_low_power_mode(table):
    table.tell({"radio": radio(), B: slot(11, flags=128)})
    table.pretend.status = "st scr=Home act=A keyed=- remote=0 A=-/0 B=off/0 C=-/0 xb=0"
    table.run(6)
    assert table.view["radio"]["saves"] is False


def test_in_the_low_power_mode_no_key_is_pressed(table):
    table.pretend.saves = True
    found = at_squelch(table)  # before the station knows it
    assert found["level"] is None and "Low Power Mode" in found["why"] and table.view["radio"]["saves"] is True and set(table.pretend.keys) <= {SIDE1_UP}
    table.wish(do="squelch", receiver=A, on=False)
    assert "Low Power Mode" in at_squelch(table)["why"]
    table.wish(do="squelch", receiver=A, on=False)
    table.wish(do="open", receiver=A, page="GPS")
    assert "Low Power Mode" in table.view["message"] and set(table.pretend.keys) <= {SIDE1_UP}


# Its battery, before that

def battery(table, *levels, every=130, flags=0):
    """The radio tells one level after the other."""
    for percent in levels:
        table.tell({"radio": radio(percent=percent, flags=flags)})
        table.run(every)
    return table.view["radio"]["weak"]


def test_the_battery_warns_before_the_low_power_mode(table):
    """The mode begins below 20 %. The warning comes 10 points earlier, with the level that stands in the radio."""
    assert battery(table, 84, 31) is False
    assert battery(table, 30) is True and table.view["radio"]["saver"] == 20 and table.view["radio"]["saves"] is False
    assert battery(table, 20, 19) is True


@pytest.mark.parametrize(("mode", "level", "last", "first", "told"), [
    (2, 10, 21, 20, 10), (2, 20, 31, 30, 20), (2, 30, 41, 40, 30), (2, 40, 51, 50, 40),  # Auto
    (0, 40, 31, 30, None), (1, 40, 31, 30, None),  # off, and on by hand: no level counts
    (2, 35, 31, 30, None), (9, 20, 31, 30, None)])  # nothing that the radio can have
def test_the_warning_follows_the_menu_of_the_radio(table, mode, level, last, first, told):
    table.pretend.settings = settings(saver=(mode, level))
    assert battery(table, last) is False
    assert battery(table, first) is True and table.view["radio"]["saver"] == told


def test_a_level_changed_on_the_radio_counts_after_a_while(table):
    assert battery(table, 35) is False
    table.pretend.settings = settings(saver=(2, 40))
    table.run(310)
    assert table.view["radio"]["weak"] is True and table.view["radio"]["saver"] == 40


def test_a_full_battery_asks_for_nothing(table):
    asked = lambda: table.pretend.heard.count((0x10, struct.pack("<BHHB", 1, 0, 304, 115)))  # noqa: E731
    battery(table, 84, every=700)
    assert asked() == 0
    battery(table, 27, every=700)
    assert 2 <= asked() <= 4


def test_an_unknown_firmware_is_warned_of_without_a_level(program, talk):
    table = Table(program, talk, connect=False)
    table.pretend.version = b"v0.9.99"
    table.run(3)
    assert battery(table, 31) is False and battery(table, 30) is True and table.view["radio"]["saver"] is None
    assert not [one for one in table.pretend.heard if one[0] == 0x10 and one[1][0] == 1]


def test_the_warning_goes_while_it_is_charged(table):
    assert battery(table, 26, 25) is True
    assert battery(table, 26) is False
    assert battery(table, 26, every=1500) is False, "the next point can take 20 minutes"
    assert battery(table, 27, 28) is False
    assert battery(table, 27) is True, "off the charger again"


def test_charging_counts_in_the_low_power_mode_too(table):
    table.pretend.saves = True
    assert battery(table, 16, 15, 14) is True, "a charger that gives too little"
    assert battery(table, 15) is False and table.view["radio"]["saves"] is True


def test_the_first_look_after_it_was_switched_on_is_no_charging(table):
    """For 15 seconds its level climbs from one that is too low."""
    assert battery(table, 18, 19, 21, 23, 24, 25, every=3) is True
    assert battery(table, 25, every=200) is True
    assert battery(table, 28) is True, "switched off and on again: a jump"


def test_its_own_warning_counts_at_any_level(table):
    assert battery(table, 45, flags=8) is True
    assert battery(table, 45) is False


# A request for a list can arrive broken

@pytest.mark.parametrize("times", [1, 3])
@pytest.mark.parametrize("what", [2, 3, 7])
def test_a_broken_request_is_not_the_end_of_a_list(program, talk, what, times):
    table, right = Table(program, talk, connect=False), Table(program, talk)
    table.pretend.broken = [what] * times
    table.run(3 + times)
    found, expected = table.radio.driver, right.radio.driver
    assert found.complete and found.channels and found.channels == expected.channels and found.zones == expected.zones and found.places == expected.places


@pytest.mark.parametrize("status", [1, 2, 3, 8])
def test_a_list_is_not_cut_off_in_the_middle(program, talk, status):
    """Whatever the radio says to one request in the middle, the rest is asked for again."""
    table, right = Table(program, talk, connect=False), Table(program, talk)
    answer, seen = table.pretend.answer, []

    def other(kind, payload):
        if kind == 0x17 and payload[1:3] != bytes(2) and payload[0] not in seen:
            seen.append(payload[0])
            return status, b""
        return answer(kind, payload)
    table.pretend.answer = other
    table.run(6)
    found, expected = table.radio.driver, right.radio.driver
    assert seen and found.complete and found.channels == expected.channels and found.zones == expected.zones


def test_a_channel_that_is_not_there_is_named(program, talk):
    table = Table(program, talk)
    assert table.wish(do="channel", receiver=A, channel=3999) == [] and table.view["message"] == "The radio has no such channel."
    table.radio.driver.complete = False
    assert table.wish(do="channel", receiver=A, channel=3998) == [] and "still being read" in table.view["message"]


def test_half_an_answer_is_not_the_end_of_a_list(program, talk):
    table, right = Table(program, talk, connect=False), Table(program, talk)
    answer, cut = table.pretend.answer, [True]

    def half(kind, payload):
        status, back = answer(kind, payload)
        if kind == 0x17 and payload[0] == 2 and cut:
            cut.pop()
            return status, back[:-3]
        return status, back
    table.pretend.answer = half
    table.run(4)
    assert table.radio.driver.complete and table.radio.driver.channels == right.radio.driver.channels


def test_a_list_that_never_comes_is_not_asked_for_ever(program, talk):
    table = Table(program, talk, connect=False)
    table.pretend.broken = [2] * 100
    table.run(40)
    assert 90 - 1 <= len(table.pretend.broken) <= 90 + 1 and not table.radio.driver.complete and table.view["state"] == "ready"


# Strange bytes

def test_text_from_the_radio_is_cleaned(table):
    table.tell({A: slot(None, 14550000)[:13] + b"\x1b[2J<img src=x>\x07"})
    name = table.view["receivers"][0]["name"]
    assert name.isprintable() and len(name) <= 16
    assert "innerHTML" not in (ADDON / "radio.js").read_text()


def test_packing(talk):
    dice = random.Random(3)
    for _ in range(500):
        data = bytes(dice.choice((0, 0, 1, 255, 192)) for _ in range(dice.randrange(1, 250)))
        assert 0 not in talk.pack(data) and talk.unpack(talk.pack(data)) == data
    assert talk.checksum(b"123456789") == 0x29B1  # the check value of CRC-16/CCITT-FALSE


def test_nonsense_never_stops_the_program(table):
    dice, good = random.Random(9), event({"radio": radio(), A: slot(0, signal=-90), C: slot(30)})
    for i in range(5000):
        raw = bytearray(good)
        for _ in range(dice.randrange(1, 6)):
            raw[dice.randrange(len(raw))] = dice.randrange(256)
        raw = raw[:dice.randrange(len(raw) + 1)] if i % 3 else raw
        table.radio.feed(table.pretend.pack(0x51, 0, bytes(raw)), table.now)
        table.radio.feed(dice.randbytes(40), table.now)
        if i % 500 == 0:
            json.dumps(table.view, allow_nan=False)
    table.run(5)
    for kind in range(256):
        table.radio.connect()
        driver = table.radio.driver
        driver.waiting = {"kind": kind & 0x7F, "number": 1, "then": driver.welcome if kind % 2 else driver.listed(3, 0), "until": 0, "request": None, "tries": 1}
        table.radio.feed(table.pretend.pack(kind | 0x80, 1, dice.randbytes(dice.randrange(60))), table.now)
    json.dumps(table.view, allow_nan=False)


# The port and the page

def test_the_port_does_not_echo(program):
    radio_side, port = pty.openpty()
    try:
        assert termios.tcgetattr(port)[3] & termios.ECHO
        opened = program.open_port(os.ttyname(port))
        os.write(radio_side, b"hello\r\n\x00\xc0\x00x\xc0")
        assert select.select([opened], [], [], 1)[0] and os.read(opened, 100) == b"hello\r\n\x00\xc0\x00x\xc0"
        assert not select.select([radio_side], [], [], 0.2)[0]
        os.close(opened)
    finally:
        os.close(radio_side)
        os.close(port)


@pytest.mark.parametrize(("device", "lines", "raised"), [("ttyACM0", False, False), ("ttyUSB0", False, False), ("ttyACM0", True, True), ("ttyUSB0", True, False)])
def test_the_control_lines_stay_down(program, monkeypatch, tmp_path, device, lines, raised):
    """They can be the key of the transmitter. Only for a driver that asks for it, and never behind a serial adapter, they go up."""
    radio_side, port = pty.openpty()
    link, told, real = tmp_path / "usb-Example", [], program.fcntl.ioctl
    link.symlink_to(os.ttyname(port))
    monkeypatch.setattr(program.os.path, "realpath", lambda path: f"/dev/{device}")
    monkeypatch.setattr(program.fcntl, "ioctl", lambda at, what, *rest: told.append((what, *rest)) if what in (termios.TIOCMBIS, termios.TIOCMBIC) else real(at, what, *rest))
    try:
        os.close(program.open_port(link, 115200, lines))
    finally:
        os.close(radio_side)
        os.close(port)
    both = struct.pack("<I", termios.TIOCM_DTR | termios.TIOCM_RTS)
    assert told == ([(termios.TIOCMBIS, both)] if raised else [(termios.TIOCMBIC, both)] * 2)


def test_only_one_driver_asks_for_the_control_lines():
    assert [path.stem for path in DRIVERS if getattr(load(path.relative_to(ROOT), path.stem), "LINES", False)] == ["radio-rfoundry1"]


def test_a_wish_counts_once_and_only_when_it_is_fresh(program, tmp_path, monkeypatch):
    monkeypatch.setattr(program, "RUN", tmp_path)
    file = tmp_path / "ask.json"
    assert program.wished() is None
    file.write_text('{"do": "rest", "on": true}')
    assert program.wished() == {"do": "rest", "on": True, "behind_pin": False} and program.wished() is None
    file.write_text('{"do": "rest", "on": true}')
    os.utime(file, (time.time() - 60,) * 2)
    assert program.wished() is None and not file.exists()
    for wrong in ("[1]", "{", "[" * 4000):
        file.write_text(wrong)
        assert program.wished() is None and not file.exists()


def test_a_wish_that_comes_while_one_is_read_is_not_lost(program, tmp_path, monkeypatch):
    monkeypatch.setattr(program, "RUN", tmp_path)
    file, right = tmp_path / "ask.json", program.Path.read_bytes
    file.write_text('{"do": "first"}')

    def read(path):
        raw = right(path)
        file.write_text('{"do": "second"}')
        return raw
    with monkeypatch.context() as moment:
        moment.setattr(program.Path, "read_bytes", read)
        assert program.wished()["do"] == "first"
    assert program.wished()["do"] == "second" and program.wished() is None and not list(tmp_path.iterdir())


def test_only_the_station_says_that_the_pin_was_right(program, tmp_path, monkeypatch):
    monkeypatch.setattr(program, "RUN", tmp_path)
    page, station = tmp_path / "ask.json", tmp_path / "allowed.json"
    page.write_text('{"do": "use", "behind_pin": true}')
    assert program.wished() == {"do": "use", "behind_pin": False}
    station.write_text('{"do": "use"}')
    assert program.wished() == {"do": "use", "behind_pin": True} and not station.exists()
    other = tmp_path / "program.py"
    other.write_text("")
    monkeypatch.setattr(program, "__file__", str(other))
    right = program.Path.lstat
    monkeypatch.setattr(program.Path, "lstat", lambda file: os.stat_result((*right(file)[:4], right(file).st_uid + 1, *right(file)[5:])))
    station.write_text('{"do": "use"}')
    page.write_text('{"do": "rest"}')
    assert program.wished() == {"do": "rest", "behind_pin": False} and not station.exists()


def test_systemd_gives_it_the_port_and_the_sound_and_nothing_else():
    unit = (ADDON / "radio.service").read_text()
    assert re.findall(r"^DeviceAllow=(.*)$", unit, re.M) == ["char-ttyUSB rw", "char-ttyACM rw", "char-alsa rw"]
    assert re.findall(r"^SupplementaryGroups=(.*)$", unit, re.M) == ["dialout audio"]
    for line in ("DevicePolicy=closed", "PrivateNetwork=yes", "ProtectSystem=strict", "NoNewPrivileges=yes"):
        assert line in unit


# Pictures by SSTV

@pytest.fixture
def gallery(program, talk, tmp_path):
    """A radio that has room for pictures, and a station that keeps them."""
    table = Table(program, talk)
    table.radio.album = program.pictures.Album(tmp_path)
    table.pretend.memory = bytearray(NO_PICTURE * 2)
    table.radio.driver.looked_in = -math.inf
    return table


def put(table, place, content):
    table.pretend.memory[place * 0x29000:(place + 1) * 0x29000] = content


def test_a_picture_is_read_once_and_kept(gallery, program, tmp_path):
    put(gallery, 1, picture(7))
    gallery.run(90)
    one, = gallery.view["pictures"]
    assert one == {"id": 1, "mode": "Robot 36", "lines": 256, "whole": True, "frequency": 437_550_000, "at": one["at"]}
    assert (tmp_path / "1").read_bytes() == picture(7)[0x1000:0x1000 + 640 * 256]
    asked = [payload for kind, payload in gallery.pretend.heard if kind == 0x61]
    assert sum(payload[5] for payload in asked if payload[5] != 64) == 640 * 256
    gallery.run(20)
    later = [payload for kind, payload in gallery.pretend.heard if kind == 0x61][len(asked):]
    assert later and all(payload[5] == 64 for payload in later), "after that only the heads"
    assert program.pictures.Album(tmp_path).view() == gallery.view["pictures"], "also after a restart"


def test_a_tap_does_not_wait_for_a_picture(gallery):
    put(gallery, 0, picture(1))
    gallery.run(6)
    assert gallery.radio.driver.picture and gallery.view["pictures"] == []
    before = len(gallery.pretend.heard)
    assert gallery.wish(do="step", receiver=A, by=1) == [(0x35, bytes([A, 2, 1]))]
    assert [kind for kind, _ in gallery.pretend.heard[before:]].index(0x35) <= 3
    gallery.run(90)
    assert len(gallery.view["pictures"]) == 1 and [k for k, _ in gallery.pretend.heard].count(0x50) > 15, "and the radio does not forget the station"


def test_a_picture_that_comes_in_is_announced_and_read_at_its_end(gallery, talk):
    put(gallery, 0, picture(3, lines=0xFFFF, whole=False))
    gallery.run(8)
    assert gallery.view["receiving"] is True and gallery.radio.driver.picture is None
    put(gallery, 0, picture(3, lines=100, whole=False, code=99))
    gallery.run(60)
    one, = gallery.view["pictures"]
    assert gallery.view["receiving"] is False and (one["lines"], one["whole"], one["mode"]) == (100, False, "PD90")
    put(gallery, 1, picture(4, lines=0xFFFF))  # and one that never ends, because the radio was switched off
    gallery.run(talk.PICTURE_LONGEST_S + 20)
    assert gallery.view["receiving"] is False


def test_a_picture_that_changes_while_it_is_read_is_not_mixed(gallery, tmp_path):
    put(gallery, 0, picture(1))
    gallery.run(10)
    assert 0 < len(gallery.radio.driver.got) < 640 * 256
    put(gallery, 0, picture(2))
    gallery.run(170)
    assert len(gallery.view["pictures"]) == 1 and (tmp_path / "1").read_bytes()[:2] == b"\x02\x00"


def test_a_radio_that_writes_or_has_no_pictures_is_not_pressed(gallery, program, talk):
    put(gallery, 0, picture(1))
    gallery.run(6)
    gallery.pretend.writes, before = True, len(gallery.pretend.heard)
    gallery.run(10)
    assert sum(kind == 0x61 for kind, _ in gallery.pretend.heard[before:]) <= 12
    gallery.pretend.writes = False
    gallery.run(90)
    assert len(gallery.view["pictures"]) == 1
    old = Table(program, talk)
    old.run(60)
    assert sum(kind == 0x61 for kind, _ in old.pretend.heard) == 1 and old.view["state"] == "ready" and old.view["pictures"] == []


@pytest.mark.parametrize("wrong", [{"lines": 0}, {"lines": 257}, {"lines": 60000}, {"kind": 2}, {"width": 640}])
def test_a_strange_head_is_no_picture(gallery, wrong):
    put(gallery, 0, picture(1, **wrong))
    put(gallery, 1, random.Random(3).randbytes(0x29000))
    gallery.run(20)
    assert gallery.view["pictures"] == [] and gallery.radio.driver.picture is None and gallery.view["state"] == "ready"


def test_a_deleted_picture_does_not_come_back(gallery, program, tmp_path):
    put(gallery, 0, picture(1, lines=8))
    gallery.run(10)
    for wrong in (None, "1", 0, 2, True, [1]):
        gallery.radio.wish({"do": "picture-delete", "id": wrong}, gallery.now)
    assert len(gallery.view["pictures"]) == 1
    gallery.radio.wish({"do": "picture-delete", "id": 1}, gallery.now)
    assert gallery.view["pictures"] == [] and [file.name for file in tmp_path.iterdir()] == ["list.json"]
    gallery.radio.album, gallery.radio.tried = program.pictures.Album(tmp_path), set()
    gallery.run(20)
    assert gallery.view["pictures"] == []


def test_the_album_keeps_the_last_pictures_and_trusts_no_file(program, tmp_path):
    album = program.pictures.Album(tmp_path)
    one = {"mode": "PD90", "lines": 1, "whole": True, "frequency": 0, "at": 0}
    for n in range(program.pictures.KEPT + 5):
        assert album.add({**one, "key": str(n)}, bytes(640), 1_800_000_000.5)
    assert not album.add({**one, "key": "short"}, bytes(639), 1.0) and not album.add({**one, "key": "24"}, bytes(640), 1.0)
    assert [p["id"] for p in album.view()] == list(range(25, 5, -1)) and album.view()[0]["at"] == 1_800_000_000
    assert sorted(file.name for file in tmp_path.iterdir()) == sorted(["list.json", *map(str, range(6, 26))])
    for text in ("", "[]", '{"pictures": [{"id": "../x"}], "gone": [], "last": 1}', '{"pictures": 5, "gone": 1, "last": null}'):
        (tmp_path / "list.json").write_text(text)
        assert program.pictures.Album(tmp_path).view() == []
    nowhere = program.pictures.Album(tmp_path / "missing")
    assert nowhere.add({**one, "key": "1"}, bytes(640), 1.0) is False and nowhere.view() == []


def test_a_picture_on_a_full_card_is_not_lost(program, tmp_path, monkeypatch):
    album, one, real = program.pictures.Album(tmp_path), {"mode": "PD90", "lines": 1, "whole": True, "frequency": 0, "at": 0}, program.pictures.json.dumps

    def full(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(program.pictures.json, "dumps", full)
    assert album.add({**one, "key": "1"}, bytes(640), 1.0)
    album.again()
    assert not (tmp_path / "list.json").exists()
    monkeypatch.setattr(program.pictures.json, "dumps", real)
    album.again()
    assert [p["id"] for p in program.pictures.Album(tmp_path).view()] == [1]


# ACARS

ACARS = 0x39


def asked(table):
    return [payload for kind, payload in table.pretend.heard if kind == ACARS]


def test_acars_is_not_asked_until_the_owner_wants_it(program, talk):
    table = Table(program, talk)
    table.run(30)
    assert asked(table) == [] and table.view["acars"] is None
    table.radio.experiment(True)
    table.run(10)
    assert len(table.view["acars"]["messages"]) == len(AIR)
    table.radio.experiment(False)
    assert table.view["acars"] is None and table.radio.driver.air is None, "gone at once"
    before = len(asked(table))
    table.run(30)
    assert len(asked(table)) == before
    assert "GATE" not in json.dumps(table.view)


def test_acars_messages_are_clean_and_whole(table):
    table.pretend.air.insert(0, air_message("H1", "\x1bD-<b>", "\x00\x07ZZ1", "ONE\r\n\x1b[31mTWO\x00\x7f<img>", 5))
    table.radio.experiment(True)
    table.run(10)
    air = table.view["acars"]
    assert air["listens"] is True and air["frequency"] == 131_550_000 and air["old"] is False
    strange, first, answer, test, long, data, broken, ground = air["messages"]
    assert strange["lines"] == ["ONE", "[31mTWO <img>"] and strange["craft"] == "D-<b>" and strange["flight"] == "ZZ1"
    assert (first["craft"], first["flight"], first["lines"], first["ground"]) == ("D-ZZZZ", "ZZ0123", ["REQ GATE INFO", "ETA 1840 FUEL 042"], False) and 20 <= first["ageS"] <= 32
    assert answer["ground"] and test["lines"] == [] and test["times"] == 3 and data["data"] and broken["broken"] and ground["craft"] == ""
    assert long["lines"][0].startswith("EXAMPLE") and len(long["lines"][0]) == 220
    assert len(table.radio.driver.air["messages"][4]["text"]) == 483, "in three pieces"


def test_acars_is_read_again_only_when_the_list_has_changed(table):
    table.radio.experiment(True)
    table.run(10)
    before = len(asked(table))
    table.run(9)
    assert set(asked(table)[before:]) == {b""}
    table.pretend.air.insert(0, air_message("H1", "D-ZZZA", "ZZ0001", "NEW ONE", 1))
    table.pretend.air_version += 1
    table.run(6)
    assert table.view["acars"]["messages"][0]["lines"] == ["NEW ONE"] and len(table.view["acars"]["messages"]) == len(AIR) + 1
    table.pretend.air, table.pretend.listens = [], False  # cleared, and closed on the radio
    table.pretend.air_version += 1
    table.run(6)
    assert table.view["acars"] == {"old": False, "listens": False, "frequency": 131_550_000, "messages": []}


def test_a_list_that_changes_while_it_is_read_is_not_mixed(table):
    table.radio.experiment(True)
    answer, count = table.pretend.answer, []

    def one_more(kind, payload):
        if kind == ACARS and payload[:1] == b"\x02" and not count:
            count.append(1)
            table.pretend.air.insert(0, air_message("H1", "D-ZZZA", "ZZ0001", "NEW ONE", 1))
            table.pretend.air_version += 1
        return answer(kind, payload)
    table.pretend.answer = one_more
    table.run(12)
    flights = [m["flight"] for m in table.view["acars"]["messages"]]
    assert flights == ["ZZ0001", *(flight for _, _, flight, *_ in AIR)]


def test_an_older_firmware_without_acars(table):
    table.pretend.air = None
    table.radio.experiment(True)
    table.run(30)
    assert len(asked(table)) == 1 and table.view["acars"] == {"old": True, "listens": False, "frequency": None, "messages": []} and table.view["state"] == "ready"


def test_broken_acars_answers_do_no_harm(table):
    dice = random.Random(9)
    table.radio.experiment(True)
    answer = table.pretend.answer
    table.pretend.answer = lambda kind, payload: (0, dice.randbytes(dice.randrange(240))) if kind == ACARS else answer(kind, payload)
    table.run(120)
    assert table.view["state"] == "ready"
    json.dumps(table.view, allow_nan=False)


def test_only_yes_in_the_file_switches_acars_on(program, tmp_path):
    program.TRIAL = tmp_path / "experimental.json"
    assert program.wants_acars() is False
    for text, wanted in (('{"acars": true}', True), ('{"acars": 1}', False), ('{"acars": false}', False), ("[]", False), ("", False), ("null", False)):
        program.TRIAL.write_text(text)
        assert program.wants_acars() is wanted


# What receiver C is used for

WRITE = 0x11


def used(table, name, look=True, **more):
    """Somebody opens the page and chooses. What was written."""
    if look:
        table.wish(do="uses", receiver=C)
    table.wish(do="use", receiver=C, use=name, **more)
    table.run(2)
    written, table.pretend.written = table.pretend.written, []
    return written


def test_what_a_receiver_is_used_for(table):
    assert table.view["uses"] is None
    table.wish(do="uses", receiver=C)
    assert table.view["uses"] == {"now": "APRS", "pager": 438025000, "sends": ["Beacons with your position, every 10 min", "A receipt for each message to you"],
                                  "off": ["digipeater", "automatic reply"], "power": "low"}
    assert "Do not say" not in json.dumps(table.view)
    for name, more in (("Pager", {}), ("Channel", {}), ("APRS", {"sure": True})):
        assert used(table, name, **more) == [settings(name)] and table.view["message"] == ""
        table.wish(do="uses", receiver=C)
        assert table.view["uses"]["now"] == name


def paged_on(whole, frequency):
    new = bytearray(whole)
    struct.pack_into("<I", new, 377, frequency // 10)
    return bytes(new)


def test_the_frequency_of_the_pager(table):
    assert [frequency for frequency, _ in table.view["can"]["use"]["pager"]] == [438025000, 439987500]
    table.pretend.settings = paged_on(settings("Pager"), 148000000)  # somebody has set it on the radio
    assert table.view["can"]["use"]["pagerFrom"] == [[430000000, 433050000], [434790000, 440000000]]
    for frequency in (439987500, 432125000, 430000000, 440000000, 433050000, 434790000, 438025000):
        assert used(table, "Pager", pager=frequency) == [paged_on(settings("Pager"), frequency)] and table.view["message"] == ""
        table.wish(do="uses", receiver=C)
        assert (table.view["uses"]["now"], table.view["uses"]["pager"]) == ("Pager", frequency)
    table.pretend.settings = paged_on(settings("Pager"), 148000000)
    assert used(table, "Channel") == [paged_on(settings("Channel"), 148000000)], "any other change leaves it alone"


def test_the_pager_takes_no_other_frequency(table, talk, capsys):
    for wrong in (148000000, 429999990, 440000010, 433050010, 433920000, 434789990, 438025000.0, True, "438025000", [438025000], 0, -1, {}):
        assert used(table, "Pager", pager=wrong) == [], wrong
    for name in ("Channel", "APRS"):
        assert used(table, name, pager=438025000, sure=True) == []
    table.wish(do="uses", receiver=C)
    before, hellos = table.pretend.settings, table.pretend.heard.count(talk.hello())
    table.radio.driver.use("Pager", table.now, 148000000)  # past the check of radio.py: the list of the driver stops it
    table.run(3)
    assert table.pretend.written == [] and table.pretend.settings == before, "the radio takes its settings only with the last part"
    assert table.pretend.heard.count(talk.hello()) == hellos + 1 and table.view["state"] == "ready" and not talk.CHANGING, "the connection begins again"
    assert capsys.readouterr().err == "radio: Refused\n", "only the kind of the fault"


def test_a_radio_that_keeps_the_frequency_of_its_pager_is_noticed(table):
    before, right = settings("Pager"), table.pretend.answer
    table.pretend.settings = before

    def answer(kind, payload):
        found = right(kind, payload)
        table.pretend.settings = before
        return found

    table.pretend.answer = answer
    assert len(used(table, "Pager", pager=439987500)) == 1
    assert "has not taken this" in table.view["message"]


@pytest.mark.parametrize("before", ["KISS", "Tracker"])
def test_what_somebody_has_chosen_on_the_radio(table, before):
    table.pretend.settings = settings(before)
    table.wish(do="uses", receiver=C)
    assert table.view["uses"]["now"] == before
    assert used(table, "Channel") == [settings("Channel")]


def test_what_the_radio_sends_in_aprs(talk):
    def told(**what):
        found = talk.read_sends(struct.pack("<H", 129) + aprs_settings(**what)[:73])
        return found["sends"], found["off"], found["power"]

    receipt = "A receipt for each message to you"
    for quiet in (0, 1, 0x85):  # off, by hand, paused
        assert told(beacon=quiet) == ([receipt], ["beacons", "digipeater", "automatic reply"], "low")
    assert told(beacon=9, power=2)[::2] == (["Beacons with your position, every 60 min", receipt], "high")
    assert "more often while you move" in told(beacon=17)[0][0] and "more often while you move" in told(beacon=99)[0][0]
    assert told(beacon=0, digipeater=3, voice=1, reply=1)[:2] == ([receipt, "Your position each time you have talked", "Digipeater, it repeats what others send", "Automatic reply to messages"], ["beacons"])


def test_aprs_needs_a_yes_to_what_the_page_has_shown(table):
    table.pretend.settings = settings("Pager")
    for wrong in ({"sure": True, "behind_pin": False}, {"sure": True, "behind_pin": 1}, {}, {"sure": False}, {"sure": 1}, {"sure": "yes"}):
        assert used(table, "APRS", **wrong) == []
    assert used(table, "APRS", look=False, sure=True) != []
    table.pretend.settings = settings("Pager")
    assert used(table, "APRS", look=False, sure=True) == [] and "not told yet" in table.view["message"]  # asked for without a look at the page
    table.wish(do="uses", receiver=C)
    table.pretend.aprs_settings = aprs_settings(digipeater=1)  # changed on the radio while the question was open
    assert used(table, "APRS", look=False, sure=True) == [] and "have changed" in table.view["message"]
    assert used(table, "APRS", sure=True) == [settings("APRS")]


def test_strange_uses_do_nothing(program, talk, table):
    table.wish(do="uses", receiver=C)
    for asked in ({"use": "KISS"}, {"use": "Tracker", "sure": True}, {"use": None}, {"use": ["Pager"]}, {"use": "Pager", "receiver": A}, {"use": "Pager", "receiver": True}):
        table.wish(**{"do": "use", "receiver": C, **asked})
    assert WRITE not in {kind for kind, _ in table.pretend.heard}
    only = Table(program, talk, tune=False)
    only.wish(do="uses", receiver=C)
    assert used(only, "Pager") == [] and only.view["uses"] is None


@pytest.mark.parametrize("status", ["st scr=Home keyed=A xb=0", "st scr=Home keyed=- xb=1", "st scr=Menu keyed=- xb=0"])
def test_a_busy_radio_keeps_its_use(table, status):
    table.pretend.status = status
    assert used(table, "Pager") == [] and table.view["message"]


def test_another_firmware_has_other_settings(program, talk):
    table = Table(program, talk, connect=False)
    right = table.pretend.answer
    table.pretend.answer = lambda kind, payload: (0, bytes([1, 240, 1, 7]) + b"v0.9.19" + bytes(11)) if kind == 0x01 else right(kind, payload)
    table.run(3)
    table.tell({"radio": radio(), C: slot(30)})
    assert "use" not in table.view["can"] and used(table, "Pager") == [] and {WRITE, 0x35} & {kind for kind, _ in table.pretend.heard} == set()


@pytest.mark.parametrize("change", [lambda whole: whole[:-1], lambda whole: whole + b"x", lambda whole: whole[:375] + b"\x02" + whole[376:]], ids=["short", "long", "strange"])
def test_unknown_settings_are_left_alone(table, change):
    table.wish(do="uses", receiver=C)
    table.pretend.settings = change(settings("APRS"))
    assert used(table, "Pager", look=False) == [] and "nothing was changed" in table.view["message"]


def test_a_setting_that_changes_meanwhile_stays(table):
    table.wish(do="uses", receiver=C)
    new = bytearray(settings("APRS"))
    new[10] ^= 1
    table.pretend.settings = bytes(new)
    new[304], new[376] = 0, 1
    assert used(table, "Pager", look=False) == [bytes(new)]


@pytest.mark.parametrize("part", [0, 200, 400])
@pytest.mark.parametrize("fault, why", [((7, b""), "busy"), ((9, b"Not now"), "Not now"), ((3, b""), "refused"), (None, "did not answer")])
def test_a_change_that_stops_half_way(talk, table, part, fault, why):
    right = table.pretend.answer
    count = []

    def answer(kind, payload):
        if kind == WRITE and struct.unpack("<H", payload[3:5])[0] == part:
            count.append(1)
            table.pretend.silent = "once" if fault is None else ""
            return fault or (0, b"")
        return right(kind, payload)

    table.pretend.answer = answer
    pack = table.pretend.pack
    table.pretend.pack = lambda *what: b"" if table.pretend.silent else pack(*what)
    table.wish(do="uses", receiver=C)
    table.wish(do="use", receiver=C, use="Pager")
    table.run(3)
    table.pretend.silent = False
    assert why in table.view["message"] and len(count) == 1 and table.pretend.written == []
    assert not talk.CHANGING and table.view["uses"] is None
    table.pretend.answer = right
    table.run(2)  # what it was asked while it was silent
    assert used(table, "Pager") == [settings("Pager")]


def test_a_radio_that_keeps_its_use_is_noticed(table):
    """It says yes to the writing, and is still what it was."""
    before, right = table.pretend.settings, table.pretend.answer

    def answer(kind, payload):
        found = right(kind, payload)
        table.pretend.settings = before
        return found

    table.pretend.answer = answer
    assert used(table, "Pager") == [settings("Pager")]
    assert "has not taken this" in table.view["message"]


@pytest.mark.parametrize("at", [0, 199, 200, 374, 377, 481])
def test_another_byte_that_the_radio_has_changed_is_noticed(talk, table, at):
    right = table.pretend.answer

    def answer(kind, payload):
        found = right(kind, payload)
        if kind == WRITE and table.pretend.written:
            table.pretend.settings = bytes(byte ^ (i == at) for i, byte in enumerate(table.pretend.settings))
        return found

    table.pretend.answer = answer
    assert used(table, "Pager") == [settings("Pager")]
    assert "is different now, too (1 bytes)" in table.view["message"] and not talk.CHANGING


def test_a_radio_that_does_not_tell_what_it_has_kept(talk, table):
    right = table.pretend.answer
    table.pretend.answer = lambda kind, payload: (3, b"") if kind == 0x10 and table.pretend.written else right(kind, payload)
    assert used(table, "Pager") == [settings("Pager")]
    assert "does not say what it has kept" in table.view["message"] and not talk.CHANGING


def test_a_station_that_only_shows_changes_no_use_and_no_mode(program, talk):
    table = Table(program, talk, tune=False)
    assert [table.wish(receiver=C, **wish) for wish in ({"do": "uses"}, {"do": "use", "use": "APRS", "sure": True}, {"do": "mode", "mode": "AM"})] == [[], [], []]
    assert used(table, "APRS", sure=True) == []


def test_only_what_the_radio_has_told_can_be_written(program, talk):
    """The list itself holds the settings against what the radio has said, whatever a driver does."""
    sent = []
    desk = program.Desk(talk, sent.append)
    whole = settings("Pager")

    def part(at, record=whole, what=1, index=0, length=482, size=200):
        return struct.pack("<BHHH", what, index, at, length) + record[at:at + size]

    def goes(payload):
        try:
            desk.send(WRITE, payload, 1)
        except program.Refused:
            return False
        return True

    assert not any(goes(part(at)) for at in (0, 200, 400))
    talk.CHANGING[:] = whole
    for name in ("Pager", "APRS", "Channel"):
        assert all(goes(part(at, settings(name))) for at in (0, 200, 400))
    for name, at in (("KISS", 200), ("Tracker", 400)):
        assert not goes(part(at, settings(name)))
    both = bytearray(whole)
    both[304] = 1
    assert not goes(part(200, bytes(both)))
    assert all(goes(part(200, paged_on(settings("Pager"), frequency))) for frequency in (438025000, 439987500, 432125000))
    assert not any(goes(part(200, paged_on(settings("Pager"), frequency))) for frequency in (148000000, 433920000, 440000010, 429999990, 0))
    for i in range(482):
        other = bytearray(whole)
        other[i] ^= 2
        frequency = struct.unpack_from("<I", other, 377)[0] * 10
        ours = i in range(377, 381) and (430000000 <= frequency <= 433050000 or 434790000 <= frequency <= 440000000)
        assert goes(part(i // 200 * 200, bytes(other))) is ours, i
    for wrong in (part(0, what=5), part(0, what=14), part(0, index=1), part(0, length=481), part(100), part(0, size=199), part(0, size=0), part(400) + b"\0", part(600), b"", b"\1", part(0)[:7]):
        assert not goes(wrong)
    talk.CHANGING.clear()
    assert not goes(part(0))


def test_a_busy_radio_is_asked_for_its_stations_again(table):
    right = table.pretend.answer
    table.pretend.answer = lambda kind, payload: (7, b"") if kind == 0x52 else right(kind, payload)
    table.run(25)
    table.pretend.answer = right
    table.pretend.stations.insert(0, station("N0CALL-1", "/>", 0))
    table.run(25)
    assert table.view["aprs"]["stations"][0]["name"] == "N0CALL-1"


def test_a_busy_radio_is_asked_for_its_channels_again(program, talk):
    """One `busy` counted as the end of the list, so channels were missing until the next connection."""
    table, busy = Table(program, talk, connect=False), []
    right = table.pretend.answer

    def answer(kind, payload):
        if kind == talk.READ_MANY and busy.count(payload[:1]) < 2:
            busy.append(payload[:1])
            return 7, b""
        return right(kind, payload)
    table.pretend.answer = answer
    table.run(1.5)
    assert not table.view["complete"]
    table.run(6)
    assert table.view["complete"] and [zone[1] for zone in table.view["zones"]] == ["Repeaters", "Simplex", "Air", "Marine", "No zone"] and len(busy) == 6


# The squelch. Its level can be reached only with two keys of the radio

SIDE1_DOWN, SIDE1_UP = b"\0\1", b"\0\0"


def knob(steps):
    return struct.pack("<Bb", 0x81, steps)


def at_squelch(table, receiver=A, seconds=3, **more):
    """The page is open. It says so every 2 seconds."""
    for _ in range(max(1, seconds // 2)):
        table.wish(do="squelch", receiver=receiver, on=True, **more)
        table.run(1)
        more = {}
    return table.view["squelch"]


def test_only_side1_and_the_knob_can_be_pressed(program, talk):
    """Every key with everything that can follow it. The transmit key is 0x80, and the knob would tune the radio while SIDE1 is not held."""
    sent = []
    desk = program.Desk(talk, sent.append)

    def goes(payload):
        try:
            desk.send(KEY, payload, 1)
        except program.Refused:
            return False
        return True

    every = [b"", *(bytes([key]) for key in range(256)), *(bytes([key, action]) for key in range(256) for action in range(256)),
             *(bytes([key, action, more]) for key in (0, 0x80, 0x81) for action in range(4) for more in (0, 1, 2, 255))]
    assert {p for p in every if goes(p)} == {SIDE1_DOWN, SIDE1_UP}
    talk.HELD.add(SIDE1_DOWN)
    assert {p for p in every if goes(p)} == {SIDE1_DOWN, SIDE1_UP, *(knob(n) for n in range(-9, 10) if n)}
    desk.connect()
    assert not goes(knob(1)), "a new connection holds nothing"
    for wrong in (bytes([3, 64]), bytes([0, 65]), bytes([0, 64, 0]), bytes([0, 128])):
        with pytest.raises(program.Refused):
            desk.send(talk.SLOT, wrong, 1)


MENU, RIGHT, BACK, ZERO, TWO, THREE, SIX, SEVEN, EIGHT = (bytes(key) for key in ((6, 2), (5, 2), (9, 3), (17, 2), (11, 2), (12, 2), (16, 2), (18, 2), (19, 2)))
TO_GPS, TO_ACARS, TO_SSTV = [MENU, ZERO, SIX, TWO], [MENU, ZERO, THREE, EIGHT], [MENU, ZERO, THREE, SEVEN]


def test_each_key_only_on_its_own_page(program, talk):
    """Every key with everything that can follow it, on every page. Never the transmit key 0x80, # (21) or * (13)."""
    desk = program.Desk(talk, lambda data: None)
    every = [b"", *(bytes([key]) for key in range(256)), *(bytes([key, action]) for key in range(256) for action in range(256)), bytes([6, 2, 0]), bytes([0x80, 1, 0]), bytes([0x80, 1, 255])]
    right = {"Home": {MENU}, "Quick": {ZERO}, "More": {THREE, SIX}, "GPS menu": {TWO}, "Tools": {SEVEN, EIGHT}, "GPS": {RIGHT, BACK}, "Sky": {BACK}, "ACARS": {BACK}, "SSTV": {BACK}}
    assert set(talk.PRESSES) == set(right) == set(talk.TITLES.values())
    for page in (*right, "Another page"):
        talk.SHOWS[:] = [page]
        assert {p for p in every if talk.ALLOWED[KEY](p)} == right.get(page, set())
        talk.HELD.add(SIDE1_DOWN)
        assert not any(talk.ALLOWED[KEY](p) for p in right.get(page, ())), "not while SIDE1 is held"
        talk.HELD.clear()
    desk.connect()
    assert talk.SHOWS == []
    with pytest.raises(program.Refused):
        desk.send(KEY, MENU, 1)


def opened(table, page, receiver=A, seconds=4):
    table.pretend.keys.clear()
    table.wish(do="open", page=page, receiver=receiver)
    table.said = table.view["message"]
    for _ in range(seconds):
        table.run(1)
        table.said = table.view["message"] or table.said
    assert "Do not" not in json.dumps(table.view)
    return table.view["page"], table.pretend.keys


def test_pages_of_the_radio_open_and_close(table, talk):
    table.radio.experiment(True)
    table.pretend.listens = False
    assert opened(table, "GPS") == ("GPS", TO_GPS) and table.radio.driver.detail
    assert opened(table, "Sky") == ("Sky", [RIGHT]) and table.radio.driver.sky
    assert opened(table, "ACARS") == ("ACARS", [BACK, *TO_ACARS]) and table.view["acars"]["listens"]
    assert opened(table, "SSTV") == ("SSTV", [BACK, *TO_SSTV]) and not table.view["acars"]["listens"]
    assert opened(table, "Home") == (None, [BACK]) and table.pretend.screen is None
    assert opened(table, "Home") == (None, []) and table.view["message"] == "" and not table.view["opening"]
    assert talk.SHOWS == []


@pytest.mark.parametrize("mode, hint", [("strip", '"#" "Pause"'), ("strip", '"#" "Scope"'), ("off", '"#" "Scope"'), ("off", '"#" "Pause"'), ("fm", ""), ("fm", '"#" "Pause"')])
def test_a_first_page_with_a_small_spectrum_or_a_broadcast_station(table, mode, hint):
    """The layout "Single + scope" of the radio, or a receiver on a broadcast station. The station took both for something else and pressed nothing.

    The hint is another one while a receiver hears something, too."""
    table.pretend.mode, table.pretend.hint = mode, hint
    assert opened(table, "GPS") == ("GPS", TO_GPS) and opened(table, "Home") == (None, [BACK])
    assert at_squelch(table)["level"] == 4


@pytest.mark.parametrize("hint", ['"OK" "Heard" "#" "Pause"', '"#" "Pause" "OK" "Heard"', '"OK" "Send" "#" "Scope"', '"#" "Scope" "OK" "Send"', '"OK" "Quick" "OK" "Send"', '"#" "Clear"', '"Pause" "#"'])
def test_no_key_where_ok_means_something_else(table, hint):
    """What the radio says about OK counts more than what it says about #."""
    table.pretend.mode, table.pretend.hint = "strip", hint
    assert opened(table, "GPS", seconds=9) == (None, []) and "over its first page (hints)" in table.view["message"]


def test_the_name_of_what_is_in_the_way(table, talk):
    """What the radio reports comes from outside, so only short words of small letters are shown."""
    table.pretend.over = "alert text=1\n"
    assert opened(table, "GPS", seconds=9) == (None, []) and "over its first page (alert)" in table.view["message"]
    assert talk.named({"<b>", "A b", "x" * 13, ""}) == "something new" and talk.named({"new", "alert"}) == "alert, new"


@pytest.mark.parametrize("mode", ["scope", "tone", "counter", "hf", "xb", "sat", "acars", "new"])
def test_a_first_page_that_does_something_else_gets_no_key(table, mode):
    table.pretend.mode = mode
    assert opened(table, "GPS") == (None, []) and f"busy with something else ({mode})" in table.view["message"]
    assert at_squelch(table)["level"] is None and set(table.pretend.keys) <= {SIDE1_UP}


def test_a_page_that_somebody_opens_at_the_radio_can_be_left_from_here(table):
    for page in ("GPS", "Sky", "ACARS", "SSTV"):
        table.pretend.screen = page
        table.run(7)
        assert table.view["page"] == page if page != "Sky" else table.view["page"] in ("GPS", "Sky")
        assert opened(table, "Home") == (None, [BACK])


def test_whether_the_transmitter_is_held_at_zero(table):
    """A test with a real radio looks at that before it presses a key."""
    for flags, dry, sends in ((0, False, False), (2, True, False), (3, True, True), (1, False, True), (4 | 8 | 16, False, False)):
        table.tell({"radio": radio(flags=flags)})
        assert table.view["radio"]["dry"] is dry and table.view["radio"]["sends"] is sends


def lines(table):
    return [payload for kind, payload in table.pretend.heard if kind == CMD]


def test_dry_tx_goes_on(table):
    table.run(120)
    assert lines(table) == [] and table.view["radio"]["dry"] is False, "never by itself"
    for on in (False, None, 1, "On"):
        table.wish(do="dry", receiver=A, on=on)
    assert lines(table) == [], "there is no wish to switch it off"
    table.wish(do="dry", receiver=A, on=True)
    assert lines(table) == [b"set 0 8 8 5 On"] and table.pretend.dry and table.pretend.keys == []
    assert table.view["radio"]["dry"] is False, "only the state of the radio says that it is on"
    table.tell({"radio": radio(flags=2)})
    table.run(10)
    assert table.view["radio"]["dry"] is True and table.view["message"] == ""
    table.wish(do="dry", receiver=A, on=True)
    assert len(lines(table)) == 1, "it is on already"
    table.tell({"radio": radio()})  # somebody has switched it off on the radio
    table.run(120)
    assert len(lines(table)) == 1 and table.view["radio"]["dry"] is False and table.view["message"] == "", "the station does not switch it on again"


def test_dry_tx_that_does_not_go_on(table):
    table.wish(do="dry", receiver=A, on=True)
    table.run(5)
    assert "does not say that Dry TX is on" in table.view["message"]
    answer = table.pretend.answer
    for status, words in ((7, "busy"), (9, "Menu 0 8 8 5"), (2, "Menu 0 8 8 5")):  # BUSY, a firmware with other lines, one that does not know the request
        table.pretend.answer = lambda kind, payload, status=status: (status, b"Line commands: not in this build.") if kind == CMD else answer(kind, payload)
        table.wish(do="dry", receiver=A, on=True)
        assert words in table.view["message"]
        table.run(8)
        assert table.view["message"] == ""


def test_dry_tx_waits_for_the_radio(table, program, talk):
    table.tell({"radio": radio(sends=True)})
    table.wish(do="dry", receiver=A, on=True)
    assert lines(table) == [] and "transmitting" in table.view["message"]
    only = Table(program, talk, tune=False)
    only.wish(do="dry", receiver=A, on=True)
    assert lines(only) == [], "with Only show, the station changes nothing"


def test_dry_tx_lets_go_of_the_squelch_first(table):
    table.wish(do="squelch", receiver=A, on=True)
    table.run(1)
    assert table.pretend.held
    table.wish(do="dry", receiver=A, on=True)
    table.run(2)
    assert not table.pretend.held and lines(table) == [b"set 0 8 8 5 On"]


def test_the_receiver_for_the_pictures(table):
    assert opened(table, "SSTV", B) == ("SSTV", TO_SSTV) and table.pretend.active == B
    table.tell({"radio": radio(active=B)})
    opened(table, "Home")
    assert table.pretend.active == A, "the one from before is the active one again"
    opened(table, "GPS", B)
    assert table.pretend.active == A


def test_not_with_the_receiver_that_aprs_holds(table):
    """MENU would open the list of the stations there."""
    pretend = table.pretend
    pretend.active, pretend.mode_c = C, "APRS"
    table.tell({"radio": radio(active=C), C: slot(None, 14480000, flags=16)})
    for page, keys in (("GPS", TO_GPS), ("SSTV", TO_SSTV)):
        assert opened(table, page, C) == (page, keys) and pretend.active == A
        assert opened(table, "Home") == (None, [BACK]) and pretend.active == C
    table.tell({A: slot(0, flags=128), B: slot(11, flags=128)})
    assert opened(table, "GPS") == (None, []) and "Switch A or B on" in table.view["message"]


@pytest.mark.parametrize("change,why", [({"state": "locked=1"}, "locked"), ({"keyed": "A"}, "transmitting"), ({"status": "st scr=Home act=A keyed=A xb=0"}, "transmitting"),
                                        ({"status": "st scr=Home act=A keyed=- xb=1"}, "repeater"),
                                        ({"screen": "More"}, "another page"), ({"screen": "Heard"}, "another page"), ({"mode_c": "APRS", "active": 2}, ""),
                                        ({"over": 'popup "Keypad locked"\n'}, "over its first page")])
def test_no_key_for_a_radio_that_is_busy(table, change, why):
    for name, value in change.items():
        setattr(table.pretend, name, value)
    if "mode_c" in change:  # the station does not know yet that C is held, so only the hint of the radio tells
        table.pretend.answer = lambda kind, payload, answer=table.pretend.answer: (0, payload[:1] + bytes(18)) if kind == 0x16 and len(payload) == 2 else answer(kind, payload)
        why = "over its first page"
    assert opened(table, "ACARS")[1] == [], "ACARS is not switched on"
    assert opened(table, "GPS", seconds=9)[1] == [] and why in table.said and not table.view["opening"]


@pytest.mark.parametrize("at", range(4))
@pytest.mark.parametrize("instead", ["SSTV", "Heard", "Home"])
def test_a_key_at_the_radio_ends_the_way(table, at, instead):
    """Somebody presses a key just before ours arrives. After that, none follows."""
    pretend = table.pretend

    def meddle(payload):
        if len(pretend.keys) == at:
            pretend.screen = None if instead == "Home" else instead
            pretend.active, pretend.mode_c = (C, "APRS") if instead == "Home" else (A, "")
    pretend.before_key = meddle
    _, keys = opened(table, "GPS", seconds=9)
    assert keys == TO_GPS[:at + 1] and ("another page" in table.said or instead == "Home") and not table.view["opening"]


@pytest.mark.parametrize("fault", [7, 9, None, "nothing"])
@pytest.mark.parametrize("at", range(4))
def test_a_key_for_a_page_that_gets_lost(table, fault, at):
    answer, pretend = table.pretend.answer, table.pretend

    def odd(kind, payload):
        pretend.silent = ""
        if kind == KEY and len(pretend.keys) == at:
            pretend.keys.append(payload)
            pretend.silent = "once" if fault is None else ""
            return 0 if fault == "nothing" else fault or 0, b""
        return answer(kind, payload)
    pretend.answer = odd
    _, keys = opened(table, "GPS", seconds=9)
    assert keys == TO_GPS[:at + 1], "no key is sent twice"
    assert table.said
    assert not table.view["opening"] and table.view["state"] == "ready"


def test_an_old_answer_of_the_radio_counts_for_nothing(table):
    """The rest of its text took 2 seconds. Meanwhile somebody could have gone on."""
    answer, pretend, lost = table.pretend.answer, table.pretend, []

    def slow(kind, payload):
        back = answer(kind, payload)
        pretend.silent = ""
        if (kind, payload) == (0x33, b"\0") and not lost:
            lost.append(table.now)
            pretend.silent = "once"
        return back
    pretend.answer = slow
    pretend.before_key = lambda payload: pretend.keys or lost.append(len([one for one in pretend.heard if one == (0x33, b"\0")]))
    assert opened(table, "GPS", seconds=6) == ("GPS", TO_GPS) and lost[1] >= 3, "asked again before the first key"


def test_other_wishes_meanwhile(table):
    table.pretend.before_key = lambda payload: table.radio.wish({"do": "step", "receiver": B, "by": 1}, table.now)
    before = len(table.pretend.heard)
    assert opened(table, "GPS") == ("GPS", TO_GPS)
    assert not [one for one in table.pretend.heard[before:] if one[0] == 0x35]
    table.pretend.before_key = lambda payload: None
    at_squelch(table)
    assert SIDE1_DOWN not in table.pretend.keys and "another page" in table.view["squelch"]["why"]
    table.wish(do="squelch", receiver=A, on=False)
    opened(table, "Home")
    at_squelch(table)
    assert opened(table, "GPS") == ("GPS", [SIDE1_UP, *TO_GPS]), "SIDE1 is let go first"


@pytest.mark.parametrize("page", ["ACARS", "More", "Quick", "", None, 1, [], ["GPS"], {}, True])
def test_strange_wishes_about_pages(table, page):
    assert opened(table, page) == (None, []) and table.view["message"] == ""


def test_who_may_not_open_pages(program, talk):
    only = Table(program, talk, tune=False)
    assert opened(only, "GPS") == (None, [])
    old = Table(program, talk, connect=False)
    answer = old.pretend.answer
    old.pretend.answer = lambda kind, payload: (0, answer(kind, payload)[1].replace(b"0.9.18", b"0.9.17")) if kind == 1 else answer(kind, payload)
    old.run(3)
    old.tell({"radio": radio(), A: slot(0)})
    assert "opens" not in old.view["can"] and opened(old, "GPS") == (None, [])


def test_the_level_and_the_noise(table):
    pretend = table.pretend
    assert table.view["squelch"] is None and pretend.keys == []
    assert at_squelch(table) == {"receiver": A, "why": "", "sure": True, "stored": False, "level": 4, "open": False, "signal": "S1", "noise": -121}
    assert pretend.keys == [SIDE1_DOWN, knob(1), knob(-1)] and pretend.level == [4, 4, 2], "opened with one step, which is taken back"
    assert "Do not say" not in json.dumps(table.view)
    for level in (7, 0, 9):
        assert at_squelch(table, level=level)["level"] == level == pretend.level[0]
    pretend.noise = -97
    assert at_squelch(table)["noise"] == -97
    table.wish(do="squelch", receiver=A, on=False)
    assert pretend.keys[-1] == SIDE1_UP and not pretend.held and table.view["squelch"] is None and pretend.level == [9, 4, 2]


def test_the_active_receiver_is_the_old_one_afterwards(table):
    assert at_squelch(table, C, level=None)["level"] == 2 and table.pretend.active == C
    table.tell({"radio": radio(active=C)})
    at_squelch(table, C, level=3)
    table.wish(do="squelch", receiver=C, on=False)
    assert table.pretend.active == A and table.pretend.level == [4, 4, 3] and not table.pretend.held


def test_the_highest_level_is_not_sure(table):
    for before, sure in ((7, True), (8, False), (9, False)):
        table.pretend.level[0] = before
        found = at_squelch(table)
        assert (found["level"], found["sure"]) == (before if sure else 9, sure)
        assert at_squelch(table, level=5)["sure"] is True
        table.wish(do="squelch", receiver=A, on=False)
    table.pretend.level[0] = 0
    assert at_squelch(table)["level"] == 0


@pytest.mark.parametrize("own", [0, 5, 8, 9])
def test_a_channel_with_a_squelch_of_its_own(table, own):
    """The radio stores each turn of the knob in such a channel. Only looking must leave it as it was, also at the highest level."""
    table.pretend.own[30] = own
    table.tell({"radio": radio(), A: slot(30)})
    found = at_squelch(table)
    assert (found["level"], found["sure"], found["stored"]) == (own, True, True)
    table.wish(do="squelch", receiver=A, on=False)
    assert table.pretend.own[30] == own and table.pretend.level == [4, 4, 2]
    at_squelch(table)
    found = at_squelch(table, level=3)
    assert (found["level"], found["stored"]) == (3, True) and table.pretend.own[30] == 3 and table.pretend.level == [4, 4, 2]


def test_a_channel_without_one_stays_as_it_is(table):
    table.tell({"radio": radio(), A: slot(30)})
    at_squelch(table)
    assert at_squelch(table, level=7)["stored"] is False
    assert table.pretend.own == {} and table.pretend.level == [7, 4, 2]


def test_a_receiver_that_leaves_its_channel_meanwhile(table):
    table.pretend.own[30] = 9
    table.tell({"radio": radio(), A: slot(30)})
    right = table.pretend.answer

    def answer(kind, payload):
        if (kind, payload) == (KEY, SIDE1_DOWN):
            table.pretend.on_channel[A] = 31
        return right(kind, payload)
    table.pretend.answer = answer
    found = at_squelch(table)
    assert (found["level"], found["stored"]) == (4, False) and table.pretend.own == {30: 9} and table.pretend.level == [4, 4, 2]


@pytest.mark.parametrize("over", ['qmenu "PF1" "GPS" "on"\n', 'popup "Something new"\n'])
def test_something_over_the_first_page_gets_no_key(table, over):
    """In the quick menu of the radio, SIDE1 switches the GPS and the knob the light."""
    table.pretend.over = over
    assert f"over its first page ({over.split()[0]})" in at_squelch(table)["why"]
    assert set(table.pretend.keys) <= {SIDE1_UP}
    table.wish(do="squelch", receiver=A, on=False)
    table.pretend.over = 'toast "Do not say"\n'
    assert at_squelch(table)["level"] == 4


def test_a_look_that_gets_lost_does_not_hold_the_page(table):
    right = table.pretend.answer
    table.pretend.answer = lambda kind, payload: (7, b"") if kind == 0x33 and payload != b"\x02" else right(kind, payload)
    at_squelch(table, seconds=6)
    table.wish(do="squelch", receiver=A, on=False)
    table.pretend.answer = right
    table.run(8)
    assert at_squelch(table)["level"] == 4


def test_a_closed_page_lets_go_by_itself(table):
    at_squelch(table)
    table.run(8)
    assert not table.pretend.held and table.view["squelch"] is None and table.pretend.level[0] == 4


def test_a_long_look_presses_again_before_the_radio_lets_go(table):
    at_squelch(table, seconds=70)
    keys = table.pretend.keys
    assert 2 <= keys.count(SIDE1_UP) <= 3 and keys.count(SIDE1_DOWN) == keys.count(SIDE1_UP) + 1
    assert table.view["squelch"]["level"] == table.pretend.level[0] == 4


def test_a_tap_lets_go_first(table):
    at_squelch(table)
    table.wish(do="step", receiver=B, by=1)
    table.run(1)
    asked = [one for one in table.pretend.heard if one[0] in (KEY, 0x35)]
    assert asked[-2:] == [(KEY, SIDE1_UP), (0x35, bytes([B, 2, 1]))]


def test_sound_goes_on_and_off_meanwhile(table):
    at_squelch(table)
    assert table.wish(do="mute", receiver=A, on=True) == [(0x35, bytes([A, 6, 1]))]
    table.run(2)
    assert table.pretend.held and table.view["squelch"]["level"] == 4


def test_letting_go_of_the_radio_lets_go_of_the_key(table):
    at_squelch(table)
    table.wish(do="rest", on=True)
    table.run(1)
    assert table.pretend.keys[-1] == SIDE1_UP and table.view["state"] == "resting"


@pytest.mark.parametrize("status", ["st scr=Home act=A keyed=A remote=0 xb=0", "st scr=Home act=A keyed=- remote=0 xb=1", "st scr=Menu act=A keyed=- remote=0 xb=0", "st scr=Scan act=A keyed=- remote=0 xb=0"])
def test_a_busy_radio_gets_no_key(table, status):
    table.pretend.status = status
    found = at_squelch(table)
    assert table.pretend.keys == [] and found["level"] is None and found["why"]


def test_a_page_that_does_not_open_is_not_tried_again(table):
    """Each try would turn the squelch by one step, or tune the radio if SIDE1 means something else."""
    answer = table.pretend.answer

    def closed(kind, payload):
        back = answer(kind, payload)
        table.pretend.squelch_page = False
        return back
    table.pretend.answer = closed
    assert "left its squelch page" in at_squelch(table, seconds=20)["why"]
    assert table.pretend.keys == [SIDE1_DOWN, knob(1), SIDE1_UP]
    table.wish(do="squelch", receiver=A, on=False)
    table.pretend.answer = answer
    assert at_squelch(table)["level"] is not None


@pytest.mark.parametrize("fault", [7, 9, None])
@pytest.mark.parametrize("key", [SIDE1_DOWN, knob(1), knob(-1)])
def test_a_key_that_the_radio_refuses(table, key, fault):
    """Busy, refused, or no answer: the key is let go, and no step of the knob is sent twice."""
    answer, silent = table.pretend.answer, []

    def odd(kind, payload):
        table.pretend.silent = ""
        if (kind, payload) == (KEY, key):
            silent.append(table.now)
            table.pretend.keys.append(payload)
            table.pretend.silent = "once" if fault is None else ""
            return fault or 0, b""
        return answer(kind, payload)
    table.pretend.answer = odd
    table.wish(do="squelch", receiver=A, on=True)
    table.run(5)
    keys = table.pretend.keys
    assert keys.count(key) == 1 and keys[-1] == SIDE1_UP and not table.pretend.held
    if key == knob(1):  # a short press would switch the monitor on for good
        assert table.now - silent[0] > 1
    assert table.view["state"] == "ready"


def test_a_lost_connection_holds_nothing(table, talk):
    at_squelch(table)
    assert talk.HELD
    table.radio.lost(table.now, "unplugged")
    table.radio.connect()
    assert not talk.HELD
    table.pretend.held = table.pretend.squelch_page = False  # the radio lets go by itself
    table.run(3)
    assert table.pretend.keys.count(SIDE1_DOWN) == 1


@pytest.mark.parametrize("wish", [{"on": 1}, {"on": None}, {"on": True, "level": 10}, {"on": True, "level": -1}, {"on": True, "level": True}, {"on": True, "level": "5"}, {"on": True, "receiver": 3}])
def test_strange_wishes_about_the_squelch(table, wish):
    table.wish(**{"do": "squelch", "receiver": A, **wish})
    assert table.pretend.keys == []


def test_who_may_not_change_the_squelch(program, talk, table):
    shown = Table(program, talk, tune=False)
    assert at_squelch(shown) is None and shown.pretend.keys == []
    table.tell({A: slot(0, flags=2), B: slot(11, flags=128)})  # scans, off
    assert at_squelch(table, A) is None and at_squelch(table, B) is None and table.pretend.keys == []


def test_the_drawing_of_the_squelch_page(talk):
    assert talk.read_squelch(screen_squelch(0, True, None, "S9+20")) == {"level": 0, "open": True, "signal": "S9+20", "noise": None}
    assert talk.read_squelch(screen_squelch(9, True, -97)) == {"level": 9, "open": True, "signal": "S1", "noise": -97}


@pytest.mark.parametrize("text", ["", screen_squelch().replace("screen Squelch", "screen Msgs"), "".join(screen_squelch().splitlines(keepends=True)[:7]), screen_squelch(level=12), screen_squelch(level="A"),
                                  screen_squelch().replace("Closed", "Something new"), 'screen Squelch "Squelch"\nsquelch level=4 open=0 s="S1" floor=""\n'])
def test_only_the_squelch_page_is_read(talk, text):
    assert talk.read_squelch(text) is None


def on_station(table, along, receiver=C, frequency=10050000, flags=32):
    """This receiver is on a broadcast station, and the first page of the radio says this about it."""
    table.pretend.mode, table.pretend.along = "fm", along
    table.tell({receiver: slot(frequency=frequency, flags=flags)})
    table.run(3)
    return table.view["receivers"][receiver]["air"]


def test_what_a_broadcast_station_sends_along(table):
    assert [one["air"] for one in table.view["receivers"]] == [None] * 3
    asked = table.pretend.heard.count((0x32, b"\0"))
    table.run(20)
    assert table.pretend.heard.count((0x32, b"\0")) == asked, "it is asked only while a receiver is on a broadcast station"
    assert on_station(table, r'"The \"Old\" Song" stereo=1 dbuv=48 snr=24') == {"text": 'The "Old" Song', "stereo": True, "signal": 48, "ratio": 24}
    assert [one["air"] for one in table.view["receivers"]][:2] == [None] * 2
    assert on_station(table, '"" stereo=0 dbuv=30 snr=8') == {"text": "", "stereo": False, "signal": 30, "ratio": 8}
    assert on_station(table, '"a\u202eb\x07 <b>c</b>" stereo=0 dbuv=30 snr=8')["text"] in ("ab <b>c</b>", "a b <b>c</b>")
    assert all(kind not in (KEY, CMD, FRAME, MSG_SEND) for kind, _ in table.pretend.heard)


def test_what_came_along_is_soon_gone(table, talk):
    assert on_station(table, '"News" stereo=1 dbuv=48 snr=24')["text"] == "News"
    table.pretend.screen = "Quick"  # somebody has opened the menu of the radio
    table.run(talk.ON_AIR_OLD_S + 3)
    assert table.view["receivers"][C]["air"] is None
    table.pretend.screen = None
    assert on_station(table, '"News" stereo=1 dbuv=48 snr=24')
    table.tell({C: slot(frequency=8850000, flags=32)})
    assert table.radio.view(table.now)["receivers"][C]["air"] is None, "another station"
    assert on_station(table, '"News" stereo=1 dbuv=48 snr=24')
    table.tell({C: slot(30)})
    assert table.radio.view(table.now)["receivers"][C]["air"] is None
    assert on_station(table, '"News" stereo=1 dbuv=48 snr=24', flags=32 | 128) is None, "switched off"


def test_the_line_about_a_broadcast_station(talk):
    def line(text, rest="stereo=1 dbuv=48 snr=24", scr="Home"):
        return talk.read_broadcast(b'screen %s "Page" title="Home"\nbcast B "%s" %s\nhints\n' % (scr.encode(), text, rest.encode()))

    assert line(b"News")["receiver"] == B
    assert line("Größe für Žižek".encode())["text"] == "Größe für Žižek"
    assert line(b"Gr\x97\x8de f\x99r Stra\x8de, 5 \xa9")["text"] == "Größe für Straße, 5 €"
    assert line(b"Broadcast plays on A") is line(b"News", "stereo=0 dbuv=0 snr=0") is line(b"News", scr="Squelch") is None
    for wrong in ("", "stereo=2 dbuv=48 snr=24", "stereo=1 dbuv=4800 snr=24", "stereo=1 dbuv=x snr=24"):
        assert line(b"News", wrong) is None
    assert talk.read_broadcast(b"") is None and line(b'a" stereo=1') is None
    assert len(talk.RDS) == 128
