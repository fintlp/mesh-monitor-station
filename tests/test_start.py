import os
import socket
import struct
import subprocess
import sys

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


def test_no_messages_of_the_display_program_on_the_display():
    unit = (ROOT / "system/mesh-station-kiosk.service").read_text().splitlines()
    assert {"StandardInput=tty-fail", "StandardOutput=journal", "StandardError=journal"} <= set(unit)


def test_the_display_starts_without_a_mouse_or_a_touch_display():
    assert "Environment=WLR_LIBINPUT_NO_DEVICES=1" in (ROOT / "system/mesh-station-kiosk.service").read_text().splitlines()


class Screen:
    """Plays the display program and reads what the dots send, like the real one it wants the numbers in order."""

    def __init__(self, link):
        self.link, self.data, self.files, self.last = link, b"", [], 1

    def event(self, target, code, body=b""):
        self.link.sendall(struct.pack("=II", target, (len(body) + 8) << 16 | code) + body)

    def next(self):
        while len(self.data) < 8 or len(self.data) < struct.unpack_from("=II", self.data)[1] >> 16:
            more, files, _, _ = socket.recv_fds(self.link, 65536, 4)
            assert more, "the dots have ended"
            self.data, self.files = self.data + more, self.files + files
        target, word = struct.unpack_from("=II", self.data)
        body, self.data = self.data[8:word >> 16], self.data[word >> 16:]
        return target, word & 0xFFFF, body

    def new(self, number):
        assert number == self.last + 1
        self.last = number


@pytest.fixture
def screen(tmp_path):
    with socket.socket(socket.AF_UNIX) as door:
        door.bind(str(tmp_path / "way"))
        door.listen()
        env = {**os.environ, "XDG_RUNTIME_DIR": str(tmp_path), "WAYLAND_DISPLAY": "way"}
        dots = subprocess.Popen([sys.executable, "-I", ROOT / "station/waiting.py"], env=env, stderr=subprocess.PIPE, text=True)
        door.settimeout(10)
        link = door.accept()[0]
        link.settimeout(10)
        with link:
            yield Screen(link), dots
        dots.kill()
        dots.communicate()


def test_the_dots_wait_for_the_browser(screen):
    screen, dots = screen
    assert screen.next() == (1, 1, struct.pack("=I", 2))
    screen.new(2)
    ids = {}
    for name, interface in ((7, b"wl_shm\0\0"), (8, b"wl_seat\0"), (9, b"xdg_wm_base\0"), (4, b"wl_compositor\0\0\0")):
        screen.event(2, 0, struct.pack("=II", name, len(interface.rstrip(b"\0")) + 1) + interface + struct.pack("=I", 1))
        if name != 8:
            target, code, body = screen.next()
            assert (target, code, struct.unpack_from("=I", body)[0]) == (2, 0, name)
            ids[name] = struct.unpack("=I", body[-4:])[0]
            screen.new(ids[name])
    surface, role, window = (struct.unpack_from("=I", screen.next()[2])[0] for _ in range(3))
    for number in (surface, role, window):
        screen.new(number)
    assert screen.next() == (surface, 6, b"")

    screen.event(ids[9], 0, struct.pack("=I", 77))
    assert screen.next() == (ids[9], 3, struct.pack("=I", 77))
    screen.event(window, 0, struct.pack("=iiII", 200, 100, 4, 4))
    screen.event(role, 0, struct.pack("=I", 5))
    assert screen.next() == (role, 4, struct.pack("=I", 5))
    target, code, body = screen.next()
    pool, size = struct.unpack("=II", body)
    screen.new(pool)
    assert (target, code, size) == (ids[7], 0, 200 * 100 * 4 * 3)
    with open(screen.files[0], "rb") as file:
        file.seek(0)
        frames = file.read()
    assert len(frames) == size and frames[:4] == bytes((0x14, 0x11, 0x0D, 0))
    for frame in range(3):
        colours = [frames[(frame * 100 + 50) * 200 * 4 + (100 + dot * 44) * 4:][:3] for dot in (-1, 0, 1)]
        assert [colour == bytes((0xBF, 0xD4, 0x2D)) for colour in colours] == [dot == frame for dot in range(3)]
    buffers = [struct.unpack_from("=I", screen.next()[2])[0] for _ in range(3)]
    for number in buffers:
        screen.new(number)
    assert screen.next()[:2] == (pool, 1)
    shown = [struct.unpack_from("=I", [screen.next() for _ in range(3)][0][2])[0] for _ in range(4)]
    assert shown == [*buffers, buffers[0]]

    screen.event(window, 0, struct.pack("=iiI", 200, 100, 0))  # the browser is in front
    assert dots.wait(10) == 0


def test_the_dots_say_why_they_do_not_work(screen):
    screen, dots = screen
    screen.event(1, 0, struct.pack("=III", 2, 0, 4) + b"bad\0")
    assert "refused it: bad" in dots.communicate(timeout=10)[1]
    assert dots.returncode == 1
