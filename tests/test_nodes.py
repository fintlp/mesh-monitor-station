"""Several nodes of one mesh: their settings, who reads them, and what the display calls them."""
import json
import threading
import time

import pytest
from conftest import load

LAKE = {"mode": "direct", "host": "192.0.2.41", "port": 4403}


@pytest.fixture
def nodes():
    return load("station/nodes.py", "station_nodes")


def ask(admin, action, pin="123456", **more):
    try:
        return {"ok": True, **admin.request(json.dumps({"action": action, "pin": pin, **more}))}
    except admin.Problem as problem:
        return {"ok": False, "message": str(problem)}


def add(admin, mesh="meshtastic", host="192.0.2.41", **more):
    return ask(admin, "source-add", **{"mesh": mesh, "mode": "direct", "host": host, "port": 4403, **more})


@pytest.mark.parametrize("name", ["", None, 3, "meshtastic-1", "meshtastic-10", "meshtastic-2/../x", "Meshtastic", "mesh", "meshcore-", ["meshcore"]])
def test_an_id_is_part_of_a_file_name(nodes, name):
    assert not nodes.right(name)
    assert nodes.right("meshtastic") and nodes.right("meshcore-9")


def test_damaged_files_and_odd_entries_leave_the_rest(nodes, tmp_path):
    file = tmp_path / "sources.json"
    assert nodes.stored(file) == {}
    file.write_text(json.dumps({"meshcore": {"mode": "off"}, "meshtastic-2": LAKE, "../x": LAKE, "meshtastic": 7}))
    (tmp_path / nodes.MORE).write_text(json.dumps({"meshcore-2": LAKE, "meshtastic-3": LAKE, "meshcore": LAKE, "meshcore-3": {"mode": "gateway"}}))
    assert list(nodes.stored(file)) == ["meshtastic-3", "meshcore", "meshcore-2"] and nodes.stored(file)["meshcore"] == {"mode": "off"}
    (tmp_path / nodes.MORE).write_text("[")
    assert list(nodes.stored(file)) == ["meshcore"]


def test_add_name_and_remove(admin, server, monkeypatch):
    monkeypatch.setattr(server, "ETC", admin.ETC)
    before = admin.sources()
    assert add(admin) == {"ok": True, "message": "Saved", "mesh": "meshtastic-2"}
    assert add(admin, "meshcore", "192.0.2.42")["mesh"] == "meshcore-2" and add(admin, host="192.0.2.43")["mesh"] == "meshtastic-3"
    assert list(admin.sources()) == ["meshtastic", "meshtastic-2", "meshtastic-3", "meshcore", "meshcore-2"]
    assert admin.commands[-1] == ("systemctl", "restart", "mesh-station-direct.service")
    ask(admin, "source-name", mesh="meshtastic-2", name=" Lake\u202e ")
    assert admin.info()["sources"]["meshtastic-2"]["label"] == "Lake" and admin.info()["sources"]["meshtastic-3"]["label"] == "Meshtastic 3"
    assert server.configured()["names"] == {"meshtastic": "Meshtastic", "meshtastic-2": "Lake", "meshtastic-3": "Meshtastic 3", "meshcore": "MeshCore", "meshcore-2": "MeshCore 2"}
    assert server.configured()["direct"] == ["meshtastic-2", "meshtastic-3", "meshcore-2"]
    # another address is another node, but it stands in the same place on the display
    ask(admin, "source-set", mesh="meshtastic-2", mode="direct", host="192.0.2.44", port=4403)
    assert admin.sources()["meshtastic-2"]["name"] == "Lake"
    history = admin.DATA.with_name("history-meshtastic-2.jsonl")
    history.write_text("[]\n")
    assert ask(admin, "source-remove", mesh="meshtastic-2")["message"] == "Removed"
    assert not history.exists() and "meshtastic-2" not in admin.sources() and "meshtastic-2" not in admin.show()["numbers"]
    assert add(admin)["mesh"] == "meshtastic-2" and admin.called("meshtastic-2") == "Meshtastic 2"  # the gap is filled, without the old name
    ask(admin, "source-remove", mesh="meshtastic-2"), ask(admin, "source-remove", mesh="meshtastic-3"), ask(admin, "source-remove", mesh="meshcore-2")
    assert admin.sources() == before


def test_a_free_first_place_is_taken_first(admin):
    """Only the first one can come through OpenClaw, so nobody shall need to know about the places."""
    ask(admin, "source-set", mesh="meshcore", mode="off")
    assert add(admin, "meshcore")["mesh"] == "meshcore"
    ask(admin, "source-set", mesh="meshcore", mode="off")
    assert ask(admin, "source-add", mesh="meshcore", mode="gateway")["mesh"] == "meshcore"
    for request in ({"mesh": "meshcore", "mode": "gateway"}, {"mesh": "meshcore", "mode": "off"}, {"mesh": "meshcore-2", "mode": "direct", "host": "192.0.2.41", "port": 5000}, {"mesh": None, "mode": "usb"}):
        assert not ask(admin, "source-add", **request)["ok"]
    add(admin, "meshcore")
    for request in ({"mode": "gateway"}, {"mode": "off"}):
        assert not ask(admin, "source-set", mesh="meshcore-2", **request)["ok"]
    for mesh in ("meshcore", "meshcore-3", "../x", None):
        assert not ask(admin, "source-remove", mesh=mesh)["ok"]


