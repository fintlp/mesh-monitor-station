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

ADDON = ROOT / "station"
SERVICE = "mesh-station-radio"


@pytest.fixture
def pi(tmp_path):
    """The installer in a folder that looks like a Raspberry Pi. What it tells systemd goes into a list."""
    top = tmp_path / "pi"
    (tmp_path / "usb").mkdir()
    bench = Bench(tmp_path / "usb")
    shutil.copytree(ROOT / "station", top / "opt/mesh-station/current")
    for folder in ("etc/mesh-station/addon", "etc/systemd/system", "etc/udev/rules.d", "var/lib", "run", "bin"):
        (top / folder).mkdir(parents=True)
    file = top / "opt/mesh-station/current/radio-install.sh"
    script = file.read_text()
    for place in ("/opt/mesh-station", "/etc/mesh-station", "/etc/systemd", "/etc/udev", "/var/lib/mesh-station-radio", "/run/mesh-station-radio"):
        script = script.replace(place, f"{top}{place}")
    (top / "meminfo").write_text("MemAvailable:  400000 kB\n")
    file.write_text(script.replace("/proc/meminfo", str(top / "meminfo")))
    for name, does in (("id", "echo 0"), ("systemctl", f'echo "$*" >> {top}/calls'), ("udevadm", f'echo "udevadm $*" >> {top}/calls'), ("ip", f'echo "ip $*" >> {top}/calls')):
        (top / "bin" / name).write_text(f"#!/bin/sh\n{does}\n")
        (top / "bin" / name).chmod(0o755)

    def install(*words):
        done = subprocess.run(["bash", str(file), *words], env={**bench.env, "PATH": f"{top}/bin:{os.environ['PATH']}"}, capture_output=True, text=True)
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
    assert before == (ADDON / "radio.service").read_text() and [p.name for p in pi.etc.glob("addons/*")] == []
    code, said = pi.install(second)
    assert code == 1 and "number 2" in said and pi.stored()["device"] == first, "the first radio is not replaced by accident"
    code, said = pi.install(first, "number", "2")
    assert code == 1 and "Another radio uses" in said
    assert pi.install(second, "number", "2", "name", "RT-950 shack", "show")[0] == 0
    assert pi.stored()["device"] == first and pi.stored()["name"] == ""
    assert pi.stored("-2") == {"device": second, "driver": "ferrite1", "tune": False, "locator": "", "here": False, "name": "RT-950 shack"}
    page = pi.etc / "addons/radio-2"
    assert (page / "addon.js").read_text() == (ADDON / "radio.js").read_text()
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


def test_the_kind_of_radio_is_said_once(pi):
    pi.bench.plug("ttyUSB0", "1.2")
    cable = pi.bench.name("1.2")
    for words in (["driver"], ["driver", ""], ["driver", "other"], ["driver", "ferrite1 rfoundry1"], ["driver", "../x"]):
        assert pi.install(cable, *words)[0] == 1 and not (pi.etc / "radio.json").exists(), words
    assert pi.install(cable, "driver", "rfoundry1")[0] == 0 and pi.stored()["driver"] == "rfoundry1"
    assert pi.install(cable, "show")[0] == 0 and (pi.stored()["driver"], pi.stored()["tune"]) == ("rfoundry1", False)
    assert pi.install("refresh", "quiet")[0] == 0 and pi.stored()["driver"] == "rfoundry1"
    assert pi.install(cable, "driver", "ferrite1")[0] == 0 and pi.stored()["driver"] == "ferrite1"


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


