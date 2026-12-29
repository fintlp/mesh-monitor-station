import json
import os
import pty
import socket
import struct
import subprocess
import sys
import threading
import time
import tty
from pathlib import Path
from types import SimpleNamespace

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


def test_packets_per_hour_and_the_latest_stations(direct):
    load, heard, now = direct.Load(), direct.Heard(), time.time()
    load.add(1000, 0)
    load.add(1050, 1800)
    assert load.per_hour() == 100
    for i in range(30):
        heard.add(str(i), now - i * 60, f"Station {i}" + "x" * 50, 5, 1)
    heard.add("old", now - 48 * HOUR, "Old")
    heard.add("nameless", now)
    heard.count(HOUR)
    latest = heard.latest()
    assert len(latest) == 20 and latest[0]["name"].startswith("Station 0x") and len(latest[0]["name"]) == 32
    assert "old" not in heard.about


def test_history_reads_the_lines_of_earlier_versions(direct, tmp_path):
    file, base = tmp_path / "h.jsonl", 1_800_000_000 // HOUR * HOUR
    file.write_text(json.dumps([base, -100, 3, 9]) + "\n")
    history = direct.History(file)
    history.add(base + HOUR, -101, 4, 9, 11.2, 250, 4.12)
    view = direct.History(file).view(base + HOUR)
    assert [row[1:] for row in view["hours"]] == [[-100, 3, None, None, None], [-101, 4, 11.2, 250, 4.12]]
    assert view["days"][-1][3:] == [11.2, 250, 4.12]


def test_meshtastic_packets(direct):
    assert direct.packets_meshtastic({}) is None
    found = direct.packets_meshtastic({"numPacketsRx": 90, "numPacketsRxBad": 4, "uptimeSeconds": 5})
    assert found == {"received": 90, "sent": 0, "damaged": 4, "repeated": 0, "doubled": 0, "dropped": 0}


def test_history_keeps_one_line_per_hour(direct, tmp_path):
    file, base = tmp_path / "h.jsonl", 1_800_000_000 // HOUR * HOUR
    history = direct.History(file)
    for hour in range(30):
        history.add(base + hour * HOUR + 5, -100 + hour % 2, hour, 50)
        history.add(base + hour * HOUR + 900, 0, 0, 0)
    file.write_text(file.read_text() + "broken\n[1]\n")
    view = direct.History(file).view(base + 29 * HOUR + 10)
    assert len(view["hours"]) == 24
    assert view["hours"][-1][1:3] == [-99, 29]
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


def fill(direct, monkeypatch):
    """A card that can be full. Files can be begun, but not finished."""
    card, real = SimpleNamespace(full=True), direct.os.replace

    def replace(*names):
        if card.full:
            raise OSError(28, "No space left on device")
        real(*names)
    monkeypatch.setattr(direct.os, "replace", replace)
    return card


def test_a_full_card_does_not_stop_the_reading(direct, tmp_path, monkeypatch, capsys):
    card, waits, seen = fill(direct, monkeypatch), [], []
    station = direct.Station(tmp_path, tmp_path / "data.json")
    values = {"noiseDbm": -100, "channelPercent": 1, "battery": None}

    def read(host, port, heard, publish, stopped, ticker):
        publish(values)  # the reader goes on after this
        seen.append(len(seen))
        if len(seen) == 3:
            card.full = False
            publish(values)
            raise Stop
        raise ConnectionError("no")

    with pytest.raises(Stop):
        station.watch("meshcore", "192.0.2.30", 5000, read, waits.append)
    assert len(seen) == 3 and len(waits) == 2
    (network,) = json.loads((tmp_path / "direct.json").read_text())["networks"]
    assert network["link"]["connected"] is True and len((tmp_path / "history-meshcore.jsonl").read_text().splitlines()) == 1
    assert list(tmp_path.glob(".direct-*")) == [] and capsys.readouterr().err.count("No space left") == 1


