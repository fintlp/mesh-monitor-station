"""NEW MESSAGE: write to somebody who has not written. Off at first, only with a known key, and not again and again without an answer."""
import base64
import json
import struct
import time

import pytest
from test_private import KEY, kept, request
from test_replies import read_until, ready, station, told


def allow(folder, **change):
    (folder / "private.json").write_text(json.dumps({"on": True, "hide": True, "reply": True, "first": True, "ask": True} | change))


def write_to(folder, shown, mesh="meshtastic", **change):
    (folder / f"send-{mesh}.json").write_text(json.dumps({"id": "a1", "at": time.time(), "first": shown, "text": "Hello"} | change))


def listed(folder, mesh="meshtastic"):
    return {row[1]: row for row in json.loads((folder / f"people-{mesh}.json").read_text())["people"]}


def person(direct, sender=2, name="Hill", key=KEY, star=False, usable=True, heard=None):
    return direct.Person(sender, key, name, 1, heard or time.time(), star, usable)


def test_the_list_is_there_only_with_all_three_switches(direct, tmp_path):
    ticker, file = station(direct, tmp_path), tmp_path / "people-meshtastic.json"
    now = time.time()
    ticker.private.people.know([person(direct, 2, "Hill", heard=now - 5), person(direct, 3, "hill\n", heard=now - 900, star=True), person(direct, 4, "Quarry", b"", usable=False)])
    ticker.private.tick()
    assert not file.exists()
    for off in ("on", "reply", "first"):
        allow(tmp_path)
        ticker.private.tick()
        rows = json.loads(file.read_text())["people"]
        assert [(row[1], row[4], row[5], row[6]) for row in rows] == [("hill", True, True, True), ("Quarry", False, False, False), ("Hill", False, True, True)]
        assert all(isinstance(row[0], str) and len(row[0]) == 12 for row in rows)  # a random number, neither the node id nor the key
        allow(tmp_path, **{off: False})
        ticker.private.tick()
        assert not file.exists()
        write_to(tmp_path, rows[2][0])
        assert ticker.outbox.take() is None and "not switched on" in told(tmp_path)["message"]
    (tmp_path / "private.json").write_text(json.dumps({"on": True, "hide": True, "reply": True}))  # from before 2026.12.9
    assert not ticker.private.people.allowed()


def test_it_goes_only_to_somebody_from_the_list_with_a_key(direct, tmp_path):
    ticker = station(direct, tmp_path)
    allow(tmp_path)
    people = ticker.private.people
    people.know([person(direct), person(direct, 4, "Quarry", b"", usable=False)])
    ticker.private.tick()
    hill, quarry = (listed(tmp_path)[name][0] for name in ("Hill", "Quarry"))
    for shown, change, reason in ((quarry, {}, "not be private"), ("other", {}, "no longer"), (2, {}, "no longer"), (None, {}, "no longer"), ([hill], {}, "no longer"), (hill, {"text": "x" * 201}, "too long")):
        write_to(tmp_path, shown, **change)
        assert ticker.outbox.take() is None and reason in told(tmp_path)["message"]
    write_to(tmp_path, hill, sender=9, key="x", to=9)  # the letter cannot name another one
    reply = ticker.outbox.take()
    assert (reply.to["sender"], reply.to["key"], reply.channel, reply.answers, reply.text) == (2, KEY, None, None, "Hello")
    ticker.outbox.sent(reply, "sent", 6)
    (own,) = kept(tmp_path)["messages"]
    assert (own["name"], own["text"], own["state"]) == ("Hill", "Hello", "sent")
    write_to(tmp_path, hill)
    assert ticker.outbox.take() is None and "in 30 seconds" in told(tmp_path)["message"]  # one limit for all that goes out
    people.know([person(direct, key=b"X" * 32)])  # the same node number with another key is somebody else
    ticker.outbox.times.clear()
    write_to(tmp_path, hill)
    assert ticker.outbox.take() is None and "no longer" in told(tmp_path)["message"]


def test_three_messages_without_an_answer_are_enough(direct, tmp_path):
    ticker = station(direct, tmp_path)
    allow(tmp_path)
    ticker.private.people.know([person(direct), person(direct, 3, "Harbour")])
    ticker.private.tick()
    names = {name: row[0] for name, row in listed(tmp_path).items()}

    def send(name):
        ticker.outbox.times.clear()
        write_to(tmp_path, names[name])
        return ticker.outbox.take()

    assert all(send("Hill") for _ in range(3))
    assert send("Hill") is None and "without an answer" in told(tmp_path)["message"]
    assert send("Harbour")
    ticker.private.add(2, "Hill", "Here I am", None, 5, key=KEY)
    assert send("Hill")
    ticker.private.people.open[2] = [time.time() - 25 * 3600] * 3
    assert send("Hill")


