import hashlib
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import pytest
from conftest import ROOT, load

MARKER = b"/libdeps/heltec-v4/"
SERIAL = "aabbcc001122"
LINK = "usb-Espressif_USB_JTAG_serial_debug_unit_AA:BB:CC:00:11:22-if00"
SIZE = 0x40000


def program(text=MARKER, size=5000, chip=9):
    return b"\xe9" + b"\0" * 11 + chip.to_bytes(2, "little") + b"\0" * 2 + text + b"\1" * size


PROGRAM = program()


def record(seq, state=0xFFFFFFFF):
    return (seq.to_bytes(4, "little") + b"\xff" * 20 + state.to_bytes(4, "little") + b"\0" * 4).ljust(0x1000, b"\xff")


def memory(app0=PROGRAM, app1=b"", otadata=b"\xff" * 0x2000, first=0x10000, factory=False):
    """A small chip with the layout of the real ones."""
    table = [(1, 2, 0x9000, 0x5000), (1, 0, 0xE000, 0x2000), (0, 0x10, first, 0x10000), (0, 0x11, 0x20000, 0x10000)]
    if factory:
        table.append((0, 0, 0x30000, 0x1000))
    entries = b"".join(b"\xaa\x50" + bytes([k, s]) + a.to_bytes(4, "little") + n.to_bytes(4, "little") + b"x" * 20 for k, s, a, n in table)
    data = bytearray(b"\xff" * SIZE)
    for at, part in ((0x8000, entries), (0xE000, otadata), (0x10000, app0), (0x20000, app1)):
        data[at:at + len(part)] = part
    return bytes(data)


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def rig(tmp_path, monkeypatch):
    module = load("station/flash.py", "station_flash")
    usb = tmp_path / "usb"
    usb.mkdir()
    (tmp_path / "ttyACM0").touch()
    (usb / LINK).symlink_to(tmp_path / "ttyACM0")
    new = program(MARKER + b"new")
    entry = {"id": "new", "mesh": "meshtastic", "name": "New", "version": "2.0", "tag": "v2", "asset": "a.bin", "marker": MARKER.decode(),
             "answersOnUsb": True, "sha256": hashlib.sha256(new).hexdigest(), "assetSha256": hashlib.sha256(new).hexdigest()}
    (tmp_path / "firmware.json").write_text(json.dumps([entry, {**entry, "id": "silent", "answersOnUsb": False}, {**entry, "id": "core", "mesh": "meshcore"}]))
    for name, value in {"DATA": tmp_path, "SERIAL": usb, "FLASH_SIZE": SIZE, "FIRMWARE": tmp_path / "firmware.json",
                        "ESPTOOL": [sys.executable, str(Path(__file__).with_name("fake_esptool.py")), str(tmp_path)]}.items():
        monkeypatch.setattr(module, name, value)
    monkeypatch.setattr(module, "fetch", lambda entry, folder: new)
    clock = Clock()

    class Rig:
        fs, folder, image, answer = module, tmp_path, new, "2.0"
        nodes = {"test-1": {"mesh": "meshtastic", "serial": SERIAL, "allowed": True}}

        def run(self, action, *args, mode=""):
            (tmp_path / "mode").write_text(mode)
            job = module.Job(action, "test-1", self.nodes, sleep=clock.sleep, clock=clock, version=lambda mesh, port: self.answer)
            return module.work(job, action, args)

        def chip(self, data=None):
            if data is not None:
                (tmp_path / "flash.bin").write_bytes(data)
            return (tmp_path / "flash.bin").read_bytes()

        def state(self):
            return json.loads((tmp_path / "status.json").read_text())

        def backups(self):
            return sorted(p.name for p in (tmp_path / "backups").glob("*.bin"))

        def wrote(self):
            return "write-flash" in (tmp_path / "calls").read_text()

    rig = Rig()
    rig.chip(memory())
    return rig