def test_what_did_not_fit_is_written_later(direct, tmp_path, monkeypatch):
    card = fill(direct, monkeypatch)
    station = direct.Station(tmp_path, tmp_path / "data.json")
    station.save("meshcore", {"heard1h": 7})
    assert not (tmp_path / "direct.json").exists()
    card.full = False
    station.keep()
    assert json.loads((tmp_path / "direct.json").read_text())["networks"][0]["heard1h"] == 7


def test_a_start_with_a_full_card(direct, tmp_path, monkeypatch):
    fill(direct, monkeypatch)
    (tmp_path / ".direct-old").write_text("cut off")
    monkeypatch.setattr(direct, "quiet_libraries", lambda: None)
    monkeypatch.setattr(direct.sys, "argv", ["direct.py", "--folder", str(tmp_path), "--sources", str(tmp_path / "none.json")])
    monkeypatch.delenv("RUNTIME_DIRECTORY", raising=False)
    rounds = []

    def sleep(seconds):
        rounds.append(seconds)
        if len(rounds) == 3:
            raise Stop
    monkeypatch.setattr(direct.time, "sleep", sleep)
    with pytest.raises(Stop):
        direct.main()
    assert list(tmp_path.iterdir()) == []


def usb_node(direct, folder, there, until, monkeypatch, takes=0):
    """Let the station read a USB node that never answers. there(second) says whether it is plugged in. Gives the seconds of the tries."""
    device, clock, tries = folder / "node", [0], []

    def pass_time(seconds):
        for _ in range(seconds):
            clock[0] += 1
            device.touch() if there(clock[0]) else device.unlink(missing_ok=True)
        if clock[0] >= until:
            raise Stop

    def read(*_):
        tries.append(clock[0])
        pass_time(takes)
        raise ConnectionError("no")

    monkeypatch.setattr(direct.time, "time", lambda: 1_800_000_000 + clock[0])
    if there(0):
        device.touch()
    with pytest.raises(Stop):
        direct.Station(folder, folder / "data.json").watch("meshtastic", str(device), None, read, pass_time)
    return tries


def test_a_usb_node_is_read_as_soon_as_it_is_plugged_in(direct, tmp_path, monkeypatch):
    (first, *_) = usb_node(direct, tmp_path, lambda now: now >= 1501, 1520, monkeypatch)
    assert 1501 <= first <= 1506


def test_a_usb_node_that_is_missing_is_named_and_not_opened(direct, tmp_path, monkeypatch):
    assert usb_node(direct, tmp_path, lambda now: False, 2000, monkeypatch) == []
    (network,) = json.loads((tmp_path / "direct.json").read_text())["networks"]
    assert (network["error"], network["link"]) == ("the node is not plugged in", {"connected": False})


def test_a_usb_node_that_does_not_answer_is_tried_more_and_more_slowly(direct, tmp_path, monkeypatch):
    assert usb_node(direct, tmp_path, lambda now: True, 1200, monkeypatch) == [0, 30, 90, 210, 510, 1110]


def test_plugging_in_again_ends_a_long_pause(direct, tmp_path, monkeypatch):
    tries = usb_node(direct, tmp_path, lambda now: not 600 <= now < 640, 660, monkeypatch)
    assert tries[:5] == [0, 30, 90, 210, 510]
    assert len(tries) == 6 and 640 <= tries[5] <= 645


def test_a_node_that_restarts_when_it_is_opened_is_not_opened_at_once_again(direct, tmp_path, monkeypatch):
    opened = []

    def there(now):
        return not any(second < now <= second + 4 for second in opened)

    real = direct.Station.watch

    def watch(self, mesh, host, port, read, sleep):
        def noted(*args):
            opened.append(direct.time.time() - 1_800_000_000)
            read(*args)

        real(self, mesh, host, port, noted, sleep)

    monkeypatch.setattr(direct.Station, "watch", watch)
    tries = usb_node(direct, tmp_path, there, 1200, monkeypatch, takes=1)
    assert len(tries) == 6 and all(later - earlier >= 30 for earlier, later in zip(tries, tries[1:], strict=False))


