"""Changes the radio preset of a pretend node on the USB cable, and back."""
import json
import threading
import time

import pytest
from playwright.sync_api import expect
from station import PIN
from test_pages import every_way

CABLE = "usb-Example_Board-if00"


class Node:
    """What direct.py would write for a node on the cable. stays: it takes the order and keeps its preset. gone: it does not come back."""

    def __init__(self, station, does="changes"):
        self.station, self.does, self.now, self.running = station, does, "LONG_FAST", True
        station.settings("sources.json", {"meshtastic": {"mode": "usb", "device": CABLE}, "meshcore": {"mode": "off"}})
        self.tell()
        threading.Thread(target=self.listen, daemon=True).start()

    def tell(self, since=None, trouble=""):
        self.station.put(self.station.ticker / "preset-meshtastic.json", {"now": self.now, "trouble": trouble, "read": time.time(), "since": since})

    def listen(self):
        box = self.station.ticker / "send-meshtastic.json"
        while self.running:
            time.sleep(0.05)
            if not box.exists():
                continue
            letter = json.loads(box.read_text())
            box.unlink()
            order = json.loads((self.station.etc / "preset.json").read_text())["meshtastic"]
            assert order["id"] == letter["preset"]
            self.station.put(self.station.ticker / "answer-meshtastic.json", {"id": letter["id"], "sent": True, "message": ""})
            time.sleep(1.5)
            if self.does == "changes":
                self.now = order["to"]
            if self.does != "gone":
                self.tell(since=2)


@pytest.fixture
def node():
    made = []

    def start(*what):
        made.append(Node(*what))
        return made[-1]

    yield start
    for one in made:
        one.running = False


def open_danger(hand):
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("Mesh setup")
    hand.press("Meshtastic")
    hand.press("Danger zone")


def change(hand, name, pin=PIN):
    hand.press(name)
    hand.sees(f"to {name}?")
    hand.enter(pin)
    hand.press("OK")


@every_way
def test_there_and_back(show, stations, node, way, size):
    station = stations(f"preset-{way}-{size}", meshes=(), direct=("meshtastic",), radio=0)
    node(station)
    hand = show(station, way, size)
    open_danger(hand)
    hand.sees("changes the node itself")
    hand.press("Radio preset")
    hand.sees("Only nodes with the same preset hear each other.")
    hand.press("Long fast")  # it has that one
    hand.sees("Only nodes with the same preset hear each other.")
    change(hand, "Medium fast", "000000")
    hand.sees("Wrong PIN")
    assert not (station.etc / "preset.json").exists()
    hand.sees("It loses everybody who stays on Long fast")
    hand.enter(PIN)
    hand.press("OK")
    hand.sees("Waiting for")
    hand.sees("is on Medium fast. The node has confirmed it.")
    hand.sees("2 stations")
    hand.press("Back to Long fast")
    hand.sees("from Medium fast to Long fast?")
    hand.enter(PIN)
    hand.press("OK")
    hand.sees("is on Long fast. The node has confirmed it.")
    hand.press("OK")
    hand.press("Last change")
    hand.sees("is on Long fast")


@pytest.mark.parametrize("size", ["lying", "upright"])
def test_a_node_that_does_not_take_it_or_does_not_come_back(show, stations, node, size):
    station = stations(f"preset-fails-{size}", meshes=(), direct=("meshtastic",), radio=0)
    pretend = node(station, "stays")
    hand = show(station, "mouse", size)
    open_danger(hand)
    hand.press("Radio preset")
    change(hand, "Short fast")
    hand.sees("is not on Short fast. The node says Long fast.")
    expect(hand.key("Back to Long fast")).to_have_count(0)
    hand.press("OK")
    pretend.does = "gone"
    change(hand, "Medium fast")
    hand.sees("Waiting for")
    orders = json.loads((station.etc / "preset.json").read_text())
    orders["meshtastic"]["at"] -= 200
    pretend.station.put(station.ticker / "preset-meshtastic.json", {"now": "LONG_FAST", "trouble": "", "read": 1, "since": None})
    station.settings("preset.json", orders)
    hand.sees("has not come back")
    hand.sees("charger of its own")
    expect(hand.key("Back to Long fast")).to_have_count(0)
    pretend.now = "MEDIUM_FAST"
    pretend.tell(0)
    hand.press("Look again")
    hand.sees("is on Medium fast. The node has confirmed it.")
    hand.sees("0 stations")


def test_only_on_the_cable(show, stations, node):
    station = stations("preset-network", meshes=(), direct=("meshtastic",), radio=0)
    hand = show(station)
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")
    hand.press("Mesh setup")
    hand.press("Meshtastic")
    expect(hand.key("Danger zone")).to_have_count(0)


def test_a_locked_node_says_why(show, stations, node):
    station = stations("preset-locked", meshes=(), direct=("meshtastic",), radio=0)
    node(station).tell(trouble="The node is locked (managed) and takes changes only from its administrator.")
    hand = show(station)
    open_danger(hand)
    hand.sees("The node is locked")
    expect(hand.key("Radio preset")).to_have_count(0)