def test_install_and_back(rig):
    before = rig.chip()
    assert rig.run("install", "new") == rig.fs.OK
    after = rig.chip()
    assert after[0x10000:0x10000 + len(rig.image)] == rig.image
    assert after[:0x10000] == before[:0x10000]  # boot loader, settings and layout stay
    assert "The node confirms it" in rig.state()["step"] and rig.state()["ok"] is True and not rig.state()["busy"]
    (backup,) = rig.backups()
    file = rig.folder / "backups" / backup
    assert file.read_bytes() == before and file.stat().st_mode & 0o077 == 0
    time.sleep(1.1)
    assert rig.run("restore", backup) == rig.fs.OK
    assert rig.chip() == before
    assert [b for b in rig.backups() if "before-restore" in b]


def test_a_program_in_the_second_slot(rig):
    """After an update over the air the second slot runs, so the new program must become the active one."""
    rig.chip(memory(app0=program(b"old stuff"), app1=program(), otadata=record(1) + record(2)))
    assert rig.run("install", "new") == rig.fs.OK
    assert rig.chip()[0xE000:0x10000] == b"\xff" * 0x2000


def test_slot_choice(rig):
    slot = rig.fs.running_slot
    assert slot(record(1) + record(2), 0, 2) == 1
    assert slot(record(3) + record(2), 0, 2) == 0
    assert slot(record(1) + record(2, state=3), 0, 2) == 0
    assert slot(b"\xff" * 0x2000, 0, 2) == 0


@pytest.mark.parametrize("chip", [
    memory(app0=program(b"/libdeps/heltec-v4-tft/")),
    memory(app0=program(), app1=program(b"another"), otadata=record(1) + record(2)),
    memory(first=0x20000), memory(factory=True), b"\xff" * SIZE,
], ids=["other-board", "marker-only-in-the-old-slot", "other-layout", "factory-slot", "empty"])
def test_wrong_board_or_layout_is_refused_after_the_backup(rig, chip):
    rig.chip(chip)
    assert rig.run("install", "new") == rig.fs.REFUSED
    assert not rig.wrote() and rig.chip() == chip
    assert rig.state()["step"].startswith("Nothing was changed")
    assert "--after hard-reset read-mac" in (rig.folder / "calls").read_text()  # the node runs again


@pytest.mark.parametrize(("mode", "answer", "silent"), [("write-fails", "2.0", False), ("", "1.0", False), ("", None, False)])
def test_a_bad_update_goes_back(rig, mode, answer, silent):
    before, rig.answer = rig.chip(), answer
    assert rig.run("install", "new", mode=mode) == rig.fs.WENT_BACK
    assert rig.chip() == before and rig.state()["ok"] is False
    assert "old firmware runs again" in rig.state()["step"]


def test_a_build_that_cannot_answer(rig):
    rig.answer = None
    assert rig.run("install", "silent") == rig.fs.OK
    assert "cannot tell its version" in rig.state()["step"]


def test_when_nothing_helps_the_screen_says_what_to_do(rig):
    assert rig.run("install", "new", mode="write-fails restore-fails") == rig.fs.NEEDS_HAND
    assert "hold PRG" in rig.state()["step"] and not rig.state()["busy"]


@pytest.mark.parametrize("mode", ["other-node", "read-fails"])
def test_no_write_without_identity_and_backup(rig, mode):
    assert rig.run("install", "new", mode=mode) in (rig.fs.REFUSED, rig.fs.FAILED)
    assert not rig.wrote() and not rig.backups()


def test_not_on_the_list_or_not_allowed(rig):
    rig.nodes = {"test-1": {**rig.nodes["test-1"], "allowed": False}}
    for action in ("install", "restore"):
        with pytest.raises(rig.fs.Refused, match="not allowed"):
            rig.run(action, "new")
    assert rig.run("backup") == rig.fs.OK
    rig.nodes = {}
    with pytest.raises(rig.fs.Refused, match="not on the list"):
        rig.run("backup")


def test_firmware_for_the_other_mesh_or_unknown(rig):
    for name in ("core", "../x", "nothing"):
        assert rig.run("install", name) == rig.fs.REFUSED
    assert not (rig.folder / "calls").exists()


def test_foreign_and_damaged_backups(rig):
    rig.run("backup")
    (name,) = rig.backups()
    folder = rig.folder / "backups"
    other = name.replace(SERIAL, "ffffffffffff")
    (folder / other).write_bytes((folder / name).read_bytes())
    for bad in (other, f"../backups/{name}", "x.bin", name.replace(".bin", ".sha256")):
        assert rig.run("restore", bad) == rig.fs.REFUSED
    (folder / name).write_bytes(b"\0" * SIZE)
    assert rig.run("restore", name) == rig.fs.REFUSED
    assert not rig.wrote()