def test_an_update_renews_the_radios_that_are_there(pi):
    assert pi.install("refresh") == (0, "") and not (pi.top / "opt/mesh-station/addons").exists() and not (pi.top / "calls").exists(), "without a radio, nothing happens"
    for tty, socket in (("ttyUSB0", "1.2"), ("ttyUSB1", "1.4")):
        pi.bench.plug(tty, socket)
    pi.install(pi.bench.name("1.2"), "show", "beside", "locator", "IO91WM")
    pi.install(pi.bench.name("1.4"), "number", "2", "name", "Shack")
    before = pi.stored(), pi.stored("-2")
    place = pi.top / "opt/mesh-station/addons/radio"
    # What an earlier version of the script has left there
    (place / "drivers").mkdir()
    for old in ("drivers/ferrite1.py", "aprs.py", "pictures.py", "settings.py", "radio.py"):
        (place / old).write_text("old")
    pages = [pi.etc / "addon/addon.js", pi.etc / "addons/radio-2/addon.js"]
    for page in pages:
        page.write_text("/* The page Radio, old */")
    (pi.top / "var/lib" / SERVICE).mkdir()
    (pi.top / "var/lib" / SERVICE / "unit.json").write_text("{}")
    (pi.top / "calls").unlink()
    assert pi.install("refresh", "quiet")[0] == 0
    assert (pi.stored(), pi.stored("-2")) == before and all(page.read_text() == (ADDON / "radio.js").read_text() for page in pages)
    parts = ("aprs", "pictures", "settings", "sound", "afsk", "net", "link", "ferrite1", "rfoundry1")
    assert sorted(file.name for file in place.iterdir()) == sorted(["radio.py", "plain.py", "usb.py", *(f"radio-{name}.py" for name in parts)])
    assert (pi.top / "var/lib" / SERVICE / "unit.json").exists(), "nobody has said that this is another radio"
    calls = (pi.top / "calls").read_text().splitlines()
    assert {f"restart {SERVICE}.service", f"restart {SERVICE}-2.service"} <= set(calls) and not [one for one in calls if "kiosk" in one]


def test_the_radio_goes_on_with_an_earlier_version_of_the_station(pi):
    """2026.12.9 has neither the files of the radio nor usb.py."""
    pi.bench.plug("ttyUSB0", "1.2")
    pi.install(pi.bench.name("1.2"))
    shutil.rmtree(pi.top / "opt/mesh-station/current")
    code = pi.top / "opt/mesh-station/addons/radio/radio.py"
    look = "import runpy, sys; found = runpy.run_path(sys.argv[1]); print(found['part']('radio-ferrite1').NAME, found['usb'].right('usb-X'))"
    done = subprocess.run([sys.executable, "-I", "-c", look, str(code)], env={"RUNTIME_DIRECTORY": str(pi.top), "STATE_DIRECTORY": str(pi.top)}, capture_output=True, text=True)
    assert done.stdout.strip().endswith("True"), done.stderr


@pytest.fixture
def desk(pi, admin, monkeypatch):
    """The settings at the display on that Raspberry Pi. A job runs at once instead of in a unit of its own."""
    real = subprocess.run
    monkeypatch.setattr(admin, "ETC", pi.etc)
    monkeypatch.setattr(admin, "SERIAL", pi.bench.serial)
    monkeypatch.setattr(admin, "memory_free", lambda: 400)
    monkeypatch.setattr(admin, "__file__", str(pi.top / "opt/mesh-station/current/admin.py"))
    monkeypatch.setattr(admin.subprocess, "run", lambda *args, **more: real(*args, **{"env": {**pi.bench.env, "PATH": f"{pi.top}/bin:{os.environ['PATH']}"}, **more}))
    for name, value in pi.bench.env.items():
        monkeypatch.setenv(name, value)
    salt = b"0" * 16
    admin.save(pi.etc / "pin.json", json.dumps({"salt": salt.hex(), "hash": admin.pin_hash("123456", salt)}))
    jobs = []

    def start(name, *words):
        jobs.append((name, *words))
        done = admin.run_job(name, *words)
        return {"message": json.loads((admin.STATE / "job.json").read_text())["message"], "code": done}
    monkeypatch.setattr(admin, "start_job", start)

    def ask(action, pin="123456", **more):
        return admin.request(json.dumps({"action": action, "pin": pin, **more}))
    return SimpleNamespace(admin=admin, ask=ask, jobs=jobs)


