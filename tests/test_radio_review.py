"""The page Radio when answers get lost or come late, when its program is stopped, and with odd numbers. All with the pretend radio."""
import json
import os
import pty
import resource
import select
import signal
import subprocess
import sys
import termios
import time
import tty

import ferrite_example as example
import pytest
from conftest import ROOT
from ferrite_example import Pretend, event, radio, slot
from test_radio import A, B, C, KEY, SIDE1_DOWN, STEPS, Pass, Table, at_scope, at_squelch, flight, knob, program, scope_table, table, talk, used  # noqa: F401


class Process:
    """The real program on a pseudo terminal, with the pretend radio at the other end."""

    def __init__(self, talk, top):  # noqa: F811
        for name in ("etc", "run", "state", "by-id"):
            (top / name).mkdir()
        self.top, name = top, "usb-Example_Cable_ABC123456-if00-port0"
        self.radio_side, port = pty.openpty()
        tty.setraw(port)
        (top / "by-id" / name).symlink_to(os.ttyname(port))
        (top / "etc/radio.json").write_text(json.dumps({"device": name, "driver": "ferrite1", "tune": True, "locator": "", "here": False, "name": ""}))
        self.pretend, self.at, self.due = Pretend(talk), {A: slot(0), B: slot(11), C: slot(30)}, False
        self.pretend.version, self.pretend.own = b"v0.9.21", {0: 3}
        self.pretend.settings += bytes(2)
        right = self.pretend.answer

        def told(kind, payload):
            if kind == 0x16 and len(payload) > 2:
                self.at[payload[0]] = slot(None, int.from_bytes(payload[2:6], "little"), mode=0)
            if kind == 0x35 and payload[1] == 1:
                self.at[payload[0]] = slot(int.from_bytes(payload[2:4], "little"))
            self.due = self.due or kind in (0x50, 0x16, 0x35)
            return right(kind, payload)
        self.pretend.answer = told
        places = {"MESH_STATION_ETC": "etc", "RUNTIME_DIRECTORY": "run", "STATE_DIRECTORY": "state", "MESH_STATION_SERIAL": "by-id", "MESH_STATION_SOUND": "etc"}
        self.program = subprocess.Popen([sys.executable, "-I", str(ROOT / "station/radio.py")], env={**os.environ, **{key: str(top / value) for key, value in places.items()}}, stderr=subprocess.DEVNULL)
        self.run(20, lambda: len(self.view().get("receivers", [])) == 3)

    def view(self):
        file = self.top / "run/radio.json"
        return json.loads(file.read_text()) if file.exists() else {}

    def run(self, seconds, until=lambda: False):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            if select.select([self.radio_side], [], [], 0.02)[0]:
                back = self.pretend.feed(os.read(self.radio_side, 4096))
                if self.due:
                    back, self.due = back + self.pretend.tell({"radio": radio(active=self.pretend.active), **self.at}), False
                if back:
                    os.write(self.radio_side, back)

    def wish(self, **asked):
        (self.top / "run/ask.new").write_text(json.dumps(asked))
        (self.top / "run/ask.new").replace(self.top / "run/ask.json")

    def stop(self):
        self.program.send_signal(signal.SIGTERM)
        self.run(20, lambda: self.program.poll() is not None)
        self.run(0.3)


@pytest.fixture
def process(talk, tmp_path):  # noqa: F811
    one = Process(talk, tmp_path)
    yield one
    one.program.kill()
    one.program.wait()


# 1. The program is stopped, as for an update

def test_a_stop_brings_the_receiver_back_from_a_satellite(process):
    now = int(time.time())
    process.wish(do="follow", receiver=B, name="Example", steps=[[now - 1, 437_800_000], [now + 600, 0]])
    process.run(10, lambda: process.at[B] != slot(11))
    process.run(1)
    process.stop()
    assert process.at[B] == slot(11), "B stays on the frequency of the satellite, and the transmit key works again 10 seconds later"


