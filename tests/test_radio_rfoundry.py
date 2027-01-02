"""The driver for RadioFoundry: it only reads, and nothing that the radio says can stop it."""
import base64
import json
import os
import pty
import random
import select
import struct
import subprocess
import sys
import termios

import pytest
from conftest import ROOT, load
from rfoundry_example import PALETTE, Pretend, answer, call, pack, picture

BLOCKED = {0x06: "a key", 0x07: "the transmit key", 0x0C: "the memory", 0x0D: "a restart", 0x0E: "messages on the air", 0x0F: "storage", 0x11: "APRS", 0x1C: "the codeplug",
           0x20: "registers", 0x24: "the transmitter", 0x29: "the port for itself"}


@pytest.fixture
def program():
    return load("station/radio.py", "addon_radio_rfoundry")


@pytest.fixture
def talk():
    return load("station/radio-rfoundry1.py", "driver_rfoundry1")


class Table:
    """The program and the pretend radio, without a cable, with a clock of their own."""

    def __init__(self, program, talk, tune=True):
        self.now, self.sent, self.pretend = 1000.0, [], Pretend()
        self.radio = program.Desk(talk, self.sent.append, tune)
        self.radio.connect()

    def run(self, seconds, watch=False):
        for i in range(int(seconds * 20)):
            self.now += 0.05
            self.pretend.clock += 50
            if watch and i % 40 == 0:
                self.radio.wish({"do": "display", "on": True}, self.now)
            self.radio.turn(self.now)
            while self.sent:
                self.radio.feed(self.pretend.feed(self.sent.pop(0)), self.now)
        return self.radio.view(self.now)


@pytest.fixture
def table(program, talk):
    return Table(program, talk)


def test_what_may_go_to_the_radio(program, talk):
    assert set(talk.ALLOWED) == {0x02, 0x05, 0x09, 0x0A} and not set(talk.ALLOWED) & set(BLOCKED)
    sent = []
    desk = program.Desk(talk, sent.append)
    for kind, payload in ((0x07, b"\x01"), (0x06, bytes([3, 19, 1, 0])), (0x0A, bytes([1, 1])), *((0x0A, bytes(one)) for one in ([23, 1], [35, 0, 0], [35, 1], [35, 1, 1, 0, 0, 0, 0], [4, 0])),
                          *((0x0A, bytes(one)) for one in ([5], [5, 0, 0, 0, 0], [24, 5, 0, 0], [25, 0], [27, 1, 0, 0, 0, 0], [31, 1, 255, 0], [34, 49, 1], [10, 3, 1, 1, 0], [])),
                          (0x0A, b"\x05" + struct.pack("<I", 144_390_000)), (0x0A, b"\x05" + struct.pack("<II", 144_800_000, 144_800_000)),
                          (0x02, b"\x01"), (0x09, b""), (0x09, b"\x02"), (0x09, bytes([0, 0])),
                          (0x05, b""), (0x05, bytes(5)), (0x05, bytes([0, 0, 1, 0, 3])), (0x05, bytes(6)), (0x29, b"\x01")):
        with pytest.raises(program.Refused):
            desk.send(kind, payload, 1)
    assert sent == []


def test_a_whole_evening_asks_nothing_else(table):
    """Whatever the page sends, only the three requests leave."""
    for asked in ({"do": "step", "by": 1}, {"do": "zone", "by": 1}, {"do": "scan", "on": True}, {"do": "mute", "on": True}, {"do": "off", "on": True}, {"do": "frequency", "frequency": 438_500_000},
                  {"do": "channel", "channel": 1}, {"do": "mode", "mode": "FM"}, {"do": "open", "page": "Home"}, {"do": "squelch", "on": True, "level": 1}, {"do": "use", "use": "APRS", "sure": True},
                  {"do": "rest", "on": True}, {"do": "listen", "on": True}, {"do": "follow", "name": "X", "steps": [[1, 1], [2, 0]]}, {"do": "display", "on": 1}, {"do": "display"}):
        table.run(1)
        table.radio.wish({"receiver": 0, "behind_pin": True, **asked}, table.now)
    view = table.run(5, watch=True)
    assert {kind for kind, _ in table.pretend.heard} == {0x02, 0x05, 0x09} and view["state"] == "ready" and view["message"] == ""


