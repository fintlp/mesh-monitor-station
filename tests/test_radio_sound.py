"""Listen: the sound of the receivers on this computer. It is off until somebody taps, nothing is kept, and it can not transmit."""
import array
import json
import math
import re
import struct
import time

import pytest
from conftest import ROOT, load
from ferrite_example import Pretend, radio, slot

SLOW, FAST = 115200, 230400


@pytest.fixture
def program():
    return load("station/radio.py", "addon_radio")


@pytest.fixture
def talk():
    return load("station/radio-ferrite1.py", "driver_ferrite1")


@pytest.fixture
def sound():
    return load("station/radio-sound.py", "addon_radio_sound")


class FakeSpeaker:
    """What the desk uses of the speaker, and all that has come to it."""

    def __init__(self):
        self.found = [{"id": "Device", "name": "USB <b>\x1b[2J speaker", "device": "-"}, {"id": "Headphones", "name": "Headphone socket", "device": "-"}]
        self.output, self.volume, self.heard, self.on, self.why, self.gone, self.starts = self.found[0], 5, b"", False, "", "", 0

    def look(self):
        pass

    def start(self, rate):
        assert rate == 12000
        self.on, self.starts = not self.why, self.starts + 1
        return self.why

    def stop(self):
        self.on = False

    def trouble(self):
        return self.gone

    def feed(self, data):
        assert self.on
        self.heard += data

    def louder(self, volume):
        self.volume = volume

    def choose(self, name):
        self.output = next(one for one in self.found if one["id"] == name)


class Cable:
    """The program and a pretend radio. What is sent at the wrong speed gets lost, and the radio then goes back to the slow one, like the real one."""

    def __init__(self, program, talk, tune=True, abilities=6):
        self.now, self.sent, self.speed, self.speeds, self.agreed = 1000.0, [], SLOW, [], -math.inf
        self.pretend, self.speaker = Pretend(talk), FakeSpeaker()
        self.pretend.abilities = abilities
        self.receiver, self.mute, self.last, self.poor = None, False, 0, False
        self.desk = program.Desk(talk, self.sent.append, tune, speaker=self.speaker, pace=self.pace)
        self.desk.connect()
        self.run(3)
        self.desk.feed(self.pretend.tell({"radio": radio(), 0: slot(0), 1: slot(11), 2: slot(30)}), self.now)

    def pace(self, speed):
        self.speed = speed
        self.speeds.append(speed)

    def run(self, seconds):
        for _ in range(int(seconds * 10)):
            self.now += 0.1
            self.desk.turn(self.now)
            while self.sent:
                data, radio = self.sent.pop(0), self.pretend
                if self.speed != radio.speed or self.poor and self.speed == FAST:
                    radio.speed, radio.listened = SLOW, False
                    continue
                before = len(radio.heard)
                answer = radio.feed(data)
                if any(kind == 0x01 for kind, _ in radio.heard[before:]):
                    self.agreed = math.inf
                self.desk.feed(answer, self.now)
                if radio.next_speed:
                    radio.speed, radio.next_speed, self.agreed = radio.next_speed, None, self.now + 3
            if self.now > self.agreed:
                self.pretend.speed, self.agreed = SLOW, math.inf
            if self.pretend.listened and not self.mute and self.speed == self.pretend.speed:
                if self.receiver is not None:
                    self.desk.feed(b"".join(self.pretend.sound(self.receiver) for _ in range(6)), self.now)
                elif self.now - self.last >= 1:
                    self.last = self.now
                    self.desk.feed(self.pretend.sound(), self.now)

    def wish(self, **asked):
        self.desk.wish(asked, self.now)

    @property
    def view(self):
        return self.desk.view(self.now)


@pytest.fixture
def cable(program, talk):
    return Cable(program, talk)


def asked(cable, kind):
    return [payload for one, payload in cable.pretend.heard if one == kind]


