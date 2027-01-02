"""The dial of the page Channels: the needle stops at saved stations, the knob goes step by step, and the radio is tuned when a needle is let go. All stations are invented."""
import math
import re

import pytest
import station as pretend
from playwright.sync_api import expect

WAYS = [("mouse", "lying"), ("finger", "lying"), ("mouse", "upright"), ("finger", "upright")]
every_way = pytest.mark.parametrize(("way", "size"), WAYS, ids=[f"{way}-{size}" for way, size in WAYS])
FULL_ZONE = 30
NAMES = ("Hill", "Lake", "Ridge", "Tower", "Valley", "Gate", "Quarry", "Harbour", "Forest", "Bridge", "Chapel", "Meadow")
# Where a receiver or a saved name is on the plate, in pixels of the page.
NEEDLE = """(letter) => {
  const disc = [...document.querySelectorAll(".plate .needle")].find((node) => node.textContent === letter && node.style.display !== "none");
  const box = disc && disc.querySelector("circle").getBoundingClientRect();
  return box && [box.x + box.width / 2, box.y + box.height / 2];
}"""
NAME = """(name) => {
  const box = [...document.querySelectorAll(".plate .name")].find((node) => node.textContent === name && node.getClientRects().length).getBoundingClientRect();
  return [box.x + box.width / 2, box.y + box.height / 2];
}"""
# Names that lie over each other, or stick out of the plate.
UNTIDY = """() => {
  const plate = document.querySelector(".plate").getBoundingClientRect();
  const names = [...document.querySelectorAll(".plate .name")].filter((node) => getComputedStyle(node).visibility === "visible" && node.getClientRects().length)
    .map((node) => [node.textContent, node.getBoundingClientRect()]);
  const wide = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 5;
  return [...names.filter(([, a]) => a.left < plate.left || a.right > plate.right + 1 || a.top < plate.top - 2 || a.bottom > plate.bottom).map(([name]) => `${name} sticks out`),
    ...names.flatMap(([one, a], i) => names.slice(i + 1).filter(([, b]) => wide(a, b)).map(([other]) => `${one} over ${other}`))];
}"""


@pytest.fixture
def tunable(shared):
    """A station of its own, because the other tests expect the receivers of theirs where they were."""
    return shared("dial")


def dial(hand, station, letter="A"):
    """The dial for a receiver, with A on Hilltop and B on Calling 70 cm."""
    station.radio.vfo.clear()
    station.radio.at.update({0: 0, 1: 11})
    hand.press(hand.page.locator("#bar").get_by_role("button", name="Radio"))
    hand.press(re.compile("^A, "))
    hand.sees("145.600")
    hand.press("Channels")
    hand.press("Dial")
    expect(hand.page.locator(".plate .name.on:visible")).to_have_text("Hilltop")  # the zone has come
    reads(hand, "145.600 MHz", "Hilltop", "Channel loaded")
    if letter != "A":
        hand.press(re.compile(f"^{letter}, "))


def reads(hand, frequency, name, about):
    expect(hand.page.locator(".where h2")).to_have_text(frequency)
    expect(hand.page.locator(".where > div")).to_have_text(name + about)
    hand.fits()


def tuned(station, number, frequency=None, channel=None):
    """What the radio itself is on: a frequency in steps of 10 Hz, or a channel."""
    station.wait(lambda: station.radio.vfo.get(number) == frequency and (frequency or station.radio.at[number] == channel), f"{frequency or channel}, it is {station.radio.vfo} {station.radio.at}")


def drag(hand, start, end, before_the_end=None):
    """Takes something at one place to another, and looks before it lets go."""
    way = [(start[0] + (end[0] - start[0]) * step / 8, start[1] + (end[1] - start[1]) * step / 8) for step in range(1, 9)]
    if hand.way == "finger":
        hand.touch("touchStart", [{"x": start[0], "y": start[1]}])
    else:
        hand.page.mouse.move(*start)
        hand.page.mouse.down()
    for x, y in way:
        hand.touch("touchMove", [{"x": x, "y": y}]) if hand.way == "finger" else hand.page.mouse.move(x, y)
        hand.page.wait_for_timeout(20)
    if before_the_end:
        before_the_end()
    hand.touch("touchEnd", []) if hand.way == "finger" else hand.page.mouse.up()


