"""What two nodes of one mesh hear: a message appears once, a station has one mark, and is new only once."""
import json
import time

import pytest
from test_events import DAY, station  # noqa: F401
from test_layers import look

NOW = time.time()


def message(mesh="meshtastic", text="Hello", at=0, name="Ann", mark=None, channel="0:Family:private", **more):
    return {"id": f"{NOW + at} {name}", "mesh": mesh, "channel": channel, "channelName": "Family", "name": name, "text": text, "at": NOW + at, "state": None, **({"mark": mark} if mark else {}), **more}


def groups(server, *messages):
    return sorted(sorted(m["mesh"] for m in g) for g in server.joined(list(messages)))


def test_the_number_of_a_message_decides(server):
    assert groups(server, message(mark="a"), message("meshtastic-2", at=300, name="Unknown", mark="a")) == [["meshtastic", "meshtastic-2"]]
    assert groups(server, message(mark="a"), message("meshtastic-2", mark="b")) == [["meshtastic"], ["meshtastic-2"]]


def test_nobody_hides_a_message_behind_the_number_of_another_one(server):
    assert len(groups(server, message(mark="a"), message("meshtastic-2", text="Something else", mark="a"))) == 2


@pytest.mark.parametrize("other,same", [
    ({}, True), ({"at": 100}, True), ({"at": 130}, False), ({"text": "Hello!"}, False), ({"name": "Bob"}, False), ({"name": "Unknown"}, True), ({"channelName": "Club"}, False)])
def test_without_a_number_the_words_the_sender_and_the_time_count(server, other, same):
    assert len(groups(server, message("meshcore"), message("meshcore-2", **other))) == (1 if same else 2)


def test_two_meshes_and_one_node_are_never_joined(server):
    assert len(groups(server, message(), message("meshcore"))) == 2
    assert len(groups(server, message(), message(at=5))) == 2


def test_somebody_writes_the_same_thing_twice(server):
    found = server.joined([message(at=0), message(at=40), message("meshtastic-2", at=41), message("meshtastic-2", at=1)])
    assert sorted(sorted(round(m["at"] - NOW) for m in g) for g in found) == [[0, 1], [40, 41]]


def test_three_nodes(server):
    assert groups(server, message("meshtastic-3"), message(), message("meshtastic-2", at=60)) == [["meshtastic", "meshtastic-2", "meshtastic-3"]]


def test_the_page_gets_one_message_with_both_copies(server, direct, tmp_path, monkeypatch):
    """The second one was sent by this station through one node, and the other node has heard it."""
    monkeypatch.setattr(server, "ETC", tmp_path)
    monkeypatch.setattr(server, "TICKER", tmp_path)
    chosen = tmp_path / "ticker.json"
    chosen.write_text(json.dumps({"meshtastic": ["0:Family:private"], "meshtastic-2": ["3:Family:private"]}))
    for mesh, index, state in (("meshtastic", 0, None), ("meshtastic-2", 3, "sent")):
        ticker = direct.Ticker(mesh, tmp_path, chosen)
        ticker.offer([(index, "Family", False)])
        ticker.add(index, 7, "Ann", "Hello", NOW - 20 + index, 4111222333)  # the number of a packet: so long that no time holds it by chance
        ticker.add(index, "x", "Roof", "Answer", NOW - 10, 77, state)
        assert "4111222333" not in (tmp_path / f"ticker-{mesh}.json").read_text()
    channels, (answer, hello) = server.heard()
    assert len(channels) == 2 and hello["at"] == NOW - 20 and "state" not in hello and "mark" not in json.dumps([hello, answer])
    assert [(c["mesh"], c["channel"]) for c in hello["copies"]] == [("meshtastic", "0:Family:private"), ("meshtastic-2", "3:Family:private")]
    assert answer["state"] == "sent" and answer["mesh"] == "meshtastic-2" and len(answer["copies"]) == 2


def test_a_station_that_the_other_node_knows_is_not_new(station):  # noqa: F811
    first, second = "meshtastic direct", "meshtastic-2 direct"
    meshes = {"meshtastic": (None, ""), "meshtastic-2": (None, ""), "meshcore": (None, "")}
    station.go(meshes=meshes, stations={first: [("Old", 5)], second: [], "meshcore direct": []})
    station.go(DAY + 60)
    station.go(stations={first: [("Old", 5)], second: [("Old", 5)], "meshcore direct": []})
    assert station.view(first, second) == []
    station.go(stations={first: [("Old", 5), ("Hill", 5)], second: [("Hill", 5)], "meshcore direct": [("Hill", 5)]})
    ways = (first, second, "meshcore direct")
    assert sorted((e["mesh"], e["names"]) for e in station.view(*ways)) == [("meshcore", ["Hill"]), ("meshtastic", ["Hill"])]


TWO = """[mesh("meshtastic", "own", [...FAR, ["Hilltop", 6, 2, 900, 2, 0], ["Twin", 1, 9, 60, 1, 0], ["Twin", 3, 9, 60, 1, 0]], { first: [0, 0] }),
  mesh("meshtastic-2", "own", [["Hilltop", 0.1, 2, 60, 0, 0], ["Quarry", -9, -5, 60, 1, 0], ["Twin", -3, 9, 30, 1, 0]], { first: [-6, 0] })"""


def test_one_mark_for_a_station_that_two_nodes_know():
    """The second node stands 6 km to the east, so both mean the same hill. What was heard last counts, so the card tells the distance to the second node."""
    both, card, one = look(f"""(() => {{ const list = {TWO}]; const map = open(list, "", []); return [map.draw(), map.tap(460, 180), open(list, "meshtastic-2", []).draw()]; }})()""")
    assert "7 on the map" in " ".join(both)  # A, B, C, Hilltop, two of Twin, Quarry
    assert "Hilltop" in card and "meshtastic, meshtastic-2" in card and "2.0 km" in card and "direct" in card
    assert "3 on the map" in " ".join(one)


def test_the_same_name_in_the_other_mesh_or_far_away_is_another_station():
    page = look("""open([mesh("meshtastic", "own", [...FAR, ["Home", 1, 1, 60, 1, 0]], { first: [0, 0] }), mesh("meshtastic-2", "own", [["Home", 9, 1, 60, 1, 0]], { first: [0, 0] }),
      mesh("meshcore", "own", [["Home", 1, 1, 60, 1, 0]], { first: [0, 0] })], "", []).draw()""")
    assert "6 on the map" in " ".join(page)


def test_a_node_without_a_common_point_has_a_map_of_its_own():
    """One node through OpenClaw does not keep the two others apart."""
    page = look(f"""open([mesh("meshcore", "own", FAR), ...{TWO}]], "", []).draw()""")
    assert "meshcore on a map of its own" in " ".join(page) and "7 on the map" in " ".join(page)
