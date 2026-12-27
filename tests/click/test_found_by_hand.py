"""Faults that somebody has found with a finger, a mouse or a keyboard on a real station, and no test before. Each one stays here."""
import json
import re
import time

import pytest
from playwright.sync_api import expect
from station import MORE_ZONES, PIN

# The map is a picture, so this notes which names were drawn into it last, and where.
NOTE_NAMES = """{
  const { fillText, clearRect } = CanvasRenderingContext2D.prototype;
  window.drawnNames = new Map();
  CanvasRenderingContext2D.prototype.clearRect = function (...where) { window.drawnNames.clear(); return clearRect.apply(this, where); };
  CanvasRenderingContext2D.prototype.fillText = function (text, x, y, ...more) { window.drawnNames.set(text, [x, y]); return fillText.call(this, text, x, y, ...more); };
}"""


def zones(hand):
    """The page with the channels of the radio, and its line of zones."""
    hand.press("Channels")
    line = hand.page.locator("#main .threads")
    expect(line.locator(".on")).to_contain_text("Repeaters")  # the zone of the receiver, first in the line
    return line


def is_inside(hand, key):
    return key.evaluate("""(node) => { const [box, line] = [node, node.closest(".threads")].map((one) => one.getBoundingClientRect());
      return box.left >= line.left - 1 && box.right <= line.right + 1; }""")


@pytest.mark.parametrize("way", ["mouse", "finger"])
def test_no_tap_is_lost_when_the_page_is_drawn_again(show, only_radio, way):
    """New numbers came between pressing a key and letting it go, the key was replaced, and nothing happened."""
    hand = show(only_radio, way)
    for _ in range(5):
        hand.press("Channels")
        expect(hand.page.locator("#main h2")).to_have_text("Channel for A", timeout=1500)
        hand.press("Back")
        expect(hand.key("Channels")).to_be_visible(timeout=1500)


def test_tab_keeps_its_place_when_the_page_is_drawn_again(show, only_radio):
    hand = show(only_radio, "keyboard")
    held = hand.page.locator(":focus")
    for _ in range(6):
        hand.page.keyboard.press("Tab")
    words = held.inner_text()
    hand.page.evaluate("() => { window.first = document.activeElement; }")
    hand.page.wait_for_function("() => !window.first.isConnected")  # the page was drawn again
    expect(held).to_have_text(words)


@pytest.mark.parametrize("how", ["pull", "arrow", "wheel"])
def test_a_mouse_reaches_the_last_zone(show, stations, how):
    """Only a finger could move the line of zones."""
    hand = show(stations(f"zones-{how}", meshes=()))  # the station remembers the zone, so each way gets a new one
    line = zones(hand)
    last = hand.key(list(MORE_ZONES.values())[-1])
    assert not is_inside(hand, last)
    for _ in range(12):
        if is_inside(hand, last):
            break
        if how == "pull":
            hand.pull(line, -300)
        elif how == "arrow":
            hand.press("More zones")
        else:
            hand.page.mouse.move(*hand.middle(line))
            hand.page.mouse.wheel(0, 300)
        hand.page.wait_for_timeout(300)
    assert is_inside(hand, last)
    hand.press(last)
    hand.press("Last Zone 1 ")
    expect(hand.page.locator("#main")).to_contain_text("Last Zone 1")


def test_all_on_the_map_shows_all_that_the_radio_has_heard(show, only_radio):
    """Without a mesh, All went to the closest view of the own place."""
    hand = show(only_radio, prepare=lambda page: page.add_init_script(NOTE_NAMES))
    hand.press("Map")
    hand.press("All")
    hand.press("24 h")
    heard = {"N0CALL-3", "N0CALL-10", "N0CALL-13"}  # up to 38 km away, in three directions
    hand.page.wait_for_function("(names) => names.every((name) => window.drawnNames.has(name))", arg=sorted(heard), timeout=5000)


def test_a_station_with_only_a_radio_is_set_up(show, only_radio):
    hand = show(only_radio)
    expect(hand.light()).to_have_text("All OK")


def test_the_middle_of_the_map_shows_what_the_radio_says(show, only_radio):
    """Live, and it goes on with the next numbers, while somebody can still tap the keys below."""
    hand = show(only_radio)
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("What to show")
    hand.press(hand.page.locator("#main button.wide").filter(has_text=re.compile("^Map")))
    hand.press("Middle of the map")
    for words in ("Connected", "3D fix", "9 satellites used", "51.501, -0.125"):
        hand.sees(words)
    hand.press("Search by name")
    hand.sees("Which town?")


def test_the_first_page_can_be_the_radio_under_its_own_name(show, only_radio):
    """The key showed the program behind the name."""
    hand = show(only_radio)
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("What to show")
    expect(hand.page.locator("#main .which button")).to_have_text(["Radio", "Messages", "Map"])


def slow(answer=None):
    """The settings take two seconds to answer, or they refuse."""
    def late(route):
        if '"info"' not in route.request.post_data and '"show-set"' in route.request.post_data:
            time.sleep(2)
            if answer:
                return route.fulfill(json=answer)
        return route.continue_()
    return lambda page: page.route("**/admin", late)


def test_a_change_in_the_settings_shows_at_once(show, stations):
    """On a small computer the answer takes a second, and until then nothing showed that the key was pressed."""
    station = stations("changes", meshes=())
    hand = show(station, prepare=slow())
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("What to show")
    chosen = hand.page.locator("#main .which button.main")
    for name in ("Messages", "Map"):  # the second one while the first one is still on its way
        hand.press(hand.page.locator("#main .which button", has_text=name))
        expect(chosen).to_have_text(name, timeout=500)
    stored = station.etc / "show.json"
    for _ in range(100):  # the page has to go on meanwhile, or the second change never leaves it
        if stored.exists() and json.loads(stored.read_text())["first"] == "map":
            break
        hand.page.wait_for_timeout(200)
    else:
        raise AssertionError("the station has not stored both changes")
    hand.page.wait_for_timeout(500)
    expect(chosen).to_have_text("Map")


def test_a_refused_change_goes_back(show, stations):
    hand = show(stations("changes", meshes=()), prepare=slow({"ok": False, "message": "Not now"}))
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("What to show")
    chosen = hand.page.locator("#main .which button.main")
    before = chosen.inner_text()
    hand.press(hand.page.locator("#main .which button", has_text="Radio" if before != "Radio" else "Messages"))
    expect(chosen).not_to_have_text(before, timeout=500)
    hand.sees("Not now")
    expect(chosen).to_have_text(before)


@pytest.mark.parametrize("page", ["Map", "Settings"])
def test_after_two_minutes_the_radio_is_back(show, only_radio, page):
    """The display went to the overview of the meshes, and without a mesh that page is empty."""
    hand = show(only_radio, prepare=lambda page: page.clock.install())
    hand.sees("Last minute")
    hand.press(page)
    expect(hand.page.locator("#main")).not_to_contain_text("Last minute")
    hand.page.clock.fast_forward(125_000)
    hand.sees("Last minute")


def test_after_two_minutes_the_meshes_are_back(show, full):
    hand = show(full, prepare=lambda page: page.clock.install())
    hand.press("Meshtastic")
    hand.press("Messages")
    hand.page.clock.fast_forward(125_000)
    hand.sees("Heard 24 h")
    expect(hand.page.locator("#main .card")).to_have_count(3)
