"""Direct messages: off at first, hidden until the PIN, never answered without the key of the other node."""
import json
import struct
import time

import pytest
from test_replies import read_until, ready, station, told

KEY = b"K" * 32


def allow(folder, on=True, hide=True, reply=True):
    (folder / "private.json").write_text(json.dumps({"on": on, "hide": hide, "reply": reply}))


def answer_to(folder, shown, mesh="meshtastic", **change):
    letter = {"id": "a1", "at": time.time(), "private": shown, "text": "On my way"} | change
    (folder / f"send-{mesh}.json").write_text(json.dumps(letter))


def kept(folder, mesh="meshtastic"):
    return json.loads((folder / f"private-{mesh}.json").read_text())


def test_nothing_is_taken_in_without_the_switch_and_all_is_forgotten_after_it(direct, tmp_path):
    ticker = station(direct, tmp_path)
    ticker.private.add(2, "Hill", "secret", None, 5, key=KEY)
    assert ticker.private.messages == []
    allow(tmp_path)
    ticker.private.add(2, "Hill\n", " a\x07 secret ", None, 5, key=KEY)
    (message,) = kept(tmp_path)["messages"]
    assert (message["name"], message["text"], message["weak"], message["state"]) == ("Hill", "a secret", False, None)
    assert set(message) == {"id", "name", "text", "at", "weak", "state"}  # no node id and no key
    ticker.private.tick()
    assert len(ticker.private.messages) == 1
    allow(tmp_path, on=False)
    ticker.private.tick()
    assert ticker.private.messages == [] == kept(tmp_path)["messages"]


def test_old_and_too_many_messages_go(direct, tmp_path):
    ticker, now = station(direct, tmp_path), time.time()
    allow(tmp_path)
    for i in range(30):
        ticker.private.add(2, "Loud", f"text {i}", now - 100 + i)
    ticker.private.add(3, "Hill", "x" * 1000, now - 200)
    assert len(ticker.private.messages) == 11 and len(ticker.private.messages[-1]["text"]) == 240
    ticker.private.messages[0]["at"] = now - 25 * 3600
    ticker.private.tick()
    assert len(ticker.private.messages) == 10


def test_an_answer_goes_only_to_the_sender_and_only_when_it_stays_private(direct, tmp_path):
    ticker = station(direct, tmp_path)
    allow(tmp_path)
    for name, weak in (("Hill", False), ("Harbour", True)):
        ticker.private.add(2, name, "Hello", None, 5, weak=weak, key=KEY)
    shown = {m["name"]: m["id"] for m in ticker.private.messages}
    for change, reason in (({"private": shown["Harbour"]}, "not private"), ({"private": "other"}, "no longer"), ({"private": None}, "no longer"), ({"private": [1]}, "no longer"),
                           ({"text": "x" * 201}, "too long")):
        answer_to(tmp_path, shown["Hill"], **change)
        assert ticker.outbox.take() is None and reason in told(tmp_path)["message"]
    allow(tmp_path, reply=False)
    answer_to(tmp_path, shown["Hill"])
    assert ticker.outbox.take() is None and "not switched on" in told(tmp_path)["message"]
    allow(tmp_path)
    answer_to(tmp_path, shown["Hill"])
    reply = ticker.outbox.take()
    assert (reply.to["sender"], reply.to["key"], reply.channel, reply.answers) == (2, KEY, None, 5)
    ticker.outbox.sent(reply, "sent", 6)
    assert ticker.messages == []  # not among the messages of the channels
    own = ticker.private.messages[0]
    assert (own["name"], own["text"], own["state"]) == ("Hill", "On my way", "sent")
    answer_to(tmp_path, own["id"])  # not to ourselves
    assert ticker.outbox.take() is None
    for state in ("heard", "delivered", "failed"):
        ticker.private.heard_back(6, state)
    assert ticker.private.messages[0]["state"] == "delivered"
    answer_to(tmp_path, shown["Hill"])
    assert ticker.outbox.take() is None and "in 30 seconds" in told(tmp_path)["message"]  # one limit for both kinds


def test_meshcore_waits_a_minute_for_the_other_node(direct, tmp_path):
    ticker = station(direct, tmp_path, "meshcore")
    allow(tmp_path)
    ticker.private.add("aa", "Hill", "On my way", time.time() - 61, "c0de", state="sent")
    ticker.private.tick()
    assert ticker.private.messages[0]["state"] == "unheard"
    ticker.private.heard_back("c0de", "delivered")  # late, but it came
    assert ticker.private.messages[0]["state"] == "delivered"


# ---- the settings and the PIN --------------------------------------------------------

def request(admin, **ask):
    return admin.request(json.dumps(ask).encode())