def test_a_stop_brings_the_receiver_back_from_the_scope(process):
    process.wish(do="scope", receiver=A, on=True, hear=145_650_000)
    process.run(10, lambda: process.at[A] != slot(0))
    process.run(1)
    process.stop()
    assert process.at[A] == slot(0)


def test_a_stop_lets_go_of_the_squelch(process):
    process.wish(do="squelch", receiver=A, on=True)
    process.run(10, lambda: process.pretend.own[0] == 4)  # the one step up that opens the page
    process.stop()
    assert not process.pretend.held and process.pretend.own[0] == 3, "the stored channel keeps another squelch"


# 2. and 3. The squelch page, with answers that come late or never

def test_two_lost_answers_do_not_end_the_program(table):  # noqa: F811
    feed, lost = table.pretend.feed, []

    def lossy(data):
        back, (kind, payload) = feed(data), table.pretend.heard[-1]
        if len(lost) < 2 and (kind, payload) in ((0x33, b"\0"), (0x32, b"")):
            lost.append(kind)
            return b""
        return back
    table.pretend.feed = lossy
    table.wish(do="squelch", receiver=A, on=True)
    table.run(15)
    assert len(lost) == 2 and not table.pretend.held and table.view["state"] == "ready"


def test_mute_right_after_squelch_does_not_block_the_taps(table):  # noqa: F811
    while not table.radio.driver.waiting:  # something else is on its way
        table.now += 0.1
        table.radio.turn(table.now)
    table.radio.wish({"do": "squelch", "receiver": A, "on": True}, table.now)
    table.radio.wish({"do": "mute", "receiver": A, "on": True}, table.now)
    table.run(5)
    table.wish(do="squelch", receiver=A, on=False)
    table.run(20)
    assert table.radio.driver.hold is None and table.wish(do="step", receiver=B, by=1) == [(0x35, bytes([B, 2, 1]))]


# 4. The knob tunes when SIDE1 is not held

def test_no_turn_of_the_knob_after_the_radio_has_let_go(table):  # noqa: F811
    right, feed, down, late = table.pretend.answer, table.pretend.feed, [], []

    def answer(kind, payload):
        if down and table.now - down[-1] >= 30:  # by itself
            table.pretend.held = table.pretend.squelch_page = False
        if (kind, payload) == (KEY, SIDE1_DOWN):
            down.append(table.now)
        if kind == KEY and payload[0] == 0x81 and not table.pretend.held:
            late.append(payload)
        return right(kind, payload)

    def lossy(data):
        back, held = feed(data), table.now - down[0] if down else 0
        return b"" if len(down) == 1 and (23.8 <= held < 27.4 or 27.4 <= held < 30.3 and table.pretend.heard[-1][0] == 0x50) else back
    table.pretend.answer, table.pretend.feed = answer, lossy
    for second in range(40):
        if second < 36:
            table.radio.wish({"do": "squelch", "receiver": A, "on": True, **({"level": 9} if len(down) == 1 and 23.8 <= table.now - down[0] < 26.8 else {})}, table.now)
        table.run(1)
    assert not late, "this has tuned the active receiver"


# 5. Changed cables

def test_another_radio_is_not_tuned_before_it_says_which_it_is(table, flight, tmp_path, program, talk):  # noqa: F811
    table.radio.unit = program.Unit(tmp_path)
    table.radio.recognise(table.now)
    assert table.radio.swapped is False
    flight.ask(STEPS)
    flight.run(8)
    table.now += 5  # the first step is due, and the cable leads to another radio
    table.radio.lost(table.now, "unplugged")
    table.sent.clear()
    table.pretend = other = Pretend(talk)
    other.unit = bytes(range(50, 62))
    table.radio.connect()
    for _ in range(80):
        table.now += 0.1
        table.radio.turn(table.now)
        while table.sent:
            table.radio.feed(other.feed(table.sent.pop(0)), table.now)
            if other.heard[-1][0] == 0x50:
                table.tell({"radio": radio(), A: slot(0), B: slot(11), C: slot(30)})
    assert table.radio.swapped is True and [one for one in other.heard if one[0] in (0x16, 0x35) and len(one[1]) > 1] == []