def test_a_node_that_keeps_restarting(rig):
    job = rig.fs.Job("backup", "test-1", rig.nodes)
    clock, port = Clock(), rig.folder / "ttyACM0"

    def sleep(seconds):
        clock.sleep(seconds)
        if int(clock.now) % 10 == 0:
            port.unlink()
            time.sleep(0.01)
            port.touch()

    job.sleep, job.clock = sleep, clock
    assert not job.stays()
    job.sleep = clock.sleep
    assert job.stays()


# ---- firmware files

@pytest.fixture
def flash():
    return load("station/flash.py", "station_flash_files")


def entry_for(data, asset=None, **more):
    return {"mesh": "meshtastic", "tag": "v2", "asset": "a.zip", "marker": MARKER.decode(), "sha256": hashlib.sha256(data).hexdigest(),
            "assetSha256": hashlib.sha256(asset or data).hexdigest(), **more}


def test_fetch_from_a_zip_and_from_the_last_time(flash, tmp_path, monkeypatch):
    image, packed, asked = program(), io.BytesIO(), []
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("node.bin", image)

    def urlopen(request, timeout):
        asked.append(request.full_url)
        return io.BytesIO(packed.getvalue())

    monkeypatch.setattr(flash.urllib.request, "urlopen", urlopen)
    entry = entry_for(image, packed.getvalue(), member="node.bin")
    assert flash.fetch(entry, tmp_path) == image == flash.fetch(entry, tmp_path)
    assert asked == ["https://github.com/meshtastic/firmware/releases/download/v2/a.zip"]
    next(tmp_path.glob("*.bin")).write_bytes(b"changed on the card")
    assert flash.fetch(entry, tmp_path) == image and len(asked) == 2


@pytest.mark.parametrize(("data", "changes", "why"), [
    (program(), {"assetSha256": "0" * 64}, "checksum of the download"),
    (program(), {"sha256": "0" * 64}, "checksum of the firmware"),
    (program(chip=0), {}, "not an ESP32-S3"),
    (program(b"other"), {}, "not for this board"),
    (b"\xe9", {}, "not an ESP32-S3"),
])
def test_fetch_refuses(flash, tmp_path, monkeypatch, data, changes, why):
    monkeypatch.setattr(flash.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(data))
    with pytest.raises(flash.Refused, match=why):
        flash.fetch({**entry_for(data), **changes}, tmp_path)


def test_the_approved_list(flash):
    entries = json.loads((ROOT / "station/firmware.json").read_text())
    assert len({e["id"] for e in entries}) == len(entries)
    for e in entries:
        assert e["mesh"] in flash.REPOS
        assert re.fullmatch(r"[a-z0-9.-]{1,60}", e["id"])
        assert all(re.fullmatch(r"[0-9a-f]{64}", e[k]) for k in ("sha256", "assetSha256"))
        assert re.fullmatch(r"[A-Za-z0-9._-]+", e["tag"]) and re.fullmatch(r"[A-Za-z0-9._-]+", e["asset"])
        assert len(e["marker"]) >= 12 and isinstance(e["answersOnUsb"], bool) and e["version"] and e["name"] and e["board"]
        assert bool(e.get("member")) == e["asset"].endswith(".zip")
        assert e.get("member") or e["sha256"] == e["assetSha256"]


# ---- the settings side

@pytest.fixture
def station(admin, tmp_path, monkeypatch):
    usb, data = tmp_path / "by-id", tmp_path / "mesh-flash"
    usb.mkdir()
    (usb / LINK).touch()
    (data / "backups").mkdir(parents=True)
    (admin.OPT / "venv/bin").mkdir(parents=True)
    (admin.OPT / "venv/bin/esptool").touch()
    monkeypatch.setattr(admin, "SERIAL", usb)
    monkeypatch.setattr(admin, "FLASH", data)
    admin.save(admin.ETC / "flash.json", json.dumps({
        "test-1": {"mesh": "meshtastic", "serial": SERIAL, "allowed": True}, "test-2": {"mesh": "meshcore", "serial": "aabbcc003344", "allowed": False}}))
    return admin


