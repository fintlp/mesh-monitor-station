"""Through all pages, by mouse, finger and keyboard, lying and upright, while new numbers keep coming in."""
import http.client
import json
import re

import pytest
from hands import STICKS_OUT
from playwright.sync_api import expect
from station import PIN, RADIO

WAYS = [("mouse", "lying"), ("finger", "lying"), ("keyboard", "lying"), ("finger", "upright")]
every_way = pytest.mark.parametrize(("way", "size"), WAYS, ids=[f"{way}-{size}" for way, size in WAYS])


@every_way
def test_the_pages_of_the_meshes(show, full, way, size):
    hand = show(full, way, size)
    hand.sees("Heard 24 h")
    hand.press("Meshtastic")
    hand.sees("Dinner is ready!")
    for page, words in (("Radio", "Noise"), ("Traffic", "Positions"), ("Stations", "Hilltop Router"), ("GPS", "IO91XL"), ("Live", "Heard 1 h")):
        hand.press(hand.page.locator(".pages").get_by_role("button", name=page, exact=True))
        hand.sees(words)
    hand.press("MeshCore")
    hand.sees("Blue sky up here")
    hand.press("Home")
    hand.sees("Heard 24 h")
    hand.press("Messages")
    hand.sees("Dinner is ready!")
    hand.press("LongFast")
    hand.sees("Good reception down here today")
    expect(hand.page.locator("#main")).not_to_contain_text("Dinner")
    hand.press("What happened")
    hand.sees("Noise is higher than usual")
    hand.press("Connection")
    hand.sees("192.0.2.10")
    hand.press("Back")
    hand.sees("What happened")


@every_way
def test_the_pages_of_the_radio(show, full, way, size):
    hand = show(full, way, size)
    hand.press(hand.page.locator("#bar").get_by_role("button", name="Radio"))
    hand.sees("Last minute")
    hand.press("Channels")
    hand.sees("Channel for A")
    hand.press("Back")
    hand.press("Frequency")
    for digit in "145.5":
        hand.press(hand.page.locator(".pad").get_by_role("button", name=digit, exact=True))
    expect(hand.page.locator("#main .dots")).to_have_text("145.5")
    hand.press("Back")
    hand.press("Mode")
    hand.sees("The channel stays as it is stored")
    hand.press("Back")
    hand.press("Pictures")
    hand.sees("No picture yet")
    hand.press("Back")
    shown = lambda what: full.wait(lambda: (one := full.read("/gps.json")["radios"][0])[what] and one[what]["ageS"] < 5, what)  # noqa: E731
    full.radio.screen = "GPS"
    shown("detail")
    hand.press(hand.page.locator("#main").get_by_role("button", name="GPS", exact=True))
    for words in ("3D fix", "IO91WM", "36 m", "54 km/h", "south-west"):
        hand.sees(words)
    full.radio.screen = "Sky"
    shown("sky")
    hand.sees("grey: not used")
    full.radio.screen = None
    hand.press("Back")
    hand.press(re.compile("^C, 144.800"))
    hand.sees("N0CALL-9")
    hand.press("APRS messages")
    hand.sees("Back at seven, see you there")
    hand.press("Messages")
    hand.sees("On the way to the top")
    hand.press("Home")
    hand.sees("Heard 24 h")


@pytest.mark.parametrize("size", ["lying", "upright"])
@pytest.mark.parametrize("way", ["mouse", "finger", "keyboard"])
def test_dry_tx(show, stations, way, size):
    hand = show(stations(f"dry-{way}-{size}"), way, size)
    hand.press(hand.page.locator("#bar").get_by_role("button", name="Radio"))
    hand.press("Dry TX")
    hand.sees("The station cannot do that")
    hand.press("Switch it on")
    hand.sees("A very weak signal can still go out")
    expect(hand.page.get_by_role("button", name="Switch it on")).to_have_count(0)  # and no key to switch it off
    hand.press("Back")
    hand.press("Dry TX, on")
    hand.sees("It is on.")


KEEP_PLACES = """() => {
  const places = window.places = [], main = document.querySelector("#main");
  new MutationObserver(() => {
    const key = [...main.querySelectorAll("button")].find((one) => one.textContent === "Let go");
    if (key) places.push(Math.round(key.getBoundingClientRect().x));
  }).observe(main, { childList: true, subtree: true });
}"""


@pytest.mark.parametrize("size", ["lying", "upright"])
def test_the_radio_page_has_its_keys_in_place_at_once(show, stations, size):
    """An upright display got the wide page for a moment, and a quick tap on a key met the calls."""
    hand = show(stations(f"place-{size}"), "mouse", size)
    hand.page.evaluate(KEEP_PLACES)
    hand.press(hand.page.locator("#bar").get_by_role("button", name="Radio"))
    hand.page.wait_for_timeout(1500)
    places = hand.page.evaluate("() => window.places")
    assert len(places) > 1 and len(set(places)) == 1, places


