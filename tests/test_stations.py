"""The list of all stations: through OpenClaw with two switches, and from a node that the station reads itself."""
import io
import json
import os
import time
from types import SimpleNamespace

import pytest

NOW = 1_800_000_000


@pytest.fixture
def state(gateway, tmp_path, monkeypatch):
    folder = tmp_path / "state"
    folder.mkdir()
    monkeypatch.setattr(gateway, "STATE", folder)
    return lambda name, doc: (folder / name).write_text(json.dumps(doc))


def node(name, **more):
    return {"id": "!a1b2c3d4", "name": name, "lat": 51.4, "lon": -0.1, "lastHeard": NOW - 60, "publicKey": "SECRET", "role": "client", **more}


def test_the_list_has_names_but_no_ids_keys_or_places(gateway, state):
    state("meshtastic-nodes.json", {"nodes": [
        node("SECRET own", self=True), node("Harbour", hopsAway=2, snr=-7.5, role="router_late", lastHeard=NOW - 900),
        node("Hilltop Router", hopsAway=0, snr=6.25, role="router", deviceMetrics={"batteryLevel": 101}),
        node("Bridge", viaMqtt=True, hopsAway=0, snr=5, lastHeard=NOW + 9999), node("!a1b2c3d4", role="new role", lastHeard="odd", deviceMetrics="odd"), "odd"]})
    key = {"accountId": "default", "publicKeyHex": "ab" * 32, "lat": 51.4, "lon": -0.1, "lastHeardAt": NOW}
    state("meshcore-advert-contacts.json", {"contacts": [
        {**key, "advName": "Summit", "type": 2, "lastAdvert": NOW - 7200, "outPathLen": 0}, {**key, "advName": "Garden", "type": "odd", "lastAdvert": 0, "outPathLen": 255}]})
    sent = gateway.collect_stations({}, NOW)
    assert sent["stations"] == {
        "meshtastic": {"total": 4, "list": [
            ["Hilltop Router", 60, 0, "router", 6.25, 101], ["Harbour", 900, 2, "router", None, None], ["Bridge", None, "MQTT", "client", None, None], ["", None, None, None, None, None]]},
        "meshcore": {"total": 2, "list": [["Summit", 7200, 0, "repeater", None, None], ["Garden", None, None, None, None, None]]}}
    text = json.dumps(sent)
    assert not any(secret in text for secret in ("51.", "SECRET", "a1b2c3d4", "abab", "lat"))


def test_the_weather_goes_along_with_the_list(gateway, state):
    told = {"at": NOW - 600, "temperature": 21.46, "relativeHumidity": 40, "SECRET": 1}
    state("meshtastic-nodes.json", {"nodes": [
        node("My node", self=True, environment={**told, "at": NOW - 60}), node("Harbour", environment=told), node("Quarry", environment={**told, "at": NOW - 90000}),
        node("Hill", environment={"at": NOW, "temperature": "odd"}), node("Old Mill", environment="odd")]})
    sent = gateway.collect_stations({}, NOW)["stations"]["meshtastic"]
    assert sent["weather"] == [["My node", 60, 21.5, 40, None], ["Harbour", 600, 21.5, 40, None]]
    assert "SECRET" not in json.dumps(sent)


def test_a_long_list_keeps_the_latest_and_the_number_of_all(gateway, state):
    state("meshtastic-nodes.json", {"nodes": [node(f"{i} " + "\U0001f4e1" * 60, lastHeard=NOW - i) for i in range(600)]})
    state("meshcore-advert-contacts.json", {"contacts": [{"accountId": "default", "advName": f"{i} " + "\U0001f4e1" * 60, "publicKeyHex": "ab", "lastAdvert": NOW - i, "outPathLen": 1} for i in range(600)]})
    sent = gateway.collect_stations({}, NOW)
    found = sent["stations"]["meshtastic"]
    assert (found["total"], len(found["list"]), found["list"][-1][1]) == (600, 500, 499)
    assert len(json.dumps(sent, separators=(",", ":"), ensure_ascii=False).encode()) < 256 * 1024  # what the station takes


def test_nothing_is_sent_before_the_owner_switches_it_on(gateway, state, monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(gateway, "send", lambda text: sent.append(json.loads(text)))
    monkeypatch.setattr(gateway, "collect", lambda *_: {"networks": []})
    state("meshtastic-nodes.json", {"nodes": [node("Hilltop")]})
    with pytest.raises(SystemExit):
        gateway.switch_stations("on", {})  # no station yet
    gateway.HOME.mkdir()
    (gateway.HOME / "config.json").write_text("{}")
    gateway.push("openclaw", {}, None)
    assert [list(d) for d in sent] == [["networks"]]
    assert gateway.switch_stations("state", {}) == 0
    assert "The list of stations is off." in capsys.readouterr().out
    assert gateway.switch_stations("on", {}) == 0
    gateway.push("openclaw", {}, None)
    assert ["stations" in d for d in sent] == [False, True, False, True]
    assert gateway.switch_stations("off", {}) == 0
    assert sent[-1] == {"version": 1, "stations": {}}
    gateway.push("openclaw", {}, None)
    assert "stations" not in sent[-1]


def test_an_older_station_still_gets_its_numbers(gateway, state, monkeypatch, capsys):
    def send(text):
        if "stations" in json.loads(text):
            raise OSError("not panel data")

    monkeypatch.setattr(gateway, "send", send)
    monkeypatch.setattr(gateway, "collect", lambda *_: {"networks": []})
    gateway.write_private(gateway.HOME / "stations-on", "")
    assert gateway.push("openclaw", {}, None) == 0
    assert "sending works, but not the list of stations: the station needs version" in capsys.readouterr().err


@pytest.fixture
def station(server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "TICKER", tmp_path / "run")
    (tmp_path / "run").mkdir()

    def receive(doc):
        monkeypatch.setattr(server.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(doc).encode())))
        server.receive(tmp_path / "data" / "data.json")

    return SimpleNamespace(receive=receive, everybody=server.everybody, file=tmp_path / "run" / "stations-gateway.json", card=tmp_path / "data")


