import hashlib
import inspect
import json
import os
import re
import subprocess
import time
import urllib.error

import pytest
from conftest import ROOT


def ask(admin, action, pin="123456", **more):
    return admin.request(json.dumps({"action": action, "pin": pin, **more}))


def test_pin_is_locked_after_five_tries_even_for_the_right_one(admin, monkeypatch):
    for _ in range(5):
        with pytest.raises(admin.Problem, match="Wrong PIN"):
            admin.check_pin("999999")
    with pytest.raises(admin.Problem, match="Too many"):
        admin.check_pin("123456")
    later = time.time() + admin.LOCKED_S + 1
    monkeypatch.setattr(admin.time, "time", lambda: later)
    admin.check_pin("123456")
    assert not (admin.STATE / "tries.json").exists()


@pytest.mark.parametrize("pin", [None, 123456, "", ["123456"], "1" * 5000])
def test_odd_pins_are_wrong(admin, pin):
    with pytest.raises(admin.Problem, match="Wrong PIN"):
        admin.check_pin(pin)


def test_the_first_pin_is_chosen_once_on_the_display(admin):
    for pin in ("654321", "1234567"):  # there is one already
        with pytest.raises(admin.Problem, match="a PIN already"):
            ask(admin, "pin-first", pin=pin)
    (admin.ETC / "pin.json").unlink()
    with pytest.raises(admin.Problem, match="No PIN yet"):
        ask(admin, "info")
    for pin in ("12345", "1" * 13, "12345a", None, 123456, "123456\n"):
        with pytest.raises(admin.Problem, match="6 to 12 digits"):
            ask(admin, "pin-first", pin=pin)
    assert ask(admin, "pin-first", pin="654321") == {"message": ""}
    assert (admin.ETC / "pin.json").stat().st_mode & 0o777 == 0o600
    admin.check_pin("654321")
    with pytest.raises(admin.Problem, match="Wrong PIN"):
        admin.check_pin("123456")


def test_unknown_action_and_bad_json(admin):
    with pytest.raises(admin.Problem, match="Unknown action"):
        ask(admin, "shell")
    with pytest.raises(admin.Problem, match="Bad request"):
        admin.request("[1]")


def test_every_action_needs_the_pin(admin):
    """Only these six work without it, and each of them has its own limit. Whoever adds one must add it here."""
    source = inspect.getsource(admin.request)
    before, after = source.split("check_pin(ask.get(\"pin\"))")
    names = r'"([a-z]+(?:-[a-z]+)*)"'
    assert set(re.findall(rf"action == {names}", before)) == {"pin-first", "wifi-again", "wake", "reply", "tool", "private-read"}
    behind = set(re.findall(rf"action == {names}", after)) | set(admin.JOBS)
    assert len(behind) > 30
    for action in sorted(behind):
        (admin.STATE / "tries.json").unlink(missing_ok=True)
        with pytest.raises(admin.Problem, match="Wrong PIN"):
            ask(admin, action, pin="000000")
    assert admin.commands == []


# ---- WiFi

def fake_nmcli(admin, monkeypatch, up_works):
    def run(*cmd, **_):
        admin.commands.append(cmd)
        if cmd[:2] == ("nmcli", "-t") and "DEVICE,TYPE,CONNECTION" in cmd:
            return "eth0:ethernet:\nwlan0:wifi:Old Net\n"
        if "up" in cmd and "uuid" in cmd and not up_works:
            raise admin.Problem("secrets were required")
        return ""

    monkeypatch.setattr(admin, "run", run)


def test_wifi_goes_back_to_the_old_network(admin, monkeypatch):
    fake_nmcli(admin, monkeypatch, up_works=False)
    with pytest.raises(admin.Problem, match="old network is in use again"):
        ask(admin, "wifi-set", ssid="New", password="secret-password")
    assert list(admin.NM_DIR.iterdir()) == []
    assert admin.commands[-1][-3:] == ("up", "id", "Old Net")


def test_wifi_password_is_in_a_private_file_and_never_on_a_command_line(admin, monkeypatch):
    fake_nmcli(admin, monkeypatch, up_works=True)
    old = admin.NM_DIR / "panel-00000000.nmconnection"
    old.write_text("x")
    assert ask(admin, "wifi-set", ssid="Büro;1", password=" pass\\word")["message"] == "Connected to Büro;1"
    (file,) = admin.NM_DIR.iterdir()
    assert file.stat().st_mode & 0o777 == 0o600
    assert "psk=\\spass\\\\word" in file.read_text()
    assert "ssid=66;195;188;114;111;59;49;" in file.read_text()
    assert not any("pass\\word" in part for cmd in admin.commands for part in cmd)


@pytest.mark.parametrize("ssid,password", [("", "12345678"), ("x" * 33, "12345678"), ("a", "short"), ("a", "12345678\n[x]"), (5, "12345678")])
def test_wifi_refuses_bad_input(admin, ssid, password):
    with pytest.raises(admin.Problem):
        admin.wifi_set(ssid, password)
    assert list(admin.NM_DIR.iterdir()) == []


def test_wifi_list(admin, monkeypatch):
    monkeypatch.setattr(admin, "run", lambda *_, **__: "*:70:WPA2:Home\n :90:WPA2:Home\n :40::Open\\:Net\n :10:WPA2:\n")
    assert admin.wifi_list()["networks"] == [
        {"ssid": "Home", "signal": 70, "secure": True, "active": True, "known": False},
        {"ssid": "Open:Net", "signal": 40, "secure": False, "active": False, "known": False}]