@every_way
def test_what_a_receiver_is_used_for(show, full, way, size):
    hand = show(full, way, size)
    hand.press(hand.page.locator("#bar").get_by_role("button", name="Radio"))
    hand.press(re.compile("^C, 144.800"))
    hand.press("Use receiver C for")
    hand.sees("438.025 MHz")
    hand.press(hand.page.locator("#main").get_by_role("button", name="Pager"))
    hand.sees("No page yet")
    for frequency in ("439.9875", "438.025"):
        hand.press("Frequency of the pager")
        hand.sees("type it in")
        hand.press(re.compile(f"^{frequency} MHz"))
        hand.sees("No page yet")
        hand.press(re.compile(f"^C, {frequency}"))
    hand.press("Frequency of the pager")
    hand.press("Another frequency")
    hand.sees("in between")
    tune = hand.page.locator("#main").get_by_role("button", name="Tune", exact=True)
    for sign in "433.92":
        hand.press(hand.page.locator(".pad").get_by_role("button", name=sign, exact=True))
    expect(tune).to_be_disabled()  # others can have pagers there
    for sign in "←←←←2.125":
        hand.press(hand.page.locator(".pad").get_by_role("button", name=sign, exact=True))
    hand.press(tune)
    hand.sees("No page yet")
    hand.press(re.compile("^C, 432.125"))
    hand.press("Frequency of the pager")
    hand.sees("now 432.125 MHz")
    hand.press(re.compile("^438.025 MHz"))
    hand.press(re.compile("^C, 438.025"))
    hand.press("Use receiver C for")
    hand.press(hand.page.locator("#main").get_by_role("button", name="Channel"))
    expect(hand.page.locator("#main").get_by_role("button", name="Load a channel of this frequency: Calling 2 m")).to_be_visible()
    hand.sees("Calling 2 m")
    hand.press("Use receiver C for")
    hand.press(hand.page.locator("#main").get_by_role("button", name="APRS"))
    hand.sees("Beacons with your position, every 10 min")
    hand.sees("Off: digipeater, automatic reply")
    hand.press("No")
    hand.sees("One at a time")
    assert not full.radio.settings[304]
    hand.press(hand.page.locator("#main").get_by_role("button", name="APRS"))
    hand.press("Yes, APRS")
    for digit in reversed(PIN):
        hand.press(digit)
    hand.press(hand.page.locator("#main").get_by_role("button", name="APRS"))
    hand.sees("Wrong PIN")
    assert not full.radio.settings[304]
    for digit in PIN:
        hand.press(digit)
    hand.press(hand.page.locator("#main").get_by_role("button", name="APRS"))
    hand.sees("N0CALL-9")
    assert [(one[304], one[376]) for one in full.radio.written[-3:]] == [(0, 1), (0, 0), (1, 0)]


@every_way
def test_the_squelch(show, full, way, size):
    hand = show(full, way, size)
    hand.press(hand.page.locator("#bar").get_by_role("button", name="Radio"))
    for receiver, at, level in (("^A, ", 0, 4), ("^C, 144.800", 2, 2)):
        hand.press(re.compile(receiver))
        hand.press(re.compile("^Squelch of "))
        hand.sees("−121 dBm")
        assert full.radio.held
        hand.press("Level 7")
        hand.sees("squelch closed")
        full.wait(lambda at=at: full.radio.level[at] == 7, "the level")
        hand.press(f"Level {level}")
        full.wait(lambda at=at, level=level: full.radio.level[at] == level, "the old level")
        hand.press("Back")
        full.wait(lambda: not full.radio.held, "the key of the radio")
        hand.sees("Last minute")


def on_its_channel(hand, full):
    """The page of receiver A. Another test can have left it on a frequency."""
    full.radio.vfo.clear()
    full.radio.at[0] = 0
    hand.press(hand.page.locator("#bar").get_by_role("button", name="Radio"))
    hand.press(re.compile("^A, "))
    hand.sees("145.600")
    hand.sees("Channel 1")


@every_way
def test_the_saved_name_of_a_typed_frequency(show, full, way, size):
    """In italics as long as only the frequency is the same. A tap shows what the channel would change, and loads it."""
    hand = show(full, way, size)
    on_its_channel(hand, full)
    name = hand.page.locator("#main em").filter(has_text="Hilltop")
    expect(name).to_have_count(0)
    hand.press("Frequency")
    for digit in "145.6":
        hand.press(hand.page.locator(".pad").get_by_role("button", name=digit, exact=True))
    hand.press("Tune")
    expect(name.first).to_have_text("Hilltop")
    expect(name.first).to_have_css("font-style", "italic")
    hand.press("Load a channel of this frequency: Hilltop or 1 more")
    hand.sees("A is tuned by frequency. It sends on 145.600, no tone.")
    hand.sees("Repeaters, NFM, sends on 145.000, tone 88.5")
    hand.sees("Hillside")
    hand.fits()
    hand.press(re.compile("^Hilltop"))
    hand.sees("Channel 1, Repeaters")
    expect(name).to_have_count(0)


