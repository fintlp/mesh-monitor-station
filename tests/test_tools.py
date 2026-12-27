"""The page TOOLS: who may send a request, what goes to the node, and what becomes of the answers."""
import json
import socket
import struct
import threading
import time

import pytest

HILL, QUARRY, GARDEN = "a1" + "11" * 31, "b2" + "22" * 31, "c3" + "33" * 31  # MeshCore: two repeaters and the node of a person


def station(direct, folder, mesh="meshtastic", on=True):
    (folder / "tools.json").write_text(json.dumps({"on": on, "pin": False}))
    ticker = direct.Ticker(mesh, folder, folder / "ticker.json")
    ticker.tools.know([(2, "Hill", "router", 0, 100), (3, "Quarry", "client", 2, 200)])
    return ticker


def post(folder, mesh="meshtastic", **change):
    (folder / f"send-{mesh}.json").write_text(json.dumps({"id": "a1", "at": time.time(), "tool": "trace", "station": None, "near": False} | change))


def told(folder, mesh="meshtastic"):
    return json.loads((folder / f"answer-{mesh}.json").read_text())


def bench(folder, mesh="meshtastic"):
    return json.loads((folder / f"tools-{mesh}.json").read_text())


def test_a_request_is_taken_once_and_only_for_a_station_that_is_known(direct, tmp_path):
    ticker = station(direct, tmp_path)
    ticker.tools.tick()
    kept = bench(tmp_path)
    assert [row[1:] for row in kept["stations"]] == [["Quarry", "client", 2, 200], ["Hill", "router", 0, 100]]
    hill = kept["stations"][1][0]
    assert hill != "2" and len(hill) == 12  # not the number of the node
    post(tmp_path, station=hill)
    assert ticker.outbox.take() == ("a1", "trace", 2, False)
    assert ticker.outbox.take() is None
    for bad in ({"station": "2"}, {"station": None}, {"station": [hill]}, {"tool": "reboot", "station": hill}, {"tool": ["trace"], "station": hill}):
        post(tmp_path, **bad)
        assert ticker.outbox.take() is None and told(tmp_path)["sent"] is False
    post(tmp_path, tool="around")
    assert ticker.outbox.take().tool == "around"


def test_nothing_goes_out_without_the_switch(direct, tmp_path):
    ticker = station(direct, tmp_path, on=False)
    for stored in ('{"on": false, "pin": false}', '{"on": "yes"}', "[]", "{"):
        (tmp_path / "tools.json").write_text(stored)
        post(tmp_path, tool="around")
        assert ticker.outbox.take() is None and "not switched on" in told(tmp_path)["message"]
    (tmp_path / "tools.json").unlink()
    post(tmp_path, tool="around")
    assert ticker.outbox.take() is None
    assert direct.Ticker("meshtastic", None, tmp_path / "ticker.json").outbox.take() is None  # a station without the folder in memory


def test_requests_have_their_own_limits(direct, tmp_path, monkeypatch):
    ticker, clock = station(direct, tmp_path), [time.time()]
    monkeypatch.setattr(direct.time, "time", lambda: clock[0])

    def send():
        post(tmp_path, tool="around", at=clock[0])
        request = ticker.outbox.take()
        if request:
            ticker.tools.sent(request, 5, 30)
        return request is not None

    assert send() and not send()
    assert "in 35 seconds" in told(tmp_path)["message"]
    for _ in range(9):
        clock[0] += 36
        assert send()
    clock[0] += 36
    assert not send()
    assert "10 requests in an hour" in told(tmp_path)["message"]
    clock[0] += 3600
    ticker.outbox.busy = 45.0
    assert not send()
    assert "very busy" in told(tmp_path)["message"]
    ticker.outbox.busy = None
    assert send() and not ticker.outbox.times  # a reply does not wait for a request


def test_answers_count_only_for_the_open_request(direct, tmp_path, monkeypatch):
    ticker, clock = station(direct, tmp_path), [time.time()]
    tools = ticker.tools
    monkeypatch.setattr(direct.time, "time", lambda: clock[0])
    tools.sent(direct.Request("a1", "around", None, False), 7, 30)
    tools.found(8, 2, "Hill", "router", 6.5, 4)
    tools.traced(7, [["Hill", 1]], [])  # not what was asked
    tools.found(7, 2, "Hi\x07ll", "router", 6.5, 4)
    tools.found(7, 2, "Hill", "router", 6.5, 4)  # twice
    tools.tick()
    asked = bench(tmp_path)["asked"]
    assert (asked["state"], asked["found"], "packet" in asked, "key" in asked) == ("waiting", [["Hill", "router", 6.5, 4]], False, False)
    clock[0] += 31
    tools.tick()
    tools.found(7, 3, "Quarry", "client", 1, 1)  # too late
    tools.tick()
    assert (bench(tmp_path)["asked"]["state"], len(bench(tmp_path)["asked"]["found"])) == ("done", 1)
    tools.sent(direct.Request("a2", "trace", 3, False), 9, 60)
    clock[0] += 61
    tools.tick()
    assert (bench(tmp_path)["asked"]["state"], bench(tmp_path)["asked"]["name"]) == ("silent", "Quarry")


