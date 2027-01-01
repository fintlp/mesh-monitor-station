"""Faults that somebody has found with a finger, a mouse or a keyboard on a real station, and no test before. Each one stays here."""
import json
import re
import time

import pytest
from hands import CROPPED
from playwright.sync_api import expect
from station import MESSAGES, MORE_ZONES, PIN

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
    """A key that the page has just replaced has no place any more, so this looks again."""
    for _ in range(20):
        inside = key.evaluate("""(node) => { const [box, line] = [node, node.closest(".threads")].map((one) => one.getBoundingClientRect());
          return box.width && line.width ? box.left >= line.left - 1 && box.right <= line.right + 1 : null; }""")
        if inside is not None:
            return inside
    raise AssertionError(f"{key} has no place on the page")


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


LATE = """{
  const { fetch } = window;
  window.fetch = async (path, options) => {
    if (window.late && options && String(options.body).includes(`"${window.late}"`)) await new Promise((done) => setTimeout(done, 4000));
    return fetch(path, options);
  };
}"""


def test_a_tap_counts_while_the_settings_are_read_again(show, stations):
    """A page inside What to show reads the settings again. On a small computer that takes seconds, and until then a tap on the first page did nothing."""
    station = stations("changes", meshes=())
    hand = show(station, prepare=lambda page: page.add_init_script(LATE))
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("What to show")
    chosen = hand.page.locator("#main .which button.main")
    name = "Messages" if chosen.inner_text() != "Messages" else "Map"
    hand.page.evaluate("() => { window.late = 'info'; }")
    hand.press(hand.page.locator("#main button.wide").filter(has_text=re.compile("^Map")))
    hand.sees("Show the map")
    hand.press("Back")
    hand.press(hand.page.locator("#main .which button", has_text=name))
    expect(chosen).to_have_text(name, timeout=500)
    hand.page.wait_for_timeout(5000)  # the late answer still has the old first page
    expect(chosen).to_have_text(name)
    assert json.loads((station.etc / "show.json").read_text())["first"] == name.lower()


def test_a_slow_answer_to_one_page_holds_no_tap_on_another(show, stations):
    """The search for WiFi networks takes seconds. Somebody who went back meanwhile could open a page, but no key on it did anything."""
    hand = show(stations("changes", meshes=()), prepare=lambda page: page.add_init_script(LATE))
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.page.evaluate("() => { window.late = 'wifi-list'; }")
    hand.press("Network")
    hand.sees("Working…")
    hand.press("Back")
    hand.press("What to show")
    line = hand.page.locator("#main button.wide").filter(has_text=re.compile("^Map"))
    hand.press(line)
    expect(hand.page.locator("#main h2")).to_have_text("Map", timeout=500)
    hand.page.wait_for_timeout(4500)
    expect(hand.page.locator("#main h2")).to_have_text("Map")  # the late answer leads nobody away


@pytest.mark.parametrize("high", [480, 427])
def test_what_to_show_fits_without_a_mesh(show, only_radio, high):
    """It was a few pixels too long, so keys for up and down came for nothing. 427 is a wide window on a computer."""
    hand = show(only_radio)
    hand.page.set_viewport_size({"width": 800, "height": high})
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("What to show")
    hand.sees("First page")
    hand.page.wait_for_timeout(600)
    expect(hand.page.locator("#rail")).to_be_hidden()


@pytest.mark.parametrize("size", [(800, 480), (1920, 1080)], ids=["display", "monitor"])
@pytest.mark.parametrize("words", ["Dinner is ready!", "Hello from the hills! The view is clear today. Can you hear me well?"], ids=["one-line", "two-lines"])
def test_the_keys_beside_a_short_list_cover_nothing(show, stations, monkeypatch, size, words):
    """A large message with a key for the answer left so little room that the key for down covered the count, and later the bar."""
    monkeypatch.setitem(MESSAGES, "meshtastic", [(60, 1, "Sam", words), *MESSAGES["meshtastic"][1:]])
    hand = show(stations("short-list", meshes=(), direct=("meshtastic",), radio=0))
    hand.page.set_viewport_size({"width": size[0], "height": size[1]})
    hand.press(re.compile("^Messages"))
    hand.sees("Reply to Sam")
    rail = hand.page.locator("#rail")
    expect(rail).to_be_visible()
    hand.page.wait_for_timeout(600)
    assert rail.evaluate("""(rail) => {
      const [up, way, where, down] = rail.children, words = document.createRange();
      words.selectNodeContents(where);
      const [above, text, bar, below] = [up, words, way, down].map((one) => one.getBoundingClientRect());
      const least = parseFloat(getComputedStyle(way, "::after").minHeight) * above.width / up.offsetWidth; // the mark in the bar is at least this high
      return above.bottom <= below.top && (where.hidden || (text.top >= above.bottom && text.bottom <= below.top)) && (way.hidden || bar.height > least);
    }""")