# ---- updates

@pytest.fixture(scope="session")
def release_key(tmp_path_factory):
    key = tmp_path_factory.mktemp("key") / "release"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
    return key


@pytest.fixture(autouse=True)
def signer(admin, release_key):
    admin.SIGNERS.write_text("release " + release_key.with_suffix(".pub").read_text())

    def sign(message):
        cmd = ["ssh-keygen", "-Y", "sign", "-q", "-f", release_key, "-n", "mesh-monitor-station"]
        return subprocess.run(cmd, input=message, capture_output=True, check=True).stdout

    admin.sign = sign


def release(admin, monkeypatch, tag, files, manifest=None, signed=None, notes=None):
    lines = "".join(f"{hashlib.sha256(d).hexdigest()} {n}\n" for n, d in files.items())
    seen = []

    def download(url, *_):
        seen.append(url)
        if url.endswith("/releases/latest"):
            return json.dumps({"tag_name": tag, "body": notes}).encode()
        name = url.rsplit("/", 1)[1]
        if name == "MANIFEST.sig":
            return admin.sign((signed or f"{tag}\n" + (manifest or lines)).encode())
        return (manifest or lines).encode() if name == "MANIFEST" else files[name]

    monkeypatch.setattr(admin, "download", download)
    return seen


def install(admin, *versions):
    for version in versions:
        (admin.OPT / "releases" / version).mkdir(parents=True)
    admin.switch_to(versions[-1])


GOOD = {"server.py": b"x = 1\n", "admin.py": b"y = 1\n"}


def test_update_and_rollback(admin, monkeypatch):
    install(admin, "v2026.12.1", "v2026.12.2")
    seen = release(admin, monkeypatch, "v2026.12.10", GOOD)
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    assert admin.panel_update() == "Station updated to v2026.12.10"
    assert admin.installed() == "v2026.12.10"
    assert sorted(p.name for p in (admin.OPT / "releases").iterdir()) == ["v2026.12.10", "v2026.12.2"]
    assert all("fintlp/mesh-monitor-station" in url for url in seen)
    admin.auto_update_set("station", True)
    assert admin.rollback().startswith("Back on v2026.12.2. New versions wait")
    assert admin.auto_updates()["station"] is False
    assert admin.installed() == "v2026.12.2"


def test_update_that_does_not_start_goes_back(admin, monkeypatch):
    install(admin, "v2026.12.2")
    release(admin, monkeypatch, "v2026.12.3", GOOD)
    monkeypatch.setattr(admin, "panel_answers", lambda: admin.installed() == "v2026.12.2")
    with pytest.raises(admin.Problem, match="v2026.12.3 did not start. v2026.12.2 is running again"):
        admin.panel_update()
    assert admin.installed() == "v2026.12.2"


@pytest.mark.parametrize("files,manifest", [
    (GOOD, "0" * 64 + " server.py\n"),
    ({"server.py": b"def (", "admin.py": b""}, None),
    (GOOD, "0" * 64 + " ../evil\n"),
    ({"server.py": b""}, None),
])
def test_bad_update_changes_nothing(admin, monkeypatch, files, manifest):
    install(admin, "v2026.12.2")
    release(admin, monkeypatch, "v2026.12.3", files, manifest)
    with pytest.raises((admin.Problem, SyntaxError, OSError)):
        admin.panel_update()
    assert admin.installed() == "v2026.12.2"
    assert [p.name for p in (admin.OPT / "releases").iterdir()] == ["v2026.12.2"]


def test_update_needs_the_right_signature(admin, monkeypatch):
    install(admin, "v2026.12.2")
    lines = "".join(f"{hashlib.sha256(d).hexdigest()} {n}\n" for n, d in GOOD.items())
    for signed in ("something else", "v2026.12.1\n" + lines, lines):
        release(admin, monkeypatch, "v2026.12.3", GOOD, signed=signed)
        with pytest.raises(admin.Problem, match="signature of v2026.12.3 is not valid"):
            admin.panel_update()
    release(admin, monkeypatch, "v2026.12.3", GOOD)
    for signers, message in (("release ssh-ed25519 " + "A" * 68, "not valid"), ("# none yet\n", "no release key")):
        admin.SIGNERS.write_text(signers)
        with pytest.raises(admin.Problem, match=message):
            admin.panel_update()
    assert admin.installed() == "v2026.12.2"


INSTALLER = """echo "== Setting up"
here="$(cd "$(dirname "$0")" && pwd)"
[ "$1" = --update ] && [ -f "$here/station/server.py" ] && [ -f "$here/station/MANIFEST" ] && [ -f "$here/system/a.service" ] || exit 1
echo "$(cat "$here/VERSION")" >> OPT/ran
[ ! -e OPT/broken ] || { echo "E: no space"; exit 1; }
ln -sfn "OPT/releases/v$(cat "$here/VERSION")" OPT/current
cp "$here/station/setup-files.txt" ETC/setup-files.txt
"""


def with_setup(admin, unit=b"[Unit]\n"):
    """A release with system files: the list is one of the signed files."""
    setup = {"install.sh": INSTALLER.replace("OPT", str(admin.OPT)).replace("ETC", str(admin.ETC)).encode(), "system/a.service": unit}
    listed = "".join(f"{hashlib.sha256(d).hexdigest()} {n}\n" for n, d in setup.items()).encode()
    return {**GOOD, "setup-files.txt": listed}, {**setup, "a.service": unit}


