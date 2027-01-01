"""Saves all settings on a pretend USB stick and loads them again, on this station and in the assistant of a new one."""
import json
import re

from playwright.sync_api import expect
from station import PIN
from test_pages import every_way


def open_settings(hand):
    hand.press("Settings")
    hand.enter(PIN)
    hand.press("OK")


@every_way
def test_save_and_load(show, stations, way, size):
    station = stations(f"saved-{way}-{size}", meshes=(), direct=("meshtastic",), radio=0)
    hand = show(station, way, size)
    open_settings(hand)
    hand.press("Save and load")
    hand.sees("Not in it: the PIN")
    hand.press("Save on a USB stick")
    hand.sees("You can pull the stick out now.")
    (file,) = (station.folder / "stick").iterdir()
    assert json.loads(file.read_text())["switchOnAgain"] == ["Replies on channels", "Direct messages", "Requests on the air"]
    hand.press("OK")
    station.settings("show.json", {**json.loads((station.etc / "show.json").read_text()), "look": "dark"})
    (file.parent / "mesh-station-settings.json").write_text("{")
    open_settings(hand)
    hand.press("Save and load")
    hand.press("Load from a USB stick")
    hand.sees("mesh-station-settings.json")  # the broken one says why, and is no key
    expect(hand.key("mesh-station-settings")).to_have_count(0)
    hand.press(re.compile("1 node"))
    hand.sees("are off afterwards")
    hand.press("Cancel")
    assert json.loads((station.etc / "show.json").read_text())["look"] == "dark" and json.loads((station.etc / "reply.json").read_text())["on"]
    hand.press("Load from a USB stick")
    hand.press(re.compile("1 node"))
    hand.press("Yes")
    hand.sees("The settings are loaded.")
    assert json.loads((station.etc / "show.json").read_text())["look"] == "bright"
    assert not any(json.loads((station.etc / f"{name}.json").read_text())["on"] for name in ("reply", "private", "tools"))
    hand.press("OK")
    hand.page.locator("#start").wait_for(state="detached")
    open_settings(hand)
    hand.press("Save and load")
    hand.sees("Replies on channels")
    hand.press("Done")
    expect(hand.page.locator("#main")).not_to_contain_text("Still to do")
    station.wait(lambda: not (station.etc / "settings-todo.json").exists(), "the end of the list")


@every_way
def test_a_new_station_takes_the_settings_from_a_stick(show, stations, way, size):
    old = stations(f"old-{way}-{size}", meshes=(), direct=("meshtastic", "meshcore"), radio=0)
    old.settings("sources.json", {mesh: {"mode": "direct", "host": host, "port": 4403} for mesh, host in (("meshtastic", "192.0.2.20"), ("meshcore", "192.0.2.21"))})
    assert old.admin(action="settings-save", pin=PIN)["ok"]
    (file,) = (old.folder / "stick").iterdir()
    station = stations(f"new-{way}-{size}", meshes=(), radio=0, new=True)
    hand = show(station, way, size)
    hand.press("Set up")
    for _ in range(2):
        hand.enter(PIN)
        hand.press("OK")
    hand.sees("Welcome")
    hand.press("Load saved settings")
    hand.sees("There are no saved settings")
    (station.folder / "stick" / file.name).write_text(file.read_text())
    hand.press("Again")
    hand.press(re.compile("2 nodes"))
    hand.press("Yes")
    hand.sees("The settings are loaded.")
    hand.press("OK")
    hand.page.locator("#start").wait_for(state="detached")
    open_settings(hand)
    hand.sees("something is left to do")  # not the assistant again
    assert set(json.loads((station.etc / "sources.json").read_text())) == {"meshtastic", "meshcore"}


@every_way
def test_the_question_says_what_a_file_changes(show, stations, way, size):
    """The longest question: a node goes, and everybody can tune a radio that could only show before. Cancel and Yes still have room."""
    station = stations(f"tunes-{way}-{size}", meshes=(), direct=("meshtastic", "meshtastic-2"), radio=1)
    assert station.admin(action="settings-save", pin=PIN)["ok"]
    (file,) = (station.folder / "stick").iterdir()
    told, stored = json.loads(file.read_text()), json.loads((station.etc / "radio.json").read_text())
    hand = show(station, way, size)
    for tune in (True, False):
        station.settings("radio.json", {**stored, "tune": tune})
        open_settings(hand)
        hand.press("Save and load")
        hand.press("Load from a USB stick")
        hand.press(re.compile("1 radio"))
        hand.sees("are off afterwards")
        (hand.gone if tune else hand.sees)("can then tune one more radio")
        (hand.gone if tune else hand.sees)("One node of this station is not in the file")
        assert hand.key("Yes").is_visible()
        hand.press("Cancel")
        hand.press("Back")
        hand.press("Lock")
        file.write_text(json.dumps({**told, "nodes": {"meshtastic": told["nodes"]["meshtastic"]}}))