# 6. No room in the memory

def test_a_full_memory_does_not_end_the_program(process):
    resource.prlimit(process.program.pid, resource.RLIMIT_FSIZE, (1000, 1000))
    process.run(3)
    assert process.program.poll() is None


# 7. Odd answers

def test_numbers_that_no_display_has(table):  # noqa: F811
    table.pretend.screen, right, big = "Sky", table.pretend.answer, "9" * 400
    page = example.screen_sky().replace("t 8,257,", f"t {big},257,").replace("t 10,212,33", f"t {big},212,33")

    def answer(kind, payload):
        if (kind, payload) == (0x33, b"\3"):
            table.pretend.rest = page.encode()
            return right(0x32, b"")
        return right(kind, payload)
    table.pretend.answer = answer
    table.run(15)
    assert table.view["state"] == "ready"


def test_a_mode_for_a_frequency_that_changes_meanwhile(scope_table):  # noqa: F811
    at_scope(scope_table, 145_500_000, 12_500)
    scope_table.radio.wish({"do": "mode", "receiver": A, "mode": "FM"}, scope_table.now)
    scope_table.tell({A: slot(None, 0)})
    scope_table.run(3)


def test_a_flood_of_news_does_not_fill_the_memory(table):  # noqa: F811
    for i in range(5000):
        table.radio.feed(table.pretend.pack(0x51, 0, event({n: slot(None, 14_500_000 + i) for n in (A, B, C)})), table.now)
    assert len(table.radio.driver.queue) < 50
    table.run(1)
    assert [one[0] for one in table.radio.driver.tones.values()] == [(None, 145_049_990)] * 3


def test_a_mode_that_cannot_be_set_any_more_keeps_the_connection(scope_table):  # noqa: F811
    at_scope(scope_table, 145_500_000, 12_500)
    hellos = scope_table.pretend.heard.count(scope_table.radio.module.hello())
    scope_table.radio.wish({"do": "mode", "receiver": A, "mode": "FM"}, scope_table.now)
    scope_table.tell({A: slot(None, 0)})
    scope_table.run(3)
    assert "cannot be set" in scope_table.view["message"] and scope_table.pretend.heard.count(scope_table.radio.module.hello()) == hellos


def test_a_number_that_is_too_long_is_not_cut(talk):  # noqa: F811
    good = (8, 21, 175, 17, "9d15", False, "2 s")
    assert talk.drawing('t 8,21,175,17,0,9d15,-,"2 s"') == [good]
    assert talk.drawing('t 12345,21,175,17,0,9d15,-,"2 s" 8,21,175,17,0,9d15,-,"2 s"') == [good] and talk.drawing('t 8,21,175,12345,0,9d15,-,"2 s"') == []


def test_the_same_fault_again_and_again_does_not_fill_the_log(table, capsys):  # noqa: F811
    table.pretend.answer = lambda kind, payload: 1 / 0
    table.radio.driver.turn = lambda now: 1 / 0
    table.radio.module.Driver.turn = lambda driver, now: 1 / 0
    table.run(60)
    assert capsys.readouterr().err == "radio: ZeroDivisionError\n"


# The stop, while somebody still taps

def test_a_tap_does_not_stop_the_way_back(process):
    process.wish(do="scope", receiver=A, on=True, hear=145_650_000)
    process.run(10, lambda: process.at[A] != slot(0))
    process.run(1)
    process.program.send_signal(signal.SIGTERM)
    process.wish(do="rest", on=False)
    process.run(20, lambda: process.program.poll() is not None)
    assert process.at[A] == slot(0) and process.program.returncode == 0


# The squelch, when the connection breaks before the step that opens the page is taken back