def start(admin, **more):
    return admin.request(json.dumps({"action": "flash-start", "pin": "123456", **more}))


def test_info_lists_nodes_backups_and_firmware(station):
    names = [f"test-1-{SERIAL}-20261201-120000.bin", f"test-1-{SERIAL}-20261202-120000-before-restore.bin", "test-1-ffffffffffff-20261201-120000.bin", "x.bin"]
    for name in names:
        (station.FLASH / "backups" / name).touch()
    info = station.flash_info()
    assert info["nodes"][0] == {"name": "test-1", "mesh": "meshtastic", "allowed": True, "usb": True, "backups": [names[1], names[0]]}
    assert info["nodes"][1]["usb"] is False
    assert SERIAL not in json.dumps([{k: v for k, v in n.items() if k != "backups"} for n in info["nodes"]])
    (station.OPT / "venv/bin/esptool").unlink()
    assert station.flash_info() is None


def test_start_checks_everything_first(station):
    firmware = next(f["id"] for f in station.flash_info()["firmware"] if f["mesh"] == "meshtastic")
    foreign = next(f["id"] for f in station.flash_info()["firmware"] if f["mesh"] == "meshcore")
    for bad in ({"task": "install", "node": "gateway", "item": firmware}, {"task": "install", "node": "test-1", "item": foreign},
                {"task": "install", "node": "test-1"}, {"task": "restore", "node": "test-1", "item": "../x"}, {"task": "version", "node": "test-1"},
                {"task": "backup", "node": "test-2"}, {"task": ["x"], "node": ["test-1"]}):
        with pytest.raises((station.Problem, TypeError)):
            start(station, **bad)
    with pytest.raises(station.Problem, match="Unknown action"):
        station.request(json.dumps({"action": "flash", "pin": "123456"}))
    assert station.commands == []
    (station.SERIAL / "usb-Maker_AA:BB:CC:00:33:44-if00").touch()
    with pytest.raises(station.Problem, match="not allowed"):
        start(station, task="install", node="test-2", item=foreign)
    start(station, task="install", node="test-1", item=firmware)
    assert station.commands[-1][-5:] == ("job", "flash", "install", "test-1", firmware)


@pytest.mark.parametrize(("status", "ok", "text"), [
    ({"ok": True, "step": "Done"}, True, "Done"), ({"ok": False, "step": "Bad"}, False, "Bad"), (None, False, "The job did not start")])
def test_job_stops_the_reader_and_reports(station, monkeypatch, status, ok, text):
    def run(*cmd, **_):
        station.commands.append(cmd)
        if cmd[0] == "systemd-run" and status:
            (station.FLASH / "status.json").write_text(json.dumps(status))
        return ""

    monkeypatch.setattr(station, "run", run)
    (station.FLASH / "status.json").write_text('{"ok": true, "step": "from the last time"}')
    station.run_job("flash", "backup", "test-1")
    assert [c[:2] for c in station.commands] == [("systemctl", "stop"), ("systemd-run", "--unit=mesh-station-flash"), ("systemctl", "start")]
    assert "--property=User=mesh-flash" in station.commands[1]
    state = json.loads((station.STATE / "job.json").read_text())
    assert (state["ok"], state["message"]) == (ok, text)


def test_sources_stay_put_while_a_job_runs(station):
    with station.exclusive(), pytest.raises(station.Problem, match="Another job"):
        station.request(json.dumps({"action": "source-set", "pin": "123456", "mesh": "meshcore", "mode": "off"}))


def test_adding_a_node_on_the_command_line(station, monkeypatch):
    def answers(*lines):
        todo = iter(lines)
        monkeypatch.setattr("builtins.input", lambda _: next(todo))

    answers("1", "Bench-1", "meshcore", "")
    station.flash_node()
    nodes = station.flash_nodes()
    assert nodes["bench-1"] == {"mesh": "meshcore", "serial": SERIAL, "allowed": False}
    assert "test-1" not in nodes  # the same node under its old name
    for bad in (("2",), ("1", "../x"), ("1", "x", "lora")):
        answers(*bad)
        with pytest.raises(SystemExit):
            station.flash_node()
    station.flash_forget("bench-1")
    assert list(station.flash_nodes()) == ["test-2"]
