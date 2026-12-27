"""The file for a new memory card: card/vendor-data."""
import hashlib
import http.client
import json
import subprocess
import types
import urllib.error

import pytest
from conftest import ROOT

FILE = ROOT / "card/vendor-data"
STATION = {"server.py": b"x = 1\n"}
SETUP = {"install.sh": b"echo '== Installing'\n[ \"$(cat \"$(dirname \"$0\")/VERSION\")\" = 2026.12.8 ] || exit 1\necho done\n", "system/a.service": b"[Unit]\n"}


def part(end):
    return FILE.read_text().split(f"<<'{end}'\n")[1].split(f"\n{end}\n")[0] + "\n"


def listing(files):
    return "".join(f"{hashlib.sha256(d).hexdigest()} {n}\n" for n, d in files.items()).encode()


@pytest.fixture
def first(tmp_path, monkeypatch):
    module = types.ModuleType("first_start")
    exec(compile(part("END_OF_PROGRAM"), "run.py", "exec"), module.__dict__)
    monkeypatch.setattr(module, "FOLDER", tmp_path / "work")
    monkeypatch.setattr(module, "SCREEN", tmp_path / "screen")
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    return module


@pytest.fixture
def github(first, tmp_path, monkeypatch):
    key = tmp_path / "key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
    monkeypatch.setattr(first, "KEY", "release " + key.with_suffix(".pub").read_text().strip())

    def publish(tag="v2026.12.8", signed=None, change=None):
        station = {**STATION, "setup-files.txt": listing(SETUP)}
        manifest = listing(station)
        message = f"{signed or tag}\n".encode() + manifest
        cmd = ["ssh-keygen", "-Y", "sign", "-q", "-f", key, "-n", "mesh-monitor-station"]
        files = {first.API: json.dumps({"tag_name": tag}).encode(), f"{first.RAW}/{tag}/station/MANIFEST": manifest,
                 f"{first.ASSETS}/{tag}/MANIFEST.sig": subprocess.run(cmd, input=message, capture_output=True, check=True).stdout,
                 **{f"{first.RAW}/{tag}/station/{n}": d for n, d in station.items()}, **{f"{first.RAW}/{tag}/{n}": d for n, d in SETUP.items()}}
        if change:
            files[f"{first.RAW}/{tag}/{change}"] += b"#"
        monkeypatch.setattr(first, "download", lambda url, *_: files[url])

    return publish


def test_it_carries_the_release_key_and_the_right_names(first, admin):
    signers = (ROOT / "station/release-signers").read_text().splitlines()
    assert first.KEY in signers
    assert (first.REPO, first.SETUP_LIST, first.NAME.pattern, first.TAG.pattern) == (admin.SOURCE[0], admin.SETUP_LIST, admin.SETUP_NAME.pattern, admin.TAG.pattern)
    assert FILE.read_text().startswith("#!/bin/sh\n")  # or cloud-init would not run it
    subprocess.run(["sh", "-n", FILE], check=True)
    assert b"\r" not in FILE.read_bytes()


def test_the_unit_waits_for_the_settings_of_the_imager():
    """The program that starts it belongs to cloud-final, so it must be started without waiting."""
    unit = part("END_OF_UNIT")
    assert "After=cloud-final.service" in unit and "WantedBy=cloud-init.target" in unit
    assert "systemctl start --no-block mesh-station-first-start.service" in FILE.read_text()


def test_a_signed_release_is_downloaded_and_installed(first, github, tmp_path):
    github()
    place = first.get_release()
    assert (place / "system/a.service").read_bytes() == SETUP["system/a.service"]
    assert (place / "station/MANIFEST").exists() and (place / "VERSION").read_text() == "2026.12.8\n"
    first.install(place, first.time.monotonic())
    assert "LEAVE THE POWER ON" in (tmp_path / "screen").read_text()


@pytest.mark.parametrize("how,message", [
    ({"signed": "v2026.12.7"}, "signature of v2026.12.8 is not valid"), ({"change": "station/MANIFEST"}, "signature"),
    ({"change": "station/setup-files.txt"}, "checksum of setup-files.txt"), ({"change": "station/server.py"}, "checksum of server.py"),
    ({"change": "install.sh"}, "checksum of install.sh"), ({"change": "system/a.service"}, "checksum of system/a.service"),
    ({"tag": "v2026.12.7"}, "does not work with this file"), ({"tag": "latest"}, "does not work with this file")])
def test_anything_else_is_refused(first, github, how, message):
    github(**how)
    with pytest.raises(first.Problem, match=message):
        first.get_release()