@every_way
def test_the_scope(show, full, way, size):
    hand = show(full, way, size)
    on_its_channel(hand, full)
    hand.press("Scope")
    hand.sees("Tap a signal")
    hand.sees("1.5 MHz wide")
    assert full.radio.sweep[1:] == (1250, 120)
    tune = hand.page.locator("#main").get_by_role("button", name="Tune A", exact=True)
    expect(tune).to_be_disabled()
    hand.press("Wider")
    hand.sees("3 MHz wide")
    hand.press("Lower")
    full.wait(lambda: full.radio.sweep[0] < 14500000, "another part of the band")
    hand.press("Higher")
    hand.press("Narrower")
    hand.sees("1.5 MHz wide")
    expect(hand.key("Strongest")).to_be_enabled()  # with the first sweep of this width
    hand.press("Strongest")
    hand.sees("145.725 MHz")
    hand.sees("Lakeside")
    hand.sees("−72 dBm")
    hand.press("Next signal")
    hand.gone("145.725 MHz")
    hand.press("Peaks")
    expect(hand.key("Peaks")).to_have_attribute("aria-pressed", "false")
    hand.press(tune)
    hand.sees("Last minute")
    full.wait(lambda: full.radio.sweep is None, "the end of the scope")
    hand.press("Scope")
    full.wait(lambda: full.radio.sweep, "the scope")
    hand.press("Back")
    full.wait(lambda: full.radio.sweep is None, "the end of the scope")


def test_a_second_tap_on_a_signal_lets_you_hear_it(show, full):
    hand = show(full)
    on_its_channel(hand, full)
    hand.press("Scope")
    hand.press("Wider")
    hand.sees("3 MHz wide")
    expect(hand.key("Strongest")).to_be_enabled()
    picture = hand.page.get_by_role("img", name=re.compile("^Band scope around"))
    size = picture.bounding_box()
    centre, step, bars = full.radio.sweep
    there = ((14572500 - centre) / step + bars / 2 + 0.5) * size["width"] / bars
    picture.click(position={"x": there + 9, "y": size["height"] - 20})  # beside it, as a finger does
    hand.sees("145.725 MHz")
    hand.sees("Tap the signal again")
    picture.click(position={"x": there - 200, "y": 40})  # elsewhere: another mark, and the receiver stays
    hand.gone("145.725 MHz")
    assert full.radio.sweep
    picture.click(position={"x": there, "y": 40})
    hand.sees("145.725 MHz")
    picture.click(position={"x": there + 9, "y": 40})
    hand.sees("The scope pauses")
    full.wait(lambda: full.radio.sweep is None and full.radio.vfo.get(0) == 14572500, "the receiver on the signal")
    expect(hand.page.locator("#main")).to_contain_text(re.compile("145\\.725 MHz.*dBm"))
    hand.page.wait_for_timeout(2500)
    assert full.radio.sweep is None, "the scope waits"
    picture.click(position={"x": there + 9, "y": 40})  # once more: it goes on
    full.wait(lambda: full.radio.sweep == (centre, step, bars), "the same part of the band")
    hand.sees("Noise")
    hand.press("Hear it")
    hand.sees("The scope pauses")
    hand.press("Go on")
    hand.sees("Noise")
    hand.press("Back")
    full.wait(lambda: full.radio.sweep is None and not full.radio.vfo and full.radio.at[0] == 0, "the receiver where it was")
    hand.press("Scope")
    hand.sees("3 MHz wide")  # back where it was
    full.wait(lambda: full.radio.sweep == (centre, step, bars), "the same part of the band")


@pytest.mark.parametrize("way", ["mouse", "finger"])
def test_a_swipe_on_the_scope_moves_it_and_never_tunes(show, full, way):
    hand = show(full, way)
    on_its_channel(hand, full)
    hand.press("Scope")
    expect(hand.key("Strongest")).to_be_enabled()
    hand.press("Strongest")
    hand.sees("145.725 MHz")
    picture = hand.page.get_by_role("img", name=re.compile("^Band scope around"))
    size = picture.bounding_box()
    centre, step, bars = full.radio.sweep
    hand.pull(picture, 200)  # to the right: lower frequencies come in
    full.wait(lambda: full.radio.sweep[0] < centre, "another part of the band")
    moved = (centre - full.radio.sweep[0]) / step
    assert abs(moved - 200 / size["width"] * bars) <= 2 and (centre - full.radio.sweep[0]) % step == 0 and full.radio.sweep[1] == step
    hand.pull(picture, 40)
    if way == "finger":
        x, y = hand.middle(picture)
        before = full.radio.sweep
        hand.touch("touchStart", [{"x": x - 50, "y": y, "id": 1}, {"x": x + 50, "y": y, "id": 2}])
        for far in range(50, 111, 10):
            hand.touch("touchMove", [{"x": x - far, "y": y, "id": 1}, {"x": x + far, "y": y, "id": 2}])
            hand.page.wait_for_timeout(20)
        hand.touch("touchEnd", [])
        hand.sees("0.6 MHz wide" if before[1] == 500 else "600 kHz wide")
        full.wait(lambda: full.radio.sweep[1] == 500, "a narrower part")
    hand.page.wait_for_timeout(300)
    hand.sees("wide")
    assert full.radio.sweep, "still the scope"