def test_who_is_on_the_list(direct):
    key = base64.b64encode(KEY).decode()
    nodes = [{"num": number, "user": {"longName": name, "publicKey": key, **user}, **more} for number, name, user, more in (
        (1, "Own", {}, {}), (2, "Hill", {}, {"isFavorite": True}), (3, "Router", {"role": "ROUTER"}, {}), (4, "Sensor", {"role": "CLIENT", "isUnmessagable": True}, {}),
        (5, "Talking router", {"role": "ROUTER", "isUnmessagable": False}, {}), (6, "Internet", {}, {"viaMqtt": True}), (7, "Ham", {"isLicensed": True}, {}),
        (8, "No key", {"publicKey": ""}, {}), (9, "Bad key", {"publicKey": "%%"}, {}), (10, "Short key", {"publicKey": "AAAA"}, {}))] + [{"num": 11}]
    found = {p.name: (p.star, p.usable) for p in direct.people_meshtastic(nodes, 1)}
    assert found == {"Hill": (True, True), "Talking router": (False, True), "Ham": (False, False), "No key": (False, False), "Bad key": (False, False), "Short key": (False, False)}
    nodes[0]["user"]["isLicensed"] = True  # then the own node encrypts nothing
    assert not any(p.usable for p in direct.people_meshtastic(nodes, 1))
    contacts = {letter * 64: {"adv_name": name, "type": kind, "flags": flags} for letter, name, kind, flags in (("a", "Hill", 1, 3), ("b", "Repeater", 2, 1), ("c", "Room", 3, 0), ("d", "Garden", 1, 2))}
    assert [(p.sender, p.name, p.star, p.usable) for p in direct.people_meshcore(contacts, {})] == [("a" * 12, "Hill", True, True), ("d" * 12, "Garden", False, True)]


# ---- the settings and the PIN --------------------------------------------------------

def test_it_needs_its_own_switch_and_the_pin(admin, monkeypatch):
    ready(admin)
    monkeypatch.setattr(admin, "REPLY_S", 1)
    ask = {"action": "reply", "mesh": "meshtastic", "first": "p1", "text": "Hello"}
    for change in ({}, {"on": True}, {"on": False, "reply": True}):
        admin.private_set(**change)
        if not admin.private()["on"] or not admin.private()["reply"]:
            with pytest.raises(admin.Problem, match="first"):
                admin.private_set(first=True)
        with pytest.raises(admin.Problem, match="Writing first is switched off"):
            request(admin, **ask, pin="123456")
    admin.private_set(on=True)
    with pytest.raises(admin.Problem, match="PIN"):
        request(admin, action="private-set", first=True)
    request(admin, action="private-set", first=True, pin="123456")
    admin.private_set(hide=False)  # that is another question
    with pytest.raises(admin.Problem, match="Wrong PIN"):
        request(admin, **ask)
    with pytest.raises(admin.Problem, match="Nothing was sent"):
        request(admin, **ask, pin="123456")
    for bad in ({"first": 3}, {"private": "m1"}, {"mesh": "../x"}, {"text": " "}):
        with pytest.raises(admin.Problem, match="Bad request"):
            request(admin, **{**ask, **bad}, pin="123456")
    request(admin, action="private-set", pinEach=False, pin="123456")
    with pytest.raises(admin.Problem, match="Nothing was sent"):
        request(admin, **ask)
    admin.reply_set(pin=True)  # the PIN before each reply counts here, too
    with pytest.raises(admin.Problem, match="Wrong PIN"):
        request(admin, **ask)
    for off in ("reply", "on"):  # it does not come back by itself
        admin.private_set(on=True, reply=True, first=True)
        admin.private_set(**{off: False})
        admin.private_set(**{off: True})
        assert admin.private()["first"] is False
    admin.private_set(first=True)
    admin.source_set("meshtastic", "direct", "192.0.2.32", 4403)  # another node
    assert admin.private()["first"] is False


def test_never_through_openclaw(admin):
    ready(admin)
    admin.private_set(on=True, reply=True, first=True)
    admin.save(admin.ETC / "sources.json", json.dumps({}))
    for mesh in admin.MESHES:
        if admin.sources()[mesh]["mode"] not in ("direct", "usb"):
            with pytest.raises(admin.Problem, match="not switched on"):
                request(admin, action="reply", mesh=mesh, first="p1", text="Hello", pin="123456")


