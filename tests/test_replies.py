"""Replies from the display: who may send, what goes to the node, and how often."""
import json
import os
import socket
import struct
import threading
import time

import pytest

PUBLIC, FAMILY = "0:LongFast:public", "1:Family:private"
CHANNELS = [(0, "LongFast", True), (1, "Family", False)]


def rules(folder, on=True, mesh="meshtastic", channels=(FAMILY,)):
    (folder / "reply.json").write_text(json.dumps({"on": on, "pin": False, "quick": [], "channels": {mesh: list(channels)}}))


def station(direct, folder, mesh="meshtastic", shown=(PUBLIC, FAMILY)):
    (folder / "ticker.json").write_text(json.dumps({mesh: shown}))
    ticker = direct.Ticker(mesh, folder, folder / "ticker.json")
    ticker.offer(CHANNELS)
    ticker.outbox.offer("Example node", 200, 200)
    rules(folder, mesh=mesh)
    return ticker


def post(folder, mesh="meshtastic", **change):
    letter = {"id": "a1", "at": time.time(), "channel": FAMILY, "text": "On my way", "answers": ""} | change
    (folder / f"send-{mesh}.json").write_text(json.dumps(letter))


def told(folder, mesh="meshtastic"):
    return json.loads((folder / f"answer-{mesh}.json").read_text())


def test_a_reply_is_taken_once_and_kept_as_our_own(direct, tmp_path):
    ticker = station(direct, tmp_path)
    ticker.add(1, "!1", "Hill", "Are you there?", None, packet=77)
    (asked,) = ticker.messages
    post(tmp_path, text=" On\x07 my\nway ", answers=f"{asked['at']} Hill")
    reply = ticker.outbox.take()
    assert reply == ("a1", "On my way", 1, 77, None)
    assert ticker.outbox.take() is None and not (tmp_path / "send-meshtastic.json").exists()
    ticker.outbox.sent(reply, "sent", 78)
    assert told(tmp_path) == {"id": "a1", "sent": True, "message": ""}
    ticker.outbox.heard_back(77, "failed")  # the message of somebody else has no state
    ticker.outbox.heard_back(78, "heard")
    ticker.outbox.heard_back(78, "failed")  # the first answer counts
    kept = json.loads((tmp_path / "ticker-meshtastic.json").read_text())
    assert [(m["name"], m.get("state")) for m in kept["messages"]] == [("Example node", "heard"), ("Hill", None)]
    assert kept["send"] == {"name": "Example node", "limit": 200} and "packet" not in kept["messages"][0]


@pytest.mark.parametrize("change, reason", [
    ({"channel": PUBLIC}, "not switched on"), ({"channel": "1:Other:private"}, "not switched on"), ({"channel": [FAMILY]}, "not switched on"),
    ({"text": "\n\x07"}, "empty or too long"), ({"text": "ä" * 101}, "empty or too long"), ({"text": 3}, "."), ({"answers": ["x"], "text": ""}, "empty")])
def test_what_the_rules_refuse_never_reaches_the_node(direct, tmp_path, change, reason):
    ticker = station(direct, tmp_path)
    post(tmp_path, **change)
    assert ticker.outbox.take() is None
    answer = told(tmp_path)
    assert answer["sent"] is False and (reason in answer["message"])


def test_nothing_goes_out_without_the_switch_or_late_or_broken(direct, tmp_path):
    ticker = station(direct, tmp_path)
    for stored in ({"on": False}, {"on": "yes"}, {"channels": []}):
        rules(tmp_path, **stored)
        post(tmp_path)
        assert ticker.outbox.take() is None
    (tmp_path / "reply.json").unlink()
    post(tmp_path)
    assert ticker.outbox.take() is None
    rules(tmp_path)
    (tmp_path / "ticker.json").write_text("{}")  # the channel is no longer shown
    post(tmp_path)
    assert ticker.outbox.take() is None
    (tmp_path / "ticker.json").write_text(json.dumps({"meshtastic": [FAMILY]}))
    for at in (time.time() - 30, time.time() + 60, "now", None):
        post(tmp_path, at=at)
        assert ticker.outbox.take() is None
    for broken in ("[]", "{", "3", "{}"):
        (tmp_path / "send-meshtastic.json").write_text(broken)
        assert ticker.outbox.take() is None
    post(tmp_path)
    assert ticker.outbox.take()


