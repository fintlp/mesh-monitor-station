import json
import os
import pty
import socket
import struct
import threading
import time
import tty

import pytest

HOUR = 3600


def test_heard_ignores_wrong_clocks(direct):
    heard, now = direct.Heard(), time.time()
    heard.add("a", now - 10)
    heard.add("b", now - 2 * HOUR)
    heard.add("ahead", now + HOUR)
    heard.add("old", now - 48 * HOUR)
    heard.add(None, now)
    heard.add("none", None)
    assert (heard.count(HOUR), heard.count(24 * HOUR)) == (1, 2)


def test_load_needs_time_and_survives_a_restart(direct):
    load = direct.Load()
    load.add(100, 0)
    assert load.percent() is None
    load.add(130, 600)
    assert load.percent() == 5.0
    load.add(3, 660)
    assert load.percent() is None


def test_history_keeps_one_line_per_hour(direct, tmp_path):
    file, base = tmp_path / "h.jsonl", 1_800_000_000 // HOUR * HOUR
    history = direct.History(file)
    for hour in range(30):
        history.add(base + hour * HOUR + 5, -100 + hour % 2, hour, 50)
        history.add(base + hour * HOUR + 900, 0, 0, 0)
    file.write_text(file.read_text() + "broken\n[1]\n")
    view = direct.History(file).view(base + 29 * HOUR + 10)
    assert len(view["hours"]) == 24
    assert view["hours"][-1][1:] == [-99, 29]
    assert all(day[2] == 50 for day in view["days"])


class Stop(BaseException):
    pass


def test_waits_get_longer_and_name_the_likely_cause(direct, tmp_path):
    station, waits = direct.Station(tmp_path, tmp_path / "data.json"), []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 7:
            raise Stop

    def read(*_):
        raise ConnectionError("no")

    with pytest.raises(Stop):
        station.watch("meshcore", "192.0.2.30", 5000, read, sleep)
    assert waits == [30, 60, 120, 300, 600, 600, 600]
    (network,) = json.loads((tmp_path / "direct.json").read_text())["networks"]
    assert "another program" in network["error"]
    assert network["link"] == {"connected": False}


def test_never_connects_to_a_mesh_that_openclaw_uses(direct, tmp_path):
    (tmp_path / "data.json").write_text(json.dumps({"networks": [{"id": "meshcore"}]}))
    station = direct.Station(tmp_path, tmp_path / "data.json")

    def sleep(_):
        raise Stop

    with pytest.raises(Stop):
        station.watch("meshcore", "192.0.2.30", 5000, lambda *_: pytest.fail("connected"), sleep)


def serve(talk):
    listener = socket.create_server(("127.0.0.1", 0))

    def loop():
        peer, _ = listener.accept()
        with peer:
            talk(peer)

    threading.Thread(target=loop, daemon=True).start()
    return listener.getsockname()[1]


def serial_port(talk):
    ours, theirs = pty.openpty()
    tty.setraw(theirs)

    class Peer:
        def makefile(self, _):
            return os.fdopen(os.dup(ours), "rb", buffering=0)

        def sendall(self, data):
            os.write(ours, data)

    threading.Thread(target=talk, args=(Peer(),), daemon=True).start()
    return os.ttyname(theirs)


def read_once(direct, reader, talk, over):
    """Runs the real library against a pretend node and returns the first reading."""
    heard, found = direct.Heard(), []
    where = (serial_port(talk), None) if over == "usb" else ("127.0.0.1", serve(talk))
    reader(*where, heard, found.append, lambda: bool(found))
    return heard, found[0]


@pytest.mark.parametrize("over", ["network", "usb"])
def test_meshcore_library_against_a_pretend_node(direct, over):
    pytest.importorskip("meshcore")
    commands = []

    def talk(peer):
        stream = peer.makefile("rb")

        def send(data):
            peer.sendall(b"\x3e" + struct.pack("<H", len(data)) + data)

        while head := stream.read(3):
            body = stream.read(struct.unpack("<H", head[1:])[0])
            commands.append(body[0])
            if body[0] == 0x01:  # app start: self info
                send(bytes([5, 1, 22, 22]) + b"K" * 32 + struct.pack("<ii", 0, 0) + bytes(4) + struct.pack("<II", 869618, 62500) + bytes([8, 8]) + b"Node")
            elif body[0] == 0x38:
                send(struct.pack("<BBhbbII", 24, 1, -112, -80, 20, 100, 900))
            elif body[0] == 0x14:
                send(struct.pack("<BH", 12, 4120))
            elif body[0] == 0x04:
                now = int(time.time())
                send(struct.pack("<BI", 2, 1))
                send(b"\x03" + b"C" * 32 + bytes([2, 0, 0]) + bytes(64) + b"Hill".ljust(32, b"\0") + struct.pack("<IiiI", now - 60, 0, 0, now))
                send(struct.pack("<BI", 4, now))

    heard, values = read_once(direct, direct.read_meshcore, talk, over)
    assert values == {"noiseDbm": -112, "channelPercent": None, "ownPercent": None, "battery": {"volts": 4.12}}
    assert heard.count(HOUR) == 1
    assert set(commands) <= {0x01, 0x16, 0x38, 0x14, 0x04}  # only questions, nothing that sends or changes


@pytest.mark.parametrize("over", ["network", "usb"])
def test_meshtastic_library_against_a_pretend_node(direct, over):
    pytest.importorskip("meshtastic")
    from meshtastic.protobuf import mesh_pb2, telemetry_pb2

    received = []

    def talk(peer):
        stream = peer.makefile("rb")

        def send(**fields):
            data = mesh_pb2.FromRadio(**fields).SerializeToString()
            peer.sendall(b"\x94\xc3" + struct.pack(">H", len(data)) + data)

        while byte := stream.read(1):
            if byte != b"\x94" or stream.read(1) != b"\xc3":
                continue
            message = mesh_pb2.ToRadio.FromString(stream.read(struct.unpack(">H", stream.read(2))[0]))
            received.append(message.WhichOneof("payload_variant"))
            if message.want_config_id:
                now = int(time.time())
                send(my_info=mesh_pb2.MyNodeInfo(my_node_num=1))
                send(metadata=mesh_pb2.DeviceMetadata(firmware_version="2.7.26"))
                own = telemetry_pb2.DeviceMetrics(battery_level=101, channel_utilization=11.24, air_util_tx=0.51)
                send(node_info=mesh_pb2.NodeInfo(num=1, user=mesh_pb2.User(id="!00000001"), last_heard=now, device_metrics=own))
                send(node_info=mesh_pb2.NodeInfo(num=2, user=mesh_pb2.User(id="!00000002"), last_heard=now - 30))
                send(node_info=mesh_pb2.NodeInfo(num=3, user=mesh_pb2.User(id="!00000003"), last_heard=now - 30, via_mqtt=True))
                send(config_complete_id=message.want_config_id)

    heard, values = read_once(direct, direct.read_meshtastic, talk, over)
    assert values == {"noiseDbm": None, "channelPercent": 11.2, "ownPercent": 0.5, "battery": {"usb": True}}
    assert heard.count(HOUR) == 1
    assert "packet" not in received


def test_a_silent_usb_node_is_named_and_released(direct):
    pytest.importorskip("meshcore")
    device = serial_port(lambda peer: None)
    with pytest.raises(ConnectionError, match="does not answer"):
        direct.read_meshcore(device, None, direct.Heard(), pytest.fail, lambda: False)
    assert not [f for f in os.listdir("/proc/self/fd") if os.path.exists(f"/proc/self/fd/{f}") and os.readlink(f"/proc/self/fd/{f}") == device][1:]