@pytest.mark.parametrize("size", ["lying", "upright"])
def test_the_borders_of_the_keys_are_whole(show, stations, size):
    """The line with All, Direct and the channels cut off the thin border of its keys at the top, at the bottom and at its end."""
    hand = show(stations("borders", meshes=(), direct=("meshtastic",), radio=0), size=size)
    hand.press(re.compile("^Messages"))
    expect(hand.page.locator("#main .threads button")).to_have_count(4)
    assert hand.page.evaluate(CROPPED) == []


@pytest.mark.parametrize("fault", ["slow", "lost"])
def test_a_zone_shows_the_tap_at_once(show, stations, fault):
    """C was tuned by frequency, so no zone was open. The first tap on one showed nothing for 15 seconds."""
    station = stations(f"zone-{fault}", meshes=())
    hand = show(station)
    main = hand.page.locator("#main")
    hand.press(re.compile("^C, "))
    hand.press("Use receiver C for")
    hand.press(main.get_by_role("button", name=re.compile("^Channel")))
    hand.sees("no channel")
    hand.press("Channels")
    expect(main.locator(".threads .on")).to_contain_text("Repeaters")  # not an empty page
    hand.sees("Hilltop")
    waits = []

    def hold(route):
        if '"zone-list"' in route.request.post_data and not waits:
            waits.append(route)
            if fault == "lost":
                route.fulfill(json={"ok": False})
        else:
            route.continue_()
    hand.page.route("**/addon", hold)
    hand.press(main.get_by_role("button", name=re.compile("^Simplex")))
    expect(main.locator(".threads .on")).to_contain_text("Simplex", timeout=400)
    expect(main).to_contain_text("One moment.", timeout=400)
    expect(main).not_to_contain_text("Hilltop", timeout=400)  # a tap there would be for another zone
    expect(main).to_contain_text("Calling 2 m", timeout=3500)
    assert len(waits) == 1


def test_what_a_receiver_is_used_for_is_asked_again(show, stations):
    """The page asked once. When that got lost, it said "One moment." until somebody went back."""
    hand = show(stations("uses-lost", meshes=()))
    lost = []

    def lose(route):
        if '"uses"' in route.request.post_data and not lost:
            lost.append(route)
            route.fulfill(json={"ok": True})
        else:
            route.continue_()
    hand.page.route("**/addon", lose)
    hand.press(re.compile("^C, "))
    hand.press("Use receiver C for")
    hand.sees("One moment.")
    expect(hand.page.locator("#main").get_by_role("button", name=re.compile("^Channel"))).to_be_visible(timeout=10_000)
    assert len(lost) == 1


def test_slow_answers_do_not_pile_up(show, stations):
    """The page of the radio asked twice a second, also while the answers were late, until the browser had no connection left for a tap."""
    hand = show(stations("late", meshes=()))
    hand.sees("Hilltop")
    open_now = []
    hand.page.route("**/addon.json", lambda route: open_now.append(route))
    hand.page.wait_for_timeout(3500)
    assert 1 <= len(open_now) <= 2, "one of this page, and one of the display around it"
    for route in open_now:
        route.continue_()
    hand.page.unroute("**/addon.json")


def test_the_messages_of_aircraft_stay_when_nobody_taps(show, stations):
    """After two minutes without a tap the page starts again, and it chose receiver A, which pauses while the radio shows ACARS."""
    station = stations("acars-stays", meshes=())
    station.settings("experimental.json", {"acars": True})
    hand = show(station, prepare=lambda page: page.add_init_script("{ const { now } = Date; window.later = 0; Date.now = () => now() + window.later; }"))
    hand.press("C, 131.550, ACARS")
    hand.sees("ZZ0123")
    hand.page.evaluate("window.later += 130_000")
    hand.page.wait_for_timeout(1000)
    hand.sees("ZZ0123")
    hand.press(re.compile("^A, "))
    hand.sees("pauses")
    expect(hand.page.locator("#main")).not_to_contain_text("ZZ0123")
    hand.page.evaluate("window.later += 130_000")
    hand.sees("ZZ0123")
    expect(hand.key("Leave ACARS")).to_be_visible()


def test_a_list_that_stops_halfway_cuts_no_border(show, stations):
    """The check of the borders took a key at the edge of a list for a cut one, when the list stopped exactly there."""
    hand = show(stations("halfway", meshes=(), direct=("meshtastic",), radio=0))
    hand.press("Meshtastic")
    hand.press("Tools")
    hand.press("Trace route")
    hand.sees("Lighthouse")
    for place in ("list.scrollTop + key.getBoundingClientRect().bottom - list.getBoundingClientRect().bottom", "list.scrollHeight"):  # exactly below this key, and at the end
        hand.page.locator("#main .list").evaluate(f"""(list) => {{
          const key = [...list.children].find((one) => one.textContent.startsWith("Lighthouse"));
          list.scrollTop = {place};
        }}""")
        assert hand.page.evaluate(CROPPED) == []
