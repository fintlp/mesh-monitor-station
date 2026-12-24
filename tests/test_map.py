import io
import json
import os
import time
from types import SimpleNamespace

import pytest

HOME = (51.4779, -0.0015)
NOW = 1_800_000_000


@pytest.fixture
def state(gateway, tmp_path, monkeypatch):
    folder = tmp_path / "state"
    folder.mkdir()
    monkeypatch.setattr(gateway, "STATE", folder)
    return lambda name, doc: (folder / name).write_text(json.dumps(doc))


def node(name, lat, lon, **more):
    return {"id": "!a1b2c3d4", "name": name, "lat": lat, "lon": lon, "lastHeard": NOW - 60, "publicKey": "SECRET", **more}


def test_only_distance_and_direction_leave_the_gateway(gateway, state):
    state("meshtastic-nodes.json", {"nodes": [
        node("SECRET own", *HOME, self=True),
        node("Hilltop", HOME[0] + 0.1, HOME[1], precisionBits=32, hopsAway=0),
        node("Harbour", HOME[0], HOME[1] + 0.1, precisionBits=13, hopsAway=2),
        node("Far bridge", HOME[0] - 0.1, HOME[1], viaMqtt=True, hopsAway=0, lastHeard=NOW + 9999),
        node("Vague", HOME[0], HOME[1], precisionBits=8), node("Nowhere", 0, 0), {"name": "Silent"}, "odd", node("Other side", -51, 170)]})
    found = gateway.around("meshtastic", None, NOW)
    assert found == {"centre": "own", "total": 7, "stations": [
        ["Hilltop", 0.0, 11.1, 60, 0, 0], ["Harbour", 6.9, 0.0, 60, 2, 2.9], ["Far bridge", 0.0, -11.1, None, "MQTT", None]]}
    text = json.dumps(found)
    assert not any(secret in text for secret in ("51.", "SECRET", "a1b2c3d4", "lat"))


def test_meshcore_counts_adverts_not_the_time_of_the_sync(gateway, state):
    contact = {"accountId": "default", "advName": "Old Mill", "publicKeyHex": "ab" * 32, "lat": HOME[0], "lon": HOME[1] + 0.1, "lastAdvert": NOW - 7200, "lastHeardAt": NOW, "outPathLen": 2}
    state("meshcore-node-status.json", {"pubkey": "cd" * 32, "position": {"lat": HOME[0], "lon": HOME[1]}})
    state("meshcore-advert-contacts.json", {"contacts": [contact, {**contact, "publicKeyHex": "cd" * 32}, {**contact, "accountId": "other"}, {**contact, "outPathLen": 255, "lastAdvert": 0}]})
    assert gateway.around("meshcore", None, NOW)["stations"] == [["Old Mill", 6.9, 0.0, 7200, 2, 0], ["Old Mill", 6.9, 0.0, None, None, 0]]


def test_the_centre(gateway, state):
    state("meshtastic-nodes.json", {"nodes": [node(str(i), HOME[0] + i / 100, HOME[1]) for i in range(3)]})
    assert gateway.around("meshtastic", None, NOW)["centre"] == "middle"
    state("meshtastic-map-centre.json", {"lat": HOME[0], "lon": HOME[1]})
    assert gateway.around("meshtastic", None, NOW)["centre"] == "own"
    assert gateway.around("meshcore", None, NOW) is None


