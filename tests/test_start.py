import os
import subprocess

import pytest
from conftest import ROOT, load

PI = "console=serial0,115200 console=tty1 root=PARTUUID=abcd-02 rootfstype=ext4 fsck.repair=yes rootwait\n"
CONFIG = "arm_boost=1\n\n[cm4]\notg_mode=1\n\n[all]\n"


@pytest.fixture
def quiet():
    return load("system/quiet-start.py", "quiet_start")


def test_the_start_gets_quiet_once_and_can_be_undone(quiet, tmp_path):
    (tmp_path / "cmdline.txt").write_text(PI)
    (tmp_path / "config.txt").write_text(CONFIG)
    for _ in range(2):
        quiet.main(tmp_path)
        line = (tmp_path / "cmdline.txt").read_text()
        assert line == PI.strip().replace("tty1", "tty3") + " quiet loglevel=3 logo.nologo vt.global_cursor_default=0\n"
        assert (tmp_path / "config.txt").read_text().endswith("[all]\ndisable_splash=1\n")
        assert (tmp_path / "config.txt").read_text().count("disable_splash") == 1
    assert (tmp_path / "cmdline.txt.before-station").read_text() == PI
    quiet.main(tmp_path, undo=True)
    assert (tmp_path / "cmdline.txt").read_text() == PI
    assert (tmp_path / "config.txt").read_text() == CONFIG
    assert not list(tmp_path.glob("*.new"))


@pytest.mark.parametrize("text", ["", "console=tty1 quiet\n", PI + PI])
def test_unusual_start_options_are_left_alone(quiet, tmp_path, capsys, text):
    (tmp_path / "cmdline.txt").write_text(text)
    quiet.main(tmp_path)
    assert (tmp_path / "cmdline.txt").read_text() == text
    assert "stays as it is" in capsys.readouterr().out


def test_your_own_choice_stays(quiet):
    assert "loglevel=7" in quiet.command_line("root=/dev/sda1 loglevel=7") and "loglevel=3" not in quiet.command_line("root=/dev/sda1 loglevel=7")


@pytest.mark.parametrize("turned", [True, False])
def test_the_line_during_the_start(tmp_path, turned):
    (tmp_path / "systemctl").write_text(f'#!/bin/sh\necho x >> {tmp_path}/asked\n[ "$(wc -l < {tmp_path}/asked)" -gt 2 ]\n')
    (tmp_path / "sleep").write_text("#!/bin/sh\n")
    for tool in ("systemctl", "sleep"):
        (tmp_path / tool).chmod(0o755)
    (tmp_path / "rotate").write_text("0\n")
    if turned:
        (tmp_path / "turned").touch()
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "SCREEN": str(tmp_path / "screen"), "TURNED": str(tmp_path / "turned"), "CONSOLE": str(tmp_path)}

    def start(**more):
        done = subprocess.run(["sh", ROOT / "station/starting.sh"], env={**env, **more}, capture_output=True, timeout=20)
        assert done.returncode == 0
        return (tmp_path / "screen").read_text()

    assert start().endswith("Mesh Monitor Station is starting ..")
    assert (tmp_path / "rotate_all").exists() is turned
    (tmp_path / "asked").unlink()
    assert "Log in with SSH" in start(SECONDS_MAX="1")


def test_an_earlier_quiet_start_gets_the_other_screen(quiet):
    earlier = PI.strip() + " quiet loglevel=3 logo.nologo vt.global_cursor_default=0"
    assert quiet.command_line(earlier) == earlier.replace("console=tty1", "console=tty3") + "\n"
    assert quiet.command_line(quiet.command_line(earlier), undo=True) == PI
