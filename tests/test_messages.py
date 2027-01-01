"""Messages of channels through OpenClaw: from the log of the plugin to the display."""
import io
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

FAMILY = "1:Family:openclaw"


def line(channel, sender, text, age=60, **more):
    ts = datetime.fromtimestamp(time.time() - age, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return json.dumps({"ts": ts, "channel": f"channel:{channel}", "from": sender, "name": f"Name {sender[1:]}", "text": text, **more}) + "\n"


@pytest.fixture
def log(gateway, tmp_path, monkeypatch):
    monkeypatch.setattr(gateway, "STATE", tmp_path)
    return tmp_path / "meshtastic-group-log.jsonl"


def allow(gateway, **channels):
    gateway.write_private(gateway.HOME / "channels.json", json.dumps(channels))


@pytest.fixture
def station(server, tmp_path, monkeypatch):
    """The receiving side, with its settings and its folder in memory."""
    for name in ("ETC", "TICKER"):
        folder = tmp_path / f"server-{name.lower()}"  # not only another case than the folders of admin, macOS takes that for the same
        folder.mkdir()
        monkeypatch.setattr(server, name, folder)

    def receive(doc):
        monkeypatch.setattr(server.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(doc).encode())))
        server.receive(tmp_path / "card" / "data.json")

    def switch_on(*ids):
        (server.ETC / "ticker.json").write_text(json.dumps({"meshtastic": ids}))

    return SimpleNamespace(receive=receive, switch_on=switch_on, card=tmp_path / "card")


def test_nothing_leaves_without_the_owner(gateway, log, monkeypatch):
    log.write_text(line(0, "!1", "hello"))
    monkeypatch.setattr(gateway, "send", lambda text: pytest.fail("nothing may be sent"))
    assert gateway.send_messages("openclaw", {}) is None
    assert gateway.collect_messages({})["messages"] == {plugin: {"channels": [], "messages": []} for plugin in ("meshtastic", "meshcore")}


def test_only_the_allowed_channel_leaves(gateway, log):
    log.write_text(line(0, "!1", "SECRET public") + line(1, "!2", "too old", 25 * 3600) + line(1, "!2", "dinner") + line(11, "!2", "SECRET other")
                   + line(1, "!2", None, kind="reaction", emoji="x") + "{broken\n[]\n" + '{"ts": 5, "channel": "channel:1", "text": "x"}\n' + line(1, "!3", "x" * 900))
    allow(gateway, meshtastic={"1": "Family"})
    sent = gateway.collect_messages({})
    assert "SECRET" not in json.dumps(sent) and "!2" not in json.dumps(sent)
    part = sent["messages"]["meshtastic"]
    assert part["channels"] == [{"index": 1, "name": "Family"}]
    assert [m["text"] for m in part["messages"]] == ["x" * 240, "dinner"]
    assert set(part["messages"][0]) == {"channel", "at", "name", "text", "id"}


def test_a_loud_sender_or_channel_does_not_push_out_the_others(gateway, log):
    log.write_text(line(1, "!9", "from the family", 7200) + "".join(line(0, f"!{i % 9}", f"noise {i}", 3600 - i) for i in range(300)) + "".join(line(1, "!7", f"again {i}", 90 - i) for i in range(30)))
    allow(gateway, meshtastic={"0": "LongFast", "1": "Family"})
    texts = [(m["channel"], m["text"]) for m in gateway.collect_messages({})["messages"]["meshtastic"]["messages"]]
    assert [t for c, t in texts if c == 1] == [f"again {i}" for i in range(29, 24, -1)] + ["from the family"]
    assert len([t for c, t in texts if c == 0]) == 20


def test_the_end_of_a_long_log_is_enough(gateway, log, monkeypatch):
    monkeypatch.setattr(gateway, "TAIL", 1000)
    log.write_text("".join(line(1, "!1", f"text {i}") for i in range(100)))
    rows = gateway.read_messages(log)
    assert 3 < len(rows) < 10 and rows[-1][4] == "text 99"
    assert gateway.message_log("meshcore", "home").name == "meshcore-group-log.home.jsonl"
    with pytest.raises(OSError, match="account"):
        gateway.message_log("meshcore", "../x")