def test_the_frame_of_the_description(talk):
    data, number = talk.frame(0x09, b"\x00", 258)
    assert number == 2 and data[:7] == b"\xa5\x5a\x09\x02\x01\x00\x00" and len(data) == 9
    import binascii
    assert binascii.crc_hqx(b"123456789", 0xFFFF) == 0x29B1


def test_what_the_radio_is_on(table):
    view = table.run(2)
    one = view["receivers"][0]
    assert view["state"] == "ready" and view["about"] == "1a2b3c4d" and len(view["receivers"]) == 1
    assert (one["frequency"], one["name"], one["channel"], one["zoneName"], one["mode"]) == (438_500_000, "Hilltop", 6, "Repeaters", "DMR, CC 1, TS 2")
    assert one["open"] is False and one["signal"] is None and view["radio"]["percent"] == 80 and view["warning"] == ""
    json.dumps(view, allow_nan=False)


def test_analog_and_tuned_by_frequency(table):
    table.run(2)
    table.pretend.channel.update({"ch.rx_tone": "none:0", "ch.tx_tone": "ctcss:1000", "ch.bw": "25k"})
    table.pretend.tune(mode="fm", vfo=1, channel_number=0, channel_name="VFO", rx_hz=145_500_000)
    one = table.run(1)["receivers"][0]
    assert (one["mode"], one["tone"], one["channel"], one["name"], one["zoneName"]) == ("FM", "100.0", None, "", "")
    table.pretend.channel.update({"ch.rx_tone": "dcs:19", "ch.bw": "12k5"})
    table.pretend.tune(rx_hz=145_600_000)
    one = table.run(1)["receivers"][0]
    assert (one["mode"], one["tone"]) == ("NFM", "D023N")
    table.pretend.tune(am=1, rx_hz=121_500_000)
    assert table.run(1)["receivers"][0]["mode"] == "AM"


def test_the_tone_of_the_last_channel_is_not_shown_at_the_next(table):
    table.pretend.channel["ch.rx_tone"] = "ctcss:1000"
    table.pretend.tune(mode="fm")
    assert table.run(2)["receivers"][0]["tone"] == "100.0"
    table.pretend.core["rx_hz"] = 145_000_000  # the section about the channel is still the old one
    assert table.run(2)["receivers"][0]["tone"] == ""


def test_signal_and_who_was_heard(table):
    table.run(2)
    table.pretend.core.update(state="rx", rssi_dbm=-81)
    view = table.run(3)
    assert view["receivers"][0]["open"] and view["receivers"][0]["signal"] == -81 and view["heard"][0]["on"] and max(v for v in view["receivers"][0]["minute"] if v) == -81
    table.pretend.core.update(state="idle", rssi_dbm=-127)
    view = table.run(3)
    assert view["receivers"][0]["signal"] is None and view["heard"][0]["name"] == "Hilltop" and 2 < view["heard"][0]["lastS"] < 4
    table.pretend.core.update(state="tx")
    assert table.run(1)["receivers"][0]["sends"] and table.run(1)["radio"]["sends"]


def test_the_last_caller(table):
    assert table.run(2)["caller"] is None
    table.pretend.core.update(state="rx", rssi_dbm=-90)
    table.pretend.call.update({**call("call", 1234567, 91, "N0CALL", "World"), "call.rssi_dbm": -92})
    one = table.run(1)["caller"]
    assert one == {"id": 1234567, "name": "N0CALL", "to": 91, "group": True, "toName": "World", "on": True, "signal": -92, "ageS": 0}
    table.pretend.core.update(state="idle")
    table.pretend.call.update({**call("call"), **call("last", 1234567, 91, "N0CALL", "World"), "last.ms": table.pretend.clock})
    one = table.run(10)["caller"]
    assert one["on"] is False and one["signal"] == -92 and 9 <= one["ageS"] <= 10
    table.pretend.call.update({**call("last", 7654321, 1234567, "", "", 0), "last.ms": table.pretend.clock})
    one = table.run(2)["caller"]
    assert (one["id"], one["name"], one["group"], one["signal"]) == (7654321, "", False, None), "nothing of the caller before"