def test_a_usb_node_that_was_pulled_out_comes_back_at_once(direct, tmp_path, monkeypatch):
    # Connected for ten minutes, then away for six seconds.
    tries = usb_node(direct, tmp_path, lambda now: not 600 <= now < 606, 615, monkeypatch, takes=600)
    assert len(tries) == 2 and 606 <= tries[1] <= 611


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


def ticker_for(direct, folder, mesh, *chosen):
    choice = folder / "choice.json"
    choice.write_text(json.dumps({mesh: chosen}))
    return direct.Ticker(mesh, folder, choice)


def read_once(direct, reader, talk, over, ticker, enough=lambda: True):
    """Runs the real library against a pretend node and returns the first reading."""
    heard, found = direct.Heard(), []
    limit = time.time() + 8
    where = (serial_port(talk), None) if over == "usb" else ("127.0.0.1", serve(talk))
    reader(*where, heard, found.append, lambda: bool(found) and (enough() or time.time() > limit), ticker)
    return heard, found[0]


def test_packets_by_kind_forget_after_a_day(direct):
    kinds, start = direct.Kinds(), 1_800_000_000
    assert kinds.view(start) is None
    kinds.add("text", start)
    kinds.add("telemetry", start + 5 * HOUR)
    kinds.add("telemetry", start + 6 * HOUR)
    assert kinds.view(start + 6 * HOUR) == {"sinceS": 6 * HOUR, "counts": {"text": 1, "telemetry": 2}}
    assert kinds.view(start + 26 * HOUR) == {"sinceS": 24 * HOUR, "counts": {"telemetry": 2}}
    assert kinds.view(start + 60 * HOUR) is None