def pulled(table, until):  # noqa: F811
    table.radio.wish({"do": "squelch", "receiver": A, "on": True}, table.now)
    for tenth in range(400):
        if not tenth % 20:
            table.radio.wish({"do": "squelch", "receiver": A, "on": True}, table.now)
        table.run(0.1)
        if until():
            break
    table.radio.lost(table.now, "unplugged")
    table.sent.clear()
    table.pretend.held = table.pretend.squelch_page = False
    table.now += 40
    table.radio.connect()
    table.run(3)
    table.tell({"radio": radio(), A: slot(0), B: slot(11), C: slot(30)})
    return table.view["message"]


def test_a_cable_pulled_during_the_first_step_of_the_squelch_is_told(table):  # noqa: F811
    table.pretend.own = {0: 3}
    assert pulled(table, lambda: table.pretend.own[0] == 4) == "Squelch was interrupted. Look at the squelch of channel 1 (Hilltop): it was 3."
    table.run(60)
    assert "it was 3" in table.view["message"], "until somebody looks"
    assert at_squelch(table, seconds=4)["level"] == 4
    table.wish(do="squelch", receiver=A, on=False)
    table.run(2)
    assert table.view["message"] == ""


def test_the_same_when_the_level_belongs_to_the_receiver(table):  # noqa: F811
    assert pulled(table, lambda: table.pretend.level[A] == 5) == "Squelch was interrupted. Look at the squelch of A, it may be a step higher."


def test_the_same_when_the_key_is_pressed_again(table):  # noqa: F811
    """The radio lets go of SIDE1 after 30 seconds, so the station presses it again before, with one more step."""
    table.pretend.own = {0: 3}
    assert "it was 3" in pulled(table, lambda: table.pretend.keys.count(SIDE1_DOWN) == 2 and table.pretend.own[0] == 4)


def test_a_cable_pulled_later_is_not_told(table):  # noqa: F811
    table.pretend.own = {0: 3}
    assert pulled(table, lambda: knob(-1) in table.pretend.keys and table.view["squelch"] and table.view["squelch"]["level"] == 3) == "" and table.pretend.own == {0: 3}


def test_the_last_tap_on_mute_counts_while_the_squelch_opens(table):  # noqa: F811
    while not table.radio.driver.waiting:
        table.now += 0.1
        table.radio.turn(table.now)
    table.radio.wish({"do": "squelch", "receiver": A, "on": True}, table.now)
    table.radio.wish({"do": "mute", "receiver": B, "on": True}, table.now)
    table.radio.wish({"do": "mute", "receiver": B, "on": False}, table.now)
    table.run(5)
    assert [payload for kind, payload in table.pretend.heard if kind == 0x35] == [bytes([B, 6, 0])] and table.view["squelch"]["level"] == 4


# A look gets old

def slow(table, seconds, looks):  # noqa: F811
    """After each of the first `looks` looks, something else holds the cable up for so long."""
    right, seen = table.pretend.answer, []

    def answer(kind, payload):
        if (kind, payload) == (0x33, b"\2") and len(seen) < looks:
            seen.append(table.now)
            table.now += seconds
        return right(kind, payload)
    table.pretend.answer = answer
    return seen


def test_it_looks_again_when_the_last_look_is_old(table):  # noqa: F811
    seen = slow(table, 1.2, 1)
    assert table.wish(do="step", receiver=A, by=1) == [(0x35, bytes([A, 2, 1]))]
    at = [i for i, (kind, _) in enumerate(table.pretend.heard) if kind == 0x35][-1]
    assert len(seen) == 1 and table.pretend.heard[at - 1] == (0x33, b"\2")


def test_what_the_second_look_sees_counts(table):  # noqa: F811
    seen, right = slow(table, 1.2, 1), table.pretend.answer

    def answer(kind, payload):
        if seen:
            table.pretend.status = "st scr=Home act=A keyed=A xb=0"  # somebody has pressed the transmit key meanwhile
        return right(kind, payload)
    table.pretend.answer = answer
    assert table.wish(do="step", receiver=A, by=1) == [] and "transmitting" in table.view["message"]