def test_a_radio_is_added_at_the_display(pi, desk):
    pi.bench.plug("ttyUSB0", "1.2")
    pi.bench.plug("ttyUSB1", "1.4")
    first, second = pi.bench.name("1.2"), pi.bench.name("1.4")
    with pytest.raises(desk.admin.Problem, match="Wrong PIN"):
        desk.ask("radio-add", pin="000000", device=first, tune=True)
    assert desk.jobs == [] and not (pi.etc / "radio.json").exists()
    assert desk.ask("radio-add", device=first, tune=True)["code"] == 0
    assert pi.stored() == {"device": first, "driver": "ferrite1", "tune": True, "locator": "", "here": True, "name": ""}
    assert (pi.etc / "addon/addon.js").exists() and "kiosk" not in (pi.top / "calls").read_text()
    with pytest.raises(desk.admin.Problem, match="uses this USB device already"):
        desk.ask("radio-add", device=first, tune=True)
    (pi.etc / "sources.json").write_text(json.dumps({"meshcore": {"mode": "direct", "host": "192.0.2.7", "port": 5000}}))
    desk.ask("radio-add", device=second, tune=False)
    assert pi.stored("-2") == {"device": second, "driver": "ferrite1", "tune": False, "locator": "", "here": False, "name": ""}, "a node in the network can stand elsewhere"
    assert desk.admin.radios() == {"1": {"name": "", "device": first, "tune": True, "here": True, "driver": "ferrite1"}, "2": {"name": "", "device": second, "tune": False, "here": False, "driver": "ferrite1"}}
    desk.ask("radio-remove", radio=1)
    assert not (pi.etc / "radio.json").exists() and pi.stored("-2") and list(desk.admin.radios()) == ["2"]
    desk.ask("radio-add", device=first, tune=False)
    assert pi.stored()["tune"] is False, "the lowest free number"


def test_the_middle_of_the_map_stays_without_the_radio(pi, desk):
    """Somebody has chosen it for the station, so it is there again for the next radio."""
    chosen, told = desk.admin.DATA.with_name("map-place.json"), pi.etc / "radio-place.json"
    chosen.parent.mkdir(parents=True, exist_ok=True)
    chosen.write_text('{"lat": 51.5, "lon": -0.12, "sort": "square"}')
    pi.bench.plug("ttyUSB0", "1.2")
    cable = pi.bench.name("1.2")
    desk.ask("radio-add", device=cable, tune=True)
    first = json.loads(told.read_text())
    assert first == {"lat": 51.5, "lon": -0.12, "blurKm": 5}
    desk.ask("radio-remove", radio=1)
    assert chosen.exists() and json.loads(told.read_text()) == first
    told.unlink()  # an earlier version has deleted it
    desk.ask("radio-add", device=cable, tune=True)
    assert json.loads(told.read_text()) == first
    told.unlink()
    desk.ask("radio-set", radio=1, here=False)
    assert not told.exists()
    desk.ask("radio-set", radio=1, here=True)
    assert json.loads(told.read_text()) == first
    desk.ask("radio-remove", radio=1)
    desk.admin.own_map("forget-place")
    assert not told.exists() and not chosen.exists()


def test_what_the_display_cannot_add(pi, desk):
    pi.bench.plug("ttyUSB0", "1.2")
    cable = pi.bench.name("1.2")
    for wrong in ({"device": "usb-Somebody_Else", "tune": True}, {"device": "../../etc/passwd", "tune": True}, {"device": f"{cable}; reboot", "tune": True}, {"device": [cable], "tune": True},
                  {"device": None, "tune": True}, {"device": "remove", "tune": True}, {"device": cable, "tune": 1}, {"device": cable}):
        with pytest.raises(desk.admin.Problem):
            desk.ask("radio-add", **wrong)
    (pi.etc / "sources.json").write_text(json.dumps({"meshtastic": {"mode": "usb", "device": cable}}))
    with pytest.raises(desk.admin.Problem, match="uses this USB device already"):
        desk.ask("radio-add", device=cable, tune=True)
    desk.admin.save_sources({mesh: {"mode": "direct", "host": f"192.0.2.{n}", "port": 4403} for n, mesh in enumerate(
        ["meshtastic", "meshtastic-2", "meshtastic-3", "meshcore", "meshcore-2", "meshcore-3"])})
    with pytest.raises(desk.admin.Problem, match="At most 6"):
        desk.ask("radio-add", device=cable, tune=True)
    for wrong in (0, 1, 4, "1", True, None, [1]):
        for action, more in (("radio-remove", {}), ("radio-set", {"tune": True})):
            with pytest.raises(desk.admin.Problem):
                desk.ask(action, radio=wrong, **more)
    assert desk.jobs == [] and not list(pi.etc.glob("radio*.json"))