def offer(admin, monkeypatch, tag, unit=b"[Unit]\n", change=None):
    station, setup = with_setup(admin, unit)
    seen = release(admin, monkeypatch, tag, station)
    from_station = admin.download
    base = f"https://raw.githubusercontent.com/fintlp/mesh-monitor-station/{tag}"

    def download(url, *more):
        name = url.removeprefix(base + "/")
        if name in setup:
            seen.append(url)
            return change if change is not None and name == "system/a.service" else setup[name]
        return from_station(url, *more)

    monkeypatch.setattr(admin, "download", download)
    return seen


def ran(admin):
    return (admin.OPT / "ran").read_text().split() if (admin.OPT / "ran").exists() else []


def test_an_update_brings_new_system_files_without_ssh(admin, monkeypatch):
    install(admin, "v2026.12.2")
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    offer(admin, monkeypatch, "v2026.12.3")
    assert admin.panel_update() == "Station updated to v2026.12.3"
    assert ran(admin) == ["2026.12.3"] and admin.installed() == "v2026.12.3"
    assert "setup-files.txt" in (admin.OPT / "current/MANIFEST").read_text()  # the security check compares with it
    offer(admin, monkeypatch, "v2026.12.4")  # the same system files: the installer has nothing to do
    admin.panel_update()
    assert ran(admin) == ["2026.12.3"] and admin.installed() == "v2026.12.4"
    offer(admin, monkeypatch, "v2026.12.5", unit=b"[Service]\n")
    admin.panel_update()
    assert ran(admin) == ["2026.12.3", "2026.12.5"]


def test_going_back_also_puts_the_old_system_files_back(admin, monkeypatch):
    install(admin, "v2026.12.2")
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    for tag, unit in (("v2026.12.3", b"[Unit]\n"), ("v2026.12.4", b"[Service]\n")):
        offer(admin, monkeypatch, tag, unit)
        admin.panel_update()
    admin.rollback()
    assert ran(admin) == ["2026.12.3", "2026.12.4", "2026.12.3"]
    assert admin.installed() == "v2026.12.3"
    assert not admin.setup_waits("v2026.12.3") and admin.setup_waits("v2026.12.4")


def test_in_the_night_new_system_files_wait_for_a_tap(admin, monkeypatch):
    install(admin, "v2026.12.2")
    offer(admin, monkeypatch, "v2026.12.3")
    assert "Start it on the display" in admin.nightly_update()
    assert admin.installed() == "v2026.12.2" and ran(admin) == []
    assert json.loads((admin.ETC / "updates-found.json").read_text())["station"] == "v2026.12.3"


def test_an_installer_that_stops_goes_back(admin, monkeypatch):
    install(admin, "v2026.12.2")
    offer(admin, monkeypatch, "v2026.12.3")
    (admin.OPT / "broken").touch()
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    with pytest.raises(admin.Problem, match="E: no space. v2026.12.2 is running again"):
        admin.panel_update()
    assert admin.installed() == "v2026.12.2"


def test_it_says_when_system_files_are_not_back(admin, monkeypatch):
    install(admin, "v2026.12.2")
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    offer(admin, monkeypatch, "v2026.12.3")
    admin.panel_update()
    offer(admin, monkeypatch, "v2026.12.4", unit=b"[Service]\n")

    def setup(version):  # stops after its first change, for both versions
        (admin.ETC / "setup-files.txt").unlink(missing_ok=True)
        raise admin.Problem("The installer stopped: E: no space")

    monkeypatch.setattr(admin, "run_setup", setup)
    with pytest.raises(admin.Problem, match=r"Not all system files of v2026.12.3 are back, so start the update again later. v2026.12.3 is running again\."):
        admin.panel_update()
    assert admin.installed() == "v2026.12.3" and admin.station_check()["newer"]


def slow(admin, monkeypatch, times):
    """The restart of the services takes too long, so many times."""
    real, left = admin.run, [times]

    def run(*cmd, **more):
        if cmd[:2] == ("systemctl", "restart") and left[0]:
            left[0] -= 1
            raise subprocess.TimeoutExpired(cmd, 240)
        return real(*cmd, **more)

    monkeypatch.setattr(admin, "run", run)


def test_a_restart_that_takes_too_long_goes_back(admin, monkeypatch):
    install(admin, "v2026.12.2")
    release(admin, monkeypatch, "v2026.12.3", GOOD)
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    slow(admin, monkeypatch, 1)
    with pytest.raises(admin.Problem, match="v2026.12.3 did not start. v2026.12.2 is running again"):
        admin.panel_update()
    assert admin.installed() == "v2026.12.2" and not (admin.OPT / "previous").exists()


def test_it_does_not_say_that_the_earlier_version_runs_when_it_does_not_answer(admin, monkeypatch):
    install(admin, "v2026.12.2")
    release(admin, monkeypatch, "v2026.12.3", GOOD)
    monkeypatch.setattr(admin, "panel_answers", lambda: False)
    slow(admin, monkeypatch, 3)
    with pytest.raises(admin.Problem, match="v2026.12.2 is back in place, but does not answer yet"):
        admin.panel_update()
    assert admin.installed() == "v2026.12.2"


