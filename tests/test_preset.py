"""The danger zone: another radio preset for a node on the USB cable."""
import json
import struct
import time

import pytest
from test_direct import serial_port, serve

CABLE = "usb-Maker_Board_AABBCCDDEEFF-if00"


# ---- admin.py

@pytest.fixture
def node(admin):
    """A Meshtastic node on the cable. Whatever admin.py hands over is noted, and answered as `answer` says."""
    (admin.ETC / "sources.json").write_text(json.dumps({"meshtastic": {"mode": "usb", "device": CABLE}, "meshcore": {"mode": "off"}}))
    admin.DATA.with_name("direct.json").write_text(json.dumps({"networks": [{"id": "meshtastic", "heard1h": 19}]}))
    admin.sent, admin.answer = [], None

    def hand_over(mesh, content, what):
        admin.sent.append((mesh, content, json.loads((admin.ETC / "preset.json").read_text())[mesh]))
        if admin.answer:
            raise admin.answer

    admin.hand_over = hand_over
    tell(admin)
    return admin


def tell(admin, now="LONG_FAST", trouble="", read=100, since=None):
    (admin.TICKER / "preset-meshtastic.json").write_text(json.dumps({"now": now, "trouble": trouble, "read": read, "since": since}))


def order(admin):
    return json.loads((admin.ETC / "preset.json").read_text()) if (admin.ETC / "preset.json").exists() else {}


def test_the_order_is_there_before_the_node_hears_of_it(node):
    assert node.preset_set("meshtastic", "MEDIUM_FAST") == {"message": ""}
    ((mesh, content, stored),) = node.sent
    assert mesh == "meshtastic" and content == {"preset": stored["id"]}
    assert (stored["from"], stored["to"], stored["before"], stored["device"]) == ("LONG_FAST", "MEDIUM_FAST", 19, CABLE)
    assert (node.ETC / "preset.json").stat().st_mode & 0o777 == 0o644


def test_only_with_the_pin(node):
    ask = {"action": "preset-set", "mesh": "meshtastic", "to": "MEDIUM_FAST"}
    with pytest.raises(node.Problem, match="Wrong PIN"):
        node.request(json.dumps({**ask, "pin": "000000"}))
    assert not node.sent and not order(node)
    node.request(json.dumps({**ask, "pin": "123456"}))
    assert len(node.sent) == 1


@pytest.mark.parametrize("source", [{"mode": "direct", "host": "192.0.2.20", "port": 4403}, {"mode": "gateway"}, {"mode": "off"}])
def test_never_over_the_network_or_through_openclaw(node, source):
    (node.ETC / "sources.json").write_text(json.dumps({"meshtastic": source}))
    assert node.presets() == {}
    with pytest.raises(node.Problem, match="USB cable"):
        node.preset_set("meshtastic", "MEDIUM_FAST")
    assert not node.sent


@pytest.mark.parametrize("mesh, to, words", [("meshcore", "MEDIUM_FAST", "USB cable"), ("meshtastic", "LONG_TURBO", "USB cable"), ("meshtastic", ["MEDIUM_FAST"], "USB cable"),
                                             ([], "MEDIUM_FAST", "USB cable"), ("meshtastic", "LONG_FAST", "already")])
def test_what_does_not_fit_is_refused(node, mesh, to, words):
    with pytest.raises(node.Problem, match=words):
        node.preset_set(mesh, to)
    assert not node.sent and not order(node)


def test_a_meshcore_node_on_the_cable_has_no_preset(node):
    (node.ETC / "sources.json").write_text(json.dumps({"meshcore": {"mode": "usb", "device": CABLE}}))
    assert node.presets() == {}


def test_a_node_that_must_not_be_changed_says_why(node):
    tell(node, trouble="The node is locked.")
    with pytest.raises(node.Problem, match="locked"):
        node.preset_set("meshtastic", "MEDIUM_FAST")
    (node.TICKER / "preset-meshtastic.json").unlink()
    with pytest.raises(node.Problem, match="not told"):
        node.preset_set("meshtastic", "MEDIUM_FAST")
    assert not node.sent


