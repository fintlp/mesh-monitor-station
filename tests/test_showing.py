"""The settings of What to show: admin.py, server.py and direct.py go by the same rules, also with a file that is damaged or from another version."""
import importlib
import json
import shutil
import types

import pytest
from conftest import ROOT, load

GOOD = {"first": "map", "overview": ["hour", "message"], "channel": "1:Family:private", "map": True, "stations": True, "gps": True, "quiet": True, "chinese": True, "large": True, "look": "dark",
        "numbers": {"meshtastic": ["day"], "meshcore": []}}
USUAL = ["day", "hour", "noise", "channel", "airtime"]
FIRST = {"first": "numbers", "overview": [*USUAL, "message"], "channel": "", "map": False, "stations": False, "gps": False, "quiet": False, "chinese": False, "large": False, "look": "auto",
         "numbers": {"meshtastic": USUAL, "meshcore": USUAL}}
ONE_LIST = {"meshtastic": ["hour"], "meshcore": ["hour"]}  # before 2026.12.6 the numbers of all meshes were in "overview"
WRONG = (None, 5, 1.5, "x", "", True, [], {}, ["dark"], {"first": "map"})
WITHOUT = {name: {**GOOD, name: ONE_LIST if name == "numbers" else FIRST[name]} for name in GOOD}

FILES = {
    "no file": (None, FIRST), "an empty file": ("", FIRST), "not JSON": ("{'first': ", FIRST), "no text": (b"\xff\xfe\x00", FIRST), "half of it": (json.dumps(GOOD)[:60], FIRST),
    **{f"{text} in place of an object": (text, FIRST) for text in ("[]", '["first"]', "null", "5", '"first"', "true")},
    "all good": (GOOD, GOOD), "nothing in it": ({}, FIRST),
    **{f"no {name}": ({key: value for key, value in GOOD.items() if key != name}, WITHOUT[name]) for name in GOOD},
    **{f"{name} is {wrong!r}": ({**GOOD, name: wrong}, WITHOUT[name]) for name in GOOD for wrong in WRONG
       if not (isinstance(wrong, type(GOOD[name])) and (wrong in (True, [], {}, ["dark"]) or name == "channel"))},
    "nothing on the cards": ({**GOOD, "overview": []}, {**GOOD, "overview": []}), "only parts that do not exist": ({**GOOD, "overview": ["dark"]}, {**GOOD, "overview": []}),
    "a part that does not exist": ({**GOOD, "overview": ["hour", "wind", 5, ["day"], None, "message"]}, GOOD),
    "a number that does not exist": ({**GOOD, "numbers": {"meshtastic": ["day", "wind", {}], "meshcore": []}}, GOOD),
    "one mesh is wrong": ({**GOOD, "numbers": {"meshtastic": "day", "meshcore": []}}, {**GOOD, "numbers": {"meshtastic": ["hour"], "meshcore": []}}),
    "one mesh is missing": ({**GOOD, "numbers": {"meshcore": []}}, {**GOOD, "numbers": {"meshtastic": ["hour"], "meshcore": []}}),
    "a node that is gone": ({**GOOD, "numbers": {**GOOD["numbers"], "meshcore-2": ["day"]}}, GOOD),
    "from 2026.12.5": ({"first": "messages", "overview": ["day", "noise", "message"], "channel": "", "map": True},
                       {**FIRST, "first": "messages", "overview": ["day", "noise", "message"], "map": True, "numbers": {"meshtastic": ["day", "noise"], "meshcore": ["day", "noise"]}}),
    "from a later version": ({**GOOD, "first": "weather", "moon": "full"}, {**GOOD, "first": "numbers"}),
}


@pytest.fixture
def programs(admin, server, direct, monkeypatch, tmp_path):
    """All three, with the same folder for the settings."""
    monkeypatch.setattr(server, "ETC", admin.ETC)
    monkeypatch.setattr(server, "TICKER", admin.TICKER)
    station = direct.Station(tmp_path, tmp_path / "data.json", tmp_path, admin.ETC / "ticker.json")
    station.around = types.SimpleNamespace(changed=1, view=dict)

    def on_the_map():
        station.told = None
        station.tell_map()
        return (tmp_path / direct.MAP_FILE).exists()
    return admin, server, on_the_map


def put(admin, content):
    if content is not None:
        (admin.ETC / "show.json").write_bytes(content if isinstance(content, bytes) else (content if isinstance(content, str) else json.dumps(content)).encode())


@pytest.mark.parametrize("name", FILES)
def test_all_programs_read_the_same(programs, name):
    admin, server, on_the_map = programs
    content, right = FILES[name]
    put(admin, content)
    assert admin.show() == right
    assert server.show() == right
    assert on_the_map() is right["map"]
    answer = admin.request(json.dumps({"action": "show-set", "look": "bright", "pin": "123456"}))  # and it can be repaired at the display
    assert answer["show"] == admin.show() == server.show() == {**right, "look": "bright"}


def test_two_meshes_never_share_a_list(programs):
    admin, server, _ = programs
    put(admin, {"overview": ["day", "hour", "message"]})
    admin.show_set(mesh="meshcore", part="day", on=False)
    assert server.show()["numbers"] == {"meshtastic": ["day", "hour"], "meshcore": ["hour"]} and server.show()["overview"] == ["day", "hour", "message"]


def test_an_earlier_version_can_still_read_it(programs):
    """After a way back. 2026.12.5 to 2026.12.10 need these three, and take the others when they are there."""
    admin, *_ = programs
    for content, _ in FILES.values():
        put(admin, content)
        admin.show_set(large=True)
        kept = json.loads((admin.ETC / "show.json").read_text())
        assert list(FIRST) == [name for name in FIRST if name in kept]
        assert kept["first"] in ("numbers", "messages", "map") and isinstance(kept["overview"], list) and isinstance(kept["channel"], str) and isinstance(kept["numbers"], dict)


def test_a_setting_of_a_later_version_stays(programs):
    """After a way back, somebody changes something, and then the station goes forward again."""
    admin, server, _ = programs
    put(admin, {**GOOD, "moon": "full"})
    admin.show_set(look="bright")
    assert json.loads((admin.ETC / "show.json").read_text()) == {**GOOD, "look": "bright", "moon": "full"}
    assert "moon" not in server.show()


def test_admin_works_on_when_an_update_changes_the_folder(admin, tmp_path):
    """The folder behind `current` changes while admin.py runs, and the other version may have no showing.py."""
    new, current = tmp_path / "new", tmp_path / "current"
    shutil.copytree(ROOT / "station", new)
    (tmp_path / "old").mkdir()
    current.symlink_to(new)
    spec = importlib.util.spec_from_file_location("station_admin_swapped", current / "admin.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ETC = admin.ETC
    nodes = load("station/nodes.py", "station_nodes_kept")
    module.nodes = lambda: nodes
    shutil.rmtree(new)
    current.unlink()
    current.symlink_to(tmp_path / "old")
    put(admin, {"first": "map"})
    assert module.show() == {**FIRST, "first": "map"}