def test_the_most_that_can_be_sent_fits(gateway, log, server):
    log.write_text("".join(line(c, f"!{s}", "\U0001f600" * 58) for c in range(8) for s in range(20)))
    allow(gateway, meshtastic={str(c): "\U0001f600" * 8 for c in range(8)})
    text = json.dumps(gateway.collect_messages({}), separators=(",", ":"))
    assert text.count('"at"') == 160 and len(text) < server.MAX_BYTES / 1.2


def test_allow_and_remove(gateway, log, monkeypatch, tmp_path, capsys):
    sent = []
    monkeypatch.setattr(gateway, "send", lambda text: sent.append(json.loads(text)["messages"]["meshtastic"]))
    monkeypatch.setattr(gateway, "openclaw_json", lambda *_: {"channelAccounts": {"meshtastic": [{"accountId": "default", "meshChannels": [{"index": 0, "name": ""}, {"index": 1, "name": "Family"}]}]}})
    log.write_text(line(1, "!1", "hello"))
    gateway.write_private(gateway.HOME / "config.json", "{}")
    gateway.write_private(gateway.HOME / "mesh-station.py", "old")
    assert gateway.channels("openclaw", {}, "allow", "meshtastic", 1, None) == 0
    assert sent[-1]["channels"] == [{"index": 1, "name": "Family"}] and len(sent[-1]["messages"]) == 1
    assert "def channels" in (gateway.HOME / "mesh-station.py").read_text()  # the automation knows it, too
    with pytest.raises(SystemExit, match="name"):
        gateway.channels("openclaw", {}, "allow", "meshtastic", 0, None)
    assert gateway.channels("openclaw", {}, "list", None, None, None) == 0
    out = capsys.readouterr().out
    assert '1  "Family", 1 messages stored, ALLOWED' in out and '0  "no name", 0 messages stored, not allowed' in out
    assert gateway.channels("openclaw", {}, "remove", "meshtastic", 1, None) == 0
    assert sent[-1] == {"channels": [], "messages": []}  # so that the display forgets them
    with pytest.raises(SystemExit, match="not allowed"):
        gateway.channels("openclaw", {}, "remove", "meshtastic", 1, None)
    for i in range(8):
        gateway.channels("openclaw", {}, "allow", "meshcore", i, "x")
    with pytest.raises(SystemExit, match="At most"):
        gateway.channels("openclaw", {}, "allow", "meshcore", 9, "x")


def test_an_older_station_gets_the_numbers_only(gateway, log, monkeypatch, capsys):
    def send(text):
        if "networks" not in json.loads(text):
            raise OSError("not panel data")

    monkeypatch.setattr(gateway, "send", send)
    monkeypatch.setattr(gateway, "collect", lambda *_: {"networks": []})
    allow(gateway, meshtastic={"1": "Family"})
    assert gateway.push("openclaw", {}, None) == 0
    words = capsys.readouterr().err
    assert gateway.WORKS in words and "2026.12.5" in words


def test_from_the_gateway_to_the_display(gateway, log, server, station):
    log.write_text(line(1, "!1", "Dinner\u202e is <b>ready</b>\x07"))
    allow(gateway, meshtastic={"1": "Family"})
    station.receive(gateway.collect_messages({}))
    assert server.heard() == ([], [])  # off until somebody switches it on
    station.switch_on(FAMILY)
    channels, (message,) = server.heard()
    assert channels == [{"id": FAMILY, "mesh": "meshtastic", "name": "Family"}]
    assert (message["text"], message["name"], message["channelName"]) == ("Dinner is <b>ready</b>", "Name 1", "Family")
    assert server.heard(off=["meshtastic"]) == ([], [])
    assert not station.card.exists()  # nothing on the card
    allow(gateway, meshtastic={"1": "Neighbours"})  # another name is another channel
    station.receive(gateway.collect_messages({}))
    assert server.heard() == ([], [])