def test_a_refused_change_leaves_nothing_behind(node):
    before = {"meshtastic": {**dict.fromkeys(("id", "from", "to"), "x"), "at": 1, "before": 1, "device": CABLE}}
    (node.ETC / "preset.json").write_text(json.dumps(before))
    (node.ETC / "ticker.json").write_text('{"meshtastic": ["0:LongFast:public"]}')
    node.answer = node.Problem("Nothing was sent.")
    with pytest.raises(node.Problem):
        node.preset_set("meshtastic", "MEDIUM_FAST")
    assert order(node) == before and node.ticker_choice()["meshtastic"] == ["0:LongFast:public"]
    node.answer = node.Unsure("It may have been sent.")  # then the next connection tells
    with pytest.raises(node.Problem):
        node.preset_set("meshtastic", "MEDIUM_FAST")
    assert order(node)["meshtastic"]["to"] == "MEDIUM_FAST"


def test_what_has_become_of_it(node, monkeypatch):
    node.preset_set("meshtastic", "MEDIUM_FAST")
    state = lambda: node.presets()["meshtastic"]["change"]["state"]  # noqa: E731
    at = order(node)["meshtastic"]["at"]
    assert state() == "waiting"
    with pytest.raises(node.Problem, match="not finished"):
        node.preset_set("meshtastic", "SHORT_FAST")
    tell(node, "MEDIUM_FAST", read=at + 20, since=3)
    assert state() == "done" and node.presets()["meshtastic"]["change"]["since"] == 3
    tell(node, "LONG_FAST", read=at + 20)
    assert state() == "same"
    tell(node, read=100)
    monkeypatch.setattr(node.time, "time", lambda: at + 200)
    assert state() == "gone"
    monkeypatch.setattr(node.time, "time", lambda: at + 25 * 3600)
    assert node.presets()["meshtastic"]["change"] is None  # an old story
    monkeypatch.setattr(node.time, "time", lambda: at + 200)
    (node.ETC / "sources.json").write_text(json.dumps({"meshtastic": {"mode": "usb", "device": CABLE.replace("AA", "BB")}}))
    assert node.presets()["meshtastic"]["change"] is None  # another node


def test_the_channel_that_is_called_after_the_preset_stays_switched_on(node):
    old, new, family = "0:LongFast:public", "0:MediumFast:public", "1:Family:private"
    (node.ETC / "ticker.json").write_text(json.dumps({"meshtastic": [old, family]}))
    (node.ETC / "reply.json").write_text(json.dumps({"on": True, "pin": True, "quick": ["Yes"] * 4, "channels": {"meshtastic": [family]}}))
    (node.ETC / "show.json").write_text(json.dumps({**node.show(), "channel": old}))
    node.preset_set("meshtastic", "MEDIUM_FAST")
    assert node.ticker_choice()["meshtastic"] == sorted([old, new, family])
    assert node.replies()["channels"]["meshtastic"] == [family]  # nobody has allowed answers there
    assert node.show()["channel"] == new


def test_a_channel_that_is_off_stays_off(node):
    node.preset_set("meshtastic", "MEDIUM_FAST")
    assert node.ticker_choice()["meshtastic"] == []


# ---- direct.py

def ticker_with(direct, folder, **change):
    (folder / "preset.json").write_text(json.dumps({"meshtastic": {"id": "t1", "from": "LONG_FAST", "to": "MEDIUM_FAST", "at": time.time(), **change}}))
    ticker = direct.Ticker("meshtastic", folder, folder / "ticker.json")
    ticker.preset.offer("LONG_FAST", "")
    return ticker


def letter(folder, token="t1"):
    (folder / "send-meshtastic.json").write_text(json.dumps({"id": "a1", "at": time.time(), "preset": token}))


def told(folder, name="answer"):
    return json.loads((folder / f"{name}-meshtastic.json").read_text())


def test_an_order_counts_once(direct, tmp_path):
    ticker = ticker_with(direct, tmp_path)
    letter(tmp_path)
    assert ticker.outbox.take() == direct.Change("a1", "MEDIUM_FAST")
    letter(tmp_path)
    assert ticker.outbox.take() is None and told(tmp_path)["sent"] is False


@pytest.mark.parametrize("change", [{"id": "other"}, {"at": 1}, {"at": time.time() + 9000}, {"at": "now"}, {"to": "LONG_FAST"}, {"to": "LONG_TURBO"}, {"to": 4}])
def test_a_letter_alone_changes_nothing(direct, tmp_path, change):
    ticker = ticker_with(direct, tmp_path, **change)
    letter(tmp_path)
    assert ticker.outbox.take() is None and told(tmp_path)["sent"] is False


