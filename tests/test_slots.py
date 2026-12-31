"""The danger zone: one more public channel for a node on the USB cable, and away again."""
import json
import time

import pytest
from test_preset import CABLE, lora, node_of, read, told

NAME = "Nordküste"


# ---- admin.py

@pytest.fixture
def node(admin):
    (admin.ETC / "sources.json").write_text(json.dumps({"meshtastic": {"mode": "usb", "device": CABLE}, "meshcore": {"mode": "off"}}))
    admin.sent, admin.answer = [], None

    def hand_over(mesh, content, what):
        admin.sent.append((mesh, content, json.loads((admin.ETC / "slots.json").read_text())[mesh]))
        if admin.answer:
            raise admin.answer

    admin.hand_over = hand_over
    tell(admin)
    return admin


def tell(admin, *more, trouble="", why="", read=100):
    channels = [{"name": name, "kind": kind} for name, kind in (("LongFast", "first"), ("Family", "private"), *more)]
    (admin.TICKER / "slots-meshtastic.json").write_text(json.dumps({"channels": channels, "trouble": trouble, "why": why, "read": read}))


def done(admin, *more, **what):
    tell(admin, *more, read=json.loads((admin.ETC / "slots.json").read_text())["meshtastic"]["at"] + 1, **what)
    return admin.slots()["meshtastic"]["change"]


def test_add_and_remove(node):
    assert node.slots()["meshtastic"]["free"] == 6
    node.slot_set("meshtastic", "add", NAME)
    (_, content, order), = node.sent
    assert content == {"slot": order["id"]} and (order["do"], order["to"], order["device"]) == ("add", NAME, CABLE)
    assert node.slots()["meshtastic"]["change"]["state"] == "waiting"
    with pytest.raises(node.Problem, match="not finished"):
        node.slot_set("meshtastic", "add", "Other")
    assert done(node, (NAME, "public"))["state"] == "done"
    assert [(c["name"], c["mine"], c["last"]) for c in node.slots()["meshtastic"]["channels"]] == [("LongFast", False, False), ("Family", False, False), (NAME, True, True)]
    node.slot_set("meshtastic", "remove", NAME)
    assert done(node, (NAME, "public"), why="Not so.") == {"do": "remove", "to": NAME, "state": "same", "why": "Not so."}
    assert done(node)["state"] == "done"


def test_only_with_the_pin(node):
    ask = {"action": "slot-set", "mesh": "meshtastic", "do": "add", "name": NAME}
    with pytest.raises(node.Problem, match="Wrong PIN"):
        node.request(json.dumps({**ask, "pin": "000000"}))
    assert not node.sent and not (node.ETC / "slots.json").exists()
    node.request(json.dumps({**ask, "pin": "123456"}))
    assert len(node.sent) == 1


@pytest.mark.parametrize("source", [{"mode": "direct", "host": "192.0.2.20", "port": 4403}, {"mode": "gateway"}, {"mode": "off"}])
def test_never_over_the_network_or_through_openclaw(node, source):
    (node.ETC / "sources.json").write_text(json.dumps({"meshtastic": source}))
    assert node.slots() == {}
    with pytest.raises(node.Problem, match="USB cable"):
        node.slot_set("meshtastic", "add", NAME)


@pytest.mark.parametrize("do, name, words", [
    ("add", "", "Type a name"), ("add", " Name", "Type a name"), ("add", "A\nB", "Type a name"), ("add", "A\u202eB", "Type a name"), ("add", NAME + "ss", "too long"), ("add", "Admin", "something else"),
    ("add", "Family", "already"), ("add", "LongFast", "already"), ("add", None, "USB cable"), ("replace", NAME, "USB cable"),
    ("remove", "LongFast", "Only the last"), ("remove", "Family", "Only the last"), ("remove", "Unknown", "Only the last")])
def test_what_does_not_fit_is_refused(node, do, name, words):
    with pytest.raises(node.Problem, match=words):
        node.slot_set("meshtastic", do, name)
    assert not node.sent and not (node.ETC / "slots.json").exists()


