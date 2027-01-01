"""The settings of the radio in a file, and back. With the pretend radio of the other tests, behind a real pretend cable."""
import json
import os
import pty
import struct
import threading
import tty

import pytest
from conftest import load

LONG = 482
FIRST = bytes(i % 251 for i in range(LONG))


@pytest.fixture
def talk():
    return load("station/radio-ferrite1.py", "driver_ferrite1")


@pytest.fixture
def keeper():
    return load("station/radio-settings.py", "radio_settings")


class Radio:
    """Takes the settings only with the last part, like the real one."""

    def __init__(self, talk):
        self.talk, self.settings, self.coming, self.version = talk, FIRST, b"", b"v0.9.18"
        self.lies, self.deaf_at, self.written = b"", None, 0
        self.end, self.port = pty.openpty()
        tty.setraw(self.end)
        tty.setraw(self.port)
        self.thread = threading.Thread(target=self.live, daemon=True)
        self.thread.start()

    def live(self):
        frames = self.talk.Frames()
        while True:
            try:
                data = os.read(self.end, 4096)
            except OSError:
                return
            for kind, number, payload in frames.feed(data):
                answer = self.answer(kind, payload)
                if answer is not None:
                    body = bytes([kind | 0x80, number]) + answer
                    body += struct.pack("<H", self.talk.checksum(body))
                    os.write(self.end, b"\0" + self.talk.pack(body) + b"\0")

    def answer(self, kind, payload):
        if kind == self.talk.HELLO:
            return bytes([0, 1, 240, 1, len(self.version)]) + self.version + bytes(9)
        if kind == self.talk.READ:
            at = struct.unpack("<BHHB", payload)[2]
            return b"\0" + struct.pack("<H", LONG) + self.settings[at:at + 200]
        at = struct.unpack("<BHHH", payload[:7])[2]
        if at == self.deaf_at:
            return None
        self.written += 1
        self.coming = self.coming[:at] + payload[7:]
        if len(self.coming) == LONG:
            self.settings = self.lies or self.coming
        return b"\0"


@pytest.fixture
def radio(talk):
    return Radio(talk)


def test_keep_and_back(keeper, talk, radio, tmp_path):
    folder = tmp_path / "kept"
    file = keeper.keep(keeper.Link(talk, radio.port), folder)
    assert (radio.written, file.stat().st_mode & 0o777, folder.stat().st_mode & 0o777) == (0, 0o600, 0o700)
    whole = keeper.stored(talk, file)
    assert whole == FIRST
    radio.settings = bytes([9]) + FIRST[1:]
    asked = []
    assert keeper.back(keeper.Link(talk, radio.port, whole), whole, lambda n: asked.append(n)) is None and radio.written == 0 and asked == [1]
    assert keeper.back(keeper.Link(talk, radio.port, whole), whole, lambda n: True) == 1 and radio.settings == FIRST
    assert keeper.back(keeper.Link(talk, radio.port, whole), whole, lambda n: 1 / 0) == 0  # the same already, so nothing is asked


@pytest.mark.parametrize("part", [0, 200, 400])
def test_a_cable_pulled_out_while_writing_changes_nothing(keeper, talk, radio, part):
    radio.settings = before = bytes([9]) + FIRST[1:]
    radio.deaf_at = part
    with pytest.raises(keeper.Trouble, match="as before"):
        keeper.back(keeper.Link(talk, radio.port, FIRST), FIRST, lambda n: True)
    assert radio.settings == before


def test_a_radio_that_keeps_something_else_is_noticed(keeper, talk, radio):
    radio.settings, radio.lies = bytes([9]) + FIRST[1:], bytes([8]) + FIRST[1:]
    with pytest.raises(keeper.Trouble, match="something else"):
        keeper.back(keeper.Link(talk, radio.port, FIRST), FIRST, lambda n: True)


def test_a_file_goes_back_only_to_settings_of_the_same_length(keeper, talk, radio):
    radio.version = b"v0.9.21"
    with pytest.raises(keeper.Trouble, match="another version"):
        keeper.back(keeper.Link(talk, radio.port, FIRST), FIRST, lambda n: True)
    assert radio.written == 0


def test_another_firmware_is_left_alone(keeper, talk, radio, tmp_path):
    radio.version = b"v0.9.19"
    with pytest.raises(keeper.Trouble, match=r"0\.9\.19"):
        keeper.keep(keeper.Link(talk, radio.port), tmp_path / "kept")
    with pytest.raises(keeper.Trouble):
        keeper.back(keeper.Link(talk, radio.port, FIRST), FIRST, lambda n: True)
    assert radio.written == 0 and not (tmp_path / "kept").exists()


@pytest.mark.parametrize("change", [{"version": "0.9.17"}, {"settings": FIRST[1:].hex()}, {"settings": (b"\1" + FIRST[1:]).hex()}, {"sha256": ""}, {"settings": 5}])
def test_a_damaged_file_is_refused(keeper, talk, tmp_path, change):
    file = tmp_path / "file.json"
    file.write_text(json.dumps({"version": "0.9.18", "settings": FIRST.hex(), "sha256": keeper.digest(FIRST), **change}))
    with pytest.raises(keeper.Trouble):
        keeper.stored(talk, file)


def test_only_these_requests_leave(keeper, talk):
    """No key, no command, no beacon, and no writing without the file."""
    link = keeper.Link(talk, 0)
    for kind in range(256):
        for payload in (b"", b"\0", b"\x80\1\xff", struct.pack("<BHHH", 1, 0, 0, LONG) + FIRST[:200]):
            assert not link.allowed(kind, payload)
    link = keeper.Link(talk, 0, FIRST)
    assert link.allowed(talk.WRITE, struct.pack("<BHHH", 1, 0, 0, LONG) + FIRST[:200])
    assert not link.allowed(talk.WRITE, struct.pack("<BHHH", 5, 0, 0, LONG) + FIRST[:200])


@pytest.mark.parametrize("at, word", [(304, "APRS"), (418, "Tracker"), (375, "KISS"), (376, "")])
def test_the_question_names_what_can_transmit(keeper, talk, monkeypatch, capsys, at, word):
    whole = bytes(int(i == at) for i in range(LONG))
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    assert keeper.really(3, keeper.transmits(talk, whole)) is True
    said = capsys.readouterr().out
    assert word in said and ("transmit by itself" in said) is bool(word)

