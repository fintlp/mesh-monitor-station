"""The GPS of the nodes of OpenClaw: off until it is switched on at the gateway and at the display."""
import io
import json
import os
import time
from types import SimpleNamespace

import pytest

NOW = 1_800_000_000
PLACE = {"lat": 51.4779, "lon": -0.0015}


@pytest.fixture
def state(gateway, tmp_path, monkeypatch):
    folder = tmp_path / "state"
    folder.mkdir()
    monkeypatch.setattr(gateway, "STATE", folder)
    return lambda name, doc: (folder / name).write_text(json.dumps(doc))


def nodes_file(**own):
    other = {"id": "!SECRET", "name": "SECRET", "lat": 48.8589, "lon": 2.2945, "gps": {"mode": "on"}}
    return {"nodes": [other, {"id": "!SECRET", "name": "SECRET", "self": True, "publicKey": "SECRET", **own}]}


def test_only_the_own_nodes_and_only_what_the_page_shows(gateway, state):
    lat, lon = 51.500729, -0.124625
    state("meshtastic-nodes.json", nodes_file(lat=lat, lon=lon, altitude=46, precisionBits=32,
                                              gps={"mode": "on", "satellites": 11, "pdop": 1.4, "speedKmh": 4, "courseDeg": 270, "at": NOW - 90, "more": "SECRET"}))
    state("meshcore-node-status.json", {"name": "SECRET", "pubkey": "SECRET", "position": {"lat": 1, "lon": 1},
                                        "gps": {"mode": "on", **PLACE, "altitude": 47, "capturedAt": "2027-01-15T07:59:00.000Z"}})
    sent = gateway.collect_gps({}, NOW)
    assert sent == {"version": 1, "gps": {
        "meshtastic": {"state": "on", "stored": False, "lat": 51.5007, "lon": -0.1246, "height": 46, "blurKm": 0, "used": 11, "spread": 1.4, "speed": 4, "course": 270, "ageS": 90},
        "meshcore": {"state": "on", "stored": False, **PLACE, "height": 47, "ageS": 60}}}
    gateway.write_private(gateway.HOME / "meshcore-off", "")  # a mesh that is left out sends nothing at all
    assert list(gateway.collect_gps({}, NOW)["gps"]) == ["meshtastic"]


def test_a_plugin_that_knows_only_the_place(gateway, state):
    state("meshtastic-nodes.json", nodes_file(**PLACE, altitude=46, precisionBits=13))
    state("meshcore-node-status.json", {"pubkey": "SECRET", "position": PLACE})
    sent = gateway.collect_gps({}, NOW)["gps"]
    assert (sent["meshtastic"]["state"], sent["meshtastic"]["height"], sent["meshtastic"]["used"], round(sent["meshtastic"]["blurKm"], 1)) == ("", 46, None, 2.9)
    assert (sent["meshcore"]["state"], sent["meshcore"]["stored"], sent["meshcore"]["lat"], sent["meshcore"]["ageS"]) == ("", True, 51.4779, None)


def test_nothing_known_and_odd_files(gateway, state):
    assert gateway.collect_gps({}, NOW)["gps"] == {}
    state("meshtastic-nodes.json", nodes_file(gps="odd", lat="x", lon=5))
    state("meshcore-node-status.json", {"gps": {"mode": "off", "capturedAt": 5}, "position": {"lat": 0, "lon": 0}})
    sent = gateway.collect_gps({}, NOW)["gps"]
    assert list(sent) == ["meshcore"]
    assert (sent["meshcore"]["state"], sent["meshcore"]["lat"], sent["meshcore"]["ageS"]) == ("off", None, None)