def test_a_full_or_locked_node_is_left_alone(node):
    tell(node, *((f"Name {n}", "public") for n in range(6)))
    with pytest.raises(node.Problem, match="no free place"):
        node.slot_set("meshtastic", "add", NAME)
    tell(node, trouble="The node is locked.")
    with pytest.raises(node.Problem, match="locked"):
        node.slot_set("meshtastic", "add", NAME)


def test_a_channel_with_one_behind_it_or_from_somebody_else_stays(node):
    node.slot_set("meshtastic", "add", NAME)
    done(node, (NAME, "public"), ("Later", "public"))
    for name in (NAME, "Later"):
        with pytest.raises(node.Problem, match="Only the last"):
            node.slot_set("meshtastic", "remove", name)


def test_what_was_not_sent_leaves_nothing_behind(node):
    node.answer = node.Problem("Nothing was sent.")
    with pytest.raises(node.Problem):
        node.slot_set("meshtastic", "add", NAME)
    assert node.slots()["meshtastic"]["change"] is None


def test_a_new_channel_is_off_also_with_a_name_from_before(node):
    (node.ETC / "ticker.json").write_text(json.dumps({"meshtastic": [f"2:{NAME}:public", "1:Family:private"]}))
    (node.ETC / "reply.json").write_text(json.dumps({"on": True, "pin": True, "quick": ["Yes"] * 4, "channels": {"meshtastic": [f"2:{NAME}:public", "1:Family:private"]}}))
    node.slot_set("meshtastic", "add", NAME)
    assert node.ticker_choice()["meshtastic"] == node.replies()["channels"]["meshtastic"] == ["1:Family:private"]


# ---- direct.py

def slot(index, name="", psk=b"\1", role="SECONDARY", **more):
    from meshtastic.protobuf import channel_pb2
    return channel_pb2.Channel(index=index, role=role, settings=channel_pb2.ChannelSettings(name=name, psk=psk, **more))


def channels(*more):
    return {one.index: one for one in (slot(0, role="PRIMARY"), slot(1, "Family", b"S" * 32, uplink_enabled=True), *more)}


def ordered(direct, folder, do, name=NAME):
    (folder / "slots.json").write_text(json.dumps({"meshtastic": {"id": "t1", "do": do, "to": name, "at": time.time()}}))
    (folder / "send-meshtastic.json").write_text(json.dumps({"id": "a1", "at": time.time(), "slot": "t1"}))
    return direct.Ticker("meshtastic", folder, folder / "ticker.json")


def carry_out(direct, folder, monkeypatch, ticker, kept):
    """The three connections: the letter, the change, and what the node says then."""
    monkeypatch.setattr(direct.Slots, "CLOSE_S", 0.2)
    received = []
    (folder / "slots-meshtastic.json").unlink(missing_ok=True)
    read(direct, ticker, node_of(kept, received, False), lambda: False)
    assert not received and told(folder)["sent"] is True
    (folder / "slots-meshtastic.json").unlink()
    there = (folder / "slots-meshtastic.json").exists
    read(direct, ticker, node_of(kept, received, False), there)
    if received:
        assert not there()  # nothing is told before the node has said it itself
        read(direct, ticker, node_of(kept, received, False), there)
    return received