def test_a_repair_keeps_the_way_back(admin, monkeypatch):
    install(admin, "v2026.12.2")
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    offer(admin, monkeypatch, "v2026.12.3")
    admin.panel_update()
    (admin.ETC / "setup-files.txt").unlink()  # the installer was cut off
    admin.panel_update()
    assert ran(admin) == ["2026.12.3", "2026.12.3"]
    assert admin.rollback().startswith("Back on v2026.12.2") and admin.installed() == "v2026.12.2"


class PowerCut(BaseException):
    """Ends the program where it is, and nothing tidies up."""


def cut(admin, monkeypatch, job, switched):
    """The power goes while a version is put in place, before or after the switch to it."""
    def place(version):
        if switched:
            admin.switch_to(version)
        raise PowerCut

    with monkeypatch.context() as patch:
        patch.setattr(admin, "put_in_place", place)
        with pytest.raises(PowerCut):
            job()


@pytest.mark.parametrize("switched", [True, False])
def test_the_way_back_is_right_after_a_power_cut(admin, monkeypatch, switched):
    install(admin, "v2026.12.2")
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    for number in (3, 4):
        offer(admin, monkeypatch, f"v2026.12.{number}", b"[Unit]\n" * number)
        admin.panel_update()
    offer(admin, monkeypatch, "v2026.12.5")
    cut(admin, monkeypatch, admin.panel_update, switched)
    assert admin.earlier() == ("v2026.12.4" if switched else "v2026.12.3")
    (admin.ETC / "setup-files.txt").unlink()  # as the installer does at its start
    admin.panel_update()
    assert admin.installed() == "v2026.12.5" and admin.earlier() == "v2026.12.4" and not (admin.OPT / "came-from").exists()
    assert sorted(p.name for p in (admin.OPT / "releases").iterdir()) == ["v2026.12.4", "v2026.12.5"]
    cut(admin, monkeypatch, admin.rollback, switched)
    assert admin.earlier() == ("v2026.12.5" if switched else "v2026.12.4")
    admin.rollback()
    assert admin.installed() == ("v2026.12.5" if switched else "v2026.12.4")


def test_an_update_that_fails_leaves_the_way_back_as_it_was(admin, monkeypatch):
    install(admin, "v2026.12.2")
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    release(admin, monkeypatch, "v2026.12.3", GOOD)
    admin.panel_update()
    release(admin, monkeypatch, "v2026.12.4", GOOD)
    monkeypatch.setattr(admin, "panel_answers", lambda: admin.installed() == "v2026.12.3")
    with pytest.raises(admin.Problem, match="v2026.12.3 is running again"):
        admin.panel_update()
    assert admin.earlier() == "v2026.12.2" and not (admin.OPT / "came-from").exists()


def test_everything_is_on_the_card_before_the_switch(admin, monkeypatch):
    install(admin, "v2026.12.2")
    seen, replace = [], os.replace
    monkeypatch.setattr(admin.os, "sync", lambda: seen.append("sync"))
    monkeypatch.setattr(admin.os, "replace", lambda a, b: (seen.append(os.path.basename(b)), replace(a, b)))
    admin.switch_to("v2026.12.2")
    assert seen == ["sync", "current", "sync"]


@pytest.mark.parametrize("exchange", [True, False])
def test_a_folder_takes_the_place_of_the_one_before(admin, monkeypatch, tmp_path, exchange):
    new, final = tmp_path / ".new", tmp_path / "v2026.12.2"
    for folder, text in ((new, "new"), (final, "old")):
        folder.mkdir()
        (folder / "a").write_text(text)
    real = subprocess.run

    def run(cmd, **more):  # the mv of Debian 13 can do it, others not
        if not exchange:
            return real(["false"])
        for a, b in ((new, tmp_path / "x"), (final, new), (tmp_path / "x", final)):
            a.rename(b)
        return real(["true"])

    monkeypatch.setattr(admin.subprocess, "run", run)
    admin.put_folder(new, final)
    assert (final / "a").read_text() == "new" and [p.name for p in tmp_path.glob("*2026*")] == ["v2026.12.2"] and not new.exists()


def test_the_message_says_when_the_radio_was_not_renewed(admin, monkeypatch):
    install(admin, "v2026.12.2")
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    monkeypatch.setattr(admin, "renew_radios", lambda version: False)
    release(admin, monkeypatch, "v2026.12.3", GOOD)
    assert admin.panel_update() == "Station updated to v2026.12.3. The radio still has its earlier program."
    assert f'echo "{admin.RADIO_LEFT}"' in (ROOT / "install.sh").read_text()


def test_changed_system_files_are_refused(admin, monkeypatch):
    install(admin, "v2026.12.2")
    offer(admin, monkeypatch, "v2026.12.3", change=b"evil")
    with pytest.raises(admin.Problem, match="Checksum differs: system/a.service"):
        admin.panel_update()
    assert ran(admin) == [] and admin.installed() == "v2026.12.2"
    assert not any((admin.OPT / "setup").iterdir())
    assert [p.name for p in (admin.OPT / "releases").iterdir()] == ["v2026.12.2"]


@pytest.mark.parametrize("name", ["../x", "/etc/passwd", "system/../x", "system/a/b", "other/x", "system/"])
def test_the_list_of_system_files_stays_in_its_folder(admin, name):
    assert not admin.SETUP_NAME.fullmatch(name)