def test_without_an_order_or_with_a_trouble(direct, tmp_path):
    ticker = ticker_with(direct, tmp_path)
    ticker.preset.offer("LONG_FAST", "The node is locked.")
    letter(tmp_path)
    assert ticker.outbox.take() is None and "locked" in told(tmp_path)["message"]
    ticker.preset.offer("LONG_FAST", "")
    (tmp_path / "preset.json").unlink()
    letter(tmp_path)
    assert ticker.outbox.take() is None


def node_of(kept, received, restarts):
    """A pretend Meshtastic node. kept: its settings, which stay when it restarts."""
    from meshtastic.protobuf import admin_pb2, channel_pb2, config_pb2, mesh_pb2

    def talk(peer):
        stream = peer.makefile("rb")

        def send(**fields):
            data = mesh_pb2.FromRadio(**fields).SerializeToString()
            peer.sendall(b"\x94\xc3" + struct.pack(">H", len(data)) + data)

        while byte := stream.read(1):
            if byte != b"\x94" or stream.read(1) != b"\xc3":
                continue
            message = mesh_pb2.ToRadio.FromString(stream.read(struct.unpack(">H", stream.read(2))[0]))
            if message.WhichOneof("payload_variant") == "packet":
                received.append(message.packet)
                order = admin_pb2.AdminMessage.FromString(message.packet.decoded.payload)
                if order.WhichOneof("payload_variant") == "set_channel":
                    if not kept.get("locked"):
                        kept["slots"][order.set_channel.index] = order.set_channel
                elif not kept.get("locked"):
                    kept["lora"].CopyFrom(order.set_config.lora)
                if restarts:
                    return
            if message.want_config_id:
                send(my_info=mesh_pb2.MyNodeInfo(my_node_num=1))
                send(node_info=mesh_pb2.NodeInfo(num=1, user=mesh_pb2.User(id="!00000001", long_name="My node", is_licensed=kept.get("licensed", False))))
                send(config=config_pb2.Config(lora=kept["lora"]))
                send(config=config_pb2.Config(security=config_pb2.Config.SecurityConfig(is_managed=kept.get("managed", False))))
                for index in range(8) if "slots" in kept else ():
                    if index != kept.get("lost"):
                        send(channel=kept["slots"].get(index) or channel_pb2.Channel(index=index))
                if "slots" not in kept:
                    send(channel=channel_pb2.Channel(index=0, role="PRIMARY", settings=channel_pb2.ChannelSettings(name=kept.get("name", ""), psk=kept.get("psk", b"\1"))))
                send(config_complete_id=message.want_config_id)
    return talk


def lora(**change):
    from meshtastic.protobuf import config_pb2
    return config_pb2.Config.LoRaConfig(**{"use_preset": True, "region": "EU_868", "hop_limit": 5, "tx_power": 14, "config_ok_to_mqtt": True, "sx126x_rx_boosted_gain": True, **change})


def read(direct, ticker, talk, until, port=False):
    limit = time.time() + 20
    where = ("127.0.0.1", serve(talk)) if port else (serial_port(talk), None)
    direct.read_meshtastic(*where, direct.Heard(), lambda values: None, lambda: until() or time.time() > limit, ticker)
    assert time.time() < limit


@pytest.mark.parametrize("locked", [False, True])
def test_a_change_goes_to_the_node_and_is_read_back(direct, tmp_path, monkeypatch, locked):
    pytest.importorskip("meshtastic")
    monkeypatch.setattr(direct.Preset, "CLOSE_S", 0.2)
    kept, received = {"lora": lora(), "locked": locked}, []
    before = lora()
    ticker = ticker_with(direct, tmp_path)
    ticker.preset.now = ""
    letter(tmp_path)
    read(direct, ticker, node_of(kept, received, False), lambda: False)  # it ends by itself, to read the node once more before the change
    assert not received and told(tmp_path)["sent"] is True
    kept["lora"].hop_limit = before.hop_limit = 6  # somebody has changed this meanwhile, with an app
    read(direct, ticker, node_of(kept, received, False), lambda: False)
    (packet,) = received
    assert packet.to == 1 and packet.decoded.portnum == 6  # to the own node, as an admin message
    from meshtastic.protobuf import admin_pb2
    order = admin_pb2.AdminMessage.FromString(packet.decoded.payload)
    assert order.WhichOneof("payload_variant") == "set_config"
    changed = order.set_config.lora
    assert changed.modem_preset == 4
    changed.modem_preset = 0
    assert changed == before  # and nothing else
    assert told(tmp_path)["sent"] is True and told(tmp_path, "preset")["now"] == "LONG_FAST"  # not before the node says it
    monkeypatch.setattr(direct.Preset, "count", lambda *_: setattr(ticker, "again", True))
    read(direct, ticker, node_of(kept, received, False), lambda: getattr(ticker, "again", False))
    assert told(tmp_path, "preset")["now"] == ("LONG_FAST" if locked else "MEDIUM_FAST") and len(received) == 1


