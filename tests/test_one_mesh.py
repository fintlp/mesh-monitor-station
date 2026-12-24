"""One mesh from a node of the station, the other one through OpenClaw."""
import io
import json
import time
from types import SimpleNamespace

import pytest

NOW = time.time()


@pytest.fixture
def pair(gateway, server, admin, tmp_path, monkeypatch):
    """A gateway with both plugins and everything allowed, bound to a station."""
    sent = []
    state = tmp_path / "plugins"
    state.mkdir()
    monkeypatch.setattr(gateway, "STATE", state)
    for name in ("ETC", "TICKER"):
        monkeypatch.setattr(server, name, getattr(admin, name))
    monkeypatch.setattr(gateway, "read_plugin", lambda _, plugin, label, account: {"id": plugin, "label": label, "heard24h": 5})
    monkeypatch.setattr(gateway, "node_channels", lambda _, plugin, account: ({1: f"{plugin} channel"}, {}))
    monkeypatch.setattr(gateway, "plugin_stores", lambda *_: False)
    row = {"channel": "channel:1", "from": "!1", "name": "x", "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 60))}
    for plugin in ("meshtastic", "meshcore"):
        (state / f"{plugin}-group-log.jsonl").write_text(json.dumps({**row, "text": f"{plugin} text"}) + "\n")
    (state / "meshtastic-nodes.json").write_text(json.dumps({"nodes": [
        {"id": "!2", "name": "meshtastic station", "lat": 51.4, "lon": 0.1, "lastHeard": NOW - 60}]}))
    (state / "meshcore-advert-contacts.json").write_text(json.dumps({"contacts": [
        {"advName": "meshcore station", "publicKeyHex": "ab" * 32, "lat": 51.4, "lon": 0.1, "lastAdvert": NOW - 60, "outPathLen": 0}]}))

    def send(text):
        sent.append(text)
        monkeypatch.setattr(server.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(text.encode())))
        out = io.StringIO()
        with monkeypatch.context() as inside:
            inside.setattr(server.sys, "stdout", out)
            server.receive(admin.DATA)
        return out.getvalue()

    monkeypatch.setattr(gateway, "send", send)
    gateway.write_private(gateway.HOME / "config.json", '{"host": "192.0.2.20"}')
    gateway.write_private(gateway.HOME / "channels.json", json.dumps({p: {"1": f"{p} channel"} for p in ("meshtastic", "meshcore")}))
    for mark in ("map-on", "stations-on"):
        gateway.write_private(gateway.HOME / mark, "")
    return SimpleNamespace(sent=sent, node=lambda: monkeypatch.setattr(admin, "usb_list", lambda: {"devices": [{"id": "usb-node", "usedBy": None}]}))


@pytest.mark.parametrize("choose", [False, True])
def test_nothing_of_the_mesh_leaves(gateway, pair, choose, capsys):
    if choose:
        gateway.write_private(gateway.HOME / "station-chooses.json", "{}")
    assert gateway.push("openclaw", {}, None) == 0
    before = "".join(pair.sent)
    assert before.count("meshtastic station") == 2 and "meshcore station" in before and "meshtastic channel" in before
    pair.sent.clear()
    assert gateway.switch_mesh("openclaw", {}, "meshtastic", "off") == 0
    after = "".join(pair.sent)
    assert after.count("meshcore station") == 2 and "meshcore channel" in after
    # Only the empty list of messages may name it. That one clears the display.
    assert after.replace('"meshtastic":{"channels":[],"messages":[]}', "").count("meshtastic") == 0
    assert "Never the node that OpenClaw uses" in capsys.readouterr().out
    gateway.switch_mesh("openclaw", {}, None, None)
    assert "Meshtastic: left out" in capsys.readouterr().out