def test_an_older_station_catches_up_with_a_second_tap(admin, monkeypatch):
    """Versions before this one install only the program. Then the same version is offered once more, for its system files."""
    install(admin, "v2026.12.3")
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    offer(admin, monkeypatch, "v2026.12.3")
    (admin.OPT / "releases/v2026.12.3/setup-files.txt").write_bytes(with_setup(admin)[0]["setup-files.txt"])
    assert ask(admin, "station-check")["newer"]
    assert admin.panel_update() == "Station updated to v2026.12.3"
    assert ran(admin) == ["2026.12.3"]
    assert not ask(admin, "station-check")["newer"]
    assert "up to date" in admin.panel_update()


@pytest.mark.parametrize("tag", ["v2026.12.2", "v2026.12.1"])
def test_no_downgrade(admin, monkeypatch, tag):
    install(admin, "v2026.12.2")
    release(admin, monkeypatch, tag, GOOD)
    assert "up to date" in admin.panel_update()


def test_the_check_only_looks(admin, monkeypatch):
    install(admin, "v2026.12.2")
    notes = "**New:** see [the list](https://example.org/x) and `more`\r\n<b>line</b>\x1b[31m\n\nSecond paragraph"
    seen = release(admin, monkeypatch, "v2026.12.3", GOOD, notes=notes)
    found = ask(admin, "station-check")
    assert found == {"installed": "v2026.12.2", "latest": "v2026.12.3", "newer": True, "notes": "New: see the list and more <b>line</b> [31m"}
    assert len(seen) == 1
    assert json.loads((admin.ETC / "updates-found.json").read_text())["station"] == "v2026.12.3"
    assert admin.installed() == "v2026.12.2"
    release(admin, monkeypatch, "v2026.12.2", GOOD, notes="x" * 5000)
    found = ask(admin, "station-check")
    assert json.loads((admin.ETC / "updates-found.json").read_text())["station"] is None
    assert not found["newer"] and len(found["notes"]) == 300


@pytest.mark.parametrize("error,message", [
    (urllib.error.URLError("no route"), "connected to the internet"), (TimeoutError(), "connected to the internet"),
    (urllib.error.HTTPError("", 404, "", {}, None), "no release yet"), (urllib.error.HTTPError("", 403, "", {}, None), "error 403")])
def test_no_answer_from_github_is_explained(admin, monkeypatch, error, message):
    def download(*_):
        raise error

    monkeypatch.setattr(admin, "download", download)
    with pytest.raises(admin.Problem, match=message):
        ask(admin, "station-check")


def test_a_job_shows_its_steps_and_its_result(admin, monkeypatch):
    install(admin, "v2026.12.2")
    release(admin, monkeypatch, "v2026.12.3", GOOD)
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    steps, save = [], admin.save

    def watch(path, text, mode=0o600):
        save(path, text, mode)
        if path == admin.PROGRESS:
            assert path.stat().st_mode & 0o777 == 0o644
            steps.append(json.loads(text))

    monkeypatch.setattr(admin, "save", watch)
    assert admin.run_job("station-update") == 0
    assert "Downloading file 2 of 2" in [s["step"] for s in steps]
    percents = [s["percent"] for s in steps if s["percent"] is not None]
    assert percents == sorted(percents) and percents[-1] == 90
    assert all(s["busy"] for s in steps[:-1])
    assert steps[-1] == {"action": "station-update", "busy": False, "ok": True, "step": "Station updated to v2026.12.3", "percent": None}
    steps.clear()
    admin.rollback()  # from the command line, without a job
    admin.JOBS["flash"] = lambda: "ok"
    admin.run_job("flash")  # has its own file
    assert steps == []


APT = """#!/bin/bash
fd=${2#APT::Status-Fd=}
echo "dlstatus:1:50.0:Retrieving file 1 of 2" >&$fd
echo "pmstatus:libexample:25.0:Unpacking libexample (arm64)" >&$fd
echo "pmstatus:dpkg-exec:100.0:Running dpkg" >&$fd
echo "Reading package lists..."
echo "E: Something: went wrong" >&2
echo "last line"
sleep 30 >/dev/null 2>&1 &
exit $APT_CODE
"""


def test_apt_reports_its_progress(admin, monkeypatch, tmp_path):
    (tmp_path / "apt-get").write_text(APT)
    (tmp_path / "apt-get").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    monkeypatch.setenv("APT_CODE", "0")
    steps = []
    monkeypatch.setattr(admin, "step", lambda *a: steps.append(a))
    monkeypatch.setattr(admin.threading.Thread, "join", lambda *_, join=admin.threading.Thread.join: join(_[0], 1))
    start = time.monotonic()
    admin.real_apt("upgrade", base=10, download=30, install=60, timeout=20)  # sleep keeps the pipe open and must not block
    assert steps == [("Downloading file 1 of 2", 25), ("Installing libexample", 55), ("Installing", 100)]
    assert time.monotonic() - start < 10
    monkeypatch.setenv("APT_CODE", "100")
    with pytest.raises(admin.Problem, match="^E: Something: went wrong$"):
        admin.real_apt("upgrade", base=10, download=30, install=60, timeout=20)