def test_hostile_messages(server, station):
    now = time.time()
    station.switch_on(FAMILY)
    good = {"channel": 1, "at": now + 9999, "name": "", "text": "ok", "id": "a"}
    odd = [{**good, "channel": [1]}, {**good, "channel": 2}, {**good, "at": "x"}, {**good, "at": float("nan")}, {**good, "text": 5}, {**good, "text": "\u200b"}, 7, None]
    station.receive({"version": 1, "messages": {"meshtastic": {"channels": [{"index": 1, "name": "Family"}, {"index": "x", "name": "y"}, 3], "messages": [*odd, good] * 300}, "other": 1, "meshcore": []}})
    _, found = server.heard()
    assert 0 < len(found) < 200 and {(m["text"], m["name"]) for m in found} == {("ok", "Unknown")} and all(m["at"] <= time.time() for m in found)
    for broken in ({"meshtastic": {"channels": 5}}, {"meshtastic": {"messages": 5}}):
        with pytest.raises(SystemExit):
            station.receive({"version": 1, "messages": broken})


def test_without_a_place_in_memory_nothing_is_kept(server, station):
    server.TICKER.rmdir()
    with pytest.raises(SystemExit, match="install.sh"):
        station.receive({"version": 1, "messages": {}})
    assert not station.card.exists()


def test_the_settings_of_the_display(admin, server, monkeypatch):
    monkeypatch.setattr(server, "ETC", admin.ETC)
    assert admin.OVERVIEW == server.OVERVIEW and admin.show() == server.show()
    (admin.TICKER / "gateway-meshtastic.json").write_text(json.dumps({"channels": [{"id": FAMILY, "name": "Family"}], "messages": []}))
    assert admin.ticker_info() == {"meshtastic": [{"id": FAMILY, "name": "Family", "public": True, "on": False}], "meshcore": None}
    with pytest.raises(admin.Problem, match="not switched on"):
        admin.show_set(channel=FAMILY)
    admin.ticker_set("meshtastic", FAMILY, True)
    admin.show_set(channel=FAMILY)
    for page in ("map", "messages"):
        admin.show_set(first=page)
        assert server.show()["first"] == page
    admin.show_set(mesh="meshtastic", part="battery", on=True)
    admin.show_set(mesh="meshcore", part="day", on=False)
    admin.show_set(quiet=True)
    admin.show_set(chinese=True)
    admin.show_set(large=True)
    assert server.show() == {"first": "messages", "overview": ["day", "hour", "noise", "channel", "airtime", "message"], "channel": FAMILY, "map": False, "stations": False, "gps": False, "quiet": True,
                             "look": "auto", "chinese": True, "large": True,
                             "numbers": {"meshtastic": ["day", "hour", "noise", "channel", "airtime", "battery"], "meshcore": ["hour", "noise", "channel", "airtime"]}}
    assert admin.show() == server.show()
    admin.show_set(part="message", on=False)
    assert "message" not in server.show()["overview"] and server.show()["numbers"]["meshcore"] == ["hour", "noise", "channel", "airtime"]
    for bad in ({"first": "x"}, {"part": "x", "on": True}, {"part": "day", "mesh": "meshcore"}, {"part": "day", "on": True}, {"part": "day", "on": True, "mesh": "x"},
                {"part": ["day"], "on": True}, {"channel": 5}, {"quiet": "yes"}, {"chinese": "yes"}, {"large": "yes"}, {"look": "pink"}, {"look": True}, {"look": ["dark"]}):
        with pytest.raises(admin.Problem):
            admin.show_set(**bad)
    for look in ("bright", "dark", "auto"):
        admin.show_set(look=look)
        assert admin.show()["look"] == server.show()["look"] == look
    (admin.ETC / "show.json").write_text(json.dumps({**admin.show(), "look": "pink"}))
    assert admin.show()["look"] == server.show()["look"] == "auto"
    (admin.ETC / "show.json").write_text(json.dumps({"first": "messages", "overview": ["noise", "message"], "channel": ""}))  # from before the switch, with one list for both meshes
    assert server.show()["quiet"] is server.show()["large"] is False and admin.show()["numbers"] == server.show()["numbers"] == {"meshtastic": ["noise"], "meshcore": ["noise"]}
    admin.unbind()
    assert admin.ticker_choice()["meshtastic"] == [] and not (admin.TICKER / "gateway-meshtastic.json").exists()
    (admin.ETC / "show.json").write_text("[]")
    assert server.show()["first"] == "numbers"