def test_the_switch_at_the_gateway(gateway, state, monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(gateway, "send", lambda text: sent.append(json.loads(text)))
    monkeypatch.setattr(gateway, "collect", lambda *_: {"networks": []})
    state("meshtastic-nodes.json", nodes_file(**PLACE))
    with pytest.raises(SystemExit):
        gateway.switch_gps("on", {})  # no station yet
    gateway.HOME.mkdir()
    (gateway.HOME / "config.json").write_text("{}")
    gateway.push("openclaw", {}, None)
    assert [list(d) for d in sent] == [["networks"]]
    assert gateway.switch_gps("on", {}) == 0
    gateway.push("openclaw", {}, None)
    assert ["gps" in d for d in sent] == [False, True, False, True]
    assert gateway.switch_gps("off", {}) == 0
    assert sent[-1] == {"version": 1, "gps": {}}
    gateway.push("openclaw", {}, None)
    assert "gps" not in sent[-1]
    said = capsys.readouterr().out
    assert "Meshtastic: has a position, a later version" in said and "51." not in said  # an agent reads this
    assert "gps-on" in gateway.PERMISSIONS  # disconnect and a new station end it


def test_show_hides_the_place(gateway, state, monkeypatch, capsys):
    state("meshtastic-nodes.json", nodes_file(**PLACE))
    monkeypatch.setattr(gateway, "collect", lambda *_: {"networks": []})
    monkeypatch.setattr(gateway.sys, "argv", ["mesh-station.py", "show"])
    gateway.write_private(gateway.HOME / "gps-on", "")
    gateway.main()
    said = capsys.readouterr().out
    assert "not shown here" in said and "51." not in said


def test_an_older_station_still_gets_its_numbers(gateway, state, monkeypatch, capsys):
    def send(text):
        if "gps" in json.loads(text):
            raise OSError("not panel data")

    monkeypatch.setattr(gateway, "send", send)
    monkeypatch.setattr(gateway, "collect", lambda *_: {"networks": []})
    gateway.write_private(gateway.HOME / "gps-on", "")
    assert gateway.push("openclaw", {}, None) == 0
    assert "sending works, but not the GPS of the nodes: the station needs version" in capsys.readouterr().err


@pytest.fixture
def station(server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "TICKER", tmp_path / "run")
    monkeypatch.setattr(server, "ETC", tmp_path / "etc")
    known = {"direct": [], "off": [], "names": {}}
    monkeypatch.setattr(server, "configured", lambda: known)
    for name in ("run", "etc"):
        (tmp_path / name).mkdir()

    def receive(doc):
        monkeypatch.setattr(server.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(doc).encode())))
        server.receive(tmp_path / "data" / "data.json")

    def switch(on):
        (tmp_path / "etc" / "show.json").write_text(json.dumps({"first": "numbers", "overview": [], "channel": "", "gps": on}))

    return SimpleNamespace(receive=receive, switch=switch, known=known, gps=server.nodes_gps, file=tmp_path / "run" / "gps-gateway.json", card=tmp_path / "data")


def test_the_station_shows_it_only_when_switched_on_and_forgets_it(station):
    told = {"state": "on", "stored": False, **PLACE, "height": 46, "used": 11, "ageS": 90}
    station.receive({"version": 1, "gps": {"meshtastic": told, "meshcore": {"state": "<b>" * 9, "lat": 91, "lon": 0, "used": "x"}, "strange": told}})
    assert station.gps() == [] and not station.card.exists()
    station.switch(True)
    first, second = station.gps()
    assert {name: first[name] for name in told} == told and first["openclaw"] is True and first["mesh"] == "meshtastic"
    assert (second["lat"], second["lon"], second["used"], len(second["state"])) == (None, None, None, 10)
    station.known["off"] = ["meshcore"]
    assert [one["mesh"] for one in station.gps()] == ["meshtastic"]
    station.known["direct"] = ["meshtastic"]  # then only its own answer counts, and there is none yet
    assert station.gps() == []
    station.known.update(direct=[], off=[])
    old = time.time() - 16 * 60
    os.utime(station.file, (old, old))
    assert station.gps() == []
    for bad in ("odd", {"meshtastic": "odd"}, {"meshtastic": {"lat": 1}}):
        station.file.write_text(json.dumps({"version": 1, "gps": bad}))
        assert station.gps() == []


def test_the_switch_at_the_display(admin):
    assert admin.show()["gps"] is False
    assert admin.show_set(gps=True)["show"]["gps"] is True
    with pytest.raises(admin.Problem):
        admin.show_set(gps="yes")
    (admin.TICKER / "gps-gateway.json").write_text("{}")
    admin.unbind()
    assert not (admin.TICKER / "gps-gateway.json").exists()