SLOW = """() => {
  const real = window.fetch;
  let last = null; // the last whole sweep
  window.slow = 0;
  window.fetch = async (...all) => {
    const answer = await real(...all);
    if (!all[1] || !all[1].method || all[1].method === "GET") await new Promise((go) => setTimeout(go, window.slow));
    if (!/json/.test(answer.headers.get("content-type") || "")) return answer;
    const text = await answer.text();
    const nothing = { centre: null, step: null, bars: null, levels: [], noise: null };
    const told = JSON.parse(text, (key, value) => {
      if (key !== "scope" || !value || !value.levels) return value;
      if (value.bars) last = value;
      return window.blank ? { ...value, ...nothing } : window.middle && last ? { ...last, centre: window.middle } : value;
    });
    return new Response(JSON.stringify(told), { headers: answer.headers });
  };
}"""


def test_quick_taps_on_the_scope_all_count(show, full):
    """The page still has the numbers from before the first tap when the second one comes. Lower and then Higher is the same place again."""
    hand = show(full)
    on_its_channel(hand, full)
    hand.press("Scope")
    picture = hand.page.get_by_role("img", name=re.compile("^Band scope around"))
    picture.wait_for()
    full.wait(lambda: full.radio.sweep and full.radio.sweep[0] == 14560000, "the scope around receiver A")  # and no more where another test left it
    start = full.radio.sweep
    hand.page.evaluate(SLOW)
    hand.page.evaluate("window.slow = 1000")
    hand.press("Lower")
    full.wait(lambda: full.radio.sweep[0] < start[0], "a lower part of the band")
    hand.press("Higher")
    hand.page.evaluate("window.slow = 0")
    full.wait(lambda: full.radio.sweep == start, "the first part again")
    hand.page.wait_for_timeout(2500)
    assert full.radio.sweep == start, "and it stays there"
    picture = hand.page.get_by_role("img", name=re.compile("^Band scope"))
    hand.page.evaluate("window.blank = true")  # the radio is on its way, and has no sweep yet
    hand.page.wait_for_timeout(1500)
    hand.pull(picture, 100)
    hand.pull(picture, 100)
    width = picture.bounding_box()["width"]
    full.wait(lambda: abs((start[0] - full.radio.sweep[0]) / start[1] - 200 / width * start[2]) <= 3, "both swipes")


def test_the_scope_waits_for_the_last_tap(show, full):
    """Lower and then Higher, and the lower part comes late. Narrower in that moment is still about the last place."""
    hand = show(full)
    on_its_channel(hand, full)
    hand.press("Scope")
    hand.page.get_by_role("img", name=re.compile("^Band scope around")).wait_for()
    full.wait(lambda: full.radio.sweep and full.radio.sweep[0] == 14560000, "the scope around receiver A")  # and no more where another test left it
    start = full.radio.sweep
    hand.page.evaluate(SLOW)
    hand.page.evaluate("(middle) => { window.middle = middle; }", start[0] * 10)  # what the page is told for now
    hand.press("Lower")
    full.wait(lambda: full.radio.sweep[0] < start[0], "a lower part of the band")
    lower = full.radio.sweep[0] * 10  # the radio counts in 10 Hz
    hand.press("Higher")
    hand.page.wait_for_timeout(1500)
    hand.page.evaluate("(middle) => { window.middle = middle; }", lower)
    hand.page.get_by_role("img", name=re.compile(f"^Band scope around {lower / 1e6:.3f}")).wait_for()
    hand.press("Narrower")
    hand.page.evaluate("window.middle = 0")
    full.wait(lambda: full.radio.sweep[1] < start[1], "a narrower part")
    assert full.radio.sweep[0] == start[0], "around the last place"


@every_way
def test_the_low_power_mode(show, full, way, size):
    hand = show(full, way, size)
    hand.press(hand.page.locator("#bar").get_by_role("button", name="Radio"))
    hand.press(re.compile("^A, "))
    hand.sees("Last minute")
    full.radio.saves = True
    try:
        expect(hand.page.locator("#main")).to_contain_text("Low Power Mode at 84 %: only A receives", timeout=15000)
        assert hand.page.evaluate(STICKS_OUT) == []
        hand.press(re.compile("^C, .*, pauses"))
        hand.sees("only A receives")
    finally:
        full.radio.saves = False
    expect(hand.page.locator("#main")).not_to_contain_text("Low Power Mode", timeout=15000)