def turn(hand, steps):
    """The dot of the knob goes round, 12 degrees for a step, and a little more, because a hand is not exact."""
    box = hand.page.get_by_role("slider", name="Tuning knob").bounding_box()
    middle, far = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2), box["width"] * 0.35
    at = lambda degrees: (middle[0] + far * math.sin(math.radians(degrees)), middle[1] - far * math.cos(math.radians(degrees)))  # noqa: E731
    whole = steps * 12 + math.copysign(4, steps)
    parts = [at(whole * part / 12) for part in range(13)]
    if hand.way == "finger":
        hand.touch("touchStart", [{"x": parts[0][0], "y": parts[0][1]}])
        for x, y in parts[1:]:
            hand.touch("touchMove", [{"x": x, "y": y}])
        return hand.touch("touchEnd", [])
    hand.page.mouse.move(*parts[0])
    hand.page.mouse.down()
    for part in parts[1:]:
        hand.page.mouse.move(*part)
    hand.page.mouse.up()


@every_way
def test_the_needle_stops_only_at_saved_stations(show, tunable, way, size):
    """While it moves, only the page follows. The radio is tuned when somebody lets go."""
    hand = show(tunable, way, size)
    dial(hand, tunable)
    start, lake = hand.page.evaluate(NEEDLE, "A"), hand.page.evaluate(NAME, "Lakeside")

    def still_there():
        reads(hand, "145.725 MHz", "Lakeside", "Channel loaded")
        hand.page.wait_for_timeout(700)
        assert tunable.radio.at[0] == 0 and not tunable.radio.vfo

    drag(hand, start, (lake[0] - 12, start[1]), still_there)
    tuned(tunable, 0, channel=1)
    hand.page.wait_for_timeout(1200)
    reads(hand, "145.725 MHz", "Lakeside", "Channel loaded")
    expect(hand.page.locator(".plate .name.on:visible")).to_have_text("Lakeside")
    name = hand.page.evaluate(NAME, "North Ridge")  # a tap on a name, on another band
    hand.press_at(*name)
    tuned(tunable, 0, channel=2)
    reads(hand, "438.775 MHz", "North Ridge", "Channel loaded")


@every_way
def test_the_knob_goes_step_by_step(show, tunable, way, size):
    """Also between the stations. On a saved one it loads the channel."""
    hand = show(tunable, way, size)
    dial(hand, tunable)
    turn(hand, 1)
    tuned(tunable, 0, frequency=14561250)
    reads(hand, "145.6125 MHz", "Between stations", "Tuned by frequency")
    turn(hand, 3)
    tuned(tunable, 0, channel=5)
    reads(hand, "145.650 MHz", "River Valley", "Channel loaded")
    hand.press("Steps of the knob: 12.5 kHz")
    turn(hand, -1)
    tuned(tunable, 0, frequency=14562500)
    hand.press("Steps of the knob: 25 kHz")
    turn(hand, -1)
    tuned(tunable, 0, frequency=14562000)
    hand.press("Steps of the knob: 5 kHz")
    expect(hand.page.get_by_role("button", name="Steps of the knob: 12.5 kHz")).to_be_visible()
    for _ in range(3):  # to the end of the scale, and no further
        turn(hand, -4)
    reads(hand, "145.550 MHz", "Between stations", "Tuned by frequency")