def test_a_node_serves_one_connection(admin, tmp_path, monkeypatch):
    add(admin)
    assert add(admin)["message"] == "Meshtastic 2 has this address"
    assert add(admin, port=4404)["ok"]  # for example behind one router
    (tmp_path / "by-id").mkdir()
    (tmp_path / "by-id/usb-Maker_Board_AA11BB-if00").touch()
    monkeypatch.setattr(admin, "SERIAL", tmp_path / "by-id")
    usb = {"mode": "usb", "device": "usb-Maker_Board_AA11BB-if00"}
    assert add(admin, "meshcore", **usb)["mesh"] == "meshcore-2"
    assert add(admin, **usb)["message"] == "MeshCore 2 uses this USB device"
    taken = load("station/usb.py", "station_usb").taken([admin.ETC / "sources.json", admin.ETC / "more-sources.json"])
    assert taken == [("A mesh", "usb-Maker_Board_AA11BB-if00")]


def test_a_node_beside_the_one_of_openclaw(admin, server, monkeypatch):
    """OpenClaw delivers the first one. The numbers of the other one do not get mixed up with them, whatever the gateway sends."""
    monkeypatch.setattr(server, "ETC", admin.ETC)
    sent = {"data": {"networks": [{"id": "meshtastic", "label": "Meshtastic", "heard1h": 1}, {"id": "meshtastic-2", "heard1h": 666}]}, "ageS": 5}
    admin.DATA.write_text(json.dumps(sent["data"]))
    assert not ask(admin, "source-set", mesh="meshtastic", **LAKE)["ok"]
    assert add(admin)["ok"]
    ask(admin, "source-name", mesh="meshtastic-2", name="Lake")
    direct = {"data": {"networks": [{"id": "meshtastic-2", "label": "Meshtastic 2", "direct": True, "readAt": time.time(), "heard1h": 2}]}, "ageS": 1}
    assert [(n["id"], n["label"], n["heard1h"]) for n in server.networks(sent, direct)] == [("meshtastic", "Meshtastic", 1), ("meshtastic-2", "Lake", 2)]


def test_not_more_than_six_and_not_without_memory(admin, tmp_path, monkeypatch):
    memory = tmp_path / "meminfo"
    monkeypatch.setattr(admin, "MEMORY", memory)
    memory.write_text("MemTotal: 900000 kB\nMemAvailable:   102400 kB\n")
    assert "only 100 MB" in add(admin)["message"]
    memory.write_text("MemAvailable:   409600 kB\n")
    (admin.ETC / "radio.json").write_text(json.dumps({"device": "usb-Radio"}))
    (admin.ETC / "sdr.json").write_text("{}")
    assert [add(admin, host=f"192.0.2.{n}")["ok"] for n in range(50, 55)] == [True] * 4 + [False]  # nothing is bound, so the two ways through OpenClaw do not count
    memory.unlink()
    (admin.ETC / "radio.json").unlink()
    assert add(admin, host="192.0.2.60")["ok"]


@pytest.mark.parametrize("name", [None, 7, "x" * 17, "meshcore", "MESHTASTIC"])
def test_names_that_do_not_work(admin, name):
    add(admin)
    assert not ask(admin, "source-name", mesh="meshtastic-2", name=name)["ok"]
    assert admin.called("meshtastic-2") == "Meshtastic 2"


def test_the_first_node_has_a_name_too_and_an_empty_one_brings_back_the_usual(admin):
    ask(admin, "source-name", mesh="meshcore", name="Roof")
    assert admin.called("meshcore") == "Roof" and admin.sources()["meshcore"]["mode"] == "gateway"
    ask(admin, "source-name", mesh="meshcore", name="")
    assert admin.called("meshcore") == "MeshCore" and "name" not in json.loads((admin.ETC / "sources.json").read_text())["meshcore"]


def test_another_node_begins_with_everything_off(admin):
    ask(admin, "private-set", on=True)
    assert "off again" in add(admin)["message"] and admin.private()["on"] is False
    ask(admin, "private-set", on=True)
    ask(admin, "source-remove", mesh="meshtastic-2")
    assert admin.private()["on"] is True  # nothing new to show