def test_a_failed_installation_says_why(first, tmp_path):
    (tmp_path / "work").mkdir()
    (tmp_path / "install.sh").write_text("echo '== One'\necho 'E: Unable to fetch some archives'\necho more\nexit 100\n")
    with pytest.raises(first.Problem, match="E: Unable to fetch some archives"):
        first.install(tmp_path, first.time.monotonic())


def test_the_long_step_shows_how_far_it_is(first):
    lines = ["== Looking", "Get:1 http://192.0.2.1 InRelease", "== Installing the browser", "Reading package lists..."]
    assert first.progress(lines) == ""
    lines += ["1 upgraded, 2 newly installed, 0 to remove and 0 not upgraded.", "Get:1 http://192.0.2.1 a", "Get:2 http://192.0.2.1 b"]
    assert first.progress(lines) == "Part 1 of 3, downloading: 2 of 3"
    lines += ["Preparing to unpack .../a.deb ...", "Unpacking a (1) ..."]
    assert first.progress(lines) == "Part 2 of 3, unpacking: 1 of 3"
    lines += ["Setting up a (1) ...", "Setting up b (1) ..."]
    assert first.progress(lines) == "Part 3 of 3, setting up: 2 of 3"
    assert first.progress([*lines, "== Installing the libraries"]) == ""


def test_the_time_goes_on_every_second(first, monkeypatch, tmp_path):
    (tmp_path / "work").mkdir()
    (tmp_path / "install.sh").write_text("while [ ! -e \"$(dirname \"$0\")/enough\" ]; do sleep 0.02; done\n")
    shown, clock = [], iter(range(158, 100000))
    monkeypatch.setattr(first.time, "monotonic", lambda: next(clock))

    def show(*lines):
        shown.append(" ".join(lines))
        if len(shown) == 3:
            (tmp_path / "enough").touch()

    monkeypatch.setattr(first, "show", show)
    first.install(tmp_path, 100)
    assert [text.partition("so far: ")[2].partition(" LEAVE")[0].strip() for text in shown[:3]] == ["0 min 58 s", "0 min 59 s", "1 min 00 s"]


@pytest.mark.parametrize("size,at", [("30 100", "\033[15;49H"), ("72 256", "\033[24;63H"), ("", "\033[15;49H")])
def test_the_text_stays_visible_when_a_big_monitor_falls_back_to_a_small_picture(first, monkeypatch, tmp_path, size, at):
    monkeypatch.setattr(first.subprocess, "run", lambda cmd, **_: subprocess.CompletedProcess(cmd, 0, size))
    first.show("Test")
    assert f"{at}Test" in (tmp_path / "screen").read_text()


@pytest.mark.parametrize("error,kind", [
    (urllib.error.URLError("no route"), "Offline"), (TimeoutError(), "Offline"),
    (http.client.IncompleteRead(b""), "Offline"), (urllib.error.HTTPError("", 403, "", {}, None), "Problem")])
def test_no_network_is_not_the_same_as_an_error(first, monkeypatch, error, kind):
    def urlopen(*_, **__):
        raise error

    monkeypatch.setattr(first.urllib.request, "urlopen", urlopen)
    with pytest.raises(first.Problem) as caught:
        first.download(first.API)
    assert type(caught.value).__name__ == kind


def test_it_goes_on_until_the_network_is_there(first, monkeypatch, tmp_path):
    tries, done, clock = [], [], iter(range(0, 100000, 100))
    monkeypatch.setattr(first.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(first.subprocess, "run", lambda cmd, **_: done.append(cmd) or subprocess.CompletedProcess(cmd, 0, "30 100"))

    def get_release():
        tries.append((tmp_path / "screen").read_text())
        if len(tries) < 4:
            raise first.Offline("No connection to the internet yet.")
        return tmp_path

    shown, show = [], first.show
    monkeypatch.setattr(first, "show", lambda *lines: (shown.append(" ".join(lines)), show(*lines)))
    monkeypatch.setattr(first, "get_release", get_release)
    monkeypatch.setattr(first, "install", lambda *_: done.append("installed"))
    monkeypatch.setattr(first, "Path", lambda *_: tmp_path / "unit")
    monkeypatch.setattr(first.shutil, "rmtree", lambda *_, **__: None)
    first.main()
    assert [d for d in done if d == "installed" or "disable" in d] == ["installed", ["systemctl", "disable", first.UNIT]]
    assert any("password wrong" in text for text in shown)
    assert "password wrong" not in shown[1]  # the WiFi needs a moment at first