@every_way
def test_the_battery_of_the_radio(show, full, way, size):
    """Everywhere at the top, and on its page with the reason. It goes as soon as the battery is charged."""
    hand = show(full, way, size)
    full.radio.percent = 27
    try:
        expect(hand.page.locator("body")).to_contain_text("Radio: battery 27 %", timeout=15000)
        hand.press(hand.page.locator("#bar").get_by_role("button", name="Radio"))
        for receiver in "AC":
            hand.press(re.compile(f"^{receiver}, "))
            hand.sees("Radio battery 27 %. Charge it: below 20 %, Low Power Mode leaves only one receiver on.")
            assert hand.page.evaluate(STICKS_OUT) == []
            assert hand.page.evaluate("() => [...document.querySelectorAll('#main .note')].every((one) => one.scrollWidth <= one.clientWidth)"), "not cut off"
    finally:
        full.radio.percent = 84
    expect(hand.page.locator("body")).not_to_contain_text("attery", timeout=15000)


@every_way
def test_the_map(show, full, way, size):
    hand = show(full, way, size)
    hand.press("Map")
    hand.sees("on the map")
    for key in ("7 d", "1 h", "24 h", "+", "−", "All"):
        hand.press(hand.page.locator("#main").get_by_role("button", name=key, exact=True))
    hand.sees("Meshtastic in the centre")
    hand.press("All")
    hand.sees("MeshCore in the centre")
    hand.press("Near")
    expect(hand.page.locator("#main")).not_to_contain_text("in the centre")


@every_way
def test_the_settings_behind_the_pin(show, full, way, size):
    hand = show(full, way, size)
    hand.press("Settings")
    hand.enter("999999")
    hand.press("OK")
    hand.sees("Wrong PIN")
    hand.enter(PIN)
    hand.press("OK")
    for page, words in (("Mesh setup", "OpenClaw"), ("What to show", "First page"), ("Network", "WiFi"), ("System update", "System update"), ("Time", "Time zone"), ("Display, restart", "Appearance")):
        hand.press(page)
        hand.sees(words)
        hand.press("Back")
        hand.sees("Setup assistant")
    hand.press("What to show")
    hand.press("GPS of the nodes")
    hand.sees("to about 10 m")
    hand.press("Back")
    hand.press("Back")
    hand.press("Lock")
    hand.sees("Help and about")


@every_way
def test_acars_only_after_the_note(show, stations, way, size):
    station = stations(f"acars-{way}-{size}", meshes=())
    hand = show(station, way, size)
    hand.sees("Last minute")
    expect(hand.page.locator("#main")).not_to_contain_text("ACARS")

    def settings():
        hand.press("Settings")
        hand.enter(PIN)
        hand.press("OK")
        hand.press("Extended functionality")
        hand.sees("At your own risk")
    settings()
    switch = hand.page.get_by_role("switch")
    hand.press(switch)
    hand.sees("not meant for you")
    hand.press("Cancel")
    expect(switch).to_have_attribute("aria-checked", "false")
    hand.press(switch)
    hand.press("I have checked")
    expect(switch).to_have_attribute("aria-checked", "true")
    hand.press("Home")
    hand.press("C, 131.550, ACARS")
    for words in ("ZZ0123", "ETA 1840 FUEL 042", "Link test", "Damaged on the way", "A, B and APRS pause", "pauses"):
        hand.sees(words)
    hand.press("APRS list")
    hand.sees("N0CALL-9")
    hand.press("Use receiver C for")
    hand.sees("until you leave it")
    hand.press("Back")
    hand.press("C, 131.550, ACARS")
    hand.sees("ZZ0123")
    hand.press("Messages")
    hand.sees("Back at seven, see you there")
    expect(hand.page.locator("#main")).not_to_contain_text("ZZ0123")
    main = hand.page.locator("#main")
    hand.press(main.get_by_role("button", name="ACARS", exact=True))
    hand.sees("ZZ0123")
    expect(main).not_to_contain_text("Back at seven")
    station.radio.listens = False
    hand.press("Home")
    hand.press("C, 144.800, quiet")
    hand.sees("N0CALL-9")
    hand.press("Use receiver C for")
    hand.press(main.get_by_role("button", name="ACARS"))
    hand.press("Open ACARS")
    hand.sees("ZZ0123")
    assert station.radio.screen == "ACARS"
    hand.press("Leave ACARS")
    hand.sees("N0CALL-9")
    assert station.radio.screen is None and not station.radio.listens
    settings()
    hand.press(switch)
    expect(switch).to_have_attribute("aria-checked", "false")
    hand.press("Home")
    hand.sees("Last minute")
    expect(hand.page.locator("#main")).not_to_contain_text("ACARS")