def test_the_station_forgets_it_and_takes_its_own_node(gateway, pair, server, admin):
    pair.node()
    (admin.ETC / "ticker.json").write_text(json.dumps({"meshtastic": ["1:meshtastic channel:openclaw"], "meshcore": ["1:meshcore channel:openclaw"]}))
    gateway.push("openclaw", {}, None)
    assert {m["mesh"] for m in server.heard()[1]} == set(server.maps()) == {"meshtastic", "meshcore"}
    with pytest.raises(admin.Problem, match="leave this mesh out"):
        admin.source_set("meshtastic", "usb", device="usb-node")
    gateway.switch_mesh("openclaw", {}, "meshtastic", "off")
    assert {m["mesh"] for m in server.heard()[1]} == set(server.maps()) == {"meshcore"}
    admin.source_set("meshtastic", "usb", device="usb-node")
    assert admin.sources()["meshtastic"]["mode"] == "usb"
    with pytest.raises(admin.Problem):
        admin.source_set("meshcore", "usb", device="usb-node")

    gateway.switch_mesh("openclaw", {}, "meshtastic", "on")
    assert admin.gateway_meshes() == {"meshtastic", "meshcore"}


def test_one_mesh_must_be_left(gateway, pair):
    gateway.switch_mesh("openclaw", {}, "meshcore", "off")
    pair.sent.clear()
    with pytest.raises(SystemExit, match="nothing left to send"):
        gateway.switch_mesh("openclaw", {}, "meshtastic", "off")
    assert pair.sent == [] and not gateway.left_out("meshtastic")


def test_a_station_that_is_off_hears_it_later(gateway, pair, monkeypatch, capsys):
    def off(_):
        raise OSError("no answer")

    monkeypatch.setattr(gateway, "send", off)
    assert gateway.switch_mesh("openclaw", {}, "meshtastic", "off") == 1
    assert gateway.left_out("meshtastic") and "every minute" in capsys.readouterr().out


def test_disconnect_forgets_the_choice(gateway, pair, monkeypatch):
    gateway.switch_mesh("openclaw", {}, "meshtastic", "off")
    monkeypatch.setattr(gateway, "find_jobs", lambda _: [])
    gateway.disconnect("openclaw")
    assert not gateway.left_out("meshtastic")


@pytest.mark.parametrize("named", [True, False])
def test_a_street_map_of_the_mesh_goes_with_it(gateway, pair, monkeypatch, capsys, named):
    (gateway.STATE / "meshcore-node-status.json").write_text(json.dumps({"pubkey": "cd" * 32, "position": {"lat": 51.5, "lon": 0.2}}))
    places = []
    monkeypatch.setattr(gateway, "load_ground", lambda kind, centre, _: places.append(centre) or {"levels": []})
    monkeypatch.setattr(gateway, "send", pair.sent.append)
    file = gateway.HOME / "streets.json"
    assert gateway.switch_ground("streets", True, {}) == 0
    if not named:  # as an older version wrote it
        stored = json.loads(file.read_text())
        assert stored.pop("mesh") == "meshcore"
        file.write_text(json.dumps(stored))
    gateway.switch_mesh("openclaw", {}, "meshtastic", "off")
    assert file.exists()  # it is around the other one
    gateway.switch_mesh("openclaw", {}, "meshtastic", "on")
    gateway.switch_mesh("openclaw", {}, "meshcore", "off")
    assert not file.exists() and json.dumps({"version": 1, "streets": {}}) in pair.sent
    assert "is deleted on the station" in capsys.readouterr().out
    assert gateway.switch_ground("streets", True, {}) == 0
    assert places == [(51.5, 0.2), (51.4, 0.1)]


def test_a_station_that_is_off_keeps_the_street_map_until_later(gateway, pair, monkeypatch, capsys):
    gateway.write_private(gateway.HOME / "streets.json", json.dumps({"id": "a", "lat": 51.4, "lon": 0.1, "mesh": "meshcore"}))

    def away(_):
        raise OSError("no answer")

    monkeypatch.setattr(gateway, "send", away)
    gateway.switch_mesh("openclaw", {}, "meshcore", "off")
    assert (gateway.HOME / "streets.json").exists() and "map streets off" in capsys.readouterr().out