def test_the_place_of_a_caller_stays_in_the_radio(table):
    table.pretend.call.update(call("last", 1234567, 91, "N0CALL"))
    assert "51.5" not in json.dumps(table.run(3)) and "51.5" not in repr(vars(table.radio.driver))


def test_the_display_only_while_somebody_looks(table):
    table.run(5)
    assert 0x05 not in {kind for kind, _ in table.pretend.heard}
    shown = table.run(3, watch=True)["display"]
    assert (shown["width"], shown["height"], shown["palette"]) == (160, 128, PALETTE) and base64.b64decode(shown["points"]) == picture() and shown["ageS"] <= 1
    table.pretend.shown, table.pretend.drawn = picture(2), 2
    assert base64.b64decode(table.run(3, watch=True)["display"]["points"]) == picture(2)
    before = table.run(8)
    count = len([1 for kind, _ in table.pretend.heard if kind == 0x05])
    table.run(5)
    assert before["display"] is None and count == len([1 for kind, _ in table.pretend.heard if kind == 0x05])


def test_the_display_is_there_for_a_radio_that_is_only_shown(program, talk):
    assert Table(program, talk, tune=False).run(4, watch=True)["display"]


def test_two_pictures_are_never_mixed(table):
    dice = random.Random(4)
    table.pretend.shown = dice.randbytes(10240)  # eleven parts
    table.pretend.draws = 3
    assert base64.b64decode(table.run(4, watch=True)["display"]["points"]) == table.pretend.shown
    table.pretend.shown, table.pretend.draws = dice.randbytes(10240), 10 ** 6  # it draws all the time
    assert base64.b64decode(table.run(4, watch=True)["display"]["points"]) != table.pretend.shown
    table.pretend.draws = 0
    table.pretend.flags = 1
    assert table.run(3, watch=True)["state"] == "ready"


def test_another_display_is_left_out(table, talk):
    good = b"".join([struct.pack("<HHBBBBBBIIIIB", 160, 128, 4, 3, 0, 0, 0, 0, 10, 0, 10240, 1, 0), bytes(32), bytes(10)])
    assert talk.read_shot(good)[0]["size"] == 10240
    inside = struct.pack("<HHBBBBBBIIIIB", 160, 128, 4, 3, 1, 1, 2, 2, 10, 0, 78 * 126, 1, 2) + bytes(42)
    assert (talk.read_shot(inside)[0]["width"], talk.read_shot(inside)[0]["height"]) == (156, 126)
    for wrong in (b"", good[:58],
                  struct.pack("<HHBBBBBBIIIIB", 160, 128, 16, 3, 0, 0, 0, 0, 10, 0, 40960, 1, 0) + bytes(42), struct.pack("<HHBBBBBBIIIIB", 160, 128, 4, 3, 0, 0, 200, 0, 10, 0, 10240, 1, 2) + bytes(42),
                  struct.pack("<HHBBBBBBIIIIB", 160, 128, 4, 3, 0, 0, 0, 0, 10, 0, 2 ** 31, 1, 0) + bytes(42), struct.pack("<HHBBBBBBIIIIB", 5000, 5000, 4, 3, 0, 0, 0, 0, 10, 0, 10240, 1, 0) + bytes(42)):
        with pytest.raises(ValueError):
            talk.read_shot(wrong)


def test_unpacking(talk):
    dice = random.Random(3)
    for _ in range(200):
        data = b"".join(bytes([dice.randrange(256)]) * dice.randrange(1, 400) for _ in range(dice.randrange(1, 20)))
        assert talk.unpack(pack(data), len(data)) == data
    assert talk.unpack(b"\x32abc\x03\x00\x50hello", 14) == b"abcabcabchello"  # a match that runs into itself
    for wrong in (b"", b"\x10", b"\x32abc\x00\x00\x10x", b"\x32abc\x09\x00\x10x", b"\xf0\xff\xff", b"\x50hello", b"\x1fa\x01\x00\xff\xff\xff\xff\x00\x10x"):
        with pytest.raises(ValueError):
            talk.unpack(wrong, 10)