@every_way
def test_pages_on_the_radio(show, stations, way, size):
    station = stations(f"opens-{way}-{size}", meshes=())
    hand, radio = show(station, way, size), station.radio
    hand.press(re.compile("^B, "))
    hand.press(re.compile("^GPS$"))
    hand.press("Open on the radio")
    hand.sees("54 km/h")
    assert radio.screen == "GPS"
    hand.press("Satellites")
    hand.sees("BeiDou")
    assert radio.screen == "Sky"
    hand.press("Leave GPS")
    station.wait(lambda: radio.screen is None, "the first page")
    hand.sees("Open on the radio")
    hand.press("Back")
    hand.press(re.compile("^Pictures$"))
    hand.sees("B becomes that")
    hand.press("Open SSTV")
    hand.sees("SSTV is open on the radio")
    assert radio.screen == "SSTV" and radio.active == 1
    hand.press("Leave SSTV")
    hand.sees("Open SSTV")
    station.wait(lambda: radio.active == 0, "the old receiver")
    radio.state = "locked=1"
    hand.press("Open SSTV")
    hand.sees("The keys of the radio are locked.")
    assert radio.screen is None


@every_way
def test_listening(show, stations, way, size):
    station = stations(f"listens-{way}-{size}", meshes=())
    hand, radio = show(station, way, size), station.radio
    played = lambda: (file := station.etc / "aplay.log").exists() and file.read_text().splitlines()  # noqa: E731
    hand.press(re.compile("^Listen$"))
    hand.sees("one at a time")
    assert not played() and not radio.listened, "nothing plays before somebody asks for it"
    hand.press(hand.page.locator("#main button.main"))
    hand.sees("You hear A, ")
    assert radio.listened and "CARD=Speaker" in played()[0], "USB comes first"
    hand.press("Louder")
    hand.press("Louder")
    station.wait(lambda: json.loads((station.run / "radio.json").read_text())["sound"]["volume"] == 7, "the volume")
    hand.press("Headphone socket")
    station.wait(lambda: "CARD=Headphones" in played()[-1], "the other output")
    hand.press("Back")
    hand.press(re.compile("^Listen, on$"))
    hand.press("Stop")
    hand.sees("one at a time")
    station.wait(lambda: not radio.listened, "the end of the sound")
    hand.press("Back")
    hand.press(re.compile("^Listen$"))


@every_way
def test_a_broadcast_station(show, stations, way, size):
    station = stations(f"broadcast-{way}-{size}", meshes=())
    hand, radio = show(station, way, size), station.radio
    radio.mode, radio.along = "fm", '"A long text with <b>signs</b> and the name of a song, 64 letters." stereo=1 dbuv=48 snr=24'
    hand.press(re.compile("^C, 100.500"))
    for words in ("STEREO", "24 dB signal-to-noise", "48 dBµV", "<b>signs</b>"):
        hand.sees(words)
    hand.sees("receives")
    expect(hand.page.locator("#main")).not_to_contain_text("quiet")
    expect(hand.page.locator("#main")).not_to_contain_text("Last minute")
    radio.along = '"" stereo=0 dbuv=20 snr=9'
    hand.sees("Mono")
    hand.sees("No text from this station")
    radio.screen = "Quick"
    hand.page.get_by_text("while the radio shows its first page").wait_for(timeout=15000)  # what it has told counts for some seconds
    radio.screen, radio.mode = None, "off"
    hand.press(re.compile("^A, "))
    hand.sees("Last minute")


@every_way
def test_a_radio_is_added_and_removed(show, stations, way, size):
    station = stations(f"adds-{way}-{size}", meshes=(), cable=True)
    hand = show(station, way, size)
    main = hand.page.locator("#main")

    def mesh_setup():
        hand.press("Settings")
        hand.enter(PIN)
        hand.press("OK")
        hand.press("Mesh setup")

    def words():
        return [json.loads(line) for line in (station.etc / "installer.log").read_text().splitlines()]
    mesh_setup()
    hand.press("Add")
    hand.press(re.compile("^Amateur radio"))
    hand.sees("Which cable is the radio on?")
    hand.sees("The station opens only the cable that you choose.")
    hand.press(main.get_by_role("button", name=re.compile("free")))
    hand.sees("The station never presses the transmit key.")
    hand.press("Back")
    hand.sees("Which cable is the radio on?")
    assert not (station.etc / "installer.log").exists(), "nothing happens before the last choice"
    hand.press(main.get_by_role("button", name=re.compile("free")))
    hand.press(re.compile("^Show and tune"))
    hand.sees("The radio has a page now")
    assert words() == [[RADIO, "number", "1", "beside", "quiet"]]
    station.start_radio()
    hand.press(re.compile("^A, "))
    hand.sees("Repeaters")
    mesh_setup()
    hand.press("Add")
    hand.press(re.compile("^Amateur radio"))
    expect(main.get_by_role("button", name=re.compile("used for a radio"))).to_be_disabled()
    hand.press("Back")
    hand.press("Back")
    hand.sees("shows and tunes")
    hand.press(main.get_by_role("button", name=re.compile("shows and tunes")))
    tune, here = (hand.page.get_by_role("switch", name=name) for name in ("Everybody at the display can tune", "It stands beside this station"))
    expect(here).to_have_attribute("aria-checked", "true")
    hand.press(tune)
    expect(tune).to_have_attribute("aria-checked", "false")
    hand.press(here)
    expect(here).to_have_attribute("aria-checked", "false")
    stored = {"device": RADIO, "driver": "ferrite1", "tune": False, "locator": "", "here": False, "name": ""}
    station.wait(lambda: json.loads((station.etc / "radio.json").read_text()) == stored, "the new choice")
    hand.press(re.compile("^Remove"))
    hand.sees("The radio itself is not changed.")
    hand.press("Cancel")
    hand.sees("only shows")
    hand.press(main.get_by_role("button", name=re.compile("only shows")))
    hand.press(re.compile("^Remove"))
    hand.press("Yes")
    hand.sees("The radio is gone from this station")
    assert words()[1:] == [["remove", "1", "quiet"]]
    expect(hand.light()).to_have_text("Not set up")


