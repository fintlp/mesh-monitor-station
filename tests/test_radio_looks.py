"""Nothing reaches the radio on an old look, and no step of the squelch stays untold. With the pretend radio."""
import ferrite_example as example
import pytest
from ferrite_example import radio, slot
from test_radio import KEY, SIDE1_DOWN, SIDE1_UP, A, B, C, Table, at_squelch, knob, lines, program, table, talk, used  # noqa: F401

INFO, STATUS, WRITE, READ, MANY = 0x02, 0x33, 0x11, 0x10, 0x17
RECEIVERS = {"radio": radio(), A: slot(0), B: slot(11), C: slot(30)}


def lose(table, match, times=1):  # noqa: F811
    """The radio hears these requests and does them, but its answers get lost."""
    feed, lost = table.pretend.feed, []

    def lossy(data):
        back = feed(data)
        if len(lost) < times and match(*table.pretend.heard[-1]):
            lost.append(table.now)
            return b""
        return back
    table.pretend.feed = lossy
    return lost


def before(table, does):  # noqa: F811
    """Something happens before each answer of the radio."""
    right = table.pretend.answer

    def answer(kind, payload):
        does(kind, payload)
        return right(kind, payload)
    table.pretend.answer = answer


def unplug(table, receivers=RECEIVERS):  # noqa: F811
    table.radio.lost(table.now, "unplugged")
    table.sent.clear()
    table.pretend.held = table.pretend.squelch_page = False
    table.radio.connect()
    table.run(3)
    table.tell(receivers)


def broken_at_the_step(table, receiver=A):  # noqa: F811
    """The cable is pulled out right after the step that opens the page."""
    steps = len([one for one in table.pretend.keys if one == knob(1)])
    table.radio.wish({"do": "squelch", "receiver": receiver, "on": True}, table.now)
    while len([one for one in table.pretend.keys if one == knob(1)]) == steps:
        table.run(0.1)
    unplug(table)


# The settings

def test_it_writes_no_settings_while_the_radio_transmits(table):  # noqa: F811
    """Two answers get lost while the settings are read, and somebody presses the transmit key meanwhile."""
    table.pretend.settings = example.settings("Pager")
    table.wish(do="uses", receiver=C)
    lost = lose(table, lambda kind, payload: (kind, payload) == (READ, table.radio.module.SETTINGS_PARTS[1]), 2)

    def transmits(*_):
        if lost:
            table.pretend.status = "st scr=Home act=A keyed=A xb=0"
    before(table, transmits)
    table.wish(do="use", receiver=C, use="Channel")
    table.run(12)
    assert len(lost) == 2 and WRITE not in [kind for kind, _ in table.pretend.heard]


def test_it_takes_back_no_setting_that_somebody_has_just_changed(table):  # noqa: F811
    """The first part is read. Then answers get lost, and somebody changes a setting in the first part."""
    table.pretend.settings = example.settings("Pager")
    table.wish(do="uses", receiver=C)
    lost, changed = lose(table, lambda kind, payload: (kind, payload) == (READ, table.radio.module.SETTINGS_PARTS[1]), 2), []

    def changes(*_):
        if len(lost) == 1 and not changed:
            new = bytearray(table.pretend.settings)
            new[50] ^= 1
            table.pretend.settings = bytes(new)
            changed.append(new[50])
    before(table, changes)
    table.wish(do="use", receiver=C, use="Channel")
    table.run(12)
    assert changed and table.pretend.settings[50] == changed[0]


def test_settings_that_take_too_long_are_not_written_at_all(table):  # noqa: F811
    """The radio changes nothing before the last part, and the next try begins with the first one again."""
    table.pretend.settings = first = example.settings("Pager")
    table.wish(do="uses", receiver=C)
    slow = [True]

    def waits(kind, _payload):
        if kind == WRITE and slow:
            table.now += 1.1
    before(table, waits)
    table.wish(do="use", receiver=C, use="Channel")
    table.run(3)
    assert table.pretend.written == [] and table.pretend.settings == first and WRITE in [kind for kind, _ in table.pretend.heard]
    assert table.view["message"] == "The radio was too slow, so nothing was changed. Try again." and not table.radio.module.CHANGING
    slow.clear()
    table.wish(do="uses", receiver=C)
    assert used(table, "Channel", look=False) == [example.settings("Channel")]