def test_jobs_exclude_each_other(admin, tmp_path):
    import fcntl

    other = tmp_path / "lock"
    (admin.ETC / "config.json").write_text(json.dumps({"lockFile": str(other)}))
    with open(other, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        for action in ("system-update", "station-update", "restart", "shut-down"):
            with pytest.raises(admin.Problem, match="Another job is running"):
                ask(admin, action)
    assert ask(admin, "restart")["message"] == "Restarting"
    assert admin.commands[-1] == ("systemctl", "--no-block", "reboot")
    assert ask(admin, "shut-down")["message"] == "Shutting down"
    assert admin.commands[-1] == ("systemctl", "--no-block", "poweroff")


# ---- sources

def test_direct_source(admin):
    assert ask(admin, "source-set", mesh="meshcore", mode="direct", host="192.0.2.30", port=5000)["message"] == "Saved"
    assert admin.sources()["meshcore"] == {"mode": "direct", "host": "192.0.2.30", "port": 5000}
    assert admin.sources()["meshtastic"]["mode"] == "gateway"
    assert admin.commands[-1] == ("systemctl", "restart", "mesh-station-direct.service")


@pytest.mark.parametrize("host,port", [("", 5000), ("192.0.2", 5000), ("192.0.2.300", 5000), ("-o x", 5000), ("a/b", 5000), (None, 5000),
                                       ("192.0.2.30", 0), ("192.0.2.30", "5000"), ("192.0.2.30", True), ("192.0.2.30", 70000)])
def test_direct_source_refuses_bad_addresses(admin, host, port):
    with pytest.raises(admin.Problem):
        admin.source_set("meshcore", "direct", host, port)


def test_a_mesh_that_openclaw_uses_cannot_be_read_directly(admin):
    admin.DATA.write_text(json.dumps({"networks": [{"id": "meshcore"}]}))
    with pytest.raises(admin.Problem, match="OpenClaw uses this mesh"):
        admin.source_set("meshcore", "direct", "192.0.2.30", 5000)
    admin.source_set("meshtastic", "direct", "192.0.2.31", 4403)
    admin.unbind()
    admin.source_set("meshcore", "direct", "192.0.2.30", 5000)


def test_the_assistant_is_offered_until_it_is_done(admin):
    ask = lambda action: admin.request(admin.json.dumps({"action": action, "pin": "123456"}))  # noqa: E731
    assert ask("info")["setUp"] is False
    ask("setup-done")
    assert ask("info")["setUp"] is True


def test_usb_source(admin, tmp_path, monkeypatch):
    folder = tmp_path / "by-id"
    folder.mkdir()
    for name in ("usb-Maker_Board_AA11-if00", "usb-Maker_Board_BB22-if00", "usb-odd name", "other"):
        (folder / name).touch()
    monkeypatch.setattr(admin, "SERIAL", folder)
    ask(admin, "source-set", mesh="meshcore", mode="usb", device="usb-Maker_Board_AA11-if00")
    assert admin.sources()["meshcore"]["device"] == "usb-Maker_Board_AA11-if00"
    assert ask(admin, "usb-list")["devices"] == [{"id": "usb-Maker_Board_AA11-if00", "usedBy": "meshcore"}, {"id": "usb-Maker_Board_BB22-if00", "usedBy": None}]
    for device in ("usb-Maker_Board_AA11-if00", "usb-gone", "../../sda", "usb-odd name", None):
        with pytest.raises(admin.Problem):
            admin.source_set("meshtastic", "usb", device=device)
    admin.DATA.write_text(json.dumps({"networks": [{"id": "meshtastic"}]}))
    with pytest.raises(admin.Problem, match="OpenClaw uses this mesh"):
        admin.source_set("meshtastic", "usb", device="usb-Maker_Board_BB22-if00")


def test_a_new_version_also_restarts_the_reader_of_the_nodes(admin, monkeypatch):
    monkeypatch.setattr(admin, "panel_answers", lambda: True)
    admin.activate("v2026.12.2", "v2026.12.1")
    assert "mesh-station-direct.service" in admin.commands[-2] and admin.commands[-1] == ("systemctl", "--no-block", "try-restart", "mesh-station-apps.service")


def test_turn_the_picture_and_back(admin, monkeypatch):
    flag = admin.ETC / "display-turned"
    for turned in (True, True, False, False):
        assert admin.request(json.dumps({"action": "display-set", "pin": "123456", "turned": turned}))["turned"] is turned
        assert flag.exists() is turned
    with pytest.raises(admin.Problem):
        admin.request(json.dumps({"action": "display-set", "pin": "123456", "turned": "yes"}))
    with pytest.raises(admin.Problem):
        admin.request(json.dumps({"action": "display-set", "pin": "000000", "turned": True}))
    monkeypatch.setenv("MESH_STATION_ETC", str(admin.ETC))
    monkeypatch.setattr(admin.sys, "argv", ["admin.py", "turn-display"])
    for expected in (True, False):
        assert admin.main() == 0
        assert flag.exists() is expected


def test_brightness_for_day_and_night(admin, monkeypatch, tmp_path):
    monkeypatch.setattr(admin, "BACKLIGHT", tmp_path / "backlight")
    monkeypatch.setattr(admin, "NIGHT", tmp_path / "timer.d" / "night.conf")
    assert admin.brightness() is None
    with pytest.raises(admin.Problem):
        ask(admin, "brightness-set", day=50)
    panel = tmp_path / "backlight" / "panel"
    panel.mkdir(parents=True)
    (panel / "max_brightness").write_text("255\n")
    (panel / "brightness").write_text("255\n")
    admin.brightness_apply()  # nothing chosen yet, nothing changes
    assert (panel / "brightness").read_text() == "255\n"
    assert ask(admin, "brightness-set", day=60)["brightness"]["day"] == 60
    assert (panel / "brightness").read_text() == "153"
    assert admin.commands == []
    ask(admin, "brightness-set", on=True, night=10, **{"from": "21:30"})
    assert admin.NIGHT.read_text() == "[Timer]\nOnCalendar=*-*-* 21:30:00\nOnCalendar=*-*-* 07:00:00\n"
    assert ("systemctl", "restart", "mesh-station-brightness.timer") in admin.commands
    for now, value in (("21:29", "153"), ("21:30", "26"), ("06:59", "26"), ("07:00", "153")):
        monkeypatch.setattr(admin.time, "strftime", lambda *_, now=now: now)
        admin.brightness_apply()
        assert (panel / "brightness").read_text() == value
    for wrong in ({"day": 9}, {"night": 101}, {"day": True}, {"day": "50"}, {"from": "24:00"}, {"to": "7:00"}, {"from": "07:00"}, {"to": "07:00\n"}, {"on": 1}):
        with pytest.raises(admin.Problem):
            ask(admin, "brightness-set", **wrong)
    # A new message at night, when the owner wants it.
    monkeypatch.setattr(admin.time, "strftime", lambda *_: "23:00")
    admin.brightness_apply()
    before = len(admin.commands)
    admin.request('{"action": "wake"}')
    assert ((panel / "brightness").read_text(), len(admin.commands)) == ("26", before)
    with pytest.raises(admin.Problem):
        ask(admin, "brightness-set", wake="yes")
    ask(admin, "brightness-set", wake=True)
    admin.request('{"action": "wake"}')
    assert (panel / "brightness").read_text() == "153"
    assert "--on-active=30" in admin.commands[-1] and admin.commands[-1][-3:] == ("systemctl", "start", "mesh-station-brightness.service")
    admin.brightness_apply()
    assert (panel / "brightness").read_text() == "26"
    before = len(admin.commands)
    monkeypatch.setattr(admin.time, "strftime", lambda *_: "12:00")
    admin.request('{"action": "wake"}')
    assert len(admin.commands) == before
    ask(admin, "brightness-set", on=False)
    assert "OnCalendar" not in admin.NIGHT.read_text()


def test_the_night_also_works_without_a_brightness_setting(admin, server, monkeypatch, tmp_path):
    """A display that is dark at night needs the two times, even when its brightness cannot be changed."""
    monkeypatch.setattr(server, "ETC", admin.ETC)
    monkeypatch.setattr(admin, "BACKLIGHT", tmp_path / "backlight")
    monkeypatch.setattr(admin, "NIGHT", tmp_path / "night.conf")
    assert admin.night() == server.night() == {"from": "22:00", "to": "07:00"}
    assert ask(admin, "night-set", **{"from": "21:30"})["night"] == {"from": "21:30", "to": "07:00"} == server.night()
    assert admin.commands == [] and not admin.NIGHT.exists()
    for wrong in ({"from": "24:00"}, {"to": "7:00"}, {"to": "21:30"}, {"to": None}, {"to": "07:00\n"}):
        with pytest.raises(admin.Problem):
            ask(admin, "night-set", **wrong)
    panel = tmp_path / "backlight" / "panel"
    panel.mkdir(parents=True)
    (panel / "max_brightness").write_text("255\n")
    (panel / "brightness").write_text("255\n")
    ask(admin, "brightness-set", on=True)
    done = ask(admin, "night-set", to="06:00")
    assert done["night"] == {"from": "21:30", "to": "06:00"} == server.night() and done["brightness"]["on"] is True
    assert "06:00:00" in admin.NIGHT.read_text()  # the brightness follows
    for broken in ("[]", "x", '{"from": 5, "to": "07:00"}'):
        (admin.ETC / "brightness.json").write_text(broken)
        assert server.night() == {"from": "22:00", "to": "07:00"}


def test_only_known_time_zones(admin, monkeypatch):
    def run(*cmd, **_):
        admin.commands.append(cmd)
        return "Europe/Vienna\nAmerica/Argentina/Salta\nEtc/GMT+1\nUTC\n" if "list-timezones" in cmd else ""

    monkeypatch.setattr(admin, "run", run)
    assert ask(admin, "zone-list")["zones"] == ["Europe/Vienna", "America/Argentina/Salta", "UTC"]
    ask(admin, "zone-set", zone="Europe/Vienna")
    assert admin.commands[-1] == ("timedatectl", "set-timezone", "Europe/Vienna")
    for wrong in ("Etc/GMT+1", "../../etc/passwd", "--help", None, 5):
        with pytest.raises(admin.Problem):
            ask(admin, "zone-set", zone=wrong)
        assert "set-timezone" not in admin.commands[-1]


def test_time_server(admin, monkeypatch, tmp_path):
    file = tmp_path / "timesyncd.conf.d" / "mesh-station.conf"
    monkeypatch.setattr(admin, "TIMESYNC", file)
    assert admin.time_server() == ""
    ask(admin, "time-server-set", host="ntp.example.org")
    assert file.read_text() == "[Time]\nNTP=ntp.example.org\n"
    assert admin.time_server() == "ntp.example.org"
    assert admin.commands[-1] == ("systemctl", "restart", "systemd-timesyncd.service")
    for wrong in ("a b", "x\nFallbackNTP=evil", "-x", None):
        with pytest.raises(admin.Problem):
            ask(admin, "time-server-set", host=wrong)
    assert admin.time_server() == "ntp.example.org"
    ask(admin, "time-server-set", host="")
    assert not file.exists()


# ---- WiFi: networks that are known

def known_nmcli(admin, monkeypatch, connected="", works=()):
    names = {"u-home": "Home", "u-shed": "Shed"}

    def run(*cmd, **_):
        admin.commands.append(cmd)
        if "DEVICE,TYPE,CONNECTION" in cmd:
            return f"wlan0:wifi:{connected}\n"
        if "UUID,TYPE" in cmd:
            return "u-lan:802-3-ethernet\nu-home:802-11-wireless\nu-shed:802-11-wireless\n"
        if "802-11-wireless.ssid" in cmd:
            return names[cmd[-1]] + "\n"
        if "wifi" in cmd and "list" in cmd:
            return "*:70:WPA2:Home\n :50:WPA2:Other\n"
        if "uuid" in cmd and cmd[-1] not in works:
            raise admin.Problem("no secrets")
        return ""

    monkeypatch.setattr(admin, "run", run)
    return lambda: [cmd[-1] for cmd in admin.commands if "up" in cmd]


def test_known_networks_are_marked(admin, monkeypatch):
    known_nmcli(admin, monkeypatch, "Home")
    assert [(n["ssid"], n["known"]) for n in admin.wifi_list()["networks"]] == [("Home", True), ("Other", False)]


def test_a_known_network_needs_no_password(admin, monkeypatch):
    tried = known_nmcli(admin, monkeypatch, "Home", works=("u-shed",))
    assert ask(admin, "wifi-join", ssid="Shed")["message"] == "Connected to Shed"
    assert tried() == ["u-shed"]


def test_a_saved_password_that_fails_goes_back_and_asks(admin, monkeypatch):
    tried = known_nmcli(admin, monkeypatch, "Home")
    with pytest.raises(admin.Problem, match="Enter it again"):
        ask(admin, "wifi-join", ssid="Shed")
    assert tried() == ["u-shed", "Home"]
    with pytest.raises(admin.Problem, match="not known"):
        ask(admin, "wifi-join", ssid="Other")


def test_the_station_connects_again_without_the_pin(admin, monkeypatch):
    tried = known_nmcli(admin, monkeypatch, works=("u-shed",))
    assert admin.request('{"action": "wifi-again"}')["message"] == "Connected to Shed"
    assert tried() == ["u-home", "u-shed"]
    assert (admin.STATE / "wifi-lost.log").stat().st_mode & 0o777 == 0o600


def test_without_the_pin_nothing_happens_while_the_wifi_works(admin, monkeypatch):
    tried = known_nmcli(admin, monkeypatch, "Home", works=("u-shed",))
    admin.request('{"action": "wifi-again", "ssid": "Shed"}')
    assert tried() == []
    with pytest.raises(admin.Problem):
        admin.request('{"action": "wifi-join", "ssid": "Shed"}')
    assert tried() == []


def test_a_wish_for_an_add_on_needs_the_pin(admin, tmp_path):
    run, other = tmp_path / "run", tmp_path / "other"
    for place in (run, other, admin.ETC / "addon", admin.ETC / "addons/radio-2"):
        place.mkdir(parents=True, exist_ok=True)
    (admin.ETC / "addon/ask").symlink_to(run)
    (admin.ETC / "addons/radio-2/ask").symlink_to(other)
    wish = {"do": "use", "use": "APRS"}
    with pytest.raises(admin.Problem, match="Wrong PIN"):
        ask(admin, "addon-wish", pin="000000", addon="", wish=wish)
    assert not list(run.iterdir())
    assert ask(admin, "addon-wish", addon="", wish=wish) == {"message": ""}
    ask(admin, "addon-wish", addon="radio-2", wish={"do": "rest"})
    assert json.loads((run / "allowed.json").read_text()) == wish and json.loads((other / "allowed.json").read_text()) == {"do": "rest"}
    for bad in ({"addon": "../addon"}, {"addon": None}, {"addon": "Radio"}, {"addon": ["radio-2"]}, {"addon": "radio-3"}, {"wish": "x"}, {"wish": {"do": "x" * 3000}}):
        with pytest.raises(admin.Problem):
            ask(admin, "addon-wish", **{"addon": "", "wish": wish, **bad})


def test_a_link_in_the_folder_of_an_add_on_is_not_followed(admin, tmp_path):
    """The folder belongs to a program without rights, and admin.py runs as root."""
    run, secret = tmp_path / "run", tmp_path / "secret"
    run.mkdir()
    secret.write_text("mine")
    (admin.ETC / "addon").mkdir(parents=True, exist_ok=True)
    (admin.ETC / "addon/ask").symlink_to(run)
    (run / "allowed.json").symlink_to(secret)
    (run / f".allowed.json.{os.getpid()}").symlink_to(secret)  # the name of the unfinished file in earlier versions. Nobody can guess it now
    ask(admin, "addon-wish", addon="", wish={"do": "use"})
    assert secret.read_text() == "mine" and not (run / "allowed.json").is_symlink()