@every_way
def test_the_example_data(show, stations, way, size):
    hand = show(stations("empty", meshes=(), radio=False), way, size)
    expect(hand.light()).to_have_text("Not set up")
    hand.press("Show example data")
    expect(hand.page.locator("#bar")).to_contain_text("Example data")
    hand.press("Meshtastic")
    for page, words in (("Node", "Example board"), ("GPS", "IO91XL"), ("Tools", "Trace route"), ("Stations", "Hilltop Router")):
        hand.press(hand.page.locator(".pages").get_by_role("button", name=page, exact=True))
        hand.sees(words)
    hand.press("Messages")
    hand.press("New message")
    hand.sees("New message to")
    hand.press("Family")
    for sign in "hi":
        hand.press(hand.page.get_by_role("button", name=sign, exact=True))
    hand.press("Send")
    hand.sees("Example, nothing was sent.")
    hand.press("End")
    hand.sees("No data yet")


def test_a_new_station_asks_for_a_pin_twice(show, tmp_path, stations):
    hand = show(stations("new", meshes=(), radio=False, new=True), "finger")
    hand.press("Set up")
    for word in ("Choose a PIN", "The same PIN again"):
        hand.sees(word)
        hand.enter(PIN)
        hand.press("OK")
    hand.sees("Welcome")


@every_way
def test_an_ai_app_is_connected_and_removed(show, stations, way, size):
    """Switch, address and key on the display, then a question with this key to the real program."""
    station = stations(f"apps-{way}-{size}", radio=0)
    hand = show(station, way, size)
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("Extended functionality")
    expect(hand.page.locator("#main")).not_to_contain_text("ACARS")  # that needs a radio
    hand.press("AI apps")
    hand.sees("They can only read")
    may, air = (hand.page.get_by_role("switch", name=name) for name in ("AI apps at home may read", "Names and texts from the air"))
    expect(may).to_have_attribute("aria-checked", "false")
    hand.press(may)
    expect(may).to_have_attribute("aria-checked", "true")
    hand.press("Add an app")
    hand.sees("The key is shown only now")
    key = hand.page.locator(".code").last.inner_text()
    assert hand.page.evaluate(STICKS_OUT) == []
    assert re.fullmatch(r"([A-Z2-9]{4}-){3}[A-Z2-9]{4}", key)
    hand.press("Done")
    hand.sees("not used yet")
    expect(hand.page.locator("#main")).not_to_contain_text(key)
    hand.press("More")
    hand.press(air)
    hand.sees("Strangers write these")
    hand.press("Cancel")
    expect(air).to_have_attribute("aria-checked", "false")
    hand.press(air)
    hand.press("Switch on")
    expect(air).to_have_attribute("aria-checked", "true")

    expect(hand.page.get_by_role("switch", name="APRS messages for your chat")).to_have_count(0)  # that needs a radio

    port = station.start_apps()
    ask = lambda name: station.ask_apps(port, key, name)  # noqa: E731
    station.wait(lambda: "Lake House" in ask("station_heard"), "the list for the apps")
    assert "Dinner is ready!" in ask("station_texts") and "LongFast" in ask("station_texts")
    for page in ("AI apps", "Extended functionality", "Settings"):
        hand.press("Back")
        expect(hand.page.locator("#main h2")).to_have_text(page)
    hand.press("Lock")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("Extended functionality")
    hand.press("AI apps")
    hand.sees("click-test, used now")
    hand.press("App 1")
    hand.sees("stops working at once")
    hand.press("Yes")
    hand.sees("Its key no longer works")
    expect(hand.page.locator("#main")).not_to_contain_text("App 1")
    hand.press(may)
    expect(may).to_have_attribute("aria-checked", "false")
    station.wait(lambda: not (station.folder / "view" / "view.json").exists(), "the end of the file for the apps")