def test_a_change_that_no_longer_fits_is_dropped(direct, tmp_path):
    pytest.importorskip("meshtastic")
    received = []
    for values, wait in (({"channel_num": 20, "region": "US"}, 60), ({"modem_preset": "MEDIUM_FAST"}, 60), ({}, -1)):
        ticker = ticker_with(direct, tmp_path)
        (tmp_path / "preset-meshtastic.json").unlink()
        ticker.preset.FRESH_S = wait
        ticker.preset.accept(direct.Change("a1", "MEDIUM_FAST"))
        read(direct, ticker, node_of({"lora": lora(**values)}, received, False), (tmp_path / "preset-meshtastic.json").exists)
        assert not received and ticker.preset.next is None


def test_a_node_over_the_network_is_never_changed(direct, tmp_path):
    pytest.importorskip("meshtastic")
    received = []
    (tmp_path / "preset.json").write_text(json.dumps({"meshtastic": {"id": "t1", "from": "LONG_FAST", "to": "MEDIUM_FAST", "at": time.time()}}))
    ticker = direct.Ticker("meshtastic", tmp_path, tmp_path / "ticker.json")
    letter(tmp_path)
    read(direct, ticker, node_of({"lora": lora()}, received, False), (tmp_path / "answer-meshtastic.json").exists, port=True)
    assert not received and told(tmp_path)["sent"] is False and not (tmp_path / "preset-meshtastic.json").exists()


@pytest.mark.parametrize("values, more, words", [
    ({}, {}, ""), ({"channel_num": 1}, {}, ""), ({"region": "US"}, {}, ""), ({"modem_preset": "LONG_MODERATE"}, {}, ""), ({}, {"name": "Family"}, ""), ({}, {"name": "LongFast", "psk": b"S" * 32}, ""),
    ({"region": "UNSET"}, {}, "no region"), ({"use_preset": False}, {}, "of its own"), ({"modem_preset": "NARROW_SLOW"}, {}, "special region"), ({"modem_preset": 99}, {}, "does not know"),
    ({}, {"managed": True}, "locked"), ({"region": "US", "channel_num": 20}, {}, "fixed frequency"), ({"override_frequency": 869.5}, {}, "fixed frequency"), ({}, {"name": "LongFast"}, "typed in")])
def test_when_a_change_would_not_work_the_node_is_left_alone(direct, tmp_path, values, more, words):
    pytest.importorskip("meshtastic")
    ticker = direct.Ticker("meshtastic", tmp_path, tmp_path / "ticker.json")
    read(direct, ticker, node_of({"lora": lora(**values), **more}, [], False), (tmp_path / "preset-meshtastic.json").exists)
    trouble = told(tmp_path, "preset")["trouble"]
    assert words in trouble and bool(trouble) == bool(words)


def test_the_stations_since_the_change(direct, tmp_path):
    ticker, heard = ticker_with(direct, tmp_path, at=time.time() - 600), direct.Heard()
    heard.add("a", time.time() - 60)
    heard.add("b", time.time() - 3000)
    ticker.preset.count(heard)
    assert told(tmp_path, "preset")["since"] == 1
    ticker.preset.read = 5  # the node has not told anything since then
    ticker.preset.count(heard)
    assert told(tmp_path, "preset")["since"] is None


def test_a_node_that_may_be_starting_is_left_in_peace(direct, tmp_path):
    """After a change, the next connection waits. Until then nothing opens the port."""
    station, log = direct.Station(tmp_path, tmp_path / "data.json"), []

    def read(host, port, heard, publish, stopped, ticker):
        log.append("read")
        if log.count("read") == 2:
            raise SystemExit
        ticker.preset.rest = time.time() + ticker.preset.REST_S

    with pytest.raises(SystemExit):
        station.watch("meshtastic", "192.0.2.20", 4403, read, log.append)
    assert log[0] == "read" and 25 < log[1] <= 30 and log[2] == "read"