@every_way
def test_from_station_to_station(show, tunable, way, size):
    hand = show(tunable, way, size)
    dial(hand, tunable)
    for frequency, name in (("145.650", "River Valley"), ("145.725", "Lakeside"), ("145.775", "Quarry"), ("438.775", "North Ridge")):
        hand.press("Next station")
        reads(hand, f"{frequency} MHz", name, "Channel loaded")
    tuned(tunable, 0, channel=2)
    hand.press("Station before")
    tuned(tunable, 0, channel=7)
    hand.press("Only 70 cm")
    expect(hand.page.locator(".plate .name").filter(has_text="Quarry")).to_have_count(0)
    reads(hand, "145.775 MHz", "Quarry", "Not on this dial")
    hand.press("All bands")
    reads(hand, "145.775 MHz", "Quarry", "Channel loaded")


@every_way
def test_a_zone_tunes_nothing(show, tunable, way, size):
    """It only changes what is printed. Another receiver has a needle of its own."""
    hand = show(tunable, way, size)
    dial(hand, tunable)
    hand.press("Simplex")
    reads(hand, "145.600 MHz", "Hilltop", "Not on this dial")
    assert hand.page.evaluate(NEEDLE, "A") is None
    hand.page.wait_for_timeout(600)
    assert tunable.radio.at == {0: 0, 1: 11} and not tunable.radio.vfo
    hand.press_at(*hand.page.evaluate(NEEDLE, "B"))
    reads(hand, "433.500 MHz", "Calling 70 cm", "Channel loaded")
    hand.press("Next station")
    tuned(tunable, 1, channel=10)
    assert tunable.radio.at[0] == 0
    hand.press("List")
    hand.sees("Channel for B")
    hand.press("Dial")
    hand.press("Back")
    hand.sees("Last minute")


@every_way
def test_only_the_frequency_fits(show, tunable, way, size):
    """The name is in italics then, and the key loads the channel."""
    hand = show(tunable, way, size)
    dial(hand, tunable)
    tunable.radio.vfo[0] = 14572500
    reads(hand, "145.725 MHz", "Lakeside", "Channel not loaded")
    expect(hand.page.locator(".plate .name.fits")).to_have_text("Lakeside")
    hand.press("Next station")
    tuned(tunable, 0, channel=1)
    reads(hand, "145.725 MHz", "Lakeside", "Channel loaded")
    expect(hand.page.locator(".plate .name.fits")).to_have_count(0)


def test_the_knob_with_a_keyboard(show, tunable):
    hand = show(tunable, "mouse")
    dial(hand, tunable)
    knob = hand.page.get_by_role("slider", name="Tuning knob")
    knob.focus()
    for key in ("ArrowRight", "ArrowUp", "ArrowLeft"):
        hand.page.keyboard.press(key)
        hand.page.wait_for_timeout(600)  # new numbers come in, and the knob keeps the focus
    tuned(tunable, 0, frequency=14561250)
    expect(knob).to_have_attribute("aria-valuetext", "145.6125 MHz, between stations")