def test_limits_protect_the_channel(direct, tmp_path, monkeypatch):
    ticker, clock = station(direct, tmp_path), [time.time()]
    monkeypatch.setattr(direct.time, "time", lambda: clock[0])

    def send():
        post(tmp_path, at=clock[0])
        return ticker.outbox.take() is not None

    assert send() and not send()
    assert "in 30 seconds" in told(tmp_path)["message"]
    for _ in range(19):
        clock[0] += 31
        assert send()
    clock[0] += 31
    assert not send()
    assert "20 messages in an hour" in told(tmp_path)["message"]
    clock[0] += 3600
    ticker.outbox.busy = 45.0
    assert not send()
    assert "very busy" in told(tmp_path)["message"]
    ticker.outbox.busy = 12.0
    assert send()


def test_without_the_folder_in_memory_nothing_is_sent(direct, tmp_path):
    ticker = direct.Ticker("meshtastic", None, tmp_path / "ticker.json")
    ticker.outbox.offer("Example node", 200, 200)
    assert ticker.outbox.take() is None


# ---- the settings and the PIN --------------------------------------------------------

def ready(admin):
    admin.source_set("meshcore", "off")
    admin.source_set("meshtastic", "direct", "192.0.2.31", 4403)
    channels = [{"id": PUBLIC, "name": "LongFast", "public": True}, {"id": FAMILY, "name": "Family", "public": False}]
    (admin.TICKER / "ticker-meshtastic.json").write_text(json.dumps({"channels": channels, "messages": []}))
    admin.ticker_set("meshtastic", FAMILY, True)


def ask(admin, **more):
    return admin.request(json.dumps({"action": "reply", "mesh": "meshtastic", "channel": FAMILY, "text": "Yes", "answers": ""} | more).encode())


def test_switches_for_replies(admin):
    ready(admin)
    assert admin.replies() == {"on": False, "pin": False, "quick": ["Yes", "No", "On my way", "Thank you"], "channels": {"meshtastic": [], "meshcore": []}}
    with pytest.raises(admin.Problem, match="PIN"):
        admin.request(b'{"action": "reply-set", "on": true}')
    admin.request(b'{"action": "reply-set", "pin": "123456", "on": true}')
    with pytest.raises(admin.Problem, match="switched on"):
        admin.reply_set(mesh="meshtastic", channel=PUBLIC, allowed=True)  # not shown
    admin.reply_set(mesh="meshtastic", channel=FAMILY, allowed=True)
    admin.reply_set(quick=["Ja", "", " Bin  unterwegs ", "Danke"])
    assert admin.replies() == {"on": True, "pin": False, "quick": ["Ja", "", "Bin unterwegs", "Danke"], "channels": {"meshtastic": [FAMILY], "meshcore": []}}
    for bad in ({"on": 1}, {"pin": "no"}, {"mesh": "x", "channel": FAMILY, "allowed": True}, {"mesh": "meshtastic", "channel": FAMILY}, {"quick": ["x"]}, {"quick": ["x" * 41] * 4}, {"quick": [1] * 4}):
        with pytest.raises(admin.Problem, match="Bad request"):
            admin.reply_set(**bad)
    admin.ticker_set("meshtastic", FAMILY, False)  # a channel that is not shown can not be answered
    assert admin.replies()["channels"]["meshtastic"] == []
    admin.ticker_set("meshtastic", FAMILY, True)
    admin.reply_set(mesh="meshtastic", channel=FAMILY, allowed=True)
    admin.source_set("meshtastic", "direct", "192.0.2.32", 4403)  # another node
    assert admin.replies()["channels"]["meshtastic"] == []