def test_the_text_needs_the_pin(admin):
    ready(admin)
    assert admin.private() == {"on": False, "hide": True, "reply": False, "first": False, "ask": True}
    now = time.time()
    message = {"id": "m1", "name": "Hill", "text": "a secret", "at": now, "weak": False, "state": None}
    (admin.TICKER / "private-meshtastic.json").write_text(json.dumps({"messages": [message, {**message, "id": "old", "at": now - 25 * 3600}]}))
    read = {"action": "private-read", "mesh": "meshtastic", "id": "m1"}
    with pytest.raises(admin.Problem, match="switched off"):
        request(admin, **read, pin="123456")
    with pytest.raises(admin.Problem, match="PIN"):
        request(admin, action="private-set", on=True)
    request(admin, action="private-set", pin="123456", on=True)
    with pytest.raises(admin.Problem, match="Wrong PIN"):
        request(admin, **read)
    assert request(admin, **read, pin="123456")["text"] == "a secret"
    for bad in ({"id": "old"}, {"id": ["m1"]}, {"mesh": "meshcore"}):
        with pytest.raises(admin.Problem, match="no longer"):
            request(admin, **{**read, **bad}, pin="123456")
    with pytest.raises(admin.Problem, match="Bad request"):
        request(admin, **{**read, "mesh": "../x"}, pin="123456")
    admin.private_set(hide=False)
    assert request(admin, **read)["text"] == "a secret"
    with pytest.raises(admin.Problem, match="Bad request"):
        admin.private_set(reply="yes")
    admin.source_set("meshtastic", "direct", "192.0.2.32", 4403)  # another node
    assert admin.private()["on"] is False


def test_an_answer_needs_its_own_switch_and_the_pin(admin, monkeypatch):
    ready(admin)
    monkeypatch.setattr(admin, "REPLY_S", 1)
    ask = {"action": "reply", "mesh": "meshtastic", "private": "m1", "text": "Yes"}
    admin.reply_set(on=True)
    for change in ({}, {"on": True}, {"on": False, "reply": True}):
        admin.private_set(**change)
        with pytest.raises(admin.Problem, match="switched off"):
            request(admin, **ask, pin="123456")
    admin.private_set(on=True)
    with pytest.raises(admin.Problem, match="Wrong PIN"):
        request(admin, **ask)
    with pytest.raises(admin.Problem, match="Nothing was sent"):
        request(admin, **ask, pin="123456")
    with pytest.raises(admin.Problem, match="Bad request"):
        request(admin, **{**ask, "private": 3}, pin="123456")
    admin.private_set(hide=False)
    with pytest.raises(admin.Problem, match="Nothing was sent"):
        request(admin, **ask)
    admin.reply_set(on=False)  # the switch for channels does not count here
    with pytest.raises(admin.Problem, match="Nothing was sent"):
        request(admin, **ask)