@pytest.mark.parametrize("size", ["lying", "upright"])
def test_a_full_zone(show, stations, monkeypatch, size):
    """Many stations, more bands than fit, several on one frequency: no name lies over another, and the chosen one always has its name."""
    bands = ((14400000, 2500, 24), (43000000, 12500, 24), (11800000, 90000, 9), (8800000, 190000, 8), (15600000, 2500, 8), (2696500, 1000, 5))
    zone, channels = {FULL_ZONE: "Everything"}, {}
    for band, (first, step, count) in enumerate(bands):
        for i in range(count):
            channels[200 + len(channels)] = (FULL_ZONE, first + step * (i // 2 if i < 6 else i), f"{NAMES[i % 12]} {NAMES[(i * 5 + band) % 12]}"[:16])
    monkeypatch.setattr(pretend, "MORE_ZONES", zone)
    monkeypatch.setattr(pretend, "MORE_CHANNELS", channels)
    one = stations(f"full-zone-{size}", meshes=())
    one.radio.at[0] = 200
    hand = show(one, "mouse", size)
    hand.press("Channels")
    hand.press("Dial")
    expect(hand.page.locator(".where > div")).to_contain_text("1 of 2 on this frequency")
    expect(hand.page.locator(".plate .band")).to_have_count(6)
    for _ in range(14):
        hand.page.get_by_role("button", name="Next station").click()
        loaded = hand.page.locator(".where > div > div").inner_text()
        assert loaded in hand.page.locator(".plate .name.on:visible").all_text_contents()
        assert hand.page.evaluate(UNTIDY) == []
        hand.fits()
    hand.press("Only FM")
    hand.press("Next station")
    assert hand.page.evaluate(NEEDLE, "A")
    assert hand.page.evaluate(UNTIDY) == []


def test_only_show(show, tunable):
    """When the right to tune goes while the dial is open, it shows where the receivers are, and nothing moves them."""
    def change(route):
        data = route.fetch().json()
        route.fulfill(json={**data, "data": {**data["data"], "tune": False}})

    hand = show(tunable, "mouse")
    dial(hand, tunable)
    hand.page.route(re.compile(r"/addon\.json"), change)
    reads(hand, "145.600 MHz", "Hilltop", "Tuning is switched off.")
    expect(hand.key("Next station")).to_be_disabled()
    drag(hand, hand.page.evaluate(NEEDLE, "A"), hand.page.evaluate(NAME, "Lakeside"))
    turn(hand, 3)
    hand.page.wait_for_timeout(800)
    reads(hand, "145.600 MHz", "Hilltop", "Tuning is switched off.")
    assert tunable.radio.at == {0: 0, 1: 11} and not tunable.radio.vfo
    hand.page.unroute_all(behavior="wait")


@pytest.mark.parametrize("size", ["lying", "upright"])
def test_a_needle_is_no_swipe(show, shared, size):
    """From four sources on, a finger that goes sideways turns to the next one, but not on the dial."""
    one = shared("dial-many", meshes=("meshcore",), direct=("meshtastic", "meshtastic-2"), radio=2)
    hand = show(one, "finger", size)
    radio = one.radios[0]
    radio.vfo.clear()
    radio.at[0] = 0
    hand.press(hand.page.locator("#bar .many button").filter(has_text="Radio"))
    hand.press("Channels")
    hand.press("Dial")
    drag(hand, hand.page.evaluate(NEEDLE, "A"), hand.page.evaluate(NAME, "Quarry"))
    hand.page.wait_for_timeout(500)
    reads(hand, "145.775 MHz", "Quarry", "Channel loaded")
    turn(hand, -2)
    hand.page.wait_for_timeout(500)
    expect(hand.page.locator(".plate")).to_be_visible()


# The frame of the station reads the numbers of an add-on, too. Here its answers come late, as on a busy computer.
LATE = """{
  const { fetch } = window;
  window.fetch = async (path, how) => {
    const late = String(path).includes("addon.json") && /\\/panel\\.js/.test(new Error().stack);
    const answer = await fetch(path, how);
    if (late) await new Promise((done) => setTimeout(done, 700));
    return answer;
  };
}"""


def test_old_numbers_do_not_come_back(show, tunable):
    """The dial went back to the zone from before for a moment, because the frame had drawn the page with older numbers than the page itself had."""
    hand = show(tunable, "mouse", prepare=lambda page: page.add_init_script(LATE))
    dial(hand, tunable)
    for zone, name in (("Simplex", "Calling"), ("Repeaters", "Quarry")) * 3:
        hand.press(zone)
        expect(hand.page.locator(".plate .name").filter(has_text=name).first).to_be_visible()
        assert hand.page.evaluate("""async (name) => {
  for (const end = Date.now() + 1000; Date.now() < end; await new Promise((done) => setTimeout(done, 15)))
    if (![...document.querySelectorAll(".plate .name")].some((node) => node.textContent.startsWith(name))) return false;
  return true;
}""", name), f"{zone} went away again"