def test_each_node_has_its_own_channels_and_numbers(admin):
    add(admin)
    for mesh in ("meshtastic-2",):
        (admin.TICKER / f"ticker-{mesh}.json").write_text(json.dumps({"channels": [{"id": "0:Family:private", "name": "Family", "public": False}]}))
    assert ask(admin, "ticker-set", mesh="meshtastic-2", channel="0:Family:private", on=True)["ok"]
    assert admin.ticker_choice() == {"meshtastic": [], "meshtastic-2": ["0:Family:private"], "meshcore": []}
    assert ask(admin, "reply-set", mesh="meshtastic-2", channel="0:Family:private", allowed=True)["ok"]
    shown = ask(admin, "show-set", mesh="meshtastic-2", part="noise", on=False)["show"]["numbers"]
    assert "noise" not in shown["meshtastic-2"] and "noise" in shown["meshtastic"]
    ask(admin, "source-remove", mesh="meshtastic-2")
    assert "meshtastic-2" not in admin.replies()["channels"] and json.loads((admin.ETC / "ticker.json").read_text()).get("meshtastic-2", []) == []


def test_an_update_and_a_way_back(admin, direct, tmp_path):
    """The settings of an earlier version stay as they are. That version reads only sources.json, and must find nothing there that it does not know."""
    old = {"meshtastic": {"mode": "direct", "host": "192.0.2.31", "port": 4403}, "meshcore": {"mode": "off", "host": "", "port": 5000}}
    (admin.ETC / "sources.json").write_text(json.dumps(old))
    (admin.ETC / "show.json").write_text(json.dumps({"first": "map", "overview": ["day", "message"], "channel": "", "numbers": {"meshtastic": ["day"], "meshcore": []}}))
    assert admin.sources() == old and admin.show()["numbers"] == {"meshtastic": ["day"], "meshcore": []}
    add(admin)
    ask(admin, "source-name", mesh="meshtastic", name="Roof")
    first = json.loads((admin.ETC / "sources.json").read_text())
    assert set(first) == {"meshtastic", "meshcore"} and {k: v for k, v in first["meshtastic"].items() if k != "name"} == old["meshtastic"]
    assert list(direct.nodes.stored(admin.ETC / "sources.json")) == ["meshtastic", "meshtastic-2", "meshcore"]


def test_two_nodes_of_one_mesh_are_read_side_by_side(direct, tmp_path, monkeypatch):
    """Each one has its history and its entry. When one of them fails, the other one goes on."""
    (tmp_path / "ticker.json").write_text("{}")
    station = direct.Station(tmp_path, tmp_path / "data.json", tmp_path, tmp_path / "ticker.json")
    done = {"192.0.2.31": threading.Event(), "192.0.2.41": threading.Event()}

    class Stop(BaseException):
        pass

    def read(host, port, heard, publish, stop, ticker):
        if host == "192.0.2.41" and not done[host].is_set():
            done[host].set()
            raise OSError("gone")
        heard.add(host, time.time(), f"Station near {host}")
        publish({"noiseDbm": -100, "channelPercent": 3, "battery": None})
        done[host].set()
        raise Stop

    def watch(mesh, host):
        with pytest.raises(Stop):
            station.watch(mesh, host, 4403, sleep=lambda _: None)

    monkeypatch.setitem(direct.READERS, "meshtastic", read)
    readers = [threading.Thread(target=watch, args=one) for one in (("meshtastic", "192.0.2.31"), ("meshtastic-2", "192.0.2.41"))]
    for one in readers:
        one.start()
    for one in readers:
        one.join(5)
    told = {n["id"]: n for n in json.loads((tmp_path / "direct.json").read_text())["networks"]}
    assert {mesh: (n["label"], n["latest"][0]["name"]) for mesh, n in told.items()} == {"meshtastic": ("Meshtastic", "Station near 192.0.2.31"), "meshtastic-2": ("Meshtastic 2", "Station near 192.0.2.41")}
    assert all((tmp_path / f"{what}-{mesh}.{end}").exists() for mesh in told for what, end in (("history", "jsonl"), ("stations", "json")))


def test_the_map_starts_with_the_same_node_as_the_page(direct):
    around = direct.around.Around()
    for n, mesh in enumerate(("meshcore", "meshtastic-2", "meshtastic")):
        around.set(mesh, (47.0 + n / 100, 15.0), [("Hill", (47.1, 15.0), time.time(), 0, 0)], time.time())
    maps = around.view()["maps"]
    assert maps["meshtastic"]["first"] == [0, 0] and maps["meshcore"]["first"] != [0, 0]


def test_a_new_node_with_an_old_id_learns_again(tmp_path):
    events = load("station/events.py", "station_events").Events(tmp_path / "e.json", lambda file, raw: file.write_bytes(raw))
    seen = {"synced": True, "boot": "a", "version": "v1", "states": {}, "meshes": {"meshtastic-2": (1000, "")}, "stations": {"meshtastic-2 direct": [("Hill", 5)]}}
    events.look(seen, 1000, 10)
    assert "meshtastic-2 direct" in events.kept["known"]
    events.look({**seen, "meshes": {}, "stations": {}}, 1010, 20)
    assert events.kept["known"] == {}
