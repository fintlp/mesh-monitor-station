"""The page What happened: the list that events.py keeps, and what server.py tells it."""
import json
import time

import pytest
from conftest import load

START = 1_790_000_000
DAY = 24 * 3600


class Station:
    """A station with a clock of its own. Each look is ten seconds after the last one."""

    def __init__(self, path):
        self.path, self.wall, self.up, self.writes = path, START, 100, 0
        self.seen = {"synced": True, "boot": "one", "version": "v2026.12.9", "meshes": {"meshcore": (None, "")}, "stations": {},
                     "states": {"power": (False, ""), "heat": (False, ""), "network": (False, "network")}}
        self.open()

    def open(self):
        def write(path, raw):
            self.writes += 1
            path.write_bytes(raw)

        self.events = load("station/events.py", "station_events").Events(self.path, write)

    def restart(self, away=0, clock=0):
        """Another start of the computer. clock: how wrong its clock is then."""
        self.wall, self.up = self.wall + away + clock, 20
        self.seen = {**self.seen, "boot": self.seen["boot"] + "+", "states": {key: (False, text) for key, (_, text) in self.seen["states"].items()}}
        self.open()
        return self.go(0)

    def go(self, seconds=10, **changes):
        states = {key: changes.pop(key) for key in ("power", "heat", "network") if key in changes}
        self.seen = {**self.seen, **changes, "states": {**self.seen["states"], **{key: (bad, self.seen["states"][key][1]) for key, bad in states.items()}}}
        for _ in range(max(1, seconds // 10)):
            self.wall, self.up = self.wall + (10 if seconds else 0), self.up + (10 if seconds else 0)
            self.events.look(self.seen, self.wall, self.up)
        return self

    def view(self, *ways):
        return self.events.view(ways)

    def kinds(self):
        return [(e["kind"], e["open"], e["times"]) for e in self.view()]


@pytest.fixture
def station(tmp_path):
    return Station(tmp_path / "events.json")


GONE, BACK = {"meshcore": (None, "the node is not plugged in")}, {"meshcore": (None, "")}


def test_a_quiet_station_has_nothing_to_tell_and_leaves_the_card_alone(station):
    station.go(3600)
    assert station.view() == [] and station.writes == 1


def test_a_node_that_is_lost_and_comes_back(station):
    station.go()
    began = station.wall + 10
    station.go(100, meshes=GONE)
    assert station.view() == []  # it may only restart
    station.go(60)
    (event,) = station.view()
    assert (event["kind"], event["mesh"], event["text"], event["open"], event["since"], event["until"]) == ("lost", "meshcore", "the node is not plugged in", True, began, None)
    station.go(meshes=BACK)
    (event,) = station.view()
    assert (event["open"], event["since"], event["until"]) == (False, began, station.wall)


def test_a_short_gap_is_not_an_event(station):
    for _ in range(20):
        station.go(60, meshes=GONE).go(60, meshes=BACK)
    assert station.view() == []


def test_numbers_that_get_old_count_from_the_last_ones(station):
    station.go(600)
    last = station.wall - 300
    station.go(130, meshes={"meshcore": (last, "no new data")})
    assert station.view()[0]["since"] == last


def test_the_time_in_which_the_station_was_off_is_not_the_fault_of_the_node(station):
    station.go()
    last = station.wall
    station.restart(away=5 * 3600)
    station.go(130, meshes={"meshcore": (last, "no new data")})
    lost = station.view()[0]
    assert lost["kind"] == "lost" and lost["since"] > last + 4 * 3600


def test_the_same_trouble_again_is_one_entry_that_counts(station):
    for _ in range(3):
        station.go(20, power=True).go(120, power=False)
    assert station.kinds() == [("power", False, 3)]
    station.go(1200).go(20, power=True)
    assert station.kinds() == [("power", True, 1), ("power", False, 3)]


def test_nobody_can_tell_is_not_an_end(station):
    station.go(20, power=True).go(60, power=None)
    assert station.kinds() == [("power", True, 1)]


def test_newest_on_top(station):
    station.go(20, network=True)
    station.go(600, network=False).go(20, heat=True).go(600, heat=False).go(20, power=True)
    assert [e["kind"] for e in station.view()] == ["power", "heat", "network"]


def test_a_restart_keeps_the_list_and_is_in_it(station):
    station.go(20, power=True)
    station.restart(away=300).go()
    start, power = station.view()
    assert (start["kind"], start["since"]) == ("start", station.wall - station.up)
    assert (power["kind"], power["open"], power["end"], power["until"]) == ("power", False, "restart", power["since"])  # nobody knows when it ended


def test_only_the_program_started_again(station):
    station.go(200, meshes=GONE)
    station.open()
    station.go()
    assert station.kinds() == [("lost", True, 1)]
    station.go(meshes=BACK)
    assert station.kinds() == [("lost", False, 1)]


def test_another_version(station):
    station.go().go(version="v2026.12.10").go(version="v2026.12.9").go(version="")
    assert [(e["kind"], e["text"]) for e in station.view()] == [("version", "v2026.12.9"), ("version", "v2026.12.10")]


def test_a_mesh_that_somebody_takes_off_the_display(station):
    station.go(200, meshes=GONE).go(meshes={})
    assert [(e["open"], e["end"]) for e in station.view()] == [(False, "removed")]


def test_no_time_before_the_clock_is_set_and_the_right_one_afterwards(station):
    station.go()
    station.seen["synced"] = False
    station.restart(away=3600, clock=-3000)
    station.go(20, power=True).go(200, power=False)
    assert [(e["kind"], e["since"], e["until"]) for e in station.view()] == [("power", None, None), ("start", None, None)]
    station.open()  # the program alone starts again meanwhile
    station.wall += 3000
    station.go(synced=True)
    power, start = station.view()
    assert start["since"] == station.wall - station.up
    assert station.wall - 230 < power["since"] < power["until"] < station.wall


def test_a_clock_that_was_never_set(station):
    station.go(0, synced=False).go(20, power=True).go(power=False)
    station.restart(away=600).go(synced=True)
    assert [(e["kind"], e["since"] is None) for e in station.view()] == [("start", False), ("power", True)]


def rows(*names, age=60):
    return [(name, age) for name in names]


def test_new_stations_after_a_day_of_learning(station):
    way = "meshtastic direct"
    station.go(stations={way: rows("Hilltop Router", "Harbour")}).go(3600, stations={way: rows("Quarry", "Hilltop Router", "Harbour")})
    assert station.view(way) == []
    station.go(DAY)
    station.go(stations={way: rows("Bridge", "Garden", "Quarry")})
    (event,) = station.view(way)
    assert (event["kind"], event["mesh"], event["times"], event["names"]) == ("new", "meshtastic", 2, ["Bridge", "Garden"])
    station.go(600, stations={way: rows("Lighthouse", "Harbour")})
    assert [(e["times"], e["names"]) for e in station.view(way)] == [(3, ["Lighthouse", "Bridge", "Garden"])]
    station.go(DAY).go(stations={way: rows("Old Mill")})
    assert [e["times"] for e in station.view(way)] == [1, 3]


def test_a_station_that_the_node_has_not_heard_for_long_is_not_new(station):
    way = "meshcore direct"
    station.go(stations={way: rows("Garden")}).go(DAY)
    station.go(stations={way: [("Summit Repeater", 5 * DAY), ("Ridge", None)]}).go(stations={way: rows("Summit Repeater", "Ridge")})
    assert station.view(way) == []


def test_names_are_never_on_the_card(station):
    way = "meshtastic direct"
    station.go(stations={way: rows("Hilltop Router")}).go(DAY).go(stations={way: rows("Harbour", "Hilltop Router")})
    assert station.view(way)[0]["names"] == ["Harbour"]
    text = station.path.read_text()
    assert "Harbour" not in text and "Hilltop" not in text
    station.restart(away=60).go()
    assert [(e["kind"], e["times"], e["names"]) for e in station.view(way)] == [("start", 1, []), ("new", 1, [])]
    station.go(stations={way: rows("Harbour", "Hilltop Router")})
    assert [e["kind"] for e in station.view(way)] == ["start", "new"]  # it knows them again


def test_a_list_that_is_switched_off_shows_no_new_stations(station):
    way = "meshtastic openclaw"
    station.go(stations={way: rows("Harbour")}).go(DAY).go(stations={way: rows("Bridge")})
    assert len(station.view(way)) == 1 and station.view("meshcore direct") == []


def test_it_does_not_grow_without_end(station):
    way = "meshtastic direct"
    station.go(stations={way: rows("First")}).go(DAY)
    for i in range(20):
        station.go(stations={way: rows(*(f"Station {i} {n}" for n in range(500)))})
    assert len(station.view(way)[0]["names"]) == 8
    assert len(json.loads(station.path.read_text())["known"][way]["seen"]) == 3000
    for i in range(250):
        station.go(version=f"v2026.12.{i}")
    assert len(station.view()) <= 200
    station.wall += 40 * DAY
    station.go()
    assert station.view(way) == []


def test_learning_does_not_wear_out_the_card(station):
    for i in range(360):
        station.go(stations={"meshcore direct": rows(f"Station {i}")})
    assert station.writes < 10


def test_a_full_card_is_tried_again(station):
    station.go()
    good = station.events.write

    def full(path, raw):
        raise OSError("full")

    station.events.write = full
    with pytest.raises(OSError):
        station.go(power=True)
    station.events.write = good
    station.go(700)
    assert json.loads(station.path.read_text())["events"]


@pytest.mark.parametrize("text", ["", "{}", "[]", '{"events": [{"id": 1}]}', '{"events": [], "known": {"a": 1}}', "[" * 100_000])
def test_a_damaged_file_starts_a_new_list(station, text):
    station.path.write_text(text)
    station.open()
    station.go(20, power=True)
    assert station.kinds() == [("power", True, 1)]


# ---- server.py -------------------------------------------------------------------


@pytest.mark.parametrize(("network", "words"), [
    ({"ageS": 20, "link": {"connected": True}}, ""),
    ({"ageS": 20}, ""),  # plugins that do not tell the link
    ({"ageS": 400, "link": {"connected": True}}, "no new data"),
    ({"ageS": None}, "no new data"),
    ({"ageS": 20, "link": {"connected": False}}, "the node has no connection to OpenClaw"),
    ({"ageS": 20, "error": "odd"}, "no data"),
    ({"ageS": 20, "direct": True, "link": {"connected": False}, "error": "cannot reach the\u202e node"}, "cannot reach the node"),
    ({"ageS": 20, "direct": True, "link": {"connected": False}}, "no connection to the node")])
def test_what_is_wrong_with_a_mesh(server, network, words):
    assert server.wrong(network) == words


@pytest.fixture
def folders(server, tmp_path, monkeypatch):
    for name in ("ETC", "TICKER"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(server, name, tmp_path / name)
    monkeypatch.setattr(server, "BOOT", tmp_path / "boot")
    return tmp_path


def test_the_station_looks_at_all_three_ways(server, folders):
    now = time.time()
    data = folders / "data.json"
    (folders / "ETC/sources.json").write_text(json.dumps({"meshtastic": {"mode": "gateway"}, "meshcore": {"mode": "usb"}}))
    seen = server.look_around(data)
    assert seen["meshes"] == {"meshcore": (None, "no data")} and seen["stations"] == {}
    data.write_text(json.dumps({"networks": [{"id": "meshtastic", "link": {"connected": True}}, {"id": "other"}]}))
    (folders / "direct.json").write_text(json.dumps({"networks": [{"id": "meshcore", "direct": True, "readAt": now, "link": {"connected": False}, "error": "the node is not plugged in"}]}))
    sent = [["Harbour", 30, 1, "client", None, None], ["Far Away", 30, "MQTT", "client", None, None]]
    (folders / "TICKER/stations-gateway.json").write_text(json.dumps({"stations": {"meshtastic": {"total": 2, "list": sent}}}))
    (folders / "TICKER/stations-meshcore.json").write_text(json.dumps({"total": 2, "list": [["Garden", 30, 1, "client", None, None], ["", 30, 1, None, None, None]]}))
    seen = server.look_around(data)
    assert {mesh: text for mesh, (_, text) in seen["meshes"].items()} == {"meshtastic": "", "meshcore": "the node is not plugged in"}
    assert {way: [name for name, _ in found] for way, found in seen["stations"].items()} == {"meshcore direct": ["Garden"]}  # the list through OpenClaw is off here
    (folders / "ETC/show.json").write_text(json.dumps({"first": "numbers", "overview": [], "channel": "", "stations": True}))
    assert [name for name, _ in server.look_around(data)["stations"]["meshtastic openclaw"]] == ["Harbour"]
    (folders / "ETC/sources.json").write_text(json.dumps({"meshtastic": {"mode": "off"}, "meshcore": {"mode": "usb"}}))
    assert list(server.look_around(data)["meshes"]) == ["meshcore"]