def test_samples_are_few_and_forgotten_after_an_hour(direct, tmp_path, monkeypatch):
    tools, clock = station(direct, tmp_path).tools, [time.time()]
    monkeypatch.setattr(direct.time, "time", lambda: clock[0])
    for i in range(100):
        tools.hear(2, i / 8, -90)
    tools.hear(2, None)
    tools.hear(99, 5)  # the node does not list it
    tools.tick()
    (rows,) = bench(tmp_path)["samples"].values()
    assert len(rows) == 60 and rows[-1] == [clock[0], 12.38, -90]
    clock[0] += 3601
    tools.hear(3, 1)
    assert list(tools.samples) == [3]


# ---- MeshCore: the ways and the names ---------------------------------------------------

def book(**more):
    return {HILL: {"adv_name": "Hill", "type": 2, "out_path_len": 0, "out_path": "", "out_path_hash_mode": 0}, QUARRY: {"adv_name": "Quarry", "type": 2, "out_path_len": -1, "out_path": ""},
            GARDEN: {"adv_name": "Garden", "type": 1, "out_path_len": 1, "out_path": "a1", "out_path_hash_mode": 0}, **more}


def test_two_repeaters_that_look_the_same_are_not_mixed_up(direct, tmp_path):
    twin = "a1" + "44" * 31
    assert direct.named(book(), "a1") == "Hill" and direct.named(book(), "c3") == ""  # a person's node repeats nothing
    both = book(**{twin: {"adv_name": "Alm", "type": 3}})
    assert direct.named(both, "a1") == "Alm or Hill" and direct.named(both, "a111") == "Hill"
    assert direct.named(book(**{twin: {"adv_name": "Alm", "type": 2}, "a1" + "55" * 31: {"adv_name": "Tor", "type": 2}}), "a1") == "One of 3 repeaters"
    tools = station(direct, tmp_path, "meshcore").tools
    flood = {"route_type": 1, "path_hash_size": 1, "path": "b2a1", "snr": 4.5, "rssi": -80}
    direct.heard_meshcore(tools, both, flood)
    assert not tools.samples
    direct.heard_meshcore(tools, book(), flood)
    direct.heard_meshcore(tools, book(), {"route_type": 1, "path": "", "adv_key": GARDEN, "snr": -3})
    direct.heard_meshcore(tools, book(), {**flood, "route_type": 2})  # here the path says where it goes, not where it was
    direct.heard_meshcore(tools, book(), {"snr": 1})
    assert {key: [row[1:] for row in rows] for key, rows in tools.samples.items()} == {HILL: [(4.5, -80)], GARDEN: [(-3, None)]}


# ---- the settings and the PIN --------------------------------------------------------

def test_the_switch_and_the_pin(admin, monkeypatch):
    def ask(**more):
        return admin.request(json.dumps({"action": "tool", "mesh": "meshtastic", "tool": "around"} | more).encode())

    admin.source_set("meshcore", "off")
    admin.source_set("meshtastic", "direct", "192.0.2.31", 4403)
    monkeypatch.setattr(admin, "REPLY_S", 1)
    with pytest.raises(admin.Problem, match="switched off"):
        ask()
    with pytest.raises(admin.Problem, match="PIN"):
        admin.request(b'{"action": "tools-set", "on": true}')
    assert admin.request(b'{"action": "tools-set", "pin": "123456", "on": true}')["tools"] == {"on": True, "pin": False}
    for bad in ({"tool": "reboot"}, {"tool": ["trace"]}, {"mesh": "other"}, {"mesh": ["meshtastic"]}, {"station": 3}):
        with pytest.raises(admin.Problem, match="Bad request"):
            ask(**bad)
    with pytest.raises(admin.Problem, match="reads itself"):
        ask(mesh="meshcore")
    with pytest.raises(admin.Problem, match="Nothing was sent"):  # nobody takes it
        ask()
    assert not list(admin.TICKER.glob("send-*"))
    with pytest.raises(admin.Problem, match="Bad request"):
        admin.tools_set(on=1)
    admin.tools_set(pin=True)
    with pytest.raises(admin.Problem, match="Wrong PIN"):
        ask()
    box = admin.TICKER / "send-meshtastic.json"

    def node():
        while not box.exists():
            time.sleep(0.02)
        letter = json.loads(box.read_text())
        box.unlink()
        (admin.TICKER / "answer-meshtastic.json").write_text(json.dumps({"id": letter["id"], "sent": True, "message": ""}))

    monkeypatch.setattr(admin, "REPLY_S", 3)
    threading.Thread(target=node, daemon=True).start()
    assert len(ask(pin="123456")["id"]) == 16
    admin.source_set("meshtastic", "direct", "192.0.2.32", 4403)  # another node
    assert admin.tools()["on"] is False