@pytest.mark.parametrize("shown", [True, False])
@pytest.mark.parametrize("over", ["network", "usb"])
def test_meshcore_library_against_a_pretend_node(direct, over, shown, tmp_path):
    pytest.importorskip("meshcore")
    commands = []
    sent = struct.pack("<I", int(time.time()) - 50)
    queue = [bytes([16, 20, 0, 0]) + b"D" * 6 + bytes([255, 0]) + sent + b"a secret for you",  # a direct message
             bytes([17, 20, 0, 0, 0, 0, 0]) + sent + b"Hill: Good\x07 morning", bytes([17, 20, 0, 0, 1, 0, 0]) + sent + b"Hill: family only"]
    channels = [(b"Public", bytes.fromhex("8b3387e9c5cdea6ac9e5edbaa115cd72")), (b"Family", b"S" * 16), (b"", bytes(16))]

    def talk(peer):
        stream = peer.makefile("rb")

        def send(data):
            peer.sendall(b"\x3e" + struct.pack("<H", len(data)) + data)

        while head := stream.read(3):
            body = stream.read(struct.unpack("<H", head[1:])[0])
            commands.append(body[0])
            if body[0] == 0x01:  # app start: self info
                send(bytes([5, 1, 22, 22]) + b"K" * 32 + struct.pack("<ii", 51477900, -1500) + bytes(4) + struct.pack("<II", 869618, 62500) + bytes([8, 8]) + b"Node")
            elif body[0] == 0x16:
                send(bytes([13, 3, 50, 3]) + bytes(4) + b"1 Dec 2026".ljust(12, b"\0") + b"Example board".ljust(40, b"\0") + b"v1.19.0".ljust(20, b"\0"))
            elif body[0] == 0x38:
                send({0: struct.pack("<BBHIHB", 24, 0, 4120, 90000, 0, 2), 1: struct.pack("<BBhbbII", 24, 1, -112, -80, 20, 100, 900),
                      2: struct.pack("<BB7I", 24, 2, 500, 40, 30, 10, 450, 50, 7)}[body[1]])
            elif body[0] == 0x14:
                send(struct.pack("<BH", 12, 4120))
            elif body[0] == 0x28:
                send(b"\x15gps:1,gps_interval:1")
            elif body[0] == 0x27:  # voltage, then the GPS: 0.0001 degrees and cm
                send(bytes([0x8B, 0]) + b"K" * 6 + bytes([1, 116, 1, 156, 1, 136]) + b"".join(n.to_bytes(3, "big", signed=True) for n in (514779, -15, 4610)))
            elif body[0] == 0x1F:
                name, secret = channels[body[1]]
                send(bytes([18, body[1]]) + name.ljust(32, b"\0") + secret)
            elif body[0] == 0x0A:
                send(queue.pop(0) if queue else b"\x0a")
            elif body[0] == 0x04:
                for header in (0x11, 0x15, 0x15, 0x3D):  # an advert, a text heard twice and something new, each sent to everybody
                    send(bytes([0x88, 20, 200, header, 0]) + b"A" * 12)
                now = int(time.time())
                send(struct.pack("<BI", 2, 1))
                send(b"\x03" + b"C" * 32 + bytes([2, 0, 0]) + bytes(64) + b"Hill".ljust(32, b"\0") + struct.pack("<IiiI", now - 60, 51577900, -1500, now))
                send(struct.pack("<BI", 4, now))

    ticker = ticker_for(direct, tmp_path, "meshcore", *["0:Public:public"] * shown)
    heard, values = read_once(direct, direct.read_meshcore, talk, over, ticker, lambda: ticker.messages or not shown)
    assert heard.kinds.view(time.time())["counts"] == {"name": 1, "text": 2, "other": 1}
    assert values == {
        "noiseDbm": -112, "channelPercent": None, "ownPercent": None, "battery": {"volts": 4.12}, "packets1h": None,
        "packets": {"received": 500, "sent": 40, "damaged": 7, "flood": 450, "direct": 50},
        "node": {"name": "Node", "model": "Example board", "firmware": "v1.19.0", "uptimeS": 90000, "queue": 2, "frequencyMhz": 869.618, "bandwidthKhz": 62.5,
                 "spreadingFactor": 8, "codingRate": 8, "powerDbm": 22, "lastRssi": -80, "lastSnr": 5.0}}
    assert heard.count(HOUR) == 1
    (station,) = heard.latest()
    assert (station["name"], station["hops"]) == ("Hill", 0)
    ((name, _, *more),) = heard.everybody
    assert (name, more) == ("Hill", [0, "repeater", None, None])
    ((name, spot, _, *more),) = heard.spots
    assert (heard.home, name, spot, more) == ((51.4779, -0.0015), "Hill", (51.5779, -0.0015), [0, 0])
    told = json.loads((tmp_path / "ticker-meshcore.json").read_text())
    assert told["channels"] == [{"id": "0:Public:public", "name": "Public", "public": True}, {"id": "1:Family:private", "name": "Family", "public": False}]
    assert [(m["name"], m["text"]) for m in told["messages"]] == [("Hill", "Good morning")] * shown
    assert direct.told_gps(heard.gps, 0) == {**dict.fromkeys(("speed", "course", "spread", "used", "blurKm", "ageS")), "state": "on", "height": 46.1, "stored": False, "lat": 51.4779, "lon": -0.0015}
    questions = {0x01, 0x16, 0x38, 0x14, 0x04, 0x1F, 0x27, 0x28}  # nothing that sends or changes
    assert set(commands) == questions | ({0x0A} if shown else set())  # taking the messages only when a channel is on
    assert len(queue) == (0 if shown else 3)