def test_a_reply_needs_the_switch_the_channel_and_perhaps_the_pin(admin, monkeypatch):
    ready(admin)
    monkeypatch.setattr(admin, "REPLY_S", 1)
    with pytest.raises(admin.Problem, match="switched off"):
        ask(admin)
    admin.reply_set(on=True)
    with pytest.raises(admin.Problem, match="not switched on for this channel"):
        ask(admin)
    admin.reply_set(mesh="meshtastic", channel=FAMILY, allowed=True)
    for bad in ({"text": " "}, {"text": 3}, {"text": "x" * 241}, {"mesh": "other"}, {"mesh": ["meshtastic"]}, {"answers": 3}):
        with pytest.raises(admin.Problem, match="Bad request"):
            ask(admin, **bad)
    with pytest.raises(admin.Problem, match="Nothing was sent"):  # nobody takes it
        ask(admin)
    assert not list(admin.TICKER.glob("send-*"))
    admin.reply_set(pin=True)
    with pytest.raises(admin.Problem, match="Wrong PIN"):
        ask(admin)
    with pytest.raises(admin.Problem, match="Nothing was sent"):
        ask(admin, pin="123456")
    admin.source_set("meshtastic", "gateway")
    with pytest.raises(admin.Problem, match="not switched on for this channel"):
        ask(admin, pin="123456")


@pytest.mark.parametrize("answer, expected", [({"sent": True, "message": ""}, None), ({"sent": False, "message": "Not sent. Too soon."}, "Too soon"), (None, "may have been sent")])
def test_the_display_hears_what_became_of_it(admin, monkeypatch, answer, expected):
    ready(admin)
    monkeypatch.setattr(admin, "REPLY_S", 3)
    admin.reply_set(on=True, mesh="meshtastic", channel=FAMILY, allowed=True)
    box = admin.TICKER / "send-meshtastic.json"

    def node():
        while not box.exists():
            time.sleep(0.02)
        letter = json.loads(box.read_text())
        box.unlink()
        if answer:
            (admin.TICKER / "answer-meshtastic.json").write_text(json.dumps({"id": letter["id"], **answer}))

    (admin.TICKER / "answer-meshtastic.json").write_text(json.dumps({"id": "older", "sent": True, "message": ""}))
    threading.Thread(target=node, daemon=True).start()
    if expected:
        with pytest.raises(admin.Problem, match=expected):
            ask(admin)
    else:
        assert ask(admin) == {"message": ""}


