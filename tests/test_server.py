import http.client
import io
import json
import os
import threading
import time
from types import SimpleNamespace

import pytest


@pytest.fixture
def site(server, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(server, "ask_admin", lambda raw: asked.append(raw) or b'{"ok": true}')
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = httpd.server_address[1]
    httpd.RequestHandlerClass = server.handler(tmp_path / "data.json", None, port, True, job_file=tmp_path / "job.json")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(method, path, body=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        link.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
        answer = link.getresponse()
        return answer.status, answer.read(), answer.headers

    yield SimpleNamespace(call=call, asked=asked, port=port, folder=tmp_path)
    httpd.shutdown()
    httpd.server_close()


def test_pages_are_served_with_a_strict_policy(site):
    for path in ("/", "/panel.js", "/panel.css", "/inter.woff2", "/jetbrains-mono.woff2", "/addon.js"):
        status, _, headers = site.call("GET", path)
        assert status == 200
        assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert site.call("GET", "/../admin.py")[0] == 404
    assert site.call("GET", "/server.py")[0] == 404


def test_the_running_job_is_served(site):
    assert json.loads(site.call("GET", "/job.json")[1]) == {"ageS": None, "data": None}
    (site.folder / "job.json").write_text('{"step": "Downloading", "percent": 40}')
    assert json.loads(site.call("GET", "/job.json")[1]) == {"ageS": 0, "data": {"step": "Downloading", "percent": 40}}


def test_what_the_radios_say_about_their_gps(site, server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "RADIO", tmp_path / "radio")
    ask = lambda: json.loads(site.call("GET", "/gps.json")[1])["radios"]  # noqa: E731
    assert ask() == []
    told = {"radio": "", "locator": "IO91WM", "screen": ["Menu 1", "Menu 2"],
            "detail": {"seen": 12, "accuracy": 5, "height": 36, "speed": 3, "course": None, "ageS": 2, "still": False},
            "sky": {"seen": 12, "used": 7, "accuracy": 5, "ageS": 9, "satellites": [[3, "GPS", 41, 30, 60], [9, "", 12, None, None]]}, "state": "ready", "answeredS": 1,
            "help": "Help", "hint": "Menu", "lat": 51.4779, "lon": -0.0015,
            "gps": {"state": "fix", "used": 7, "fix": "3D", "from": "gps", "ageS": 3}}
    odd = {**told, "lat": "x", "sky": {**told["sky"], "satellites": [[1, "<i>", 7, 999, "x"], [2, "GPS", "x", 1, 1]]}, "gps": {**told["gps"], "used": -4, "fix": "<b>" * 9, "ageS": None}}
    for name, one in (("radio", told), ("radio-2", odd), ("radio-3", []), ("radio-4", {**told, "gps": 7})):
        (tmp_path / name).mkdir()
        (tmp_path / name / "gps.json").write_text(json.dumps(one))
    first, second = ask()
    assert first == told
    assert second["radio"] == "2" and [one[0] for one in second["sky"]["satellites"]] == [1] and second["sky"]["satellites"][0][3:] == [None, None]
    assert second["lat"] is second["lon"] is None and second["gps"]["used"] is None and len(second["gps"]["fix"]) <= 4
    old = time.time() - 60
    os.utime(tmp_path / "radio" / "gps.json", (old, old))
    first = ask()[0]
    assert first["state"] == "stopped" and first["gps"]["ageS"] == 63  # the program has gone, and with it nothing is live


def test_the_panel_learns_that_the_picture_is_turned(site, server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "ETC", tmp_path)
    assert json.loads(site.call("GET", "/data.json")[1])["turned"] is False
    (tmp_path / "display-turned").touch()
    assert json.loads(site.call("GET", "/data.json")[1])["turned"] is True


def test_the_panel_learns_which_updates_wait(site, server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "ETC", tmp_path)
    assert json.loads(site.call("GET", "/data.json")[1])["updates"] == {"station": None, "system": None}
    (tmp_path / "updates-found.json").write_text('{"station": "v2026.12.3", "system": 4}')
    assert json.loads(site.call("GET", "/data.json")[1])["updates"] == {"station": "v2026.12.3", "system": 4}


def test_the_start_is_the_right_way_up_on_a_turned_display(site, server, monkeypatch, tmp_path):
    """The page draws the end of the start before it has asked for anything."""
    monkeypatch.setattr(server, "ETC", tmp_path)
    page = site.call("GET", "/")[1]
    assert b'<html lang="en" class="dark">' in page and b'<div id="start"><b>Mesh Monitor Station</b>' in page
    (tmp_path / "display-turned").touch()
    assert b'<html lang="en" class="dark turned">' in site.call("GET", "/")[1]


def test_the_panel_learns_whether_a_message_makes_it_brighter(site, server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "ETC", tmp_path)
    for plan, wakes in ((None, False), ("odd", False), ({"on": True}, False), ({"on": False, "wake": True}, False), ({"on": True, "wake": True}, True)):
        if plan:
            (tmp_path / "brightness.json").write_text(json.dumps(plan))
        assert json.loads(site.call("GET", "/data.json")[1])["wakes"] is wakes


def test_the_panel_learns_what_is_set_up_and_the_time_zone(site, server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "ETC", tmp_path)
    monkeypatch.setattr(server, "SYNCED", tmp_path / "synchronized")
    monkeypatch.setattr(server, "LOCALTIME", tmp_path / "localtime")
    (tmp_path / "localtime").symlink_to("/usr/share/zoneinfo/America/Argentina/Salta")

    def state():
        found = json.loads(site.call("GET", "/data.json")[1])
        return found["configured"], found["clock"]

    names = {"meshtastic": "Meshtastic", "meshcore": "MeshCore"}
    assert state() == ({"direct": [], "off": [], "gateway": False, "names": names}, {"synced": False, "zone": "America/Argentina/Salta"})
    (tmp_path / "sources.json").write_text(json.dumps({"meshtastic": {"mode": "usb"}, "meshcore": {"mode": "gateway"}}))
    (tmp_path / "binding.json").write_text("{}")
    (tmp_path / "synchronized").touch()
    assert state() == ({"direct": ["meshtastic"], "off": [], "gateway": True, "names": names}, {"synced": True, "zone": "America/Argentina/Salta"})
    (tmp_path / "sources.json").write_text("[1]")
    assert state()[0]["direct"] == []


def test_other_host_names_are_refused(site):
    assert site.call("GET", "/data.json", Host="evil.example")[0] == 403


def test_settings_only_from_the_own_page(site):
    good = {"Origin": f"http://127.0.0.1:{site.port}", "Content_Type": "application/json"}
    assert site.call("POST", "/admin", "{}", **good)[0] == 200
    for change in ({"Origin": "http://evil.example"}, {"Content_Type": "text/plain"}, {"Host": "evil.example"}):
        assert site.call("POST", "/admin", "{}", **{**good, **change})[0] == 403
    assert site.call("POST", "/admin", "x" * 5000, **good)[0] == 413
    assert site.asked == [b"{}"]


def test_a_wish_for_the_add_on_goes_only_where_root_has_made_a_link(server, tmp_path):
    page, place = tmp_path / "addon", tmp_path / "run"
    page.mkdir()
    place.mkdir()
    assert server.ask_addon(page, b'{"do": 1}') is False and server.ask_addon(None, b"{}") is False
    (page / "ask").symlink_to(place)
    assert server.ask_addon(page, b'{"do": 1}') is True
    assert [file.name for file in place.iterdir()] == ["ask.json"] and (place / "ask.json").read_text() == '{"do": 1}'
    for wrong in (b"[1]", b"{", b"\xff", b"[" * 4000):
        assert server.ask_addon(page, wrong) is False
    assert (place / "ask.json").read_text() == '{"do": 1}'


def test_a_wish_for_the_add_on_only_from_the_own_page(site):
    good = {"Origin": f"http://127.0.0.1:{site.port}", "Content_Type": "application/json"}
    assert json.loads(site.call("POST", "/addon", "{}", **good)[1]) == {"ok": False}
    for change in ({"Origin": "http://evil.example"}, {"Content_Type": "text/plain"}, {"Host": "evil.example"}):
        assert site.call("POST", "/addon", "{}", **{**good, **change})[0] == 403
    assert site.asked == []


@pytest.fixture
def two_add_ons(server, tmp_path):
    """The one without a name as before, and others with a folder of their own."""
    for name in ("addon", "addons/satellites", "addons/weather"):
        place = tmp_path / name
        place.mkdir(parents=True)
        (place / "addon.js").write_text(f"// {name}")
        (place / "addon.json").write_text(json.dumps({"from": name}))
        (tmp_path / "run" / name).mkdir(parents=True)
        (place / "ask").symlink_to(tmp_path / "run" / name)
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = httpd.server_address[1]
    httpd.RequestHandlerClass = server.handler(tmp_path / "data.json", tmp_path / "addon", port, True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(method, path, body=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        link.request(method, path, body, {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}", **headers} if method == "POST" else {})
        answer = link.getresponse()
        return answer.status, answer.read()

    yield SimpleNamespace(call=call, folder=tmp_path)
    httpd.shutdown()
    httpd.server_close()


def test_several_add_ons_side_by_side(two_add_ons, server):
    call, folder = two_add_ons.call, two_add_ons.folder
    assert json.loads(call("GET", "/data.json")[1])["addons"] == ["satellites", "weather"]
    for path, name in (("/addon", "addon"), ("/addons/satellites/addon", "addons/satellites"), ("/addons/weather/addon", "addons/weather")):
        assert call("GET", f"{path}.js") == (200, f"// {name}".encode())
        assert json.loads(call("GET", f"{path}.json")[1])["data"] == {"from": name}
    # A tap reaches the add-on that it is for, and no other one.
    assert json.loads(call("POST", "/addons/weather/ask", '{"do": 1}')[1]) == {"ok": True}
    assert [str(file.relative_to(folder / "run")) for file in (folder / "run").rglob("ask.json")] == ["addons/weather/ask.json"]
    assert json.loads(call("POST", "/addon", '{"do": 2}')[1]) == {"ok": True}
    assert (folder / "run/addon/ask.json").read_text() == '{"do": 2}' and (folder / "run/addons/weather/ask.json").read_text() == '{"do": 1}'
    assert call("POST", "/addons/weather/ask", "{}", Origin="http://evil.example")[0] == 403


def test_the_pictures_of_an_add_on(two_add_ons, server):
    call, folder = two_add_ons.call, two_add_ons.folder
    assert call("GET", "/addon/pictures/1")[0] == 404, "without the link of root there is no way"
    for name in ("addon", "addons/weather"):
        album = folder / "album" / name
        album.mkdir(parents=True)
        (album / "1").write_bytes(name.encode())
        (folder / name / "pictures").symlink_to(album)
    assert call("GET", "/addon/pictures/1") == (200, b"addon") and call("GET", "/addons/weather/pictures/1") == (200, b"addons/weather")
    album = folder / "album/addon"
    (folder / "secret").write_text("x")
    (album / "2").symlink_to(folder / "secret")
    (album / "3").mkdir()
    (album / "4").write_bytes(b"")
    (album / "5").write_bytes(bytes(server.PICTURE_MOST + 1))
    (album / "list.json").write_text("{}")
    os.mkfifo(album / "6")
    for path in ("2", "3", "4", "5", "6", "7", "list.json", "../1", "1/..", "1234567", "", "%31"):
        assert call("GET", f"/addon/pictures/{path}")[0] == 404, path
    assert call("GET", "/addons/satellites/pictures/1")[0] == 404 and call("POST", "/addons/weather/pictures/1", "{}")[0] == 403


def test_nothing_else_in_the_folders_of_add_ons_is_served(two_add_ons):
    call, folder = two_add_ons.call, two_add_ons.folder
    (folder / "addons/weather/secret.txt").write_text("x")
    (folder / "addons/Odd Name").mkdir()
    (folder / "addons/Odd Name/addon.js").write_text("x")
    (folder / "addons/empty").mkdir()
    for path in ("/addons/weather/secret.txt", "/addons/weather/ask", "/addons/other/addon.js", "/addons/empty/addon.json",
                 "/addons/../addon/addon.js", "/addons/weather/../../data.json", "/addons/Odd%20Name/addon.js"):
        assert call("GET", path)[0] == 404, path
    for path in ("/addons/other/ask", "/addons/weather/addon.js", "/addons/ask"):
        assert call("POST", path, "{}")[0] == 403, path
    for name in "abcdefg":
        (folder / "addons" / name).mkdir()
        (folder / "addons" / name / "addon.js").write_text("")
    assert json.loads(call("GET", "/data.json")[1])["addons"] == [*"abcdef"]


def test_direct_readings_fill_the_gaps(site):
    now = time.time()
    (site.folder / "data.json").write_text(json.dumps({"version": 1, "networks": [{"id": "meshcore", "heard1h": 1}]}))
    (site.folder / "direct.json").write_text(json.dumps({"networks": [
        {"id": "meshcore", "heard1h": 9, "readAt": now}, {"id": "meshtastic", "heard1h": 5, "readAt": now - 100}]}))
    found = json.loads(site.call("GET", "/data.json")[1])["networks"]
    assert [(n["id"], n["heard1h"]) for n in found] == [("meshtastic", 5), ("meshcore", 1)]
    assert 99 <= found[0]["ageS"] <= 105


def test_the_list_from_openclaw_needs_the_switch_and_that_of_an_own_node_does_not(site, server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "ETC", tmp_path)
    monkeypatch.setattr(server, "TICKER", tmp_path)
    (site.folder / "data.json").write_text(json.dumps({"version": 1, "networks": [{"id": "meshcore", "stations": {"total": 1, "list": ["not from here"]}}]}))
    (site.folder / "direct.json").write_text(json.dumps({"networks": [{"id": "meshtastic", "direct": True, "readAt": time.time()}]}))
    (tmp_path / "stations-gateway.json").write_text(json.dumps({"version": 1, "stations": {"meshcore": {"total": 1, "list": [["Summit", 60, 0, "repeater", None, None]]}}}))
    (tmp_path / "stations-meshtastic.json").write_text(json.dumps({"total": 1, "list": [["Hilltop", 60, 0, "router", 6.5, 80]]}))

    def names():
        state = json.loads(site.call("GET", "/data.json")[1])
        assert state["stationsSent"] is True
        return {n["id"]: [s["name"] for s in n["stations"]["list"]] for n in state["networks"] if "stations" in n}

    assert names() == {"meshtastic": ["Hilltop"]}
    (tmp_path / "show.json").write_text(json.dumps({"first": "numbers", "overview": [], "channel": "", "stations": True}))
    assert names() == {"meshtastic": ["Hilltop"], "meshcore": ["Summit"]}


def test_a_mesh_that_is_off_is_not_shown(site, server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "ETC", tmp_path)
    (tmp_path / "sources.json").write_text(json.dumps({"meshcore": {"mode": "off"}}))
    (site.folder / "data.json").write_text(json.dumps({"version": 1, "networks": [{"id": "meshtastic"}, {"id": "meshcore"}]}))
    assert [n["id"] for n in json.loads(site.call("GET", "/data.json")[1])["networks"]] == ["meshtastic"]


def receive(server, monkeypatch, tmp_path, raw):
    monkeypatch.setattr(server.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw)))
    server.receive(tmp_path / "in" / "data.json")


def test_receive_stores_panel_data_only(server, monkeypatch, tmp_path):
    for raw in (b"", b"[]", b'{"version": 2, "networks": []}', b"x" * (server.MAX_BYTES + 1)):
        with pytest.raises(SystemExit):
            receive(server, monkeypatch, tmp_path, raw)
    assert not (tmp_path / "in").exists()
    receive(server, monkeypatch, tmp_path, b'{"version": 1, "networks": []}')
    assert (tmp_path / "in" / "data.json").stat().st_mode & 0o777 == 0o600


def test_what_the_nodes_say_about_their_gps(site, server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "TICKER", tmp_path)
    monkeypatch.setattr(server, "configured", lambda: {"direct": ["meshtastic", "meshcore", "meshcore-2"], "off": [], "gateway": False, "names": {}})
    ask = lambda: json.loads(site.call("GET", "/gps.json")[1])["nodes"]  # noqa: E731
    assert ask() == []
    told = {"state": "on", "stored": False, "ageS": 4, "lat": 51.4779, "lon": -0.0015, "height": 46, "speed": 54, "course": 225, "spread": 1.4, "used": 11, "blurKm": 0}
    odd = {**told, "state": "<b>" * 9, "lat": 91, "course": "x", "used": True, "ageS": None}
    for mesh, one in (("meshtastic", told), ("meshcore", odd), ("meshcore-2", [])):
        (tmp_path / f"gps-{mesh}.json").write_text(json.dumps(one))
    first, second = ask()
    assert first == {**told, "mesh": "meshtastic", "readS": 0, "openclaw": False}
    assert (second["mesh"], second["lat"], second["lon"], second["course"], second["used"], len(second["state"])) == ("meshcore", None, None, None, None, 10)