def test_both_meshes_on_one_map(gateway, state, station):
    state("meshtastic-nodes.json", {"nodes": [node("own", *HOME, self=True), node("Hilltop", HOME[0] + 0.1, HOME[1])]})
    state("meshcore-node-status.json", {"pubkey": "cd" * 32, "position": {"lat": HOME[0] + 0.02, "lon": HOME[1]}})
    state("meshcore-advert-contacts.json", {"contacts": [{"accountId": "default", "advName": "Old Mill", "publicKeyHex": "ab" * 32, "lat": HOME[0], "lon": HOME[1], "lastAdvert": NOW, "outPathLen": 0}]})
    sent = gateway.collect_map({})
    assert [sent["maps"][mesh]["first"] for mesh in ("meshtastic", "meshcore")] == [[0, 0], [0, -2.21]]
    station.receive(sent)
    assert station.maps()["meshcore"]["first"] == [0, -2.21]
    for bad in ("x", [1], [1, "2"], [1, 1e9], [float("nan"), 0]):
        sent["maps"]["meshcore"]["first"] = bad
        station.receive(sent)
        assert "first" not in station.maps()["meshcore"]


def test_the_largest_map_still_fits_through(gateway, state, station, monkeypatch):
    far, name, now = (HOME[0] + 1.23456, HOME[1] - 1.23456), "\U0001f4e1" * 40, int(time.time())
    contact = {"accountId": "default", "advName": name, "lat": far[0], "lon": far[1], "outPathLen": 3}
    state("meshtastic-nodes.json", {"nodes": [node("own", *HOME, self=True), *(node(name, *far, lastHeard=now - i) for i in range(600))]})
    state("meshcore-node-status.json", {"pubkey": "cd" * 32, "position": {"lat": HOME[0], "lon": HOME[1]}})
    state("meshcore-advert-contacts.json", {"contacts": [{**contact, "publicKeyHex": f"{i:064x}", "lastAdvert": now - i} for i in range(600)]})
    sent = []
    monkeypatch.setattr(gateway, "send", sent.append)
    monkeypatch.setattr(gateway, "map_is_on", lambda: True)
    assert gateway.send_map({}) is None
    station.receive(sent[0])  # refuses what is too large
    assert [(len(m["stations"]), m["total"], m["stations"][0][0]) for m in station.maps().values()] == [(500, 600, name)] * 2
    assert all(499 <= m["stations"][-1][3] < 530 for m in station.maps().values())  # the ones heard last


def test_half_an_emoji_in_a_name_does_not_stop_the_sending(gateway, tmp_path, monkeypatch):
    (tmp_path / "config.json").write_text('{"host": "192.0.2.1"}')
    monkeypatch.setattr(gateway, "HOME", tmp_path)
    run = gateway.subprocess.run
    monkeypatch.setattr(gateway.subprocess, "run", lambda cmd, **how: run(["cat"], **how))
    assert gateway.send(json.dumps(["\ud83d Caf\u00e9"], ensure_ascii=False)) == '["? Caf\u00e9"]'


def test_radios_far_apart_get_no_common_map(gateway, state):
    state("meshtastic-nodes.json", {"nodes": [node("own", *HOME, self=True), node("Hilltop", *HOME)]})
    state("meshcore-node-status.json", {"pubkey": "cd" * 32, "position": {"lat": HOME[0] + 5, "lon": HOME[1]}})
    state("meshcore-advert-contacts.json", {"contacts": [{"accountId": "default", "advName": "Old Mill", "publicKeyHex": "ab" * 32, "lat": HOME[0] + 5, "lon": HOME[1], "lastAdvert": NOW, "outPathLen": 0}]})
    maps = gateway.collect_map({})["maps"]
    assert "first" in maps["meshtastic"] and "first" not in maps["meshcore"]


