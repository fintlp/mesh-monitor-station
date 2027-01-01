"""APRS out of the sound of a radio: the tones, the packets, and what is in them."""
import random

import aprs_example as example
import pytest
from conftest import load
from test_radio_rfoundry_net import Table, frame  # noqa: F401

PLACE = "!4903.50N/07201.75W>"


@pytest.fixture
def program():
    return load("station/radio-afsk.py", "radio_afsk")


def heard(program, *lines, now=100.0, **sound):
    ear = program.Ear()
    for line in lines:
        for block in example.blocks(example.sound(example.packet(line), **sound) + [0] * 2400):
            ear.hear(block, now)
    return ear


def said(program, line):
    return program.read(example.packet(line))


@pytest.mark.parametrize("sound", [{}, {"loud": 300}, {"loud": 32000}, {"high": 0.5}, {"high": 0.4, "noise": 0.05}, {"high": 1.8}, {"noise": 0.2}, {"hum": 1.4}, {"speed": 1206}, {"speed": 1194}, {"flags": 12}])
def test_a_packet_as_different_radios_play_it(program, sound):
    ear = heard(program, f"N0CALL-7>APRS,WIDE1-1:{PLACE}Hello", **sound)
    assert ear.packets == 1, "found in several ways, and counted once"
    one, = ear.stations(100)
    assert (one["name"], one["symbol"], one["times"], one["text"], one["path"]) == ("N0CALL-7", "/>", 1, "Hello", "WIDE1-1")
    assert one["place"] == pytest.approx((49.05833, -72.02917), abs=1e-4)


def test_most_packets_come_through_the_noise(program):
    lines = [f"N0CALL-{number}>APRS:>number {number}" for number in range(1, 16)]
    assert len(heard(program, *lines, noise=0.2).stations(100)) >= 14


def test_noise_and_speech_are_no_packet(program):
    chance, ear = random.Random(1), program.Ear()
    for _ in range(50 * 20):
        ear.hear([chance.randint(-9000, 9000) for _ in range(160)], 0)
    assert ear.packets == 0 and ear.stations(0) == []


def test_a_broken_packet_is_dropped(program):
    good = example.packet(f"N0CALL>APRS:{PLACE}")
    bits = example.bits(good)
    assert program.packet(bits[40 * 8:-24]) is None or program.packet(bits[40 * 8:-24]) == good  # with the zeros still in it
    for at in range(400, len(bits) - 40, 37):
        ways = program.Bits()
        wrong = [*bits[:at], bits[at] ^ 1, *bits[at + 1:]]
        assert [found for bit in wrong if (found := ways.bit(bit))] == []
    ways = program.Bits()
    assert [found for bit in bits if (found := ways.bit(bit))] == [good]


def test_an_endless_packet_does_not_fill_the_memory(program):
    ways = program.Bits()
    for bit in [0, 1, 1, 1, 1, 1, 1, 0] + [0, 1] * 20_000:
        ways.bit(bit)
        assert len(ways.bits or ()) <= 8 * program.LONGEST + 1


def test_the_way_of_a_packet(program):
    one = said(program, "N0CALL>APRS,N0DIGI*,WIDE2-1:>on the hill")
    assert one["path"] == "N0DIGI*,WIDE2-1" and one["text"] == "on the hill"


