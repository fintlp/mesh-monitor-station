"""Two cables with the same chip and no serial number get the same name in Linux."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import ROOT, load

CABLE = "usb-1a86_USB_Serial-if00-port0"
BOARD = "usb-Maker_Board_AABBCCDDEEFF-if00"


class Bench:
    """Sockets of a pretend computer: the links that Linux makes, and what it knows about each device."""

    def __init__(self, folder):
        self.serial, self.paths, self.ttys, self.dev, self.usb = (folder / name for name in ("by-id", "by-path", "tty", "dev", "devices"))
        for place in (self.serial, self.paths, self.ttys, self.dev, self.usb):
            place.mkdir()
        self.env = {"MESH_STATION_SERIAL": str(self.serial), "MESH_STATION_TTYS": str(self.ttys)}

    def socket(self, socket):
        return f"platform-3f980000.usb-usb-0:{socket}:1.0-port0"

    def name(self, socket, kind="1a86:7523"):
        return f"{self.socket(socket)}@{kind}"

    def plug(self, tty, socket, name=CABLE, kind="1a86:7523", serial=None):
        device, node = self.usb / f"1-{socket}", self.dev / tty
        part = device / f"1-{socket}:1.0"
        (part / tty).mkdir(parents=True)
        (device / "idVendor").write_text(kind[:4] + "\n")
        (device / "idProduct").write_text(kind[5:] + "\n")
        if serial:
            (device / "serial").write_text(serial + "\n")
        (part / "bInterfaceNumber").write_text("00\n")
        (self.ttys / tty).mkdir()
        (self.ttys / tty / "device").symlink_to(part / tty)
        node.touch()
        for link in (self.serial / name, self.paths / self.socket(socket), self.paths / self.socket(socket).replace("usb-usb-", "usb-usbv2-")):
            link.unlink(missing_ok=True)  # the last device takes the name away from the one before
            link.symlink_to(node)

    def pull(self, tty):
        (self.ttys / tty / "device").unlink()
        (self.ttys / tty).rmdir()
        (self.dev / tty).unlink()
        for folder in (self.serial, self.paths):
            for link in folder.iterdir():
                if not link.exists():
                    link.unlink()
        for file in self.usb.rglob("*"):
            if file.is_dir() and file.name == tty:
                file.parent.parent.rename(self.usb / f"gone-{tty}")
                break


@pytest.fixture
def bench(tmp_path, monkeypatch):
    made = Bench(tmp_path)
    for name, value in made.env.items():
        monkeypatch.setenv(name, value)
    return made


@pytest.fixture
def usb(bench):
    return load("station/usb.py", "station_usb")


def test_a_device_with_a_serial_number_goes_into_every_socket(bench, usb):
    bench.plug("ttyACM0", "1.2", BOARD, "303a:1001", "AABBCCDDEEFF")
    assert [d.id for d in usb.devices()] == [BOARD] and usb.trouble(BOARD) == ""
    bench.pull("ttyACM0")
    bench.plug("ttyACM1", "1.5", BOARD, "303a:1001", "AABBCCDDEEFF")
    assert [d.id for d in usb.devices()] == [BOARD] and usb.path(BOARD) == str(bench.serial / BOARD)


@pytest.mark.parametrize("serial", [None, "0001"])
def test_a_device_without_one_is_known_by_its_socket(bench, usb, serial):
    bench.plug("ttyUSB0", "1.2", serial=serial)
    assert [(d.id, d.name) for d in usb.devices()] == [(bench.name("1.2"), CABLE)]
    assert usb.right(bench.name("1.2")) and usb.path(bench.name("1.2")) == str(bench.paths / bench.socket("1.2"))


def test_both_devices_with_the_same_name_are_there(bench, usb):
    bench.plug("ttyUSB0", "1.2")
    bench.plug("ttyUSB1", "1.4")
    assert len(list(bench.serial.iterdir())) == 1, "Linux shows only one"
    assert [d.id for d in usb.devices()] == [bench.name("1.2"), bench.name("1.4")]
    assert usb.trouble(bench.name("1.2")) == usb.trouble(bench.name("1.4")) == ""


def test_two_devices_with_the_same_serial_number(bench, usb):
    for tty, socket in (("ttyACM0", "1.2"), ("ttyACM1", "1.4")):
        bench.plug(tty, socket, BOARD, "303a:1001", "AABBCCDDEEFF")
    assert [d.id for d in usb.devices()] == [bench.name("1.2", "303a:1001"), bench.name("1.4", "303a:1001")]


def test_when_one_is_pulled_out_the_other_one_does_not_take_its_place(bench, usb):
    bench.plug("ttyUSB0", "1.2")
    bench.plug("ttyUSB1", "1.4")
    first = bench.name("1.2")
    bench.pull("ttyUSB0")
    assert not (bench.paths / bench.socket("1.2")).exists() and usb.path(first) == str(bench.paths / bench.socket("1.2"))
    assert [d.id for d in usb.devices()] == [bench.name("1.4")]


def test_something_else_in_the_socket_is_not_opened(bench, usb):
    bench.plug("ttyACM0", "1.2", BOARD, "303a:1001", "AABBCCDDEEFF")
    assert usb.trouble(bench.name("1.2")) == "other"


def test_a_name_from_an_older_version_works_until_there_are_two(bench, usb):
    bench.plug("ttyUSB0", "1.2")
    assert usb.trouble(CABLE) == ""
    (only,) = usb.devices()
    assert usb.means(CABLE, only)
    bench.plug("ttyUSB1", "1.4")
    assert usb.trouble(CABLE) == "twins" and not any(usb.means(CABLE, d) for d in usb.devices())


@pytest.mark.parametrize("name", ["", None, 7, "../../sda", "usb-odd name", "platform-x", "platform-x@1a86", "platform/../x@1a86:7523", "/dev/ttyUSB0"])
def test_other_names_are_refused(usb, name):
    assert not usb.right(name)


def test_the_settings_offer_both_and_remember_the_socket(bench, admin, monkeypatch):
    monkeypatch.setattr(admin, "SERIAL", bench.serial)
    bench.plug("ttyUSB0", "1.2")
    bench.plug("ttyUSB1", "1.4")
    (admin.ETC / "radio.json").write_text(json.dumps({"device": bench.name("1.4")}))
    assert admin.usb_list()["devices"] == [{"id": bench.name("1.2"), "usedBy": None, "name": CABLE, "socket": "1.2"}, {"id": bench.name("1.4"), "usedBy": "radio", "name": CABLE, "socket": "1.4"}]
    with pytest.raises(admin.Problem, match="radio uses"):
        admin.source_set("meshtastic", "usb", device=bench.name("1.4"))
    admin.source_set("meshtastic", "usb", device=bench.name("1.2"))
    assert admin.sources()["meshtastic"]["device"] == bench.name("1.2") and admin.usb_list()["devices"][0]["usedBy"] == "meshtastic"


@pytest.mark.parametrize("wrong, words", [("other", "another device"), ("twins", "two USB devices")])
def test_the_reader_of_the_nodes_leaves_the_wrong_device_alone(tmp_path, wrong, words):
    direct = load("station/direct.py", "station_direct")
    (tmp_path / "node").touch()

    class Enough(BaseException):
        pass

    def sleep(_):
        raise Enough

    def read(*_):
        pytest.fail("opened")

    with pytest.raises(Enough):
        direct.Station(tmp_path, tmp_path / "data.json").watch("meshcore", str(tmp_path / "node"), None, read, sleep, lambda: wrong)
    (network,) = json.loads((tmp_path / "direct.json").read_text())["networks"]
    assert words in network["error"] and network["link"] == {"connected": False}


def pick(bench, *more):
    return subprocess.run([sys.executable, "-I", str(ROOT / "station" / "usb.py"), *more], env=bench.env, capture_output=True, text=True)


def test_the_installer_of_an_addon_gets_the_name_to_remember(bench, tmp_path):
    bench.plug("ttyUSB0", "1.2")
    assert pick(bench).stdout == bench.name("1.2") + "\n"
    assert pick(bench, "pick", CABLE).stdout == bench.name("1.2") + "\n"
    used = tmp_path / "sources.json"
    used.write_text(json.dumps({"meshcore": {"mode": "usb", "device": CABLE}, "meshtastic": {"mode": "gateway"}}))
    refused = pick(bench, "pick", bench.name("1.2"), str(used))
    assert refused.returncode == 1 and refused.stdout == "" and "A mesh uses" in refused.stderr
    radio = tmp_path / "radio.json"
    radio.write_text(json.dumps({"device": bench.name("1.2")}))
    refused = pick(bench, "pick", bench.name("1.2"), str(tmp_path / "missing.json"), str(radio))
    assert refused.returncode == 1 and "Another radio uses" in refused.stderr
    bench.plug("ttyUSB1", "1.4")
    both = pick(bench, "pick", CABLE)
    assert both.returncode == 1 and bench.name("1.2") in both.stderr and bench.name("1.4") in both.stderr
    assert pick(bench, "pick", bench.name("1.4")).stdout == bench.name("1.4") + "\n"
    assert pick(bench, "pick", "usb-gone").returncode == 1


@pytest.mark.parametrize("wrong", ["other", "twins"])
def test_the_radio_program_leaves_the_wrong_device_alone(bench, tmp_path, monkeypatch, wrong):
    (tmp_path / "etc").mkdir()
    monkeypatch.setenv("MESH_STATION_ETC", str(tmp_path / "etc"))
    monkeypatch.setenv("RUNTIME_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path))
    if wrong == "twins":
        bench.plug("ttyUSB0", "1.2")
        bench.plug("ttyUSB1", "1.4")
        device = CABLE
    else:
        bench.plug("ttyACM0", "1.2", BOARD, "303a:1001", "AABBCCDDEEFF")
        device = bench.name("1.2")
    (tmp_path / "etc" / "radio.json").write_text(json.dumps({"device": device, "driver": "ferrite1", "tune": True}))
    program = load("addons/radio/radio.py", "addon_radio")
    monkeypatch.setattr(program, "open_port", lambda *_: pytest.fail("opened"))
    started = time.monotonic()

    def told(view, name="radio"):
        (tmp_path / name).write_text(view["state"])
        if name == "gps" and time.monotonic() - started > 0.5:
            raise KeyboardInterrupt

    monkeypatch.setattr(program, "tell", told)
    with pytest.raises(KeyboardInterrupt):
        program.main()
    assert [(tmp_path / name).read_text() for name in ("radio", "gps")] == [f"usb-{wrong}"] * 2  # the page GPS says the same


def test_many_quick_changes_do_not_switch_the_reader_off():
    """systemd refuses the sixth start within ten seconds, and each change of a setting is one. After a fault the program still waits."""
    unit = (Path(__file__).parents[1] / "system/mesh-station-direct.service").read_text()
    assert "StartLimitIntervalSec=0" in unit.split("[Service]")[0] and "RestartSec=30" in unit