@pytest.mark.parametrize("change", [{"proto": 2}, {"view": 11}, {"view": 5}, {"view": "x"}])
def test_another_version(table, change):
    table.pretend.version.update(change)
    assert table.run(3)["state"] == "other"
    assert {kind for kind, _ in table.pretend.heard} == {0x02}


def test_a_silent_radio_is_asked_again(table):
    table.run(2)
    table.pretend.silent = True
    assert table.run(5)["state"] == "silent" and table.radio.view(table.now)["receivers"] == []
    table.pretend.silent = False
    assert table.run(4)["state"] == "ready"


@pytest.mark.parametrize("asks", [True, False])
def test_the_radio_wants_the_control_lines(program, talk, monkeypatch, asks):
    """While they are down, a real radio takes the port for closed, and a long answer loses its start: of 802 bytes, the last 576 arrive."""
    cable, port = pty.openpty()
    up, real, pretend = [True], program.fcntl.ioctl, Pretend()  # Linux raises them when a program opens the port
    pretend.version["features"] = "x" * 700

    def ioctl(at, what, *rest):
        if what not in (termios.TIOCMBIS, termios.TIOCMBIC):
            return real(at, what, *rest)
        up[0] = what == termios.TIOCMBIS

    monkeypatch.setattr(program.fcntl, "ioctl", ioctl)
    monkeypatch.setattr(program, "usb_itself", lambda path: True)
    monkeypatch.setattr(talk, "LINES", asks)
    opened = program.open_port(os.ttyname(port), talk.BAUD, talk.LINES)
    try:
        desk, now = program.Desk(talk, lambda data: os.write(opened, data)), 1000.0
        desk.connect()
        for _ in range(100):
            now += 0.05
            desk.turn(now)
            while select.select([cable], [], [], 0)[0]:
                said = pretend.feed(os.read(cable, 4096))
                os.write(cable, said if up[0] else said[-576:])
            while select.select([opened], [], [], 0)[0]:
                desk.feed(os.read(opened, 4096), now)
        assert desk.view(now)["state"] == ("ready" if asks else "silent")
        assert ({kind for kind, _ in pretend.heard} == {0x02}) is not asks
    finally:
        for one in (opened, port, cable):
            os.close(one)


def test_a_busy_radio_is_asked_again(table):
    table.run(2)
    table.pretend.busy = 8
    assert table.run(3)["state"] == "ready"


def test_a_warning_about_the_wrong_firmware(table):
    table.pretend.board["board.variant_mismatch"] = 1
    assert "5 W or 10 W" in table.run(3)["warning"]


def test_scanning_and_a_low_battery(table):
    table.pretend.features.update(scan="zone", battery="low", battery_pct=9)
    view = table.run(4)
    assert view["receivers"][0]["scans"] and view["radio"]["weak"] and view["radio"]["percent"] == 9  # with that, the page says to charge it


def test_text_from_the_radio_is_cleaned(table):
    table.pretend.core["channel_name"] = "\x1b[2J<img src=x>\x07 and so on"
    table.pretend.call.update(call("last", 1234567, 91, "\x1b[2J" + "x" * 99))
    view = table.run(3)
    assert view["receivers"][0]["name"].isprintable() and len(view["receivers"][0]["name"]) <= 16 and view["caller"]["name"].isprintable() and len(view["caller"]["name"]) <= 32


def test_a_second_line_of_the_same_name_changes_nothing(talk):
    assert talk.words(b"rx_hz=1\nname=a=b\nrx_hz=2\nno line")["rx_hz"] == "1" and talk.words(b"name=a=b")["name"] == "a=b"