def test_the_page_gets_no_hidden_text(direct, server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ETC", tmp_path)
    monkeypatch.setattr(server, "TICKER", tmp_path)
    ticker = station(direct, tmp_path)
    assert server.private() is None
    allow(tmp_path)
    ticker.private.add(2, "Hill", "a secret", None, 5, key=KEY)
    ticker.outbox.offer("Example node", 200, 160)
    view = server.private()
    assert "a secret" not in json.dumps(view) and view["messages"][0]["hidden"] is True and view["pin"] is True
    assert view["send"] == {"meshtastic": {"name": "Example node", "limit": 160}}
    assert "a secret" not in json.dumps(server.heard())
    allow(tmp_path, hide=False, reply=False)
    view = server.private()
    assert view["messages"][0]["text"] == "a secret" and view["send"] == {} and view["pin"] is False
    allow(tmp_path, on=False)
    assert server.private() is None


# ---- the real libraries with a pretend node --------------------------------------------

@pytest.mark.parametrize("strong, asked, state", [(True, (2, "NONE"), "delivered"), (True, (1, "NONE"), "heard"), (True, (1, "PKI_FAILED"), "failed"), (False, None, None)])
def test_through_a_pretend_meshtastic_node(direct, tmp_path, strong, asked, state):
    pytest.importorskip("meshtastic")
    from meshtastic.protobuf import config_pb2, mesh_pb2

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
                routing = mesh_pb2.Routing(error_reason=asked[1]).SerializeToString()
                send(packet=mesh_pb2.MeshPacket(**{"from": asked[0]}, to=1, id=99, decoded=mesh_pb2.Data(portnum="ROUTING_APP", payload=routing, request_id=message.packet.id)))
            if message.want_config_id:
                send(my_info=mesh_pb2.MyNodeInfo(my_node_num=1))
                for number, name in ((1, "Example node"), (2, "Hill")):
                    send(node_info=mesh_pb2.NodeInfo(num=number, user=mesh_pb2.User(id=f"!0000000{number}", long_name=name)))
                send(config=config_pb2.Config(lora=config_pb2.Config.LoRaConfig(use_preset=True, region="EU_868", hop_limit=3)))
                send(config_complete_id=message.want_config_id)
                time.sleep(0.5)
                data = mesh_pb2.Data(portnum="TEXT_MESSAGE_APP", payload=b"Are you there?")
                extra = {"pki_encrypted": True, "public_key": KEY} if strong else {}
                for to in (3, 1):  # the first one is not for us
                    send(packet=mesh_pb2.MeshPacket(**{"from": 2}, to=to, id=70 + to, decoded=data, **extra))

    ticker = station(direct, tmp_path)
    allow(tmp_path)

    def enough():
        messages = ticker.private.messages
        if messages and not messages[-1].get("asked"):
            messages[-1]["asked"] = True
            answer_to(tmp_path, messages[-1]["id"])
        return any(m["state"] == state for m in messages) if strong else (tmp_path / "answer-meshtastic.json").exists()

    read_until(direct, direct.read_meshtastic, talk, ticker, enough)
    first = ticker.private.messages[-1]
    assert (first["name"], first["text"], first["weak"]) == ("Hill", "Are you there?", not strong)
    if not strong:
        assert packets == [] and "not private" in told(tmp_path)["message"]
        return
    (packet,) = packets
    assert (packet.to, packet.pki_encrypted, packet.public_key, packet.want_ack) == (2, True, KEY, True)
    assert (packet.decoded.payload, packet.decoded.reply_id) == (b"On my way", 71)


def test_through_a_pretend_meshcore_node(direct, tmp_path):
    pytest.importorskip("meshcore")
    sent, now = [], int(time.time())
    head_of = bytes([16, 20, 0, 0]) + b"C" * 6 + bytes([255])
    queue = [head_of + b"\x01" + struct.pack("<I", now) + b"output of a command", head_of + b"\x02" + struct.pack("<I", now) + b"SIGNa post in a room",
             head_of + b"\x00" + struct.pack("<I", now) + b"Are you there?"]

    def talk(peer):
        stream = peer.makefile("rb")

        def send(data):
            peer.sendall(b"\x3e" + struct.pack("<H", len(data)) + data)

        while head := stream.read(3):
            body = stream.read(struct.unpack("<H", head[1:])[0])
            if body[0] == 0x01:
                send(bytes([5, 1, 22, 22]) + b"K" * 32 + struct.pack("<ii", 0, 0) + bytes(4) + struct.pack("<II", 869618, 62500) + bytes([8, 8]) + b"Example node")
            elif body[0] == 0x16:
                send(bytes([13, 3, 50, 1]) + bytes(4) + b"1 Dec 2026".ljust(12, b"\0") + b"Example board".ljust(40, b"\0") + b"v1.19.0".ljust(20, b"\0"))
            elif body[0] == 0x38:
                send({0: struct.pack("<BBHIHB", 24, 0, 4120, 90000, 0, 2), 1: struct.pack("<BBhbbII", 24, 1, -112, -80, 20, 100, 900), 2: struct.pack("<BB7I", 24, 2, 500, 40, 30, 10, 450, 50, 7)}[body[1]])
            elif body[0] in (0x27, 0x28):  # its GPS: an old firmware does not know the question
                send(b"\x01\x01")
            elif body[0] == 0x14:
                send(struct.pack("<BH", 12, 4120))
            elif body[0] == 0x1F:
                send(bytes([18, body[1]]) + bytes(48))
            elif body[0] == 0x0A:
                send(queue.pop(0) if queue else b"\x0a")
            elif body[0] == 0x02:
                sent.append(body)
                send(b"\x06\x00" + b"\xc0\xde\xc0\xde" + struct.pack("<I", 3000))
                time.sleep(0.3)
                send(b"\x82" + b"\xc0\xde\xc0\xde" + struct.pack("<I", 900))
            elif body[0] == 0x04:
                send(struct.pack("<BI", 2, 1))
                send(b"\x03" + b"C" * 32 + bytes([1, 0, 0]) + bytes(64) + b"Hill".ljust(32, b"\0") + struct.pack("<IiiI", now - 60, 0, 0, now))
                send(struct.pack("<BI", 4, now))

    ticker = station(direct, tmp_path, "meshcore", shown=())  # also without a channel that is on
    allow(tmp_path)

    def enough():
        messages = ticker.private.messages
        if messages and not messages[-1].get("asked"):
            messages[-1]["asked"] = True
            answer_to(tmp_path, messages[-1]["id"], "meshcore")
        return any(m["state"] == "delivered" for m in messages)

    read_until(direct, direct.read_meshcore, talk, ticker, enough)
    assert [(m["name"], m["text"]) for m in ticker.private.messages] == [("Hill", "On my way"), ("Hill", "Are you there?")]
    (body,) = sent
    assert (body[:3], body[7:13], body[13:]) == (b"\x02\x00\x00", b"C" * 6, b"On my way")
    assert ticker.private.about["limit"] == 160