def test_it_is_off_until_somebody_taps(cable):
    cable.run(60)
    assert asked(cable, 0x56) == asked(cable, 0x20) == [] and not cable.speaker.on
    assert cable.view["sound"]["on"] is False and set(cable.speeds) == {SLOW}


def test_listening_and_the_way_back(cable):
    cable.receiver = 1
    cable.wish(do="listen", on=True)
    cable.run(2)
    assert asked(cable, 0x20) == [struct.pack("<I", FAST)] and asked(cable, 0x56) == [b"\1"] and cable.speed == cable.pretend.speed == FAST
    now = cable.view["sound"]
    assert (now["on"], now["comes"], now["hears"]) == (True, True, 1) and set(cable.speaker.heard) == {0x90} and len(cable.speaker.heard) % 192 == 0
    assert cable.view["state"] == "ready" and len(cable.view["receivers"]) == 3, "the numbers go on"
    cable.receiver = None
    cable.run(30)
    assert cable.view["sound"]["comes"] is True and cable.view["sound"]["hears"] is None and len(asked(cable, 0x56)) == 1
    before = len(asked(cable, 0x35))
    cable.wish(do="step", receiver=0, by=1)
    cable.run(1)
    assert len(asked(cable, 0x35)) == before + 1, "it can be tuned meanwhile"
    cable.wish(do="listen", on=False)
    assert not cable.speaker.on, "at once"
    cable.run(2)
    assert asked(cable, 0x56) == [b"\1", b"\0"] and cable.speed == cable.pretend.speed == SLOW and cable.view["state"] == "ready"
    cable.run(30)
    assert cable.view["state"] == "ready" and cable.speeds[-3:] == [SLOW, FAST, SLOW]


def test_the_radio_hears_of_its_listener_again(cable, talk):
    """A new speed is a new session, and the radio then tells no state until it is asked."""
    cable.pretend.heard.clear()
    cable.wish(do="listen", on=True)
    cable.run(1)
    kinds = [kind for kind, _ in cable.pretend.heard]
    assert talk.watch() in cable.pretend.heard[kinds.index(0x01):]


def test_only_showing_can_listen_too(program, talk):
    cable = Cable(program, talk, tune=False)
    cable.wish(do="listen", on=True)
    cable.run(2)
    assert cable.view["sound"]["comes"] is True and cable.view["tune"] is False


def test_a_radio_without_sound(program, talk):
    cable = Cable(program, talk, abilities=4)
    cable.wish(do="listen", on=True)
    cable.run(5)
    assert cable.view["sound"] is None and "listen" not in cable.view["can"] and not cable.speaker.on and asked(cable, 0x20) == []


@pytest.mark.parametrize("wish", [{"do": "listen"}, {"do": "listen", "on": 1}, {"do": "volume", "to": 11}, {"do": "volume", "to": -1}, {"do": "volume", "to": True}, {"do": "volume", "to": "5"},
                                  {"do": "output", "to": "null; reboot"}, {"do": "output", "to": ["Device"]}, {"do": "output"}])
def test_strange_wishes(cable, wish):
    cable.wish(**wish)
    cable.run(1)
    assert not cable.speaker.on and cable.speaker.volume == 5 and cable.speaker.output["id"] == "Device"


def test_volume_and_output(cable):
    cable.wish(do="listen", on=True)
    cable.wish(do="volume", to=8)
    cable.wish(do="output", to="Headphones")
    cable.run(1)
    now = cable.view["sound"]
    assert (now["volume"], now["output"], cable.speaker.starts) == (8, "Headphones", 2)
    assert "\x1b" not in json.dumps(now["outputs"]) and "\\u001b" not in json.dumps(now["outputs"])


def test_no_output(cable):
    cable.speaker.why = "There is no headphone and no speaker."
    cable.wish(do="listen", on=True)
    cable.run(1)
    assert cable.view["message"] == cable.speaker.why and cable.view["sound"]["on"] is False and asked(cable, 0x20) == []


