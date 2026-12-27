"""The page Connection: what the station tells about its cable and WiFi, without the PIN."""
import http.client
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

PANEL = (Path(__file__).parents[1] / "station/panel.js").read_text()

CABLE = "eth0:ethernet:connected"
WIFI = "wlan0:wifi:connected"
NO_CABLE = "eth0:ethernet:unavailable"
NO_WIFI = "wlan0:wifi:disconnected"


@pytest.fixture
def connection(server, monkeypatch):
    one = server.Connection()
    one.devices = [NO_CABLE, WIFI, "lo:loopback:connected (externally)", "p2p-dev-wlan0:wifi-p2p:disconnected"]
    one.routes = ["default via 192.0.2.1 dev eth0 proto dhcp metric 100", "default via 192.0.2.1 dev wlan0 proto dhcp metric 600"]
    one.list = [r" :40:Other", r"*:71:My \: home \\ net"]
    one.now = 1000.0
    one.asks = []
    monkeypatch.setattr(server.time, "monotonic", lambda: one.now)

    def run(*cmd):
        if one.devices is None:
            raise FileNotFoundError(cmd[0])
        if cmd[0] == "ip":
            return one.routes
        if "show" in cmd:
            return [f"IP4.ADDRESS[1]:192.0.2.{10 if cmd[-1] == 'eth0' else 20}/24", "IP4.GATEWAY:192.0.2.1"]
        return one.list if "wifi" in cmd else one.devices

    one.run = run
    one.answers = lambda: one.asks.append(one.now) or True
    return one


def settled(one):
    """The view after the question to the internet has come back."""
    one.view()
    with one.busy:
        return one.view()


def test_wifi_with_an_odd_name(connection):
    connection.routes = connection.routes[1:]
    assert connection.view()["ways"] == {"cable": {"on": False, "used": False}, "wifi": {
        "on": True, "used": True, "address": "192.0.2.20", "router": "192.0.2.1", "name": "My : home \\ net", "signal": 71}}


def test_both_and_the_cable_is_in_use(connection):
    connection.devices = [CABLE, WIFI]
    ways = connection.view()["ways"]
    assert (ways["cable"]["used"], ways["wifi"]["used"], ways["cable"]["address"]) == (True, False, "192.0.2.10")


def test_a_second_socket_does_not_hide_the_one_in_use(connection):
    connection.devices = [CABLE, "eth1:ethernet:unavailable", NO_WIFI]
    ways = connection.view()["ways"]
    assert ways["cable"]["on"] and ways["wifi"] == {"on": False, "used": False}


def test_without_network_manager(connection):
    connection.devices = None
    assert connection.view()["ways"] == {}


def test_the_internet_is_asked_only_now_and_then_and_old_answers_do_not_count(connection):
    assert settled(connection)["internet"] is True
    connection.now += 10
    assert settled(connection)["internet"] is True
    assert connection.asks == [1000.0]
    wait = threading.Event()
    connection.answers = lambda: not wait.wait(5)
    connection.now += 600
    assert connection.view()["internet"] is None
    assert connection.view()["internet"] is None  # and no second question while one is on its way
    wait.set()
    with connection.busy:
        assert connection.internet is False


def test_no_answer_is_not_an_error(server, monkeypatch):
    def refuse(*_, **__):
        raise server.socket.gaierror("no name server")

    monkeypatch.setattr(server.socket, "create_connection", refuse)
    assert server.Connection().answers() is False


def test_nobody_is_asked_while_the_page_is_closed(server, monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(server.CONNECTION, "view", lambda: asked.append(1) or {"ways": {}, "internet": None})
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = httpd.server_address[1]
    httpd.RequestHandlerClass = server.handler(tmp_path / "data.json", None, port, False)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        def get(path, host=None):
            link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            link.request("GET", path, headers={"Host": host} if host else {})
            answer = link.getresponse()
            return answer.status, answer.read()

        assert get("/data.json")[0] == 200
        assert asked == []
        assert json.loads(get("/connection.json")[1]) == {"ways": {}, "internet": None}
        assert get("/connection.json", "evil.example")[0] == 403
        assert asked == [1]
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_what_the_page_says():
    page = re.search(r"^  function connectionPage\(\).*?^  }$", PANEL, re.M | re.S)[0]
    code = page + """
      const isNumber = Number.isFinite, store = { settings: true };
      const el = (tag, name, ...children) => ({ name, text: children.flat(Infinity).filter(Boolean).map((c) => c.text ?? String(c)).join("|") });
      const said = (text) => text, key = (label) => ({ text: `[${label}]` }), head = (...all) => el("", "", ...all), row = head, value = (...all) => el("", "", ...all.map((v) => v ?? "–"));
      let connection;
      const says = (data) => { connection = { from: "overview", data }; return connectionPage().filter(Boolean).map((part) => part.text); };
      const wifi = { on: true, used: true, address: "192.0.2.20", router: "192.0.2.1", name: "Home", signal: 48 }, off = { on: false, used: false };
      console.log(JSON.stringify([says(null), says({ ways: { cable: off, wifi }, internet: true }), says({ ways: { cable: { ...wifi, used: true }, wifi: { ...wifi, used: false } }, internet: false }),
        says({ ways: { cable: off, wifi: off }, internet: false }), says({ ways: {}, internet: null, failed: true })]));"""
    nothing, good, both, gone, failed = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert nothing == ["Connection|Checking|[Change]|[Back]"]
    assert good == ["Connection|Internet works|[Change]|[Back]", "WiFi|Network|Home|Signal|good|48 %|Address|192.0.2.20|Router|192.0.2.1"]
    assert "No internet" in both[0] and "Cable|In use" in both[1] and "WiFi|Stands by" in both[1] and "GitHub does not answer" in both[2]
    assert "Not connected" in gone[0] and "Plug in" in gone[1] and "saved networks" in gone[1] and len(gone) == 2
    assert "Not known" in failed[0] and "cannot tell" in failed[1]
