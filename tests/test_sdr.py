"""The add-on Pager: the pages of the radio amateurs, with an RTL-SDR stick."""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time

import pytest
from conftest import ROOT, load
from pocsag_example import RATE, noise, sound

ADDON = ROOT / "addons" / "sdr"
LINE = "POCSAG1200: Address: {:7}  Function: 3  Alpha:   {}<EOT><NUL>"
TEXT = "N0CALL: Net at 19:00"


@pytest.fixture
def program(tmp_path, monkeypatch):
    for name, value in (("MESH_STATION_ETC", "etc"), ("RUNTIME_DIRECTORY", "run"), ("STATE_DIRECTORY", "state")):
        (tmp_path / value).mkdir()
        monkeypatch.setenv(name, str(tmp_path / value))
    return load("addons/sdr/sdr.py", "addon_sdr")


def parts(raw):
    return [raw[i:i + 4410] for i in range(0, len(raw) // 4410 * 4410, 4410)]


@pytest.mark.parametrize("wide", [False, True])
@pytest.mark.parametrize("beside", [0, 3000, -4000, 12000, -30000])
def test_a_station_beside_the_middle_is_moved_there(program, wide, beside):
    if abs(beside) > 6000 and not wide:
        pytest.skip("out of reach of the narrow one")
    width = program.WIDE if wide else program.NARROW
    ear = program.Ear(width)
    silence = parts(noise(random.Random(1), 3, 9000 if not wide else 5000))
    assert [ear.turn(one) for one in silence] == silence and not ear.hears and ear.beside is None
    moved = b"".join(ear.turn(one) for one in parts(sound(1234567, TEXT, width, beside)))
    assert ear.hears and ear.beside == pytest.approx(beside, abs=500)
    samples = memoryview(moved).cast("h")[4410:]
    assert abs(sum(samples) / len(samples)) * width / 2 / program.PI < 500
    ear.turn(silence[0])
    assert not ear.hears and ear.beside is not None


def test_the_loudest_sound_does_not_stop_it(program):
    ear = program.Ear(program.NARROW)
    for value in (b"\xff\x7f", b"\x00\x80", b"\x00\x00"):
        assert len(ear.turn(value * 2205)) == 4410


@pytest.mark.skipif(not shutil.which("multimon-ng"), reason="multimon-ng is not installed")
def test_multimon_reads_the_moved_sound_and_not_the_other(program, tmp_path):
    def read(raw):
        return subprocess.run(["multimon-ng", "-q", "-t", "raw", "-a", "POCSAG1200", "-f", "alpha", "-e", "-"], input=raw + bytes(44100), capture_output=True, check=True).stdout.decode()
    ear, raw = program.Ear(program.WIDE), sound(1234567, TEXT, program.WIDE, 20000)
    pages = program.Pages()
    assert read(raw) == ""
    line = read(b"".join(map(ear.turn, parts(raw)))).rstrip("\n")
    assert line == LINE.format(1234567, TEXT) and pages.read(line, 0) and pages.view(1) == [{"number": 1234567, "text": TEXT, "ageS": 1}]


def test_the_pages(program):
    pages = program.Pages()
    assert pages.read(LINE.format(100, "One<CR><LF>two \x1b[2J<img src=x>"), 0)
    assert pages.view(0)[0]["text"] == "One two [2J<img src=x>"
    for at in (10, 60, 300):
        assert pages.read(LINE.format(200, "Twice"), at)
    assert [one["ageS"] for one in pages.view(300)] == [0, 290, 300], "the same page from two transmitters counts once"
    for other in ("", "POCSAG512: Address:       1  Function: 3  Alpha:   x", "POCSAG1200: Address: 12345678  Function: 3  Alpha:   x", "FLEX: x", "POCSAG1200: Address:       1  Function: 0  Numeric: 12"):
        assert not pages.read(other, 301)
    for i in range(80):
        pages.read(LINE.format(i, "x" * 3000), 400 + i)
    assert len(pages.view(500)) == 50 and len(pages.view(500)[0]["text"]) == 240 and pages.view(10 ** 6) == []


def test_it_finds_out_how_far_the_stick_is_off(program, tmp_path):
    desk = program.Desk(438_025_000, "Pager", program.STATE)
    assert desk.begin() == (438_025_000, program.WIDE) and desk.view(0)["searching"]
    desk.ear.beside = 9000
    assert not desk.heard(["rubbish"], 0), "another station near this frequency is not taken for it"
    assert desk.heard([LINE.format(1, "x")], 0)
    assert desk.begin() == (438_034_000, program.NARROW) and not desk.view(0)["searching"]
    assert program.Desk(438_025_000, "Pager", program.STATE).begin() == (438_034_000, program.NARROW), "also after a restart"
    assert program.Desk(439_987_500, "Pager", program.STATE).wide
    for beside, now, again in ((800, 1000, False), (2000, 100, False), (2000, 1000, True), (-60_000, 5000, True)):
        desk.ear.beside = beside
        assert desk.heard([LINE.format(1, "x")], now) is again
    assert desk.offset == 9000 + 2000 - 60_000
    desk.ear.beside = -60_000
    assert not desk.heard([LINE.format(1, "x")], 9000)
    assert not desk.wish({"do": "tune", "frequency": 1}) and desk.wish({"do": "search"}) and desk.begin() == (438_025_000, program.WIDE)
    assert not desk.wish({"do": "search"}) and program.Desk(438_025_000, "Pager", program.STATE).wide


@pytest.mark.parametrize("stored, right", [
    ({"frequency": 438_025_000, "name": ""}, (438_025_000, "Pager")), ({"frequency": 439_987_500, "name": "Pages 2"}, (439_987_500, "Pages 2")),
    ({"frequency": 466_075_000}, None), ({"frequency": "438025000"}, None), ({"frequency": 438_025_000, "name": "<b>"}, None), ([], None), ({}, None)])
def test_only_the_network_of_the_radio_amateurs_can_be_chosen(program, stored, right):
    program.SETTINGS.write_text(json.dumps(stored))
    if right:
        assert program.settings() == right
    else:
        with pytest.raises(SystemExit):
            program.settings()


# The whole program with two pretend ones

RTL_FM = f"""#!{sys.executable}
import sys, time, random
sys.path.insert(0, {str(ROOT / "tests")!r})
from pocsag_example import noise, sound
from pathlib import Path
here = Path(__file__).parent
with open(here / "asked", "a") as file:
    print(*sys.argv[1:], file=file)
if (here / "gone").exists():
    sys.exit("No supported devices found.")
tuned, width = int(sys.argv[sys.argv.index("-f") + 1]), int(sys.argv[sys.argv.index("-s") + 1])
beside = 438_025_000 + 9000 - tuned
out = sys.stdout.buffer
while True:
    out.write(noise(random.Random(1), 2, 5000 if width > 22050 else 9000))
    if abs(beside) < width / 2:
        out.write(sound(1234567, "{TEXT}", width, beside))
    out.flush()
    time.sleep(0.2)
"""
MULTIMON = f"""#!{sys.executable}
import sys
raw = b"x"
while raw:
    raw = sys.stdin.buffer.read(44100)
    samples = memoryview(raw[:len(raw) // 2 * 2]).cast("h")
    if samples and abs(sum(samples)) / len(samples) < 3000:
        print({LINE.format(1234567, TEXT)!r}, flush=True)
"""


def test_the_program(program, tmp_path):
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, text in (("rtl_fm", RTL_FM), ("multimon-ng", MULTIMON)):
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    program.SETTINGS.write_text(json.dumps({"frequency": 438_025_000, "name": ""}))
    (tools / "gone").touch()
    code = (ADDON / "sdr.py").read_text().replace("AGAIN_S = 10", "AGAIN_S = 1").replace("HERE.parent.parent", repr(ROOT).replace("PosixPath", "Path"))
    (tmp_path / "sdr.py").write_text(code)
    running = subprocess.Popen([sys.executable, "-I", str(tmp_path / "sdr.py")], env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})

    def until(right):
        for _ in range(200):
            with_file = program.RUN / "sdr.json"
            view = json.loads(with_file.read_text()) if with_file.exists() else {}
            if view and right(view):
                return view
            time.sleep(0.1)
        raise AssertionError(view)
    try:
        assert until(lambda v: v["state"] == "unplugged")["pages"] == []
        (tools / "gone").unlink()
        view = until(lambda v: v["pages"] and not v["searching"] and v["state"] == "listening")
        assert view["pages"][0]["text"] == TEXT and view["offset"] == pytest.approx(9000, abs=700)
        until(lambda v: (tools / "asked").read_text().splitlines()[-1].split()[5] == str(RATE))  # the pretend one needs a moment to start
        asked = [line.split() for line in (tools / "asked").read_text().splitlines()]
        assert asked[-1][:6] == ["-M", "fm", "-f", str(438_025_000 + view["offset"]), "-s", str(RATE)] and str(program.WIDE) in asked[-2]
        (program.RUN / "ask.json").write_text('{"do": "search"}')
        wide = sum(str(program.WIDE) in line for line in asked)
        until(lambda v: sum(str(program.WIDE) in line for line in (tools / "asked").read_text().splitlines()) > wide)  # it may be over again before somebody looks
        assert TEXT not in "".join(file.read_text() for folder in (program.STATE, program.SETTINGS.parent) for file in folder.iterdir()), "no page is stored"
    finally:
        running.terminate()
        running.wait()


# What is around it

def test_it_can_only_receive():
    code = (ADDON / "sdr.py").read_text()
    assert set(re.findall(r'Popen\(\["([^"]+)"', code)) == {"rtl_fm", "multimon-ng"} and "shell" not in code
    assert "innerHTML" not in (ADDON / "addon.js").read_text()


def test_systemd_gives_it_the_stick_and_nothing_else():
    unit = (ADDON / "mesh-station-sdr.service").read_text()
    assert re.findall(r"^DeviceAllow=(.*)$", unit, re.M) == ["char-usb_device rw"]
    for line in ("DevicePolicy=closed", "PrivateNetwork=yes", "ProtectSystem=strict", "NoNewPrivileges=yes", "CapabilityBoundingSet="):
        assert line in unit.splitlines()


def test_the_installer(tmp_path):
    top = tmp_path / "pi"
    for folder in ("opt/mesh-station/current", "etc/mesh-station", "etc/systemd/system", "etc/modprobe.d", "bin"):
        (top / folder).mkdir(parents=True)
    for name in ("plain.py", "panel.js"):
        shutil.copy(ROOT / "station" / name, top / "opt/mesh-station/current")
    shutil.copytree(ADDON, tmp_path / "copy")
    script = (ADDON / "install.sh").read_text()
    for place in ("/opt/mesh-station", "/etc/mesh-station", "/etc/systemd", "/etc/modprobe.d", "/var/lib/mesh-station-sdr"):
        script = script.replace(place, f"{top}{place}")
    (tmp_path / "copy/install.sh").write_text(script)
    for name in ("id", "systemctl", "modprobe", "udevadm", "apt-get", "rtl_fm"):
        (top / "bin" / name).write_text("#!/bin/sh\necho 0\n" if name == "id" else f'#!/bin/sh\necho "{name} $*" >> {top}/calls\n')
        (top / "bin" / name).chmod(0o755)

    def install(*words):
        return subprocess.run(["bash", str(tmp_path / "copy/install.sh"), *words], env={"PATH": f"{top}/bin:/usr/bin:/bin"}, capture_output=True, text=True).returncode

    for words in ([], ["466.075"], ["438.025", "name"], ["438.025", "name", 'a"b'], ["438.025", "x", "Pages"], ["438.025", "name", "Pages", "more"]):
        assert install(*words) == 1, words
    assert not (top / "etc/mesh-station/sdr.json").exists()
    assert install("438.025", "name", "Pages 70 cm") == 0
    assert json.loads((top / "etc/mesh-station/sdr.json").read_text()) == {"frequency": 438_025_000, "name": "Pages 70 cm"}
    assert (top / "etc/modprobe.d/mesh-station-sdr.conf").read_text() == "blacklist dvb_usb_rtl28xxu\n"
    page = top / "etc/mesh-station/addons/sdr"
    assert os.readlink(page / "ask") == "/run/mesh-station-sdr" and (page / "addon.js").exists()
    assert install("remove") == 0
    left = [str(p.relative_to(top)) for p in top.rglob("*") if "sdr" in p.name]
    assert left == []