@every_way
def test_aprs_messages_for_the_chat(show, stations, way, size):
    """Off at first, with a note before it goes on. Then a program with the key gets them, and no longer when it is off."""
    station = stations(f"aprs-{way}-{size}")
    hand = show(station, way, size)
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("Extended functionality")
    hand.press("AI apps")
    hand.press(hand.page.get_by_role("switch", name="AI apps at home may read"))
    hand.press("Add an app")
    hand.sees("The key is shown only now")
    key = hand.page.locator(".code").last.inner_text()
    hand.press("Done")
    hand.press("More")
    aprs = hand.page.get_by_role("switch", name="APRS messages for your chat")
    expect(aprs).to_have_attribute("aria-checked", "false")
    hand.press(aprs)
    hand.sees("Do not quote one to your AI")
    assert hand.page.evaluate(STICKS_OUT) == []
    hand.press("Cancel")
    expect(aprs).to_have_attribute("aria-checked", "false")
    hand.press(aprs)
    hand.press("Switch on")
    expect(aprs).to_have_attribute("aria-checked", "true")
    assert hand.page.evaluate(STICKS_OUT) == []

    port = station.start_apps()

    def fetch():
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request("GET", "/aprs", headers={"Authorization": f"Bearer {key}"})
            answer = connection.getresponse()
            return answer.status, answer.read().decode()
        finally:
            connection.close()
    view = station.folder / "view" / "view.json"  # asked of the file, because each key has only 30 questions in a minute
    station.wait(lambda: view.exists() and json.loads(view.read_text()).get("aprs"), "the APRS messages")
    status, told = fetch()
    assert status == 200 and json.loads(told)["radios"][0]["messages"][0]["text"]
    hand.press(aprs)
    expect(aprs).to_have_attribute("aria-checked", "false")
    station.wait(lambda: view.exists() and "aprs" not in json.loads(view.read_text()), "the end of the APRS messages")
    assert fetch()[0] == 403


@every_way
def test_encryption_with_a_name(show, stations, way, size):
    """The router check, then name and token, then what certificate.py says. It does not run here: the test writes its files."""
    station = stations(f"apps-name-{way}-{size}", radio=0)
    station.command("getent", '[ "$2" = 192-168-1-10.sslip.io ] && echo "192.168.1.10 STREAM $2"')
    hand = show(station, way, size)
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("Extended functionality")
    hand.press("AI apps")
    hand.press(hand.page.get_by_role("switch", name="AI apps at home may read"))
    hand.press("More")
    hand.press("Encryption")
    hand.sees("Your router lets such names through")
    hand.press("I have a name")
    for letter in "my-mesh":
        hand.press(hand.page.get_by_role("button", name=letter, exact=True))
    assert hand.page.evaluate(STICKS_OUT) == []
    hand.press("Next")
    hand.sees("0 of 32")
    for letter in "0af" + "1" * 28:
        hand.press(hand.page.get_by_role("button", name=letter, exact=True))
    hand.press("Next")
    hand.sees("The token has 32")
    hand.press(hand.page.get_by_role("button", name="9", exact=True))
    hand.press("Next")
    hand.sees("letsencrypt.org/repository")
    assert not (station.etc / "apps-name.json").exists()  # nothing happens before the terms are accepted
    hand.press("Accept, get it")
    hand.sees("The station gets the certificate now")
    stored = json.loads((station.etc / "apps-name.json").read_text())
    assert stored == {"name": "my-mesh", "token": "0af11111-1111-1111-1111-111111111119"}
    folder = station.folder / "certificate"
    station.put(folder / "status.json", {"name": "my-mesh", "until": None, "fault": "token"})
    hand.sees("DuckDNS does not know this name")
    station.put(folder / "status.json", {"name": "my-mesh", "until": 1800000000, "fault": None})
    station.settings("apps-tls.pem", "-----BEGIN")
    hand.sees("renews it by itself")
    hand.press("Back")
    hand.press("Back")
    hand.sees("Address: https://my-mesh.duckdns.org:8139/mcp")
    hand.press("Add an app")
    hand.sees("https://my-mesh.duckdns.org:8139/mcp")
    assert hand.page.evaluate(STICKS_OUT) == []
    hand.press("Done")
    hand.press("More")
    hand.press("Encryption")
    hand.press("Remove this name")
    hand.press("Yes")
    hand.sees("not encrypted")
    assert not (station.etc / "apps-name.json").exists() and (station.etc / "apps-tls.pem").read_text() == ""
    station.command("getent", '[ "$2" = www.duckdns.org ] && echo "192.0.2.1 STREAM $2"')
    hand.press("Encryption")
    hand.sees("Your router blocks names")