@pytest.mark.parametrize("line, place, more", [
    ("N0CALL>APRS:=4903.50N/07201.75W-Test /A=001234", (49.05833, -72.02917), {"symbol": "/-", "height": 376, "text": "Test"}),
    ("N0CALL>APRS:@092345z4903.50S/07201.75E>088/036On the way", (-49.05833, 72.02917), {"course": 88, "speed": 67, "text": "On the way"}),
    ("N0CALL>APRS:!490 .  N/07201.75W-", (49.08333, -72.02917), {"symbol": "/-"}),
    ("N0CALL>APRS:=/5L!!<*e7>7PCComment", (49.5, -72.75), {"symbol": "/>", "course": 88, "speed": 67, "text": "Comment"}),
    ("N0CALL>APRS:=/5L!!<*e7OS]S", (49.5, -72.75), {"symbol": "/O", "height": 3049}),
    ("N0CALL>APRS:;LEADER   *092345z4903.50N/07201.75W>088/036", (49.05833, -72.02917), {"name": "LEADER", "speed": 67}),
    ("N0CALL>APRS:)AID #2!4903.50N/07201.75WA", (49.05833, -72.02917), {"name": "AID #2", "symbol": "/A"}),
    ("N0CALL>APRS:!4903.50N/07201.75W_220/004g005t077r000p000P000h50b09900wRSW", (49.05833, -72.02917), {"symbol": "/_", "course": None, "text": "220/004g005t077r000p000P000h50b09900wRSW"}),
    ("N0CALL>APRS:_10090556c220s004g005t077r000p000P000h50b09900wRSW", None, {"symbol": "/_", "text": "c220s004g005t077r000p000P000h50b09900wRSW"}),
    (b"N0CALL>S32U6T,WIDE1-1:`(_fn\"Oj/", (33.42733, -12.129), {"symbol": "/j", "speed": 37, "course": 251}),
    (b"N0CALL>S32U6T:`(_fn\"Oj/`\"4T}Hi", (33.42733, -12.129), {"height": 61, "text": "Hi"}),
    ("N0GATE>APRS:}N0CALL-3>APRS,TCPIP,N0GATE*:!4903.50N/07201.75W-Far", (49.05833, -72.02917), {"name": "N0CALL-3", "path": "N0GATE*", "text": "Far"}),
    ("N0CALL>APRS:!9999.99N/07201.75W-", None, {}), ("N0CALL>APRS:!garbage", None, {"text": "garbage"}), ("N0CALL>APRS:", None, {"text": ""}), ("N0CALL>APRS:T#005,199,000", None, {"text": ""}),
])
def test_what_is_in_a_packet(program, line, place, more):
    """Most of the examples come from the public description of APRS 1.0.1."""
    one = said(program, line)
    assert one["place"] == (None if place is None else pytest.approx(place, abs=0.01)), one
    assert {key: one[key] for key in more} == more


def test_messages_to_other_people_stay_out(program):
    one = said(program, "N0CALL>APRS::N0OTHER  :a private word{12")
    assert one["name"] == "N0CALL" and one["text"] == "" and "private" not in str(one)


def test_what_is_no_aprs(program):
    good = example.packet("N0CALL>APRS:>x")
    for wrong in (b"", good[:5], good[:13], good[:14] + b"\x13\xcc" + good[16:], good[:14], good[:14] + b"\x2f", bytes(300), b"\xff" * 300, good[:7] + bytes(6) + b"\x61" + good[14:]):
        assert program.read(wrong) is None, wrong


def test_nothing_from_the_air_can_stop_it(program):
    chance = random.Random(3)
    heads = [b"!", b"=", b"/092345z", b"@", b"`", b"'", b";", b")", b">", b"_", b"}", b":", b"}N0CALL>APRS:}N0CALL>APRS:", b"!4903.50N/07201.75W>", b"=/5L!!<*e7"]
    for number in range(20_000):
        text = chance.choice(heads) + bytes(chance.choice((chance.randrange(256), chance.randrange(32, 127))) for _ in range(chance.randrange(40)))
        to = "".join(chance.choice("0159ALPSUZK") for _ in range(6)) if number % 2 else "APRS"
        told = said(program, f"N0CALL>{to}:".encode() + text)
        if told and told["place"]:
            assert abs(told["place"][0]) <= 90 and abs(told["place"][1]) <= 180


