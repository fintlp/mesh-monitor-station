"""Several radios at one station: a program, settings, a service and a page for each of them."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest
from conftest import ROOT
from ferrite_example import Pretend
from test_radio import Table, program, talk  # noqa: F401
from test_usb import Bench

ADDON = ROOT / "addons" / "radio"
SERVICE = "mesh-station-radio"


@pytest.fixture
def pi(tmp_path):
    """The installer in a folder that looks like a Raspberry Pi. What it tells systemd goes into a list."""
    top = tmp_path / "pi"
    (tmp_path / "usb").mkdir()
    bench = Bench(tmp_path / "usb")
    shutil.copytree(ROOT / "station", top / "opt/mesh-station/current")
    for folder in ("etc/mesh-station/addon", "etc/systemd/system", "var/lib", "run", "bin"):
        (top / folder).mkdir(parents=True)
    copy = tmp_path / "copy"
    shutil.copytree(ADDON, copy)
    script = (copy / "install.sh").read_text()
    for place in ("/opt/mesh-station", "/etc/mesh-station", "/etc/systemd", "/var/lib/mesh-station-radio", "/run/mesh-station-radio"):
        script = script.replace(place, f"{top}{place}")
    (top / "meminfo").write_text("MemAvailable:  400000 kB\n")
    (copy / "install.sh").write_text(script.replace("/proc/meminfo", str(top / "meminfo")))
    for name, does in (("id", "echo 0"), ("systemctl", f'echo "$*" >> {top}/calls')):
        (top / "bin" / name).write_text(f"#!/bin/sh\n{does}\n")
        (top / "bin" / name).chmod(0o755)

    def install(*words):
        done = subprocess.run(["bash", str(copy / "install.sh"), *words], env={**bench.env, "PATH": f"{top}/bin:{os.environ['PATH']}"}, capture_output=True, text=True)
        assert not done.stderr or done.returncode, done.stderr
        return done.returncode, done.stdout + done.stderr

    def stored(number=""):
        return json.loads((top / f"etc/mesh-station/radio{number}.json").read_text())
    return SimpleNamespace(top=top, bench=bench, install=install, stored=stored, etc=top / "etc/mesh-station", units=top / "etc/systemd/system")


def test_a_second_radio_has_everything_of_its_own(pi):
    for tty, socket in (("ttyUSB0", "1.2"), ("ttyUSB1", "1.4")):
        pi.bench.plug(tty, socket)
    first, second = pi.bench.name("1.2"), pi.bench.name("1.4")
    assert pi.install(first)[0] == 0
    before = (pi.units / f"{SERVICE}.service").read_text()
    assert before == (ADDON / f"{SERVICE}.service").read_text() and [p.name for p in pi.etc.glob("addons/*")] == []
    code, said = pi.install(second)
    assert code == 1 and "number 2" in said and pi.stored()["device"] == first, "the first radio is not replaced by accident"
    code, said = pi.install(first, "number", "2")
    assert code == 1 and "Another radio uses" in said
    assert pi.install(second, "number", "2", "name", "RT-950 shack", "show")[0] == 0
    assert pi.stored()["device"] == first and pi.stored()["name"] == ""
    assert pi.stored("-2") == {"device": second, "driver": "ferrite1", "tune": False, "locator": "", "here": False, "name": "RT-950 shack"}
    page = pi.etc / "addons/radio-2"
    assert (page / "addon.js").read_text() == (ADDON / "addon.js").read_text()
    assert {name: os.readlink(page / name).removeprefix(str(pi.top)) for name in ("addon.json", "ask", "pictures")} == {
        "addon.json": f"/run/{SERVICE}-2/radio.json", "ask": f"/run/{SERVICE}-2", "pictures": f"/var/lib/{SERVICE}-2"}
    assert os.readlink(pi.etc / "addon/ask").endswith(f"/run/{SERVICE}") and (pi.units / f"{SERVICE}.service").read_text() == before
    changed = [(a, b) for a, b in zip(before.splitlines(), (pi.units / f"{SERVICE}-2.service").read_text().splitlines(), strict=True) if a != b]
    assert [b for _, b in changed] == ["ExecStart=/usr/bin/python3 -I /opt/mesh-station/addons/radio/radio.py 2", f"RuntimeDirectory={SERVICE}-2", f"StateDirectory={SERVICE}-2"]


def test_one_radio_goes_and_the_other_one_stays(pi):
    for tty, socket in (("ttyUSB0", "1.2"), ("ttyUSB1", "1.4")):
        pi.bench.plug(tty, socket)
    assert pi.install(pi.bench.name("1.2"))[0] == pi.install(pi.bench.name("1.4"), "number", "2")[0] == 0
    code = pi.top / "opt/mesh-station/addons/radio/radio.py"
    assert pi.install("remove")[0] == 0
    assert not (pi.etc / "radio.json").exists() and not (pi.etc / "addon/addon.js").exists() and code.exists() and pi.stored("-2")
    assert pi.install("remove", "2")[0] == 0
    assert not code.exists() and not list(pi.units.iterdir()) and not (pi.etc / "addons/radio-2").exists()


def test_what_the_installer_refuses(pi):
    pi.bench.plug("ttyUSB0", "1.2")
    cable = pi.bench.name("1.2")
    for words in (["number", "4"], ["number", "0"], ["number"], ["number", "2x"], ["name", 'a"b'], ["name", "x" * 17], ["name", ""], ["name", "../x"], ["other"]):
        assert pi.install(cable, *words)[0] == 1, words
    assert pi.install("remove", "../x")[0] == 1
    (pi.top / "meminfo").write_text("MemAvailable:  100000 kB\n")
    code, said = pi.install(cable, "number", "2")
    assert code == 1 and "Only 97 MB" in said and not list(pi.etc.glob("radio*.json"))


def test_a_cable_can_be_replaced_and_moved(pi):
    pi.bench.plug("ttyUSB0", "1.2")
    old = pi.bench.name("1.2")
    assert pi.install(old)[0] == pi.install(old, "show")[0] == 0
    (pi.top / "var/lib" / SERVICE).mkdir()
    (pi.top / "var/lib" / SERVICE / "unit.json").write_text("{}")
    pi.bench.pull("ttyUSB0")
    pi.bench.plug("ttyUSB0", "1.4")
    assert pi.install(pi.bench.name("1.4"))[0] == 0 and pi.stored()["device"] == pi.bench.name("1.4")
    assert not (pi.top / "var/lib" / SERVICE / "unit.json").exists(), "whoever installs has said which radio it is"


# Which radio is it?

def meet(program, talk, folder, number, alone=False):  # noqa: F811
    """The program starts again, and the radio with this number is on the cable."""
    table = Table(program, talk, connect=False)
    table.radio.unit, table.pretend.unit = program.Unit(folder, lambda: alone), number and bytes([number, *range(11)])
    table.radio.connect()
    table.run(3)
    return table


def test_two_radios_that_have_changed_places(program, talk, tmp_path):  # noqa: F811
    assert meet(program, talk, tmp_path, 1).view["state"] == "ready"
    assert meet(program, talk, tmp_path, 1).view["state"] == "ready"
    other = meet(program, talk, tmp_path, 2)
    assert other.view["state"] == "swapped" and other.view["receivers"] == [] and other.view["aprs"] is None
    assert other.wish(do="channel", receiver=0, channel=1) == [] == other.wish(do="frequency", receiver=0, frequency=145_500_000)
    assert meet(program, talk, tmp_path, 1).view["state"] == "ready", "the cables are back"
    other.wish(do="keep")
    assert other.view["state"] == "ready"
    assert meet(program, talk, tmp_path, 2).view["state"] == "ready" and meet(program, talk, tmp_path, 1).view["state"] == "swapped"


def test_a_single_radio_and_one_that_does_not_tell(program, talk, tmp_path):  # noqa: F811
    assert meet(program, talk, tmp_path, 1).view["state"] == meet(program, talk, tmp_path, 2, alone=True).view["state"] == "ready"
    assert meet(program, talk, tmp_path, None).view["state"] == "ready"  # an older firmware: nothing is claimed
    (tmp_path / "unit.json").write_text("[1")
    assert meet(program, talk, tmp_path, 3).view["state"] == "ready"


def test_its_number_and_call_sign_stay_in_the_program(program, talk, tmp_path):  # noqa: F811
    table = meet(program, talk, tmp_path, 0xAB)
    kept = (tmp_path / "unit.json").read_text()
    for text in (kept, json.dumps(table.view)):
        assert table.pretend.unit.hex() not in text and "N0CALL\"" not in text
    program.pictures.Album(tmp_path)
    assert (tmp_path / "unit.json").read_text() == kept, "the album leaves it alone"


def test_an_answer_of_another_form_gives_no_number(talk):  # noqa: F811
    good = Pretend(talk).answer(0x02, b"")[1]
    assert talk.read_unit(good) == bytes(range(1, 13)) == talk.read_unit(good[:-2])
    after = 1 + good[0] + 2 + 1  # a newer firmware counts the zones with two bytes
    assert talk.read_unit(good[:after] + b"\0" + good[after:]) == bytes(range(1, 13))
    for cut in (good[:-1], good[:-5], good + b"\0", good[:3]):
        assert talk.read_unit(cut) is None


# Both at once, over real serial lines

def test_two_programs_side_by_side(tmp_path, talk):  # noqa: F811
    (tmp_path / "etc").mkdir()
    (tmp_path / "by-id").mkdir()
    running, stop, radios = [], threading.Event(), {}
    try:
        for end, number in (("", "1"), ("-2", "2")):
            side, port = os.openpty()
            os.symlink(os.ttyname(port), tmp_path / "by-id" / f"usb-Radio_{number}")
            (tmp_path / f"etc/radio{end}.json").write_text(json.dumps({"device": f"usb-Radio_{number}", "driver": "ferrite1", "tune": True, "name": "Shack" if end else ""}))
            for kind in ("run", "state"):
                (tmp_path / f"{kind}{end}").mkdir()
            radios[end] = Pretend(talk)
            radios[end].unit = bytes([int(number)] * 11 + [7])

            def answer(side=side, radio=radios[end]):
                while not stop.is_set():
                    try:
                        if back := radio.feed(os.read(side, 1000)):
                            os.write(side, back)
                    except OSError:
                        return
            threading.Thread(target=answer, daemon=True).start()
            running.append(subprocess.Popen([sys.executable, "-I", str(ADDON / "radio.py"), *([number] if end else [])], env={
                **os.environ, "MESH_STATION_ETC": str(tmp_path / "etc"), "MESH_STATION_SERIAL": str(tmp_path / "by-id"), "RUNTIME_DIRECTORY": str(tmp_path / f"run{end}"),
                "STATE_DIRECTORY": str(tmp_path / f"state{end}")}))

        def views():
            return [json.loads(file.read_text()) if (file := tmp_path / f"run{end}/radio.json").exists() else {} for end in ("", "-2")]
        for _ in range(100):
            if all(view.get("complete") for view in views()):
                break
            stop.wait(0.1)
        assert [(view["name"], view["state"], view["complete"]) for view in views()] == [("Radio", "ready", True), ("Shack", "ready", True)]
        (tmp_path / "run-2/ask.json").write_text('{"do": "rest", "on": true}')
        for _ in range(50):
            if views()[1]["state"] == "resting":
                break
            stop.wait(0.1)
        assert [view["state"] for view in views()] == ["ready", "resting"], "a tap reaches only its own radio"
        marks = [json.loads((tmp_path / f"state{end}/unit.json").read_text())["mark"] for end in ("", "-2")]
        assert marks[0] != marks[1]
    finally:
        stop.set()
        for one in running:
            one.kill()
            one.wait()


def test_the_page_knows_its_own_name():
    code = (ADDON / "addon.js").read_text()
    line = re.search(r"^  const number = .*?\n  const called = [^\n]*$", code, re.M | re.S)[0]
    ask = 'const document = { currentScript: { src: "http://x%s/addon.js" } };%s\n console.log(called({}), "|", called({ data: { name: "Shack" } }))'
    for place, name in (("/addon", "Radio"), ("/addons/radio-2", "Radio 2")):
        assert subprocess.run(["node", "-e", ask % ("" if place == "/addon" else place, line)], capture_output=True, text=True, check=True).stdout == f"{name} | Shack\n"