def test_the_station_keeps_the_list_off_the_card_and_forgets_it(station):
    station.receive({"version": 1, "stations": {"meshtastic": {"total": 9, "list": [["Hilltop", 60, 0, "router", 6.5, 80]]}}})
    assert station.everybody() == {"meshtastic": {"total": 9, "list": [{"name": "Hilltop", "ageS": 60, "hops": 0, "kind": "router", "snr": 6.5, "battery": 80}]}}
    assert not station.card.exists()
    for minutes, age in ((5, 360), (16, None)):
        old = time.time() - minutes * 60
        os.utime(station.file, (old, old))
        assert station.everybody().get("meshtastic", {"list": [{"ageS": None}]})["list"][0]["ageS"] == age
    station.receive({"version": 1, "stations": {}})
    assert station.everybody() == {}


def test_hostile_rows_are_dropped_or_cleaned(station):
    rows = [["\u202eevil\x1b[2J", -5, "<b>", "<img>", 1e9, 500], ["d" * 500, float("nan"), True, ["client"], "1", None], ["short"], "odd", [7, None, None, None, None, None]]
    station.receive({"version": 1, "stations": {"meshtastic": {"total": "many", "list": rows}}})
    nothing = {"ageS": None, "hops": None, "kind": None, "snr": None, "battery": None}
    assert station.everybody()["meshtastic"] == {"total": 3, "list": [{"name": "evil [2J", **nothing}, {"name": "d" * 40, **nothing}, {"name": "", **nothing}]}
    for bad in ("odd", {"meshtastic": "odd"}, {"meshtastic": {"list": 5, "total": 1}}):
        station.file.write_text(json.dumps({"version": 1, "stations": bad}))
        assert station.everybody() == {}


def test_the_switch_at_the_display(admin):
    assert admin.show()["stations"] is False
    assert admin.show_set(stations=True)["show"]["stations"] is True
    with pytest.raises(admin.Problem):
        admin.show_set(stations="yes")
    (admin.TICKER / "stations-gateway.json").write_text("{}")
    admin.unbind()
    assert not (admin.TICKER / "stations-gateway.json").exists()


def test_a_node_read_by_the_station_tells_its_whole_list(direct, station):
    now = time.time()
    nodes = [{"num": 1, "user": {"longName": "My node"}},
             {"num": 2, "user": {"longName": "Hill\x1b", "role": "ROUTER"}, "lastHeard": now - 30, "snr": 6.5, "hopsAway": 0, "deviceMetrics": {"batteryLevel": 80}},
             {"num": 3, "user": {"shortName": "HB"}, "lastHeard": now - 9000, "snr": 3, "hopsAway": 2}, {"num": 4, "lastHeard": now + 9999, "viaMqtt": True}]
    assert direct.everybody_meshtastic(nodes, 1) == [["Hill", now - 30, 0, "router", 6.5, 80], ["HB", now - 9000, 2, "client", None, None], ["", None, "MQTT", None, None, None]]
    contacts = {"a": {"adv_name": "Summit", "type": 2, "out_path_len": 0, "last_advert": 5}, "b": {"adv_name": "Garden", "type": 9, "out_path_len": -1, "last_advert": now - 60}}
    assert direct.everybody_meshcore(contacts, {"a": now - 10}) == [["Summit", now - 10, 0, "repeater", None, None], ["Garden", now - 60, None, None, None, None]]


def test_impossible_weather_is_left_out(station):
    rows = [["Hill\n", 60, -12.5, 80, 1013.2], ["Odd", 60, 999, 101, 0], ["Half", 60, 20, None, 5], ["Old", "x", 20, 50, 1000], ["Short", 60], "odd"]
    station.receive({"version": 1, "stations": {"meshtastic": {"total": 0, "list": [], "weather": rows}}})
    assert [(w["name"], w["warmth"], w["humidity"], w["pressure"]) for w in station.everybody()["meshtastic"]["weather"]] == [("Hill", -12.5, 80, 1013.2), ("Half", 20, None, None)]


def test_the_list_of_a_node_goes_to_the_memory_not_to_the_card(direct, station, server, tmp_path, monkeypatch):
    class Stop(BaseException):
        pass

    def read(host, port, heard, publish, *_):
        heard.everybody = [["Old Mill", None, 1, None, None, None], ["Hilltop", time.time() - 60, 0, "router", 6.5, 80]]
        heard.feel("b", "Hilltop", time.time() - 90, {"temperature": 4})
        heard.feel("a", "Old Mill", None, {"voltage": 4})  # no weather
        publish({"noiseDbm": -100, "channelPercent": 5, "battery": None})
        raise Stop

    card = tmp_path / "card"
    card.mkdir()
    with pytest.raises(Stop):
        direct.Station(card, card / "data.json", server.TICKER, tmp_path / "ticker.json").watch("meshtastic", "192.0.2.10", 4403, read)
    found = station.everybody("meshtastic")["meshtastic"]
    assert (found["total"], [s["name"] for s in found["list"]]) == (2, ["Hilltop", "Old Mill"])
    assert [(w["name"], w["warmth"]) for w in found["weather"]] == [("Hilltop", 4)]
    assert not any("Hilltop" in file.read_text() for file in card.iterdir())