def test_broken_bytes_never_stop_it(table, talk):
    dice = random.Random(9)
    table.run(2, watch=True)
    good = [answer(kind | 0x80, 1, table.pretend.reply(kind, payload)) for kind, payload in ((2, b""), (9, b"\0"), (9, b"\1"), (9, b"\3"), (9, b"\x07"), (9, b"\x1c"), (5, bytes(4) + b"\3"))]
    for i in range(6000):
        raw = bytearray(dice.choice(good))
        body = raw[6:-2]
        for _ in range(dice.randrange(1, 6)):
            body[dice.randrange(len(body))] = dice.randrange(256)
        driver = table.radio.driver
        kind = raw[2] & 0x7F
        then = driver.shown if kind == 5 else driver.welcome if kind == 2 else driver.look(dice.choice(list(talk.SECTIONS)))
        driver.state, driver.shot = "ready", {"head": None, "data": bytearray()}
        driver.waiting = {"kind": kind, "payload": b"", "number": 1, "then": then, "until": table.now + 9, "tries": 1, "busy": False}
        table.radio.feed(answer(kind | 0x80, 1, bytes(body[:dice.randrange(1, len(body) + 1)] if i % 3 else body)), table.now)
        table.radio.feed(dice.randbytes(30), table.now)
        if i % 300 == 0:
            json.dumps(table.radio.view(table.now), allow_nan=False)
    assert len(table.radio.driver.frames.data) < 2100
    table.radio.connect()
    assert table.run(5)["state"] == "ready"


def test_answers_in_pieces_and_after_rubbish(talk):
    raw = b"\xa5\xa5\x5a\xff\xff\xff\xff noise" + answer(0x82, 7, b"\0proto=1\n") + b"\xa5"
    frames, found = talk.Frames(), []
    for byte in raw:
        found += frames.feed(bytes([byte]))
    assert found == [(0x82, 7, b"\0proto=1\n")]


def test_a_stop_does_not_wait(tmp_path):
    """This radio has nothing to bring back, so an update does not wait for it."""
    top = {name: tmp_path / name for name in ("etc", "run", "state", "by-id")}
    for folder in top.values():
        folder.mkdir()
    name = "usb-Example_Radio_ABC123456-if00"
    cable, port = pty.openpty()
    (top["by-id"] / name).symlink_to(os.ttyname(port))
    (top["etc"] / "radio.json").write_text(json.dumps({"device": name, "driver": "rfoundry1", "tune": False, "locator": "", "here": False, "name": ""}))
    places = {"MESH_STATION_ETC": "etc", "RUNTIME_DIRECTORY": "run", "STATE_DIRECTORY": "state", "MESH_STATION_SERIAL": "by-id", "MESH_STATION_SOUND": "etc"}
    one = subprocess.Popen([sys.executable, "-I", str(ROOT / "station/radio.py")], env={**os.environ, **{key: str(top[value]) for key, value in places.items()}})
    try:
        assert select.select([cable], [], [], 20)[0], "it has not asked the radio anything"
        one.terminate()
        assert one.wait(3) == 0
    finally:
        one.kill()
        one.wait()
        os.close(cable)
        os.close(port)


# To 144.800 MHz, but only after the radio cannot send any more

STEPS = [35, 4, 31, 9, 10, 5, 25]


def go(table, seconds=3, **more):
    table.run(4)  # it has to know the radio first
    table.radio.wish({"do": "on-aprs", "receiver": 0, "on": True, **more}, table.now)
    return table.run(seconds)


def test_to_aprs_without_sending(table):
    view = go(table)
    pretend = table.pretend
    assert pretend.order == STEPS and pretend.core["txlim"] == "block"
    assert view["radio"]["silenced"] is True and view["receivers"][0]["frequency"] == 144_800_000 and view["receivers"][0]["mode"] in ("FM", "NFM") and "network adapter now" in view["message"]
    # it looks whether the radio cannot send after the silence and before the first change, and once more at the end
    changes = [at for at, (kind, _) in enumerate(pretend.heard) if kind == 0x0A]
    assert (0x09, b"\0") in pretend.heard[changes[0]:changes[1]] and (0x09, b"\0") in pretend.heard[changes[5]:changes[6]]
    assert table.run(31)["message"] == "" and pretend.order == STEPS, "once for each tap"


@pytest.mark.parametrize("more", [{"on": False}, {"on": 1}, {"on": None}, {"receiver": 1}, {"receiver": None}])
def test_only_a_right_tap_goes_to_aprs(table, more):
    go(table, **more)
    assert table.pretend.order == []


def test_never_by_itself_and_not_when_it_is_only_shown(program, talk):
    table = Table(program, talk, tune=False)
    go(table)
    assert table.pretend.order == []
    table = Table(program, talk)
    table.run(30)
    assert table.pretend.order == []