def test_nothing_is_sent_before_the_owner_switches_it_on(gateway, state, monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(gateway, "send", lambda text: sent.append(json.loads(text)))
    monkeypatch.setattr(gateway, "collect", lambda *_: {"networks": []})
    state("meshtastic-nodes.json", {"nodes": [node("Hilltop", *HOME)]})
    gateway.HOME.mkdir()
    (gateway.HOME / "config.json").write_text("{}")
    gateway.push("openclaw", {}, None)
    assert [list(d) for d in sent] == [["networks"]]
    assert gateway.switch_map("state", {}) == 0
    assert "The map is off." in capsys.readouterr().out
    assert gateway.switch_map("on", {}) == 0
    gateway.push("openclaw", {}, None)
    assert ["maps" in d for d in sent] == [False, True, False, True]
    gateway.switch_map("off", {})
    assert sent[-1] == {"version": 1, "maps": {}}
    assert not gateway.map_is_on()


def test_a_station_without_the_map_still_gets_its_numbers(gateway, state, monkeypatch, capsys):
    def send(text):
        if "maps" in json.loads(text):
            raise OSError("not panel data")

    monkeypatch.setattr(gateway, "send", send)
    monkeypatch.setattr(gateway, "collect", lambda *_: {"networks": []})
    gateway.write_private(gateway.HOME / "map-on", "")
    assert gateway.push("openclaw", {}, None) == 0
    assert "sending works, but not the map: the station needs a newer version" in capsys.readouterr().err


@pytest.fixture
def station(server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "TICKER", tmp_path / "run")
    (tmp_path / "run").mkdir()

    def receive(doc):
        monkeypatch.setattr(server.sys, "stdin", SimpleNamespace(buffer=io.BytesIO((doc if isinstance(doc, str) else json.dumps(doc)).encode())))
        server.receive(tmp_path / "data" / "data.json")

    return SimpleNamespace(receive=receive, maps=server.maps, file=tmp_path / "run" / "map-gateway.json", card=tmp_path / "data")


def test_the_station_keeps_the_map_off_the_card_and_forgets_it(station):
    good = ["Hilltop", 1.5, -2, 60, 0, 0]
    station.receive({"version": 1, "maps": {"meshtastic": {"centre": "own", "total": 9, "stations": [good]}}})
    assert station.maps() == {"meshtastic": {"ageS": 0, "centre": "own", "total": 9, "stations": [good]}}
    assert not station.card.exists()
    old = time.time() - 16 * 60
    os.utime(station.file, (old, old))
    assert station.maps() == {}


def test_hostile_rows_are_dropped_or_cleaned(station):
    rows = [["\u202eevil\x1b[2J", 1, 1, 1, 1, 1], ["a", 1e300, 0, 0, 0, 0], ["b", "1", 0, 0, 0, 0], ["c", True, 0, 0, 0, 0], ["short"], "odd",
            ["d" * 500, 0, 0, -5, "<b>", 1e9], [7, 0, 0, None, None, None], ["e", float("nan"), 0, 0, 0, 0]]
    station.receive({"version": 1, "maps": {"meshtastic": {"centre": "<b>", "total": "many", "stations": rows}}})
    found = station.maps()["meshtastic"]
    assert found["centre"] == "middle"
    assert found["stations"] == [["evil [2J", 1, 1, 1, 1, 1], ["d" * 40, 0, 0, None, None, None], ["", 0, 0, None, None, None]]
    station.receive({"version": 1, "maps": {"meshtastic": "odd"}})
    assert station.maps() == {}


def test_the_switch_at_the_display(admin):
    assert admin.show()["map"] is False
    assert admin.show_set(around=True)["show"]["map"] is True
    with pytest.raises(admin.Problem):
        admin.show_set(around="yes")


def test_a_node_read_here_gives_the_same_map_as_the_gateway(direct, gateway, state):
    """The way of the node must not change what the map shows."""
    around = direct.around
    spots = [("Hilltop", HOME[0] + 0.1, HOME[1], 32, 0, NOW - 60), ("Harbour", HOME[0], HOME[1] + 0.1, 13, 2, NOW - 60), ("Far bridge", HOME[0] - 0.1, HOME[1], None, "MQTT", NOW + 9999),
             ("Vague", HOME[0], HOME[1], 8, 1, NOW), ("Nowhere", 0, 0, None, 1, NOW), ("Other side", -51, 170, None, 1, NOW)]
    here = around.Around()
    for own in ([node("own", *HOME, self=True)], []):
        state("meshtastic-nodes.json", {"nodes": own + [
            node(name, lat, lon, precisionBits=bits, lastHeard=when, **({"viaMqtt": True} if hops == "MQTT" else {"hopsAway": hops})) for name, lat, lon, bits, hops, when in spots]})
        here.set("meshtastic", HOME if own else None, [(name, around.place(lat, lon), when, hops, around.blur(bits)) for name, lat, lon, bits, hops, when in spots], NOW)
        found = here.view()["maps"]["meshtastic"]
        assert (found.pop("at"), found.pop("first")) == (NOW, [0, 0])
        assert found == gateway.around("meshtastic", None, NOW)
    assert "51." not in json.dumps(here.view())


def test_two_nodes_read_here_fit_on_one_map(direct):
    here = direct.around.Around()
    here.set("meshcore", (HOME[0] + 0.02, HOME[1]), [("Old Mill", HOME, NOW, 0, 0)], NOW)
    assert here.view()["maps"]["meshcore"]["first"] == [0, 0]
    here.set("meshtastic", HOME, [("Hilltop", HOME, NOW, 0, 0)], NOW)
    assert {mesh: one["first"] for mesh, one in here.view()["maps"].items()} == {"meshtastic": [0, 0], "meshcore": [0, -2.21]}
    here.set("meshcore", (HOME[0] + 5, HOME[1]), [("Old Mill", HOME, NOW, 0, 0)], NOW)
    assert "first" not in here.view()["maps"]["meshcore"]
    here.set("meshcore", None, [], NOW)
    assert list(here.view()["maps"]) == ["meshtastic"]


def test_the_map_of_a_node_read_here_is_there_only_while_it_is_switched_on(direct, server, tmp_path, monkeypatch):
    (tmp_path / "run").mkdir()
    station = direct.Station(tmp_path, tmp_path / "data.json", tmp_path / "run", tmp_path / "ticker.json")
    file = tmp_path / "run" / "map-direct.json"
    station.around.set("meshtastic", HOME, [("Hilltop", (HOME[0] + 0.1, HOME[1]), time.time(), 0, 0)], time.time())
    station.tell_map()
    assert not file.exists()
    (tmp_path / "show.json").write_text('{"map": true}')
    station.tell_map()
    monkeypatch.setattr(server, "TICKER", tmp_path / "run")
    assert server.maps(own=True)["meshtastic"]["stations"] == [["Hilltop", 0.0, 11.1, 0, 0, 0]]
    file.unlink()
    station.tell_map()
    assert not file.exists()  # nothing new, nothing written
    station.around.set("meshtastic", HOME, [("Hilltop", HOME, 1, 0, 0)], time.time() - 16 * 60)
    station.tell_map()
    assert server.maps(own=True) == {}  # the node has been away for too long
    (tmp_path / "show.json").write_text('{"map": false}')
    station.tell_map()
    assert not file.exists()


def test_each_mesh_gets_the_map_of_the_way_it_takes(server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "TICKER", tmp_path)
    one = {"centre": "own", "total": 1, "first": [0, 0], "at": time.time()}
    for file, name in (("map-gateway.json", "through OpenClaw"), ("map-direct.json", "read here")):
        (tmp_path / file).write_text(json.dumps({"maps": {mesh: {**one, "stations": [[name, 1, 1, 5, 0, 0]]} for mesh in ("meshtastic", "meshcore")}}))

    def seen(*direct):
        return {mesh: (m["stations"][0][0], "first" in m) for mesh, m in server.all_maps([{"id": mesh, "direct": mesh in direct} for mesh in ("meshtastic", "meshcore")]).items()}

    assert seen() == {"meshtastic": ("through OpenClaw", True), "meshcore": ("through OpenClaw", True)}
    assert seen("meshtastic", "meshcore") == {"meshtastic": ("read here", True), "meshcore": ("read here", True)}
    assert seen("meshcore") == {"meshtastic": ("through OpenClaw", False), "meshcore": ("read here", False)}  # nobody knows how far they are apart