# SIDE1

@pytest.mark.parametrize("again", [False, True], ids=["first", "again"])
def test_side1_waits_for_a_new_look(table, again):  # noqa: F811
    """SIDE1 means something else when the quick menu is open. Somebody opens it while answers get lost."""
    table.pretend.own, opened, pressed = {0: 3}, [], []
    lost = lose(table, (lambda kind, payload: (kind, payload) == (KEY, SIDE1_UP)) if again else (lambda kind, payload: kind == MANY and payload[3:] == b"\1\0"), 2)

    def opens(kind, payload):
        if lost and not opened:
            opened.append(table.now)
            table.pretend.over = 'qmenu "GPS"\n'
        if (kind, payload) == (KEY, SIDE1_DOWN) and opened:
            pressed.append(table.now)
    before(table, opens)
    for _ in range(20 if again else 5):
        table.radio.wish({"do": "squelch", "receiver": A, "on": True}, table.now)
        table.run(2)
    assert len(lost) == 2 and not pressed and "over its first page" in table.view["squelch"]["why"]


def test_a_radio_that_is_always_too_slow_gets_no_side1(table):  # noqa: F811
    def waits(kind, payload):
        if kind == MANY and payload[3:] == b"\1\0":
            table.now += 1.1
    before(table, waits)
    assert "too slow" in at_squelch(table, seconds=20)["why"] and SIDE1_DOWN not in table.pretend.keys


def test_the_squelch_stays_open_for_minutes(table):  # noqa: F811
    """Each new press has its own looks, and a level that somebody has chosen stays."""
    table.pretend.own = {0: 3}
    at_squelch(table)
    at_squelch(table, level=6)
    for _ in range(5):
        found = at_squelch(table, seconds=30)
        assert (found["level"], found["stored"], found["why"]) == (6, True, "") and table.pretend.own == {0: 6}
    assert table.pretend.keys.count(SIDE1_DOWN) >= 5


@pytest.mark.parametrize("then, own", [(slot(1), {0: 3, 1: 7}), (slot(1), {0: 3}), (slot(None, 0), {0: 3})], ids=["its own level", "no level", "a frequency"])
def test_a_level_does_not_go_into_another_channel(table, then, own):  # noqa: F811
    """Somebody changes the channel on the radio in the moment when SIDE1 is up, every 25 seconds."""
    table.pretend.own, done = dict(own), []

    def changes(kind, payload):
        if (kind, payload) == (KEY, SIDE1_UP) and not done:
            done.append(table.now)
            table.tell({A: then})
            if then == slot(None, 0):
                table.pretend.on_channel[A] = None
    at_squelch(table)
    before(table, changes)
    found = at_squelch(table, seconds=34)
    assert done and table.pretend.own == own and table.pretend.level == [4, 4, 2]
    assert (found["level"], found["stored"]) == ((7, True) if 1 in own else (4, False))


def test_a_tap_while_side1_is_pressed_again_counts(table):  # noqa: F811
    at_squelch(table)
    tapped = []

    def taps(kind, payload):
        if (kind, payload) == (KEY, SIDE1_UP) and not tapped:
            tapped.append(table.now)
            table.radio.wish({"do": "squelch", "receiver": A, "on": True, "level": 7}, table.now)
            table.now += 0.5
    before(table, taps)
    found = at_squelch(table, seconds=34)
    assert tapped and (found["level"], found["why"]) == (7, "") and table.pretend.level == [7, 4, 2]


# Dry TX