def test_a_station_keeps_its_place(program):
    ear = heard(program, f"N0CALL>APRS:{PLACE}Hello", "N0BOB>APRS:>here", "N0CALL>APRS:>status")
    first, second = ear.stations(100)
    assert (first["name"], first["times"], first["text"]) == ("N0CALL", 2, "status") and first["place"] and second["name"] == "N0BOB"
    assert ear.stations(100 + 24 * 3600 + 1) == []


def test_an_object_that_its_sender_takes_away(program):
    ear = heard(program, "N0CALL>APRS:;LEADER   *092345z4903.50N/07201.75W>", "N0CALL>APRS:;LEADER   _092345z4903.50N/07201.75W>")
    assert ear.packets == 2 and ear.stations(100) == []


def test_not_more_stations_than_the_page_takes(program):
    ear = program.Ear()
    for number in range(300):
        ear.take(example.packet(f"N{number}>APRS:>x"), number)
    assert len(ear.every) == 200 and ear.stations(300)[0]["name"] == "N299"


# On the page, over the sound of the radio

def play(table, *lines):
    for line in lines:
        for block in example.blocks(example.sound(example.packet(line)) + [0] * 480):
            table.run(0.02 * 2.5, frame(2, b"A\0" + b"".join(value.to_bytes(2, "little", signed=True) for value in block)))


@pytest.fixture
def table():
    table = Table()
    table.pretend.views["core"]["rx_hz"] = table.pretend.views["channel"]["ch.rx_hz"] = 144_800_000
    table.run(2)
    return table


def test_on_the_frequency_of_aprs_the_station_listens_by_itself(table):
    view = table.run(1)
    assert table.pretend.open and table.pretend.words == [(1, b"a1")] and view["receivers"][0]["use"] == "APRS" and view["aprs"]["stations"] == []
    play(table, f"N0CALL-7>APRS,N0DIGI*:{PLACE}Hello")
    view = table.run(0.5)
    one, = view["aprs"]["stations"]
    assert (one["name"], one["kind"], one["via"], one["text"], one["km"]) == ("N0CALL-7", "car", "N0DIGI", "Hello", None)
    assert view["sound"]["on"] is False and table.speaker.heard == b"", "nobody wants to hear it"
    table.radio.stand(None, (49.0, -72.0))
    assert table.run(0.5)["aprs"]["stations"][0]["km"] == 7


def test_on_every_other_frequency_nothing_is_decoded(table):
    play(table, f"N0CALL>APRS:{PLACE}")
    table.pretend.views["core"]["rx_hz"] = table.pretend.views["channel"]["ch.rx_hz"] = 433_550_000
    view = table.run(2)
    assert not table.pretend.open and table.pretend.words[-1][0] == 8 and view["receivers"][0]["use"] == ""
    assert len(view["aprs"]["stations"]) == 1, "what was heard stays for a day"
    table.listen()
    play(table, f"N0BOB>APRS:{PLACE}")
    assert len(table.run(0.5)["aprs"]["stations"]) == 1 and table.speaker.heard


def test_listening_and_decoding_together(table):
    table.listen()
    play(table, f"N0CALL>APRS:{PLACE}")
    table.listen(False)
    assert table.pretend.open and table.speaker.heard and len(table.run(0.5)["aprs"]["stations"]) == 1, "the sound goes on for the decoder"


def test_when_another_program_listens_it_tries_again_later(table):
    table.pretend.busy = True
    table.radio.lost(table.now, "silent")
    table.radio.connect()
    asked = table.pretend.asked.count("/ws")
    view = table.run(5)
    assert "Another program" in view["message"] and table.pretend.asked.count("/ws") == asked + 1
    table.run(60)
    assert table.pretend.asked.count("/ws") == asked + 2
    table.pretend.busy = False
    table.run(62)
    assert table.pretend.open


def test_the_stations_outlast_a_short_break(table):
    play(table, f"N0CALL>APRS:{PLACE}")
    table.radio.lost(table.now, "silent")
    table.radio.connect()
    assert len(table.run(3)["aprs"]["stations"]) == 1
