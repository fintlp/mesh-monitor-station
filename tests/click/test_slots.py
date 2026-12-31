"""Adds a public channel to a pretend node on the USB cable, and takes it away again."""
import json
import threading
import time

import pytest
from playwright.sync_api import expect
from station import PIN
from test_pages import every_way
from test_preset import CABLE, open_danger

NAME = "Nordküste"


class Node:
    """What direct.py would write for a node on the cable. does: changes, or the reason why not."""

    def __init__(self, station, *more, does="changes", trouble=""):
        self.station, self.does, self.trouble, self.running = station, does, trouble, True
        self.channels = [("LongFast", "first"), ("Family", "private"), *more]
        station.settings("sources.json", {"meshtastic": {"mode": "usb", "device": CABLE}, "meshcore": {"mode": "off"}})
        station.put(station.ticker / "preset-meshtastic.json", {"now": "LONG_FAST", "trouble": "", "read": time.time(), "since": None})
        self.tell()
        threading.Thread(target=self.listen, daemon=True).start()

    def tell(self, why=""):
        self.station.put(self.station.ticker / "slots-meshtastic.json", {"channels": [{"name": name, "kind": kind} for name, kind in self.channels], "trouble": self.trouble, "why": why, "read": time.time()})

    def listen(self):
        box = self.station.ticker / "send-meshtastic.json"
        while self.running:
            time.sleep(0.05)
            if not box.exists():
                continue
            letter = json.loads(box.read_text())
            box.unlink()
            order = json.loads((self.station.etc / "slots.json").read_text())["meshtastic"]
            assert order["id"] == letter["slot"]
            self.station.put(self.station.ticker / "answer-meshtastic.json", {"id": letter["id"], "sent": True, "message": ""})
            time.sleep(1.5)
            if self.does == "changes":
                self.channels = [*self.channels, (order["to"], "public")] if order["do"] == "add" else self.channels[:-1]
            self.tell("" if self.does == "changes" else self.does)


@pytest.fixture
def node():
    made = []

    def start(*what, **more):
        made.append(Node(*what, **more))
        return made[-1]

    yield start
    for one in made:
        one.running = False


def write(hand, name):
    """The first letter is a capital one by itself."""
    for sign in name:
        hand.press(hand.page.locator(".keyboard").get_by_role("button", name=sign, exact=True))


@every_way
def test_add_and_remove(show, stations, node, way, size):
    station = stations(f"slots-{way}-{size}", meshes=(), direct=("meshtastic",), radio=0)
    node(station)
    hand = show(station, way, size)
    open_danger(hand)
    hand.press("Channels of the node")
    hand.sees("with a key of its own")
    hand.press("Add a public channel")
    hand.press("Next")
    hand.sees("Type the name first.")
    write(hand, NAME)
    hand.sees("10 of 11 bytes")
    write(hand, "ss")
    hand.press("Next")
    hand.sees("The name is too long.")
    hand.press(hand.page.locator(".keyboard").get_by_role("button", name="Delete", exact=True))
    hand.press(hand.page.locator(".keyboard").get_by_role("button", name="Delete", exact=True))
    hand.press("Next")
    hand.sees(f"Add the public channel {NAME} to")
    hand.sees("Everybody can read and write there.")
    hand.enter("000000")
    hand.press("OK")
    hand.sees("Wrong PIN")
    assert not (station.etc / "slots.json").exists()
    hand.enter(PIN)
    hand.press("OK")
    hand.sees("Waiting for")
    hand.sees(f"{NAME} is on the node. The node has confirmed it.")
    hand.press("OK")
    hand.press(NAME)
    hand.sees(f"Remove the channel {NAME} from")
    hand.enter(PIN)
    hand.press("OK")
    hand.sees(f"{NAME} is no longer on the node.")
    hand.press("OK")
    hand.sees("6 places are free")


def test_the_new_channel_goes_on_the_display_when_somebody_wants_it(show, stations, node, monkeypatch):
    station = stations("slots-show", meshes=(), direct=("meshtastic",), radio=0)
    new = {"id": f"2:{NAME}:public", "name": NAME, "public": True}
    put = station.put
    monkeypatch.setattr(station, "put", lambda path, content: put(path, {**content, "channels": [*content["channels"], new]} if path.name == "ticker-meshtastic.json" else content))
    node(station)
    hand = show(station)
    open_danger(hand)
    hand.press("Channels of the node")
    hand.press("Add a public channel")
    write(hand, NAME)
    hand.press("Next")
    hand.enter(PIN)
    hand.press("OK")
    hand.sees("Show them here, too?")
    assert new["id"] not in json.loads((station.etc / "ticker.json").read_text())["meshtastic"]
    hand.press("Show them")
    hand.sees("Its messages are on the display.")
    station.wait(lambda: new["id"] in json.loads((station.etc / "ticker.json").read_text())["meshtastic"], "the channel")


def test_a_node_that_does_not_take_it_says_why(show, stations, node):
    station = stations("slots-fails", meshes=(), direct=("meshtastic",), radio=0)
    node(station, does="The node has not told all its channels. Try it once more.")
    hand = show(station)
    open_danger(hand)
    hand.press("Channels of the node")
    hand.press("Add a public channel")
    write(hand, "Test")
    hand.press("Next")
    hand.enter(PIN)
    hand.press("OK")
    hand.sees("Test is not on the node.")
    hand.sees("has not told all its channels")


@pytest.mark.parametrize("size", ["lying", "upright"])
def test_a_full_node(show, stations, node, size):
    station = stations(f"slots-full-{size}", meshes=(), direct=("meshtastic",), radio=0)
    node(station, *((f"Name {n}", "public") for n in range(6)))
    hand = show(station, "mouse", size)
    open_danger(hand)
    hand.press("Channels of the node")
    hand.sees("All 8 places are in use.")
    expect(hand.key("Add a public channel")).to_have_count(0)
    expect(hand.key("Name 5")).to_have_count(0)  # not from this station


def test_a_locked_node_says_why(show, stations, node):
    station = stations("slots-locked", meshes=(), direct=("meshtastic",), radio=0)
    node(station, trouble="The node is locked (managed) and takes changes only from its administrator.")
    hand = show(station)
    open_danger(hand)
    hand.press("Channels of the node")
    hand.sees("The channels cannot be changed here. The node is locked")
    expect(hand.key("Add a public channel")).to_have_count(0)