def test_what_a_radio_may_do_is_changed_at_the_display(pi, desk):
    pi.bench.plug("ttyUSB0", "1.2")
    pi.install(pi.bench.name("1.2"), "name", "Shack", "locator", "IO91WM", "beside")
    before = pi.stored()
    assert desk.ask("radio-set", radio=1, tune=False)["radios"]["1"]["tune"] is False
    assert pi.stored() == {**before, "tune": False} and ("systemctl", "restart", f"{SERVICE}.service") in desk.admin.commands
    desk.ask("radio-set", radio=1, here=False)
    assert pi.stored() == {**before, "tune": False, "here": False}
    for wrong in ({}, {"tune": "yes"}, {"tune": 1}, {"tune": True, "here": True}):
        with pytest.raises(desk.admin.Problem):
            desk.ask("radio-set", radio=1, **wrong)


def test_what_the_installer_says_reaches_the_display(pi, desk):
    pi.bench.plug("ttyUSB0", "1.2")
    (pi.etc / "addon/addon.js").write_text("/* something else */")
    told = desk.ask("radio-add", device=pi.bench.name("1.2"), tune=True)
    assert told["code"] == 1 and "another add-on without a name" in told["message"]


def test_another_version_of_the_station_brings_its_radio_along(admin, tmp_path):
    release = admin.OPT / "releases/v2026.12.99"
    release.mkdir(parents=True)
    admin.renew_radios("v2026.12.99")
    (admin.ETC / "radio.json").write_text("{}")
    admin.renew_radios("v2026.12.99")
    assert admin.commands == [], "an earlier version has no radio, and the page goes on with the files that it has"
    (release / "radio-install.sh").write_text("")
    admin.renew_radios("v2026.12.99")
    assert admin.commands == [("bash", str(release / "radio-install.sh"), "refresh", "quiet")]


def test_an_update_looks_after_a_lock_that_outlasted_its_radio(admin, tmp_path, monkeypatch):
    release = admin.OPT / "releases/v2026.12.99"
    release.mkdir(parents=True)
    (release / "radio-install.sh").write_text("")
    monkeypatch.setattr(admin, "RADIO_RULES", tmp_path / "rules")
    assert admin.renew_radios("v2026.12.99") is True and admin.commands == []
    (tmp_path / "rules").write_text("")
    assert admin.renew_radios("v2026.12.99") is True and admin.commands == [("bash", str(release / "radio-install.sh"), "refresh", "quiet")]


def test_the_display_says_that_a_removed_radio_is_still_an_adapter(pi, desk, tmp_path):
    pi.bench.plug("ttyUSB0", "1.2")
    pi.install(pi.bench.name("1.2"), "driver", "rfoundry1")
    device = tmp_path / "device"
    (device / "if").mkdir(parents=True)
    for file, what in (("idVendor", "1fc9"), ("idProduct", "0096"), ("serial", "0123456789")):
        (device / file).write_text(what)
    (tmp_path / "net/usb0").mkdir(parents=True)
    (tmp_path / "net/usb0/device").symlink_to(device / "if")
    pi.bench.env["MESH_STATION_NET"] = str(tmp_path / "net")
    told = desk.ask("radio-remove", radio=1)
    assert told["code"] == 0 and "Switch it off now" in told["message"] and not (pi.etc / "radio.json").exists()


def test_a_radio_that_was_not_renewed_is_told(admin, monkeypatch):
    release = admin.OPT / "releases/v2026.12.99"
    release.mkdir(parents=True)
    (release / "radio-install.sh").write_text("")
    (admin.ETC / "radio.json").write_text("{}")
    assert admin.renew_radios("v2026.12.99") is True

    def run(*_, **__):
        raise admin.Problem("no space")

    monkeypatch.setattr(admin, "run", run)
    assert admin.renew_radios("v2026.12.99") is False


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
    code = (ADDON / "radio.js").read_text()
    line = re.search(r"^  const number = .*?\n  const called = [^\n]*$", code, re.M | re.S)[0]
    ask = 'const document = { currentScript: { src: "http://x%s/addon.js" } };%s\n console.log(called({}), "|", called({ data: { name: "Shack" } }))'
    for place, name in (("/addon", "Radio"), ("/addons/radio-2", "Radio 2")):
        assert subprocess.run(["node", "-e", ask % ("" if place == "/addon" else place, line)], capture_output=True, text=True, check=True).stdout == f"{name} | Shack\n"