@pytest.fixture
def pair(gateway, log, server, station, admin, monkeypatch, capsys):
    """A gateway and a station that talk to each other. Every document that leaves the gateway is kept."""
    monkeypatch.setattr(server, "ETC", admin.ETC)
    monkeypatch.setattr(server, "TICKER", admin.TICKER)
    sent, names, labels, policy = [], {0: "", 1: "Family"}, {}, {"channels.meshtastic.groupPolicy": "open"}

    def send(text):
        sent.append(text)
        capsys.readouterr()
        station.receive(json.loads(text))
        return capsys.readouterr().out

    def config(command, **_):
        value = policy.get(command[3])
        return SimpleNamespace(returncode=0 if value else 1, stdout=f"{value}\n" if value else "", stderr="" if value else f"Config path is valid but unset: {command[3]}.")

    monkeypatch.setattr(gateway, "send", send)
    monkeypatch.setattr(gateway, "node_channels", lambda _, plugin, account: (dict(names), dict(labels)) if plugin == "meshtastic" else ({}, {}))
    monkeypatch.setattr(gateway.subprocess, "run", config)
    gateway.write_private(gateway.HOME / "config.json", "{}")
    gateway.write_private(gateway.HOME / "mesh-station.py", "old")
    return SimpleNamespace(sent=sent, names=names, labels=labels, policy=policy, station=station, push=lambda: gateway.send_messages("openclaw", {}))


def test_the_station_chooses_after_one_permission(gateway, log, server, admin, pair):
    log.write_text(line(0, "!1", "SECRET public") + line(1, "!2", "dinner") + line(5, "!3", "SECRET five"))
    assert pair.push() is None and pair.sent == []  # without the permission nothing leaves, not even a name
    assert gateway.channels("openclaw", {}, "station-on", None, None, None) == 0
    assert "SECRET" not in "".join(pair.sent) and "dinner" not in "".join(pair.sent)
    assert [(c["name"], c["on"]) for c in admin.ticker_info()["meshtastic"]] == [("Channel 0", False), ("Family", False), ("Channel 5", False)]
    assert admin.through_openclaw() == {"meshtastic": {"choose": True, "stored": True}, "meshcore": {"choose": True, "stored": False}}
    assert server.heard() == ([], [])

    admin.ticker_set("meshtastic", FAMILY, True)
    pair.sent.clear()
    assert pair.push() is None and len(pair.sent) == 2  # the station answers, and the texts follow at once
    assert "SECRET" not in "".join(pair.sent)
    assert [m["text"] for m in server.heard()[1]] == ["dinner"]
    pair.sent.clear()
    assert pair.push() is None and len(pair.sent) == 1

    pair.names[1] = "Neighbours"  # another channel in the same place
    pair.sent.clear()
    assert pair.push() is None and "dinner" not in "".join(pair.sent)
    assert server.heard() == ([], [])
    pair.names[1] = "Family"
    pair.push()
    pair.names.clear()  # the node is away, so the last names count
    pair.push()
    assert [m["text"] for m in server.heard()[1]] == ["dinner"]

    assert gateway.channels("openclaw", {}, "station-off", None, None, None) == 0
    assert server.heard() == ([], []) and admin.ticker_info()["meshtastic"] == []
    pair.sent.clear()
    assert pair.push() is None and "dinner" not in "".join(pair.sent) and "Family" not in "".join(pair.sent)


def test_an_older_station_gets_no_permission(gateway, log, pair, monkeypatch):
    def send(_):
        raise OSError("not panel data")

    monkeypatch.setattr(gateway, "send", send)
    with pytest.raises(SystemExit, match="2026.12.7"):
        gateway.channels("openclaw", {}, "station-on", None, None, None)
    assert not gateway.station_may_choose()


@pytest.mark.parametrize("answer", ["", "[]", "{}", '{"chosen": []}', "x" * 9000, None])
def test_a_strange_answer_sends_no_text(gateway, log, pair, monkeypatch, answer):
    log.write_text(line(1, "!2", "dinner"))
    gateway.write_private(gateway.HOME / "station-chooses.json", "{}")
    sent = []
    monkeypatch.setattr(gateway, "send", lambda text: sent.append(text) or answer)
    assert "did not say" in pair.push() and "dinner" not in "".join(sent)