def test_a_radio_that_is_always_too_slow_is_not_tuned(table):  # noqa: F811
    seen = slow(table, 1.2, 99)
    assert table.wish(do="frequency", receiver=A, frequency=145_500_000) == []
    table.run(3)
    assert len([one for one in seen]) >= 3 and "too slow" in table.view["message"]
    assert not [one for one in table.pretend.heard if one[0] in (0x16, 0x35) and len(one[1]) > 2]


# Which radio is it

def test_a_radio_without_a_number_can_be_tuned_as_soon_as_it_has_answered(program, talk, tmp_path):  # noqa: F811
    for alone in (False, True):
        table = Table(program, talk, connect=False)  # noqa: F811
        table.pretend.unit, table.radio.unit = None, program.Unit(tmp_path, lambda alone=alone: alone)
        table.radio.connect()
        while table.radio.driver.state != "ready":
            table.run(0.1)
        table.tell({"radio": radio(), A: slot(0), B: slot(11), C: slot(30)})
        table.radio.driver.introduced = False
        assert table.radio.unsure(table.now + 60) is not alone
        table.radio.driver.introduced = True
        assert table.wish(do="step", receiver=A, by=1) == [(0x35, bytes([A, 2, 1]))]


# The yes to APRS is for what stood on the page

def test_the_yes_to_aprs_carries_what_the_page_has_shown(table, program):  # noqa: F811
    table.pretend.settings = example.settings("Pager")
    table.wish(do="uses", receiver=C)
    right = {key: table.view["uses"][key] for key in ("sends", "off", "power")}
    for wrong in (None, {}, [], "low", {**right, "power": "high"}, {**right, "sends": right["sends"][1:]}, {**right, "off": []}, {"sends": right["sends"], "off": right["off"]}):
        assert used(table, "APRS", look=False, sure=True, shown=wrong) == [], wrong
        assert "have changed" in table.view["message"]
    assert used(table, "APRS", look=False, sure=True, shown=json.loads(json.dumps(right))) == [example.settings("APRS")]
    table.wish(do="uses", receiver=C)
    assert used(table, "Pager", look=False, shown=None) == [example.settings("Pager")], "only for what can send by itself"


def test_what_the_radio_tells_after_the_yes_does_not_count(table):  # noqa: F811
    """The squelch is still open, so the yes has to wait. Meanwhile somebody changes the radio, and another page asks it again."""
    table.pretend.settings = example.settings("Pager")
    at_squelch(table)
    table.wish(do="uses", receiver=C)
    shown = {key: table.view["uses"][key] for key in ("sends", "off", "power")}
    table.radio.wish({"do": "use", "receiver": C, "use": "APRS", "sure": True, "behind_pin": True, "shown": shown}, table.now)
    assert table.radio.driver.after
    table.pretend.aprs_settings = example.aprs_settings(digipeater=1)
    table.radio.driver.look_uses()
    table.run(5)
    assert table.pretend.written == [] and "have changed" in table.view["message"]


# The cable

def test_the_two_lines_go_down_before_anything_else(program, monkeypatch):  # noqa: F811
    other, port = pty.openpty()
    done, real = [], termios.tcsetattr
    monkeypatch.setattr(program.fcntl, "ioctl", lambda file, what, *more: done.append((what, *more)))
    monkeypatch.setattr(program.termios, "tcsetattr", lambda *what: (done.append("settings"), real(*what)))
    os.close(program.open_port(os.ttyname(port)))
    down = termios.TIOCMBIC, (termios.TIOCM_DTR | termios.TIOCM_RTS).to_bytes(4, "little")
    assert done == [(termios.TIOCEXCL,), down, "settings", down]
    os.close(other)
    os.close(port)


def test_a_full_memory_for_the_place(program, tmp_path):  # noqa: F811
    class Radio:
        place, rough = (51.5, -0.1), False
    program.RUN = tmp_path / "missing"
    assert program.tell_place(Radio, None) is None, "it tries again"
    program.RUN = tmp_path
    assert program.tell_place(Radio, None)["lat"] == 51.5 and (tmp_path / "place.json").exists()