def test_the_speaker_goes_away(cable):
    cable.wish(do="listen", on=True)
    cable.run(2)
    cable.speaker.gone = "The headphone or speaker does not answer."
    cable.run(3)
    assert cable.view["sound"]["on"] is False and "does not answer" in cable.view["message"] and cable.speed == SLOW


def test_the_radio_sends_no_sound(cable):
    cable.mute = True
    cable.wish(do="listen", on=True)
    cable.run(20)
    assert cable.view["sound"]["on"] is False and not cable.speaker.on and cable.view["state"] == "ready" and cable.speed == SLOW
    assert asked(cable, 0x56)[:2] == [b"\1", b"\1"], "it has asked once more"


def test_a_cable_that_is_too_slow(cable):
    """The answer at the new speed never comes. Then everything goes on as before, without sound."""
    cable.wish(do="listen", on=True)
    cable.poor = True
    cable.run(30)
    assert cable.view["state"] == "ready" and cable.view["sound"]["on"] is False and not cable.speaker.on and cable.speed == cable.pretend.speed == SLOW


def test_after_a_short_break_it_goes_on_once(cable):
    cable.wish(do="listen", on=True)
    cable.run(3)
    cable.pretend.speed, cable.pretend.listened = SLOW, False  # one bad byte, and the radio is back at the slow speed
    cable.run(20)
    assert cable.view["sound"]["comes"] is True and cable.speaker.on and cable.speed == FAST
    cable.pretend.speed, cable.pretend.listened = SLOW, False
    cable.run(20)
    assert cable.view["sound"]["on"] is False and not cable.speaker.on and cable.view["state"] == "ready", "not again and again"


@pytest.mark.parametrize("how", ["rest", "unplugged"])
def test_let_go_and_a_pulled_cable_end_it(cable, how):
    cable.wish(do="listen", on=True)
    cable.run(3)
    if how == "rest":
        cable.wish(do="rest", on=True)
        assert not cable.speaker.on
        cable.wish(do="rest", on=False)
    else:
        cable.desk.lost(cable.now, "unplugged")
        assert not cable.speaker.on
        cable.desk.connect()
    cable.run(15)
    assert cable.view["state"] == "ready" and cable.view["sound"]["on"] is False and not cable.speaker.on


def test_it_waits_while_the_radio_holds_a_key(cable, talk):
    """A new session in the middle of the squelch page would leave SIDE1 held."""
    cable.wish(do="squelch", receiver=0, on=True)
    cable.run(1)
    assert cable.desk.driver.hold
    cable.wish(do="listen", on=True)
    cable.run(1)
    assert asked(cable, 0x20) == []
    cable.wish(do="squelch", receiver=0, on=False)
    cable.run(4)
    assert cable.view["sound"]["comes"] is True and not cable.pretend.held


# The speaker

CARDS = """ 0 [Headphones     ]: bcm2835_headpho - bcm2835 Headphones
                      bcm2835 Headphones
 1 [vc4hdmi        ]: vc4-hdmi - vc4-hdmi
                      vc4-hdmi
 2 [Device         ]: USB-Audio - Example USB Headphone
                      Example USB Headphone at usb-1, full speed
 3 [Microphone     ]: USB-Audio - Only a microphone
                      Only a microphone at usb-2, full speed
"""


@pytest.fixture
def cards(tmp_path):
    for name in ("card0/pcm0p", "card1/pcm0p", "card2/pcm0p", "card2/pcm0c", "card3/pcm0c"):
        (tmp_path / "cards" / name).mkdir(parents=True)
    (tmp_path / "cards" / "cards").write_text(CARDS)
    return tmp_path / "cards"


@pytest.fixture
def player(tmp_path):
    """Writes down what it gets, as fast as it comes."""
    file = tmp_path / "player"
    file.write_text(f'#!/bin/sh\necho "$@" > {tmp_path}/words\nexec cat > {tmp_path}/played\n')
    file.chmod(0o755)
    return file