@pytest.mark.parametrize("over", ["network", "usb"])
def test_meshtastic_library_against_a_pretend_node(direct, over, tmp_path):
    pytest.importorskip("meshtastic")
    from meshtastic.protobuf import channel_pb2, config_pb2, mesh_pb2, telemetry_pb2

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
                own = telemetry_pb2.DeviceMetrics(battery_level=101, channel_utilization=11.24, air_util_tx=0.51, uptime_seconds=7200)
                send(node_info=mesh_pb2.NodeInfo(num=1, user=mesh_pb2.User(id="!00000001", long_name="My node", hw_model="HELTEC_V4", role="ROUTER"),
                                                last_heard=now, device_metrics=own,
                                                position=mesh_pb2.Position(latitude_i=514779000, longitude_i=-15000)))
                lora = config_pb2.Config.LoRaConfig(use_preset=True, region="EU_868", hop_limit=3)
                send(config=config_pb2.Config(lora=lora))
                send(config=config_pb2.Config(position=config_pb2.Config.PositionConfig(gps_mode="ENABLED")))
                send(node_info=mesh_pb2.NodeInfo(num=2, user=mesh_pb2.User(id="!00000002", long_name="Bad\n\x1bname"), last_heard=now - 30, snr=6.5, hops_away=2,
                                                position=mesh_pb2.Position(latitude_i=515007290, longitude_i=-1246250, precision_bits=13)))
                send(node_info=mesh_pb2.NodeInfo(num=3, user=mesh_pb2.User(id="!00000003"), last_heard=now - 30, via_mqtt=True))
                for index, role, name, psk in ((0, "PRIMARY", "", b"\1"), (1, "SECONDARY", "Family", b"S" * 32), (2, "DISABLED", "", b"")):
                    send(channel=channel_pb2.Channel(index=index, role=role, settings=channel_pb2.ChannelSettings(name=name, psk=psk)))
                send(config_complete_id=message.want_config_id)
                time.sleep(0.5)  # the reader starts to listen after the settings
                telemetry = mesh_pb2.Data(portnum="TELEMETRY_APP", payload=telemetry_pb2.Telemetry(time=now, device_metrics=own).SerializeToString())
                weather = telemetry_pb2.EnvironmentMetrics(temperature=-3.26, relative_humidity=81.4)
                weather = mesh_pb2.Data(portnum="TELEMETRY_APP", payload=telemetry_pb2.Telemetry(time=now, environment_metrics=weather).SerializeToString())
                place = {"latitude_i": 514779000, "longitude_i": -15000, "altitude": 46}
                for sender, more in ((1, {**place, "PDOP": 140, "ground_speed": 54, "ground_track": 22_500_000, "sats_in_view": 11, "precision_bits": 32}), (2, {**place, "latitude_i": 1})):
                    data = mesh_pb2.Data(portnum="POSITION_APP", payload=mesh_pb2.Position(**more).SerializeToString())
                    send(packet=mesh_pb2.MeshPacket(**{"from": sender}, to=0xFFFFFFFF, id=7, rx_time=now, decoded=data))
                for sender, more in ((2, {"decoded": weather}), (2, {"decoded": telemetry}), (1, {"decoded": telemetry}), (2, {"decoded": telemetry, "via_mqtt": True}), (2, {"encrypted": b"SECRET"})):
                    send(packet=mesh_pb2.MeshPacket(**{"from": sender}, to=0xFFFFFFFF, id=8, rx_time=now, **more))
                for to, channel, text, emoji in ((1, 0, "a secret for you", 0), (0xFFFFFFFF, 1, "family only", 0), (0xFFFFFFFF, 0, "\U0001f44d", 1), (0xFFFFFFFF, 0, "Good\nmorning", 0)):
                    data = mesh_pb2.Data(portnum="TEXT_MESSAGE_APP", payload=text.encode(), emoji=emoji)
                    send(packet=mesh_pb2.MeshPacket(**{"from": 2}, to=to, channel=channel, id=9, rx_time=now, decoded=data))

    ticker = ticker_for(direct, tmp_path, "meshtastic", "0:LongFast:public")
    heard, values = read_once(direct, direct.read_meshtastic, talk, over, ticker, lambda: ticker.messages)
    told = json.loads((tmp_path / "ticker-meshtastic.json").read_text())
    assert told["channels"] == [{"id": "0:LongFast:public", "name": "LongFast", "public": True}, {"id": "1:Family:private", "name": "Family", "public": False}]
    assert [(m["name"], m["text"]) for m in told["messages"]] == [("Bad name", "Good morning")]
    assert heard.kinds.view(time.time())["counts"] == {"position": 1, "telemetry": 2, "hidden": 1, "text": 4}  # not its own one, nor the one from the internet
    assert values == {
        "noiseDbm": None, "channelPercent": 11.2, "ownPercent": 0.5, "battery": {"usb": True}, "packets": None, "packets1h": None,
        "node": {"name": "My node", "model": "HELTEC V4", "role": "Router", "firmware": "2.7.26", "uptimeS": 7200, "region": "EU 868", "preset": "Long fast", "hopLimit": 3}}
    told = direct.told_gps(heard.gps, time.time())
    assert told.pop("ageS") <= 10
    assert told == {"state": "on", "height": 46, "speed": 54, "course": 225, "spread": 1.4, "used": 11, "blurKm": 0, "stored": False, "lat": 51.4779, "lon": -0.0015}
    ((name, _, *more),) = heard.weather.values()
    assert (name, more) == ("Bad name", [-3.3, 81.4, None])
    assert heard.count(HOUR) == 1
    (station,) = heard.latest()
    assert (station["name"], station["snr"], station["hops"]) == ("Bad name", 6.5, 2)
    assert [(name, more) for name, _, *more in heard.everybody] == [("Bad name", [2, "client", None, None]), ("", ["MQTT", "client", None, None])]
    assert heard.home == pytest.approx((51.4779, -0.0015))
    assert [(name, spot and pytest.approx(spot), hops, rough and round(rough, 1)) for name, spot, _, hops, rough in heard.spots] == [("Bad name", (51.500729, -0.124625), 2, 2.9), ("", None, "MQTT", None)]
    assert "packet" not in received