def test_what_the_page_gets(direct, server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ETC", tmp_path)
    monkeypatch.setattr(server, "TICKER", tmp_path)
    ticker = station(direct, tmp_path)
    allow(tmp_path)
    ticker.private.people.know([person(direct, heard=time.time() - 60)])
    ticker.private.tick()
    (row,) = server.people("meshtastic")["people"]
    assert 60 <= row.pop("ageS") <= 62 and len(row.pop("id")) == 12
    assert row == {"name": "Hill", "hops": 1, "star": False, "twin": False, "usable": True}
    assert server.people("meshcore") == server.people("../x") == {"people": []}
    assert (server.private()["first"], server.private()["ask"]) == (True, True)
    allow(tmp_path, first=False, ask=False)  # the file of direct.py is still there for a second
    assert server.people("meshtastic") == {"people": []}
    assert (server.private()["first"], server.private()["ask"]) == (False, False)
    (tmp_path / "reply.json").write_text(json.dumps({"on": False, "pin": True, "quick": []}))
    assert server.private()["ask"] is True


# ---- the real libraries with a pretend node --------------------------------------------

def once(ticker, folder, mesh, name="Hill"):
    """Writes as soon as the name is on the list, and waits until it is delivered."""
    state = {"asked": False}

    def enough():
        if not state["asked"] and (folder / f"people-{mesh}.json").exists() and name in listed(folder, mesh):
            state["asked"] = True
            write_to(folder, listed(folder, mesh)[name][0], mesh)
        return any(m["state"] == "delivered" for m in ticker.private.messages)
    return enough


def test_through_a_pretend_meshtastic_node(direct, tmp_path):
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
                routing = mesh_pb2.Routing(error_reason="NONE").SerializeToString()
                send(packet=mesh_pb2.MeshPacket(**{"from": 2}, to=1, id=99, decoded=mesh_pb2.Data(portnum="ROUTING_APP", payload=routing, request_id=message.packet.id)))
            if message.want_config_id:
                send(my_info=mesh_pb2.MyNodeInfo(my_node_num=1))
                for number, name, key in ((1, "Example node", b"O" * 32), (2, "Hill", KEY), (3, "Old Mill", b"")):
                    send(node_info=mesh_pb2.NodeInfo(num=number, is_favorite=number == 2, user=mesh_pb2.User(id=f"!0000000{number}", long_name=name, public_key=key)))
                send(config=config_pb2.Config(lora=config_pb2.Config.LoRaConfig(use_preset=True, region="EU_868", hop_limit=3)))
                send(config_complete_id=message.want_config_id)

    ticker = station(direct, tmp_path)
    allow(tmp_path)
    read_until(direct, direct.read_meshtastic, talk, ticker, once(ticker, tmp_path, "meshtastic"))
    assert {name: row[4:] for name, row in listed(tmp_path).items()} == {"Hill": [True, False, True], "Old Mill": [False, False, False]}
    (packet,) = packets
    assert (packet.to, packet.pki_encrypted, packet.public_key, packet.want_ack) == (2, True, KEY, True)
    assert (packet.decoded.payload, packet.decoded.reply_id) == (b"Hello", 0)


def test_through_a_pretend_meshcore_node(direct, tmp_path):
    pytest.importorskip("meshcore")
    sent, now = [], int(time.time())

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
            elif body[0] == 0x14:
                send(struct.pack("<BH", 12, 4120))
            elif body[0] == 0x1F:
                send(bytes([18, body[1]]) + bytes(48))
            elif body[0] == 0x0A:
                send(b"\x0a")
            elif body[0] == 0x02:
                sent.append(body)
                send(b"\x06\x00" + b"\xc0\xde\xc0\xde" + struct.pack("<I", 3000))
                time.sleep(0.3)
                send(b"\x82" + b"\xc0\xde\xc0\xde" + struct.pack("<I", 900))
            elif body[0] == 0x04:
                send(struct.pack("<BI", 2, 2))
                for key, kind, flags, name in ((b"C", 1, 1, b"Hill"), (b"D", 2, 0, b"Repeater")):
                    send(b"\x03" + key * 32 + bytes([kind, flags, 0]) + bytes(64) + name.ljust(32, b"\0") + struct.pack("<IiiI", now - 60, 0, 0, now))
                send(struct.pack("<BI", 4, now))

    ticker = station(direct, tmp_path, "meshcore", shown=())
    allow(tmp_path)
    read_until(direct, direct.read_meshcore, talk, ticker, once(ticker, tmp_path, "meshcore"))
    assert {name: row[4] for name, row in listed(tmp_path, "meshcore").items()} == {"Hill": True}
    (body,) = sent
    assert (body[:3], body[7:13], body[13:]) == (b"\x02\x00\x00", b"C" * 6, b"Hello")
