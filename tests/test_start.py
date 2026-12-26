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
def test_the_bar_during_the_start(tmp_path, turned):
    (tmp_path / "systemctl").write_text(f"""#!/bin/sh
case "$*" in
  *Progress*) sed -n "$(wc -l < {tmp_path}/asked)p" {tmp_path}/progress ;;
  *) echo x >> {tmp_path}/asked; [ "$(wc -l < {tmp_path}/asked)" -gt "$(wc -l < {tmp_path}/progress)" ] ;;
esac
""")
    (tmp_path / "sleep").write_text("#!/bin/sh\n")
    for tool in ("systemctl", "sleep"):
        (tmp_path / tool).chmod(0o755)
    (tmp_path / "rotate").write_text("0\n")
    if turned:
        (tmp_path / "turned").touch()
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "SCREEN": str(tmp_path / "screen"), "TURNED": str(tmp_path / "turned"), "CONSOLE": str(tmp_path)}

    def start(*progress, **more):
        (tmp_path / "progress").write_text("".join(f"{now}\n" for now in progress))
        (tmp_path / "asked").unlink(missing_ok=True)
        done = subprocess.run(["sh", ROOT / "station/starting.sh"], env={**env, **more}, capture_output=True, timeout=20)
        assert done.returncode == 0
        return (tmp_path / "screen").read_text()

    def white(*progress):
        shown = start(*progress)
        assert "Mesh Monitor Station" in shown and shown.count("─") == 30
        return shown.split("\033[1;30m")[0].count("─")

    # The browser gets the rest of the bar, and a bar never goes back.
    assert [white(now) for now in ("5e-05", "0.0833", "0.5", "0.735", "1", "", "x")] == [0, 1, 9, 13, 18, 0, 0]
    assert white("0.5", "0.45") == 9
    assert (tmp_path / "rotate_all").exists() is turned
    assert "Log in with SSH" in start("0.5", "0.6", SECONDS_MAX="1")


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
    """Plays the display program and reads what the bar sends, like the real one it wants the numbers in order."""

    def __init__(self, link):
        self.link, self.data, self.files, self.last = link, b"", [], 1

    def event(self, target, code, body=b""):
        self.link.sendall(struct.pack("=II", target, (len(body) + 8) << 16 | code) + body)

    def next(self):
        while len(self.data) < 8 or len(self.data) < struct.unpack_from("=II", self.data)[1] >> 16:
            more, files, _, _ = socket.recv_fds(self.link, 65536, 4)
            assert more, "the bar has ended"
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
        env = {**os.environ, "XDG_RUNTIME_DIR": str(tmp_path), "WAYLAND_DISPLAY": "way", "HOME": str(tmp_path), "TURNED": str(tmp_path / "turned")}
        bar = subprocess.Popen([sys.executable, "-I", ROOT / "station/waiting.py"], env=env, stderr=subprocess.PIPE, text=True)
        door.settimeout(10)
        link = door.accept()[0]
        link.settimeout(10)
        with link:
            yield Screen(link), bar
        bar.kill()
        bar.communicate()


def test_the_bar_waits_for_the_browser(screen, tmp_path):
    screen, bar = screen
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
    assert (target, code, size) == (ids[7], 0, 200 * 100 * 4 * 2)
    buffers = [struct.unpack_from("=I", screen.next()[2])[0] for _ in range(2)]
    for number in buffers:
        screen.new(number)
    assert screen.next()[:2] == (pool, 1)
    shown = [struct.unpack_from("=I", [screen.next() for _ in range(3)][0][2])[0] for _ in range(4)]
    assert shown == [buffers[1], buffers[0]] * 2  # never into the frame that is on the display

    screen.event(window, 0, struct.pack("=iiI", 200, 100, 0))  # the browser is in front
    assert bar.wait(10) == 0
    [kept] = (tmp_path / ".cache").iterdir()
    assert 0.5 < float(kept.read_text()) < 10


@pytest.fixture
def waiting():
    return load("station/waiting.py", "waiting")


@pytest.mark.parametrize(("width", "height"), [(800, 480), (480, 800), (1920, 1080), (320, 240)])
@pytest.mark.parametrize("turned", [False, True])
def test_the_picture_of_the_start(waiting, width, height, turned):
    name = waiting.read_name(ROOT / "station/name.png")
    lit = []
    for level in (0, 0.5, 1):
        picture, frame = waiting.Picture(width, height, turned), bytearray(width * height * 4)
        for at, row in [*picture.name(*name), *picture.bar(level)]:
            assert 0 <= at and at // 4 % width + len(row) // 4 <= width
            frame[at:at + len(row)] = row
        y = round(height / 2 + (-1 if turned else 1) * 24 * picture.scale - 0.5)
        line = [frame[(y * width + x) * 4] for x in range(width)]
        lit.append(sum(value > 200 for value in line))
        used = [x for x in range(width) if line[x]]
        assert abs(used[0] + used[-1] + 1 - width) <= 1  # in the middle
        above = sum(frame[:width * height * 2]) > sum(frame[width * height * 2:])
        assert above is not turned  # the name is over the bar
    wide = 240 * picture.scale
    assert lit[0] < wide / 20 and abs(lit[1] - wide / 2) <= 3 and abs(lit[2] - wide) <= 3


def test_the_bar_waits_before_its_end(waiting, tmp_path):
    assert [round(waiting.reached(waited, 10, 0.6), 2) for waited in (0, 5, 10, 60)] == [0.6, 0.75, 0.9, 0.9]
    assert waiting.usual_time(tmp_path / "none") == waiting.USUAL_S
    for text, usual in (("7.5\n", 7.5), ("0", 1), ("-3", 1), ("9999", waiting.LIMIT_S), ("x", waiting.USUAL_S), ("nan", 1)):
        (tmp_path / "last").write_text(text)
        assert waiting.usual_time(tmp_path / "last") == usual


def test_the_bar_says_why_it_does_not_work(screen):
    screen, bar = screen
    screen.event(1, 0, struct.pack("=III", 2, 0, 4) + b"bad\0")
    assert "refused it: bad" in bar.communicate(timeout=10)[1]
    assert bar.returncode == 1