def test_a_silent_usb_node_is_named_and_released(direct):
    pytest.importorskip("meshcore")
    device = serial_port(lambda peer: None)
    with pytest.raises(ConnectionError, match="does not answer"):
        direct.read_meshcore(device, None, direct.Heard(), pytest.fail, lambda: False, None)
    assert not [f for f in os.listdir("/proc/self/fd") if os.path.exists(f"/proc/self/fd/{f}") and os.readlink(f"/proc/self/fd/{f}") == device][1:]


@pytest.mark.parametrize("mesh", ["meshtastic", "meshcore"])
def test_a_refused_connection_is_named(direct, tmp_path, mesh):
    pytest.importorskip(mesh)
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]

    def sleep(_):
        raise Stop

    with pytest.raises(Stop):
        direct.Station(tmp_path, tmp_path / "data.json").watch(mesh, "127.0.0.1", port, sleep=sleep)
    (network,) = json.loads((tmp_path / "direct.json").read_text())["networks"]
    assert "refuses the network connection" in network["error"]


def test_what_the_libraries_print_goes_nowhere(direct, monkeypatch, capsys):
    monkeypatch.setattr(direct.sys, "stdout", direct.sys.stdout)
    direct.quiet_libraries()
    print("a whole packet")
    direct.sys.stdout.close()
    assert capsys.readouterr().out == ""


def test_too_much_memory_is_a_message_and_not_a_full_computer(tmp_path):
    code = "import importlib.util, sys, pathlib; s = importlib.util.spec_from_file_location('d', sys.argv[1]); d = importlib.util.module_from_spec(s); s.loader.exec_module(d)\n" \
           "d.part = lambda name: type('P', (), {'SOURCE': '', 'cut': lambda *_: bytearray(400 * 1024 * 1024)}); print(d.cut_streets(pathlib.Path('.')))"
    done = subprocess.run([sys.executable, "-I", "-c", code, Path(__file__).parent.parent / "station/direct.py"], input='{"id": "a", "lat": 1, "lon": 1}', capture_output=True, text=True)
    assert "too large for this computer" in done.stdout, done.stderr