def test_a_channel_comes_and_goes(direct, tmp_path, monkeypatch):
    pytest.importorskip("meshtastic")
    from meshtastic.protobuf import admin_pb2
    kept = {"lora": lora(), "slots": channels()}
    (packet,) = carry_out(direct, tmp_path, monkeypatch, ordered(direct, tmp_path, "add"), kept)
    new = admin_pb2.AdminMessage.FromString(packet.decoded.payload).set_channel
    assert packet.to == 1 and (new.index, new.role, new.settings.name, new.settings.psk) == (2, 2, NAME, b"\1")
    assert not new.settings.uplink_enabled and not new.settings.downlink_enabled
    assert new.settings.HasField("module_settings") and new.settings.module_settings.position_precision == 0
    text = (tmp_path / "slots-meshtastic.json").read_text()
    assert json.loads(text)["channels"] == [{"name": "LongFast", "kind": "first"}, {"name": "Family", "kind": "private"}, {"name": NAME, "kind": "public"}]
    assert "SSS" not in text and "U1NT" not in text  # no key, not even as base64
    (packet,) = carry_out(direct, tmp_path, monkeypatch, ordered(direct, tmp_path, "remove"), kept)
    gone = admin_pb2.AdminMessage.FromString(packet.decoded.payload).set_channel
    assert (gone.index, gone.role) == (2, 0)
    assert [c["name"] for c in told(tmp_path, "slots")["channels"]] == ["LongFast", "Family"]
    assert kept["slots"][0] == channels()[0] and kept["slots"][1] == channels()[1]


@pytest.mark.parametrize("do, more, words", [
    ("add", [(2, NAME)], "already"), ("add", [(n, f"Name {n}") for n in range(2, 8)], "no free place"), ("add", [(3, "Gap")], "usual order"),
    ("remove", [], "not the last"), ("remove", [(2, NAME), (3, "Later")], "not the last"), ("remove", [(2, NAME, b"S" * 32)], "not the last"), ("remove", [(2, NAME, b"\2")], "not the last")])
def test_the_node_has_changed_meanwhile(direct, tmp_path, monkeypatch, do, more, words):
    pytest.importorskip("meshtastic")
    kept = {"lora": lora(), "slots": channels(*(slot(*one) for one in more))}
    assert not carry_out(direct, tmp_path, monkeypatch, ordered(direct, tmp_path, do), kept)
    assert words in told(tmp_path, "slots")["why"]


@pytest.mark.parametrize("lost", [0, 1, 2, 7])
def test_a_channel_that_got_lost_on_the_cable_is_not_written_over(direct, tmp_path, monkeypatch, lost):
    pytest.importorskip("meshtastic")
    assert not carry_out(direct, tmp_path, monkeypatch, ordered(direct, tmp_path, "add"), {"lora": lora(), "slots": channels(slot(2, "Other")), "lost": lost})
    assert "not told all" in told(tmp_path, "slots")["why"]


@pytest.mark.parametrize("more, words", [({"managed": True}, "locked"), ({"licensed": True}, "radio amateurs")])
def test_a_node_that_must_not_be_changed(direct, tmp_path, monkeypatch, more, words):
    pytest.importorskip("meshtastic")
    assert not carry_out(direct, tmp_path, monkeypatch, ordered(direct, tmp_path, "add"), {"lora": lora(), "slots": channels(), **more})
    assert words in told(tmp_path, "slots")["trouble"]


def test_a_node_over_the_network_is_never_changed(direct, tmp_path):
    pytest.importorskip("meshtastic")
    received = []
    ticker = ordered(direct, tmp_path, "add")
    read(direct, ticker, node_of({"lora": lora(), "slots": channels()}, received, False), (tmp_path / "answer-meshtastic.json").exists, port=True)
    assert not received and told(tmp_path)["sent"] is False and not (tmp_path / "slots-meshtastic.json").exists()


@pytest.mark.parametrize("change", [{"id": "other"}, {"at": 1}, {"do": "replace"}, {"to": NAME + "ss"}, {"to": "admin"}, {"to": ""}, {"to": 4}, {"to": "A\u202eB"}])
def test_a_letter_alone_changes_nothing(direct, tmp_path, change):
    ticker = ordered(direct, tmp_path, "add")
    (tmp_path / "slots.json").write_text(json.dumps({"meshtastic": {"id": "t1", "do": "add", "to": NAME, "at": time.time(), **change}}))
    ticker.slots.offer([], "")
    assert ticker.outbox.take() is None and told(tmp_path)["sent"] is False