def test_a_station_gets_only_what_exists_and_not_too_much(gateway, log, pair, monkeypatch):
    log.write_text("".join(line(c, "!2", f"text {c}") for c in range(12)))
    gateway.write_private(gateway.HOME / "station-chooses.json", "{}")
    sent = []
    monkeypatch.setattr(gateway, "send", lambda text: sent.append(json.loads(text)["choose"]) or json.dumps({"chosen": {"meshtastic": [*range(300), "1", None, [2]], "meshcore": "all", "other": [1]}}))
    assert pair.push() is None
    assert {m["channel"] for m in sent[-1]["meshtastic"]["messages"]} == set(range(8)) and sent[-1]["meshcore"]["messages"] == []


def test_whether_the_plugin_stores_messages(gateway, pair, monkeypatch):
    def told(**policy):
        pair.policy.clear()
        pair.policy.update({f"channels.{path.replace('__', '.')}": value for path, value in policy.items()})
        return gateway.plugin_stores("openclaw", "meshcore", "home")

    assert told() is False
    assert told(meshcore__groupPolicy="open") is True
    assert told(defaults__groupPolicy="allowlist") is True
    assert told(meshcore__groupPolicy="open", meshcore__accounts__home__groupPolicy="disabled") is False
    assert told(meshcore__groupPolicy="open", meshcore__groupMonitorMode="session") is False
    monkeypatch.setattr(gateway.subprocess, "run", lambda *_, **__: SimpleNamespace(returncode=1, stdout="", stderr="gateway trouble"))
    assert gateway.plugin_stores("openclaw", "meshcore", None) is None


def test_at_most_eight_channels_through_openclaw(admin):
    ids = [f"{i}:Channel {i}:openclaw" for i in range(9)]
    (admin.TICKER / "gateway-meshtastic.json").write_text(json.dumps({"channels": [{"id": i, "name": i} for i in ids], "messages": []}))
    for i in ids[:8]:
        admin.ticker_set("meshtastic", i, True)
    with pytest.raises(admin.Problem, match="At most 8"):
        admin.ticker_set("meshtastic", ids[8], True)


def test_the_first_channel_without_a_name(gateway, log, server, admin, pair):
    """Better words for the display must not switch the channel off, because its number is still its name."""
    log.write_text(line(0, "!1", "hello"))
    gateway.channels("openclaw", {}, "station-on", None, None, None)
    admin.ticker_set("meshtastic", "0:Channel 0:openclaw", True)
    for words in ("Primary channel", "LongFast"):
        pair.labels[0] = words
        assert pair.push() is None
        assert [(c["name"], c["on"]) for c in admin.ticker_info()["meshtastic"]] == [(words, True), ("Family", False)]
        assert [(m["channelName"], m["text"]) for m in server.heard()[1]] == [(words, "hello")]
    pair.names.clear()  # the node is away
    pair.labels.clear()
    pair.push()
    assert server.heard()[1][0]["channelName"] == "LongFast"
    pair.names.update({0: "Neighbours"})  # a real name is another channel
    pair.push()
    assert server.heard() == ([], [])


def test_what_the_plugin_tells_about_the_first_channel(gateway, monkeypatch):
    def told(*channels):
        monkeypatch.setattr(gateway, "openclaw_json", lambda *_: {"channelAccounts": {"meshtastic": [{"accountId": "default", "meshChannels": list(channels)}]}})
        return gateway.node_channels("openclaw", "meshtastic", None)

    second = {"index": 1, "role": "secondary", "name": ""}
    assert told({"index": 0, "role": "primary", "name": ""}, second) == ({0: "", 1: ""}, {0: "Primary channel"})
    assert told({"index": 0, "role": "primary", "name": "", "presetName": "LongFast"}) == ({0: ""}, {0: "LongFast"})
    assert told({"index": 0, "role": "primary", "name": "Home", "presetName": "LongFast"}) == ({0: "Home"}, {})