def test_the_outputs(sound, cards, tmp_path):
    assert [(one["name"], one["device"]) for one in sound.outputs(cards)] == [("Example USB Headphone", "plughw:CARD=Device,DEV=0"), ("Headphone socket", "plughw:CARD=Headphones,DEV=0")]
    assert sound.outputs(tmp_path / "nothing") == []


def test_g711(sound):
    """The corners of the standard, and that every code is larger than the one before."""
    assert [sound.linear(code) for code in (0x00, 0x80, 0xFF, 0x7F, 0xFE, 0x8F)] == [-32124, 32124, 0, 0, 8, 16764]
    assert [sound.linear(code) for code in range(0x80, 0x100)] == sorted((sound.linear(code) for code in range(0x80, 0x100)), reverse=True)
    assert max(sound.table(10)) == 32124 and set(sound.table(0)) == {0} and 0 < max(sound.table(1)) < 600


def test_it_plays_in_time(sound, cards, player, tmp_path):
    speaker = sound.Speaker(tmp_path, cards, str(player))
    speaker.louder(10)
    assert speaker.start(12000) == ""
    speaker.feed(bytes([0x80]) * 6000)
    time.sleep(1)
    speaker.stop()
    played = array.array("h", (tmp_path / "played").read_bytes())
    assert played.count(32124) == 6000 and set(played) == {0, 32124}, "all of it, once, and silence around it"
    assert 0.9 * 12000 < len(played) < 1.6 * 12000, "a player that takes everything at once does not get more than the time that has passed"
    words = (tmp_path / "words").read_text()
    assert "-D plughw:CARD=Device,DEV=0" in words and "S16_LE" in words and "-r 12000" in words
    assert not list(tmp_path.rglob("*.wav")) and speaker.process is None


def test_a_very_short_call_is_heard_and_old_sound_is_not(sound, cards, player, tmp_path):
    speaker = sound.Speaker(None, cards, str(player))
    speaker.feed(bytes([0x80]) * 192)
    assert set(speaker.take(240)) == {0xFF}, "it waits a moment for more"
    speaker.came -= 0.25
    assert speaker.take(240).count(0x80) == 192
    speaker.feed(bytes(12000))
    assert len(speaker.waiting) == 2400, "it does not lag behind"


def test_what_is_kept(sound, cards, tmp_path):
    speaker = sound.Speaker(tmp_path, cards)
    speaker.louder(7)
    speaker.choose("Headphones")
    again = sound.Speaker(tmp_path, cards)
    assert (again.volume, again.output["id"], again.process) == (7, "Headphones", None)
    for wrong in ("{", "[]", '{"volume": 99, "output": "Device"}', '{"volume": true, "output": "Device"}', '{"volume": 4, "output": 4}'):
        (tmp_path / "sound.json").write_text(wrong)
        assert sound.Speaker(tmp_path, cards).volume == 5


def test_a_player_that_ends(sound, cards, tmp_path):
    file = tmp_path / "busy"
    file.write_text("#!/bin/sh\necho 'audio open error: Device or resource busy' >&2\nexit 1\n")
    file.chmod(0o755)
    speaker = sound.Speaker(None, cards, str(file))
    assert speaker.start(12000) == ""
    speaker.process.wait(5)
    assert speaker.trouble() == "Something else is using this output." and speaker.process is None and speaker.trouble() == ""
    assert "missing" in sound.Speaker(None, cards, str(tmp_path / "nothing")).start(12000)
    assert "no headphone" in sound.Speaker(None, tmp_path / "nothing").start(12000)


def test_only_the_player_is_started():
    source = (ROOT / "station/radio-sound.py").read_text()
    assert source.count("subprocess.") == source.count("subprocess.Popen") + source.count("subprocess.PIPE") + source.count("subprocess.DEVNULL") and source.count("subprocess.Popen") == 1
    assert not re.search(r"shell=|os\.system|/dev/snd|arecord", source)