def test_the_server_tells_only_what_the_display_needs(direct, server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ETC", tmp_path)
    monkeypatch.setattr(server, "TICKER", tmp_path)
    assert server.replies() is None
    ticker = station(direct, tmp_path)
    ticker.outbox.sent(direct.Reply("a1", "On my way", 1, None, None), "heard", 5)
    assert server.replies()["send"] == {"meshtastic": {"name": "Example node", "limit": 200, "channels": [FAMILY]}}
    assert server.heard()[1][0]["state"] == "heard"
    ticker.messages[0]["state"] = "<b>"
    ticker.save()
    assert "state" not in server.heard()[1][0]
    rules(tmp_path, on=False)
    assert server.replies() is None


# ---- the real libraries with a pretend node --------------------------------------------

def serve(talk):
    listener = socket.create_server(("127.0.0.1", 0))

    def loop():
        peer, _ = listener.accept()
        with peer:
            talk(peer)

    threading.Thread(target=loop, daemon=True).start()
    return listener.getsockname()[1]


def read_until(direct, reader, talk, ticker, enough):
    limit = time.time() + 12
    reader("127.0.0.1", serve(talk), direct.Heard(), lambda values: None, lambda: enough() or time.time() > limit, ticker)
    assert enough()


@pytest.mark.parametrize("reason, state", [("NONE", "heard"), ("MAX_RETRANSMIT", "unheard"), ("DUTY_CYCLE_LIMIT", "failed")])
def test_a_reply_through_a_pretend_meshtastic_node(direct, tmp_path, reason, state):
    pytest.importorskip("meshtastic")
    from meshtastic.protobuf import channel_pb2, config_pb2, mesh_pb2

    packets = []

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
                packets.append(message.packet)
                routing = mesh_pb2.Routing(error_reason=reason).SerializeToString()
                send(packet=mesh_pb2.MeshPacket(**{"from": 1}, to=1, id=99, decoded=mesh_pb2.Data(portnum="ROUTING_APP", payload=routing, request_id=message.packet.id)))
            if message.want_config_id:
                send(my_info=mesh_pb2.MyNodeInfo(my_node_num=1))
                send(node_info=mesh_pb2.NodeInfo(num=1, user=mesh_pb2.User(id="!00000001", long_name="Example node")))
                send(config=config_pb2.Config(lora=config_pb2.Config.LoRaConfig(use_preset=True, region="EU_868", hop_limit=3)))
                for index, role, name, psk in ((0, "PRIMARY", "", b"\1"), (1, "SECONDARY", "Family", b"S" * 32)):
                    send(channel=channel_pb2.Channel(index=index, role=role, settings=channel_pb2.ChannelSettings(name=name, psk=psk)))
                send(config_complete_id=message.want_config_id)

    ticker = station(direct, tmp_path)
    ticker.add(1, "!2", "Hill", "Are you there?", None, packet=77)
    post(tmp_path, answers=f"{ticker.messages[0]['at']} Hill")
    read_until(direct, direct.read_meshtastic, talk, ticker, lambda: any(m.get("state") == state for m in ticker.messages))
    (packet,) = packets
    assert (packet.to, packet.channel, packet.want_ack, packet.decoded.payload, packet.decoded.reply_id) == (0xFFFFFFFF, 1, True, b"On my way", 77)
    assert ticker.outbox.about == {"name": "Example node", "limit": 200} and told(tmp_path)["sent"] is True


@pytest.mark.parametrize("answer, state", [(b"\x00", "sent"), (b"\x01\x02", "failed")])
def test_a_reply_through_a_pretend_meshcore_node(direct, tmp_path, answer, state):
    pytest.importorskip("meshcore")
    sent = []
    channels = [(b"LongFast", bytes.fromhex("8b3387e9c5cdea6ac9e5edbaa115cd72")), (b"Family", b"S" * 16), (b"", bytes(16))]

    def talk(peer):
        stream = peer.makefile("rb")

        def send(data):
            peer.sendall(b"\x3e" + struct.pack("<H", len(data)) + data)

        while head := stream.read(3):
            body = stream.read(struct.unpack("<H", head[1:])[0])
            if body[0] == 0x01:
                send(bytes([5, 1, 22, 22]) + b"K" * 32 + struct.pack("<ii", 0, 0) + bytes(4) + struct.pack("<II", 869618, 62500) + bytes([8, 8]) + b"Example node")
            elif body[0] == 0x16:
                send(bytes([13, 3, 50, 3]) + bytes(4) + b"1 Dec 2026".ljust(12, b"\0") + b"Example board".ljust(40, b"\0") + b"v1.19.0".ljust(20, b"\0"))
            elif body[0] == 0x38:
                send({0: struct.pack("<BBHIHB", 24, 0, 4120, 90000, 0, 2), 1: struct.pack("<BBhbbII", 24, 1, -112, -80, 20, 100, 900), 2: struct.pack("<BB7I", 24, 2, 500, 40, 30, 10, 450, 50, 7)}[body[1]])
            elif body[0] in (0x27, 0x28):  # its GPS: an old firmware does not know the question
                send(b"\x01\x01")
            elif body[0] == 0x14:
                send(struct.pack("<BH", 12, 4120))
            elif body[0] == 0x1F:
                name, secret = channels[body[1]]
                send(bytes([18, body[1]]) + name.ljust(32, b"\0") + secret)
            elif body[0] == 0x0A:
                send(b"\x0a")
            elif body[0] == 0x03:
                sent.append(body)
                send(answer)
            elif body[0] == 0x04:
                send(struct.pack("<BI", 2, 0))
                send(struct.pack("<BI", 4, int(time.time())))

    ticker = station(direct, tmp_path, "meshcore")
    post(tmp_path, "meshcore")
    read_until(direct, direct.read_meshcore, talk, ticker, lambda: ticker.messages)
    (body,) = sent
    assert (body[:3], body[7:]) == (b"\x03\x00\x01", b"On my way")
    assert ticker.messages[0]["state"] == state
    assert ticker.outbox.about == {"name": "Example node", "limit": 160 - len("Example node: ")}
    assert os.path.exists(tmp_path / "answer-meshcore.json")