def test_the_server_gives_the_display_one_station(direct, server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ETC", tmp_path)
    monkeypatch.setattr(server, "TICKER", tmp_path)
    empty = {"stations": [], "samples": [], "asked": None}
    assert server.tools() == {"on": False, "pin": False} and server.workshop("meshtastic", "") == empty
    ticker = station(direct, tmp_path)
    ticker.tools.know([(2, "Hill\u202e", "<b>", 0, time.time() - 50)])
    ticker.tools.hear(2, 6.5, -90)
    ticker.tools.sent(direct.Request("a1", "trace", 2, False), 7, 60)
    ticker.tools.tick()
    found = server.workshop("meshtastic", bench(tmp_path)["stations"][0][0])
    (row,) = found["stations"]
    assert (row["name"], row["kind"], row["ageS"]) == ("Hill", None, 50)
    assert found["samples"] == [[0, 6.5, -90]] and (found["asked"]["state"], found["asked"]["leftS"]) == ("waiting", 60)
    assert server.workshop("meshtastic", "other")["samples"] == [] and server.tools()["on"] is True
    assert server.workshop("x/../../tools-meshtastic", "") == server.workshop("other", "") == empty
    (tmp_path / "tools-meshtastic.json").write_text("[]")
    assert server.workshop("meshtastic", "") == empty


# ---- the real libraries with a pretend node --------------------------------------------

def serve(talk):
    listener = socket.create_server(("127.0.0.1", 0))

    def loop():
        peer, _ = listener.accept()
        with peer:
            talk(peer)

    threading.Thread(target=loop, daemon=True).start()
    return listener.getsockname()[1]


def read_until(direct, reader, talk, ticker, enough, ask):
    """ask leaves the request as soon as the station has told the display its list."""
    limit, state = time.time() + 15, {}

    def stopped():
        if not state and ticker.tools.stations:
            state["asked"] = True
            ask()
        return enough() or time.time() > limit

    reader("127.0.0.1", serve(talk), direct.Heard(), lambda values: None, stopped, ticker)
    assert enough()


def ended(ticker, folder):
    ticker.tools.tick()
    return bench(folder, ticker.mesh)["asked"]


@pytest.mark.parametrize("tool", ["trace", "around", "refused", "silent"])
def test_requests_through_a_pretend_meshtastic_node(direct, tmp_path, tool):
    pytest.importorskip("meshtastic")
    from meshtastic.protobuf import config_pb2, mesh_pb2

    packets = []

    def talk(peer):
        stream = peer.makefile("rb")

        def send(**fields):
            data = mesh_pb2.FromRadio(**fields).SerializeToString()
            peer.sendall(b"\x94\xc3" + struct.pack(">H", len(data)) + data)

        def answer(sender, route, request, **fields):
            data = mesh_pb2.Data(portnum="TRACEROUTE_APP", payload=mesh_pb2.RouteDiscovery(**route).SerializeToString(), request_id=request)
            send(packet=mesh_pb2.MeshPacket(**{"from": sender}, to=1, id=90 + sender, decoded=data, **fields))

        while byte := stream.read(1):
            if byte != b"\x94" or stream.read(1) != b"\xc3":
                continue
            message = mesh_pb2.ToRadio.FromString(stream.read(struct.unpack(">H", stream.read(2))[0]))
            if message.WhichOneof("payload_variant") == "packet":
                packets.append(message.packet)
                send(packet=mesh_pb2.MeshPacket(**{"from": 2}, to=0xFFFFFFFF, id=50, hop_start=3, hop_limit=3, rx_snr=2.5, rx_rssi=-91, decoded=mesh_pb2.Data(portnum="POSITION_APP")))
                send(packet=mesh_pb2.MeshPacket(**{"from": 3}, to=0xFFFFFFFF, id=51, hop_start=3, hop_limit=1, rx_snr=9, rx_rssi=-70, decoded=mesh_pb2.Data(portnum="POSITION_APP")))
                number = message.packet.id
                if tool in ("refused", "silent"):
                    routing = mesh_pb2.Routing(error_reason="DUTY_CYCLE_LIMIT" if tool == "refused" else "NO_RESPONSE").SerializeToString()
                    send(packet=mesh_pb2.MeshPacket(**{"from": 1}, to=1, id=99, decoded=mesh_pb2.Data(portnum="ROUTING_APP", payload=routing, request_id=number)))
                elif tool == "trace":
                    answer(2, {"route": [], "snr_towards": [4]}, number, rx_snr=1)  # another station can not answer for this one
                    answer(3, {"route": [2, 0xFFFFFFFF], "snr_towards": [26, -128, -56], "route_back": [2], "snr_back": [8, 23]}, number, rx_snr=5.75, hop_start=4, hop_limit=3)
                else:  # a real node also takes a request to everybody as one to itself, and says at once that it has no answer
                    routing = mesh_pb2.Routing(error_reason="NO_RESPONSE").SerializeToString()
                    send(packet=mesh_pb2.MeshPacket(**{"from": 1}, to=1, id=99, decoded=mesh_pb2.Data(portnum="ROUTING_APP", payload=routing, request_id=number)))
                    answer(2, {"route": [1, 2], "snr_towards": [0, 17]}, number, rx_snr=6.5)
                    answer(9, {"route": [1, 9], "snr_towards": [0, -128]}, number, rx_snr=-7)
            if message.want_config_id:
                send(my_info=mesh_pb2.MyNodeInfo(my_node_num=1))
                for num, name, role in ((1, "Example node", "CLIENT"), (2, "Hill", "ROUTER"), (3, "Quarry", "CLIENT")):
                    send(node_info=mesh_pb2.NodeInfo(num=num, channel=1 if num == 3 else 0, last_heard=int(time.time()), user=mesh_pb2.User(id=f"!{num:08x}", long_name=name, role=role)))
                send(config=config_pb2.Config(lora=config_pb2.Config.LoRaConfig(use_preset=True, region="EU_868", hop_limit=5)))
                send(config_complete_id=message.want_config_id)

    ticker = station(direct, tmp_path)
    ticker.tools.know([])
    quiet = {"around": lambda: len(ticker.tools.asked["found"]) == 2}.get(tool, lambda: ticker.tools.asked["state"] != "waiting")
    read_until(direct, direct.read_meshtastic, talk, ticker, lambda: ticker.tools.asked is not None and quiet(),
               lambda: post(tmp_path, tool="around" if tool == "around" else "trace", station=ticker.tools.ids[3]))
    (packet,) = packets
    assert packet.decoded.want_response and packet.decoded.portnum == 70 and packet.decoded.payload == b""
    asked = ended(ticker, tmp_path)
    assert told(tmp_path)["sent"] is True
    assert [row[1:] for row in ticker.tools.samples[2]] == [(2.5, -91)] and 3 not in ticker.tools.samples  # the other one came over a hop
    if tool == "around":
        assert (packet.to, packet.hop_limit) == (0xFFFFFFFF, 0)
        assert sorted(asked["found"]) == [["", None, -7, None], ["Hill", "router", 6.5, 4.25]]
    else:
        assert (packet.to, packet.hop_limit, packet.channel) == (3, 5, 1)
    if tool == "trace":
        assert (asked["state"], asked["there"], asked["back"]) == ("done", [["Hill", 6.5], ["", None], ["Quarry", -14]], [["Hill", 2], ["Example node", 5.75]])
    if tool in ("refused", "silent"):
        assert asked["state"] == {"refused": "failed"}.get(tool, tool)


@pytest.mark.parametrize("case", ["client", "advert", "near", "unknown", "around", "old"])
def test_requests_through_a_pretend_meshcore_node(direct, tmp_path, case):
    pytest.importorskip("meshcore")
    sent = []

    def talk(peer):
        stream = peer.makefile("rb")

        def send(data):
            peer.sendall(b"\x3e" + struct.pack("<H", len(data)) + data)

        def contact(key, kind, path, name):
            send(b"\x03" + bytes.fromhex(key) + bytes([kind, 0, 255 if path is None else len(path)]) + (path or b"").ljust(64, b"\0") + name.ljust(32, b"\0") + struct.pack("<IiiI", int(time.time()), 0, 0, 5))

        while head := stream.read(3):
            body = stream.read(struct.unpack("<H", head[1:])[0])
            if body[0] == 0x01:
                send(bytes([5, 1, 22, 22]) + b"K" * 32 + struct.pack("<ii", 0, 0) + bytes(4) + struct.pack("<II", 869618, 62500) + bytes([8, 8]) + b"Example node")
            elif body[0] == 0x16:
                send(bytes([13, 3, 50, 0]) + bytes(4) + b"1 Dec 2026".ljust(12, b"\0") + b"Example board".ljust(40, b"\0") + b"v1.19.0".ljust(20, b"\0"))
            elif body[0] == 0x38:
                send({0: struct.pack("<BBHIHB", 24, 0, 4120, 90000, 0, 2), 1: struct.pack("<BBhbbII", 24, 1, -112, -80, 20, 100, 900), 2: struct.pack("<BB7I", 24, 2, 500, 40, 30, 10, 450, 50, 7)}[body[1]])
            elif body[0] in (0x27, 0x28):  # its GPS: an old firmware does not know the question
                send(b"\x01\x01")
            elif body[0] == 0x14:
                send(struct.pack("<BH", 12, 4120))
            elif body[0] == 0x04:
                send(struct.pack("<BI", 2, 3))
                contact(HILL, 2, b"", b"Hill")
                contact(QUARRY, 2, None, b"Quarry")
                contact(GARDEN, 1, b"\xa1\xb2", b"Garden")
                send(struct.pack("<BI", 4, 5))
            elif body[0] == 0x2A:  # the way of the last advert, from its sender to here
                send(b"\x01\x02" if case == "unknown" else bytes([22]) + struct.pack("<I", 0) + bytes([1]) + b"\xa1")
            elif body[0] == 0x24:
                sent.append(body)
                path = body[10:]
                send(bytes([6, 0]) + body[1:5] + struct.pack("<I", 4000))
                time.sleep(0.3)
                snrs = [4 * (9 - i) for i in range(len(path) + 1)]
                send(bytes([0x89, 0, len(path), body[9]]) + body[1:9] + path + struct.pack(f"{len(snrs)}b", *snrs))
            elif body[0] == 0x37:
                sent.append(body)
                if case == "old":
                    send(b"\x01\x01")
                    continue
                send(b"\x00")
                time.sleep(0.3)
                for key, tag in ((HILL, body[3:7]), (QUARRY, b"wrng")):
                    send(bytes([0x8E, 26, 256 - 80, 0, 0x92, 256 - 12]) + tag + bytes.fromhex(key)[:8])

    target = {"client": GARDEN, "advert": QUARRY, "near": HILL, "unknown": QUARRY}.get(case)
    ticker = station(direct, tmp_path, "meshcore")
    ticker.tools.know([])
    answer = tmp_path / "answer-meshcore.json"
    refused = case in ("unknown", "old")
    enough = answer.exists if refused else lambda: bool(ticker.tools.asked and (ticker.tools.asked["there"] or ticker.tools.asked["found"]))
    read_until(direct, direct.read_meshcore, talk, ticker, enough,
               lambda: post(tmp_path, "meshcore", tool="trace" if target else "around", station=ticker.tools.ids.get(target), near=case == "near"))
    if refused:
        assert told(tmp_path, "meshcore")["sent"] is False and ticker.tools.asked is None and not ticker.tools.times
        assert len(sent) == (case == "old")
        return
    (body,) = sent
    asked = ended(ticker, tmp_path)
    if case == "client":
        assert body[9:] == b"\x00\xa1\xb2\xa1"  # to the last repeater and back
        assert (asked["ends"], asked["there"], asked["back"]) == (True, [["Hill", 9], ["Quarry", 8]], [["Hill", 7], ["Example node", 6]])
    elif case == "advert":
        assert body[9:] == b"\x00\xa1\xb2\xa1" and asked["there"][-1] == ["Quarry", 8] and not asked["ends"]
    elif case == "near":
        assert body[9:] == b"\x00\xa1" and [row[1] for row in ticker.tools.samples[HILL]] == [8]
        assert (asked["there"], asked["back"]) == ([["Hill", 9]], [["Example node", 8]])
    else:
        assert body[1] & 0xF0 == 0x80 and asked["found"] == [["Hill", "repeater", 6.5, -3]]


def test_the_experimental_features_are_off_and_only_for_a_radio(admin):
    assert admin.experimental() is None
    with pytest.raises(admin.Problem):
        admin.experimental_set(True)
    (admin.ETC / "radio.json").write_text('{"device": "usb-Example"}')
    assert admin.experimental() == {"acars": False}
    for wrong in (1, "yes", None):
        with pytest.raises(admin.Problem):
            admin.experimental_set(wrong)
    assert admin.experimental_set(True)["experimental"] == {"acars": True} and admin.experimental() == {"acars": True}
    assert admin.experimental_set(False)["experimental"] == {"acars": False}