def test_dry_tx_goes_out_before_what_waits(table):  # noqa: F811
    """Many requests wait, as while the channels are read, and the radio is slow."""
    at = []

    def waits(kind, _payload):
        if kind == 0x31:
            at.append(table.now)
        table.now += 0.4
    before(table, waits)
    table.radio.driver.queue.extend([(table.radio.module.many(2, 0), None)] * 30)
    begun = table.now
    table.radio.wish({"do": "dry", "receiver": A, "on": True}, table.now)
    table.run(20)
    assert len(at) == 1 and at[0] - begun <= 2


def test_dry_tx_does_not_cut_a_text(table):  # noqa: F811
    driver = table.radio.driver
    driver.queue.appendleft(((table.radio.module.MORE, b""), None))
    table.radio.wish({"do": "dry", "receiver": A, "on": True}, table.now)
    assert [entry[0][0] for entry in list(driver.queue)[:2]] == [table.radio.module.MORE, 0x31]


@pytest.mark.parametrize("lost", [False, True], ids=["waits", "answer lost"])
def test_dry_tx_does_not_go_out_after_the_page_has_given_up(table, lost):  # noqa: F811
    driver = table.radio.driver
    table.radio.wish({"do": "dry", "receiver": A, "on": True}, table.now)
    if lost:
        table.pretend.silent = True
        while not lines(table):
            table.run(0.1)
    sent = len(lines(table))
    driver.dry_until = table.now - 1
    table.run(2.5)
    table.pretend.silent = False
    table.run(3)
    assert len(lines(table)) == sent and "does not say that Dry TX is on" in table.view["message"]


# A step of the squelch that stays

def test_a_lost_answer_to_the_first_step_is_told(table):  # noqa: F811
    """No pulled cable: only the answer to the first turn of the knob gets lost. Somebody then leaves the page."""
    table.pretend.own = {0: 3}
    lost = lose(table, lambda kind, payload: (kind, payload) == (KEY, knob(1)))
    table.wish(do="squelch", receiver=A, on=True)
    table.run(4)
    table.wish(do="squelch", receiver=A, on=False)
    table.run(12)
    assert lost and table.pretend.own == {0: 4}
    assert table.view["message"] == "Squelch was interrupted. Look at the squelch of channel 1 (Hilltop): it was 3."


def test_a_step_that_the_radio_refuses_is_not_told(table):  # noqa: F811
    right = table.pretend.answer
    table.pretend.answer = lambda kind, payload: (table.radio.module.BUSY, b"") if (kind, payload) == (KEY, knob(1)) else right(kind, payload)
    at_squelch(table)
    table.wish(do="squelch", receiver=A, on=False)
    table.run(40)
    assert table.pretend.level == [4, 4, 2] and table.view["message"] == ""


def test_the_message_stays_until_somebody_looks_at_that_channel(table):  # noqa: F811
    table.pretend.own = {0: 3}
    broken_at_the_step(table)
    table.tell({A: slot(1)})
    assert "channel 1 (Hilltop): it was 3" in table.view["message"]
    for receiver, there in ((A, True), (B, False)):  # A has another channel now. Then B gets the one it is about
        if receiver == B:
            table.tell({B: slot(0)})
        assert at_squelch(table, receiver, seconds=4)["level"] is not None
        table.wish(do="squelch", receiver=receiver, on=False)
        table.run(3)
        assert ("it was 3" in table.view["message"]) is there


def test_two_of_them_are_both_told(table):  # noqa: F811
    table.pretend.own = {0: 3}
    broken_at_the_step(table)
    broken_at_the_step(table, B)
    assert "it was 3" in table.view["message"]
    for receiver, then in ((A, "squelch of B, it may be a step higher"), (B, "")):
        at_squelch(table, receiver, seconds=4)
        table.wish(do="squelch", receiver=receiver, on=False)
        table.run(3)
        assert then in table.view["message"] and bool(table.view["message"]) is bool(then)


