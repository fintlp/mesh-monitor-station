"""Four sources and more: small or large cards, a light for each name, a swipe to the next one, and words that fit."""
import re

import pytest
from playwright.sync_api import expect
from station import PIN

MANY = {"meshes": ("meshcore",), "direct": ("meshtastic", "meshtastic-2"), "radio": 2}
SIZES = pytest.mark.parametrize("size", ["lying", "upright"])
# Names at the top or words on a card that lie outside their key or over the next one.
OVERLAP = """() => {
  const keys = [...document.querySelectorAll("#bar .many button")].map((node) => [node, node.getBoundingClientRect()]);
  const over = keys.flatMap(([one, a], i) => keys.slice(i + 1).filter(([, b]) => a.right > b.left + 1 && b.right > a.left + 1 && a.bottom > b.top + 1 && b.bottom > a.top + 1).map(() => one.textContent));
  const heads = [...document.querySelectorAll(".card .head")].filter((node) => node.scrollWidth > node.clientWidth + 1).map((node) => node.textContent);
  return [...over, ...heads];
}"""


def names(hand):
    return hand.page.locator("#bar .many button")


def chosen(hand, name):
    expect(hand.page.locator("#bar .many .on")).to_have_text(re.compile(rf"^{name}"))


def settled(hand):
    """The new page has slid in. A quick swipe also keeps its speed for a moment, and the browser takes a touch in that time only to stop it."""
    hand.page.wait_for_timeout(400)
    hand.page.wait_for_function("() => document.querySelector('#main').getAnimations().length === 0")


def swipe(hand, way):
    hand.pull(hand.page.locator("#main"), 200 * way)
    settled(hand)


@SIZES
@pytest.mark.parametrize("way", ["mouse", "finger"])
def test_a_swipe_goes_to_the_next_one(show, shared, way, size):
    hand = show(shared("many", **MANY), way, size)
    expect(hand.page.locator("#main .card.small")).to_have_count(5)
    expect(names(hand)).to_have_count(6)
    hand.fits()
    chosen(hand, "All")
    hand.pull(hand.page.locator("#main h2").nth(1), -200)  # a mouse also clicks the card under it
    settled(hand)
    chosen(hand, "Meshtastic")
    swipe(hand, -1)
    swipe(hand, -1)
    chosen(hand, "MeshCore")
    hand.sees("MeshCore")
    swipe(hand, -1)
    chosen(hand, "Radio")
    hand.sees("145.600")
    swipe(hand, 1)
    chosen(hand, "MeshCore")
    hand.press("Messages")
    swipe(hand, -1)
    chosen(hand, "Radio")
    hand.sees("On the way to the top")
    hand.press("Home")
    chosen(hand, "All")
    swipe(hand, 1)  # nothing is before the first one
    chosen(hand, "All")
    hand.press(hand.page.locator("#main .card.small").last)
    chosen(hand, "Shack")


@SIZES
@pytest.mark.parametrize("way", ["mouse", "finger"])
def test_large_cards_are_a_choice(show, stations, way, size):
    hand = show(stations(f"large-{way}-{size}", **MANY), way, size)
    cards = hand.page.locator("#main .card")
    expect(cards).to_have_count(5)
    hand.press("Settings")
    hand.enter(PIN)
    hand.press(hand.page.locator(".pad").get_by_role("button", name="OK", exact=True))
    hand.press("What to show")
    hand.press("Large")
    hand.sees("Three at a time")
    hand.press("Home")
    expect(cards).to_have_count(3)
    hand.fits()
    swipe(hand, -1)
    expect(cards).to_have_count(2)
    hand.sees("Shack")
    hand.fits()
    hand.press("First cards")
    expect(cards).to_have_count(3)
    settled(hand)
    hand.press("More cards")
    expect(cards).to_have_count(2)
    settled(hand)
    hand.press(cards.last)
    chosen(hand, "Shack")
    hand.press("Home")
    expect(cards).to_have_count(3)


@SIZES
def test_a_radio_without_its_cable_is_red(show, stations, size):
    station = stations(f"red-{size}", **MANY)
    hand = show(station, "mouse", size)
    light = hand.page.locator("#bar .many button i")
    expect(light.nth(4)).to_have_class("ok")
    expect(light.nth(2)).to_have_class("some")  # MeshCore with its noise
    station.radios.pop().close()
    expect(light.nth(4)).to_have_class("bad", timeout=30_000)
    expect(light.nth(3)).to_have_class("ok")
    line = hand.page.locator("#main .faults")
    expect(line).to_have_text(re.compile(r"^Warning Shack: [a-z ]+\. MeshCore: high noise$"))
    hand.fits()
    hand.press(line)
    hand.sees("What happened")
    hand.sees("Shack: ")
    hand.sees("2 open")


@SIZES
def test_long_names_and_several_warnings_fit(show, stations, size):
    station = stations(f"names-{size}", **MANY)
    for mesh, name in {"meshtastic": "Rooftop northwest", "meshtastic-2": "Gardenhouse 868", "meshcore": "Rooftop southeast"}.items():
        assert station.admin(action="source-name", pin=PIN, mesh=mesh, name=name[:16])["ok"]
    network = station.network
    wrong = [{"kind": kind, "node": False, "since": "2026-12-01T12:00:00Z", "text": kind} for kind in ("noise", "battery")]
    station.network = lambda mesh: {**network(mesh), "warnings": {**network(mesh)["warnings"], "open": wrong}}
    hand = show(station, "mouse", size)
    expect(names(hand).nth(2)).to_have_text(re.compile("^Gardenhouse"))
    expect(names(hand).nth(1)).to_have_attribute("aria-label", re.compile("^Rooftop northwes, "))  # whole for a screen reader
    expect(hand.page.locator("#main .card.small .state em")).to_have_text("+1")
    expect(hand.page.locator("#main .faults")).to_contain_text("high noise, low battery")
    assert hand.page.evaluate(OVERLAP) == []
    hand.fits()


def test_the_pages_of_a_radio_fit_below_two_lines_of_names(show, shared):
    hand = show(shared("many", **MANY), "mouse", "upright")
    main = hand.page.locator("#main")
    for name in ("Channels", "Frequency", "Scope", "Squelch", "Dry TX", "Pictures", "GPS"):
        hand.press("Home")
        hand.press(hand.page.locator("#bar .many").get_by_role("button", name="Radio"))
        hand.sees("145.600")
        hand.press(main.get_by_role("button", name=re.compile(rf"^{name}")))
        expect(main.get_by_role("button", name=re.compile("^(Back|Cancel)$")).first).to_be_visible()
        hand.fits()
    for name in ("Messages", "Map", "What happened"):
        hand.press(name)
        hand.fits()