@pytest.mark.parametrize(("core", "features"), [({"state": "tx"}, {}), ({"state": "tx_denied"}, {}), ({"hotspot": 1}, {}), ({}, {"scan": "zone"}), ({}, {"scan": "dual"}), ({}, {"scan": "?"})])
def test_a_busy_radio_stays_as_it_is(table, core, features):
    table.pretend.core.update(core)
    table.pretend.features.update(features)
    assert go(table)["message"] and table.pretend.order == []


def test_a_radio_that_cannot_be_silenced_is_not_tuned(table):
    table.pretend.refuses = {35}
    view = go(table)
    assert table.pretend.order == [35] and "does not tune" in view["message"] and view["receivers"][0]["frequency"] == 438_500_000


@pytest.mark.parametrize("says", ["off", "list", "", None])
def test_its_word_alone_is_not_enough(table, says):
    """It takes the silence, but does not show it."""
    table.pretend.deaf = True
    table.pretend.core["txlim"] = says
    if says is None:
        del table.pretend.core["txlim"]
    view = go(table)
    assert table.pretend.order == [35] and view["message"] and view["radio"]["silenced"] is False


def test_a_transmission_that_had_begun_before(table, monkeypatch):
    change = table.pretend.change
    monkeypatch.setattr(table.pretend, "change", lambda *what: (table.pretend.core.update(state="tx"), change(*what))[1])
    assert "transmitting" in go(table)["message"] and table.pretend.order == [35]


@pytest.mark.parametrize("step", STEPS[1:])
def test_it_stops_at_the_first_step_that_fails(table, step):
    table.pretend.refuses = {step}
    view = go(table)
    assert table.pretend.order == STEPS[:STEPS.index(step) + 1] and view["message"] and table.pretend.core["txlim"] == "block"


def test_a_frequency_that_it_does_not_take(table, monkeypatch):
    monkeypatch.setattr(table.pretend, "tune", lambda **core: None)
    view = go(table, 5)
    assert table.pretend.order == STEPS[:-1] and "did not take the frequency" in view["message"]


def test_a_radio_that_forgets_the_silence_on_the_way(table, monkeypatch):
    """As after a restart that nobody has noticed."""
    tune = table.pretend.tune
    monkeypatch.setattr(table.pretend, "tune", lambda **core: (tune(**core), table.pretend.core.update(txlim="off")))
    view = go(table)
    assert table.pretend.order == STEPS[:-1] and "could send again" in view["message"]


def test_a_radio_that_goes_away_on_the_way(table, monkeypatch):
    """After the silence, it says nothing more. When it is back, nothing goes on by itself."""
    table.run(4)
    table.radio.wish({"do": "on-aprs", "receiver": 0, "on": True}, table.now)
    while not table.pretend.order:
        table.run(0.05)
    table.pretend.silent = True
    table.run(10)
    table.pretend.silent = False
    table.pretend.core["txlim"] = "off"
    view = table.run(10)
    assert set(table.pretend.order) == {35} and view["state"] == "ready" and view["radio"]["silenced"] is False


def test_a_busy_radio_gets_each_step_again(table):
    table.run(4)
    table.radio.wish({"do": "on-aprs", "receiver": 0, "on": True}, table.now)
    table.pretend.busy = 3
    table.run(5)
    assert table.pretend.order == STEPS


def test_every_sentence_fits(talk):
    """The page shows 100 signs."""
    told = [look(state) for look in (talk.Driver.free, talk.Driver.still, talk.Driver.silent, talk.Driver.there) for state in ({}, {"state": "tx"}, {"txlim": "block"})]
    assert all(len(one) <= 100 for one in told)


def test_as_a_network_adapter_it_cannot_be_tuned(program, talk):
    assert "onAprs" not in talk.Net.CAN and 0x0A not in talk.Net.ALLOWED
    sent = []
    desk = program.Desk(talk.Net, sent.append)
    for step in (talk.SILENCE, *talk.TUNE, talk.TO_NETWORK):
        with pytest.raises(program.Refused):
            desk.send(talk.RADIO, step, 1)
    assert sent == []