def test_a_level_of_a_channel_says_nothing_about_the_one_of_the_receiver(table):  # noqa: F811
    broken_at_the_step(table)
    table.pretend.own = {1: 7}
    for channel, there in ((1, True), (0, False)):
        table.tell({A: slot(channel)})
        assert at_squelch(table, seconds=4)["stored"] is there
        table.wish(do="squelch", receiver=A, on=False)
        table.run(3)
        assert ("squelch of A, it may be a step higher" in table.view["message"]) is there


def test_of_the_same_channel_the_first_level_counts(table):  # noqa: F811
    table.pretend.own = {0: 3}
    broken_at_the_step(table)
    broken_at_the_step(table)
    assert table.pretend.own == {0: 5} and "it was 3" in table.view["message"]


# Which radio it is

def test_another_radio_is_not_tuned_while_its_answer_is_late(program, talk, tmp_path):  # noqa: F811
    table = Table(program, talk, connect=False)  # noqa: F811
    table.radio.unit = program.Unit(tmp_path)
    table.radio.unit.keep(bytes(range(50, 62)))
    lost = lose(table, lambda kind, _: kind == INFO, 2)
    table.radio.connect()
    for tenth in range(100):
        table.run(0.1)
        if table.radio.driver.state == "ready" and not table.radio.driver.receivers:
            table.tell(RECEIVERS)
        if not tenth % 10:
            table.radio.wish({"do": "step", "receiver": A, "by": 1}, table.now)
    assert table.radio.swapped is True and len(lost) == 2 and not [payload for kind, payload in table.pretend.heard if kind == 0x35]


def test_a_busy_radio_is_asked_again_which_one_it_is(program, talk, tmp_path):  # noqa: F811
    table = Table(program, talk, connect=False)  # noqa: F811
    table.radio.unit = program.Unit(tmp_path)
    table.radio.unit.keep(bytes(range(50, 62)))
    right, asked = table.pretend.answer, []

    def answer(kind, payload):
        if kind == INFO:
            asked.append(table.now)
            if len(asked) <= 3:
                return table.radio.module.BUSY, b""
        return right(kind, payload)
    table.pretend.answer = answer
    table.radio.connect()
    while len(asked) < 3:
        table.run(0.1)
        if table.radio.driver.state == "ready" and not table.radio.driver.receivers:
            table.tell(RECEIVERS)
        table.radio.wish({"do": "step", "receiver": A, "by": 1}, table.now)
        assert table.radio.swapped is None and not table.radio.driver.introduced
    table.run(3)
    assert len(asked) == 4 and asked[1] - asked[0] >= 1 and table.radio.swapped is True
    assert not [payload for kind, payload in table.pretend.heard if kind == 0x35]


def test_a_tap_right_after_the_answer_waits_until_it_is_compared(program, talk, tmp_path):  # noqa: F811
    """radio.py takes a tap before it looks at what the radio has just said."""
    table = Table(program, talk)  # noqa: F811
    table.radio.unit = program.Unit(tmp_path)
    table.radio.unit.keep(bytes(range(50, 62)))
    assert table.radio.driver.unit and table.radio.swapped is None and table.radio.unsure(table.now)


def test_a_driver_that_does_not_tell_gets_some_seconds(program, talk, tmp_path):  # noqa: F811
    table = Table(program, talk)  # noqa: F811
    table.radio.unit = program.Unit(tmp_path, lambda: False)
    table.radio.driver = type("Other", (), {"state": "ready"})()
    table.radio.since = table.now
    assert table.radio.unsure(table.now + 4) and not table.radio.unsure(table.now + 6)


def test_no_active_receiver_and_a_way_that_ends(table):  # noqa: F811
    """The radio can name none, and then there is none to go back to."""
    driver = table.radio.driver
    driver.way, driver.moved = {"been": set()}, (-1, A)
    queue = len(driver.queue)
    driver.stop("It stops.", table.now)
    assert len(driver.queue) == queue and driver.moved is None and driver.way is None
