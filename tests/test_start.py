import contextlib
import os
import shutil
import socket
import struct
import subprocess
import sys
import time

import pytest
from conftest import ROOT, load

PI = "console=serial0,115200 console=tty1 root=PARTUUID=abcd-02 rootfstype=ext4 fsck.repair=yes rootwait\n"
PI_3, PI_4 = b"raspberrypi,3-model-b\0brcm,bcm2837\0", b"raspberrypi,4-model-b\0brcm,bcm2711\0"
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


def test_a_raspberry_pi_3_gets_the_usb_option_once(quiet, tmp_path, capsys):
    computer = tmp_path / "compatible"
    computer.write_bytes(PI_3)
    (tmp_path / "cmdline.txt").write_text(PI)
    (tmp_path / "config.txt").write_text(CONFIG)
    for _ in range(2):
        quiet.main(tmp_path, computer=computer)
        line = (tmp_path / "cmdline.txt").read_text()
        assert line == PI.strip().replace("tty1", "tty3") + " quiet loglevel=3 logo.nologo vt.global_cursor_default=0 dwc_otg.fiq_fsm_enable=0\n"
    assert capsys.readouterr().out.count("next restart") == 1
    assert (tmp_path / "cmdline.txt.before-station").read_text() == PI
    quiet.main(tmp_path, undo=True, computer=computer)  # that is only about the text
    assert (tmp_path / "cmdline.txt").read_text() == PI.strip() + " dwc_otg.fiq_fsm_enable=0\n"


def test_other_computers_and_your_own_choice_keep_their_usb_driver(quiet, tmp_path, capsys):
    assert quiet.usb_option(PI, PI_4) == PI
    mine = PI.strip() + " dwc_otg.fiq_fsm_enable=1\n"
    assert quiet.usb_option(mine, PI_3) == mine
    (tmp_path / "cmdline.txt").write_text(PI)
    (tmp_path / "config.txt").write_text(CONFIG)
    quiet.main(tmp_path, computer=tmp_path / "missing")
    assert "dwc_otg" not in (tmp_path / "cmdline.txt").read_text()
    assert "works without it" in capsys.readouterr().out


def test_your_own_choice_stays(quiet):
    assert "loglevel=7" in quiet.command_line("root=/dev/sda1 loglevel=7") and "loglevel=3" not in quiet.command_line("root=/dev/sda1 loglevel=7")


@pytest.mark.parametrize("turned", [True, False])
def test_the_start_ends_the_picture_and_says_when_nothing_comes(tmp_path, turned):
    (tmp_path / "systemctl").write_text(f"#!/bin/sh\necho x >> {tmp_path}/asked\n[ \"$(wc -l < {tmp_path}/asked)\" -gt 3 ]\n")
    (tmp_path / "sleep").write_text(f"#!/bin/sh\necho $1 >> {tmp_path}/slept\n{shutil.which('sleep')} 0.3\n")
    for tool in ("systemctl", "sleep"):
        (tmp_path / tool).chmod(0o755)
    (tmp_path / "painter").write_text(f"import os, time\nopen({str(tmp_path / 'id')!r}, 'w').write(str(os.getpid()))\ntime.sleep(60)\n")
    (tmp_path / "rotate").write_text("0\n")
    if turned:
        (tmp_path / "turned").touch()
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "SCREEN": str(tmp_path / "screen"), "TURNED": str(tmp_path / "turned"), "CONSOLE": str(tmp_path)}

    def start(painter="painter", **more):
        (tmp_path / "asked").unlink(missing_ok=True)
        done = subprocess.run(["sh", ROOT / "station/starting.sh"], env={**env, "PAINTER": str(tmp_path / painter), **more}, capture_output=True, timeout=20)
        assert done.returncode == 0
        return (tmp_path / "screen").read_text()

    def painting():  # it was told to end a moment ago, and needs some time for that
        end = time.monotonic() + 5
        while alive() and time.monotonic() < end:
            time.sleep(0.05)
        return alive()

    def alive():
        with contextlib.suppress(ProcessLookupError):
            os.kill(int((tmp_path / "id").read_text()), 0)
            return "Z" not in subprocess.run(["ps", "-o", "stat=", "-p", (tmp_path / "id").read_text()], capture_output=True, text=True).stdout
        return False

    assert "Mesh" not in start()  # no name in the letters of the text screen
    assert (tmp_path / "slept").read_text().split() == ["1", "1", "1", "10"]  # the picture stays until the display program has its own
    assert not painting()
    assert (tmp_path / "rotate_all").exists() is turned
    assert "Log in with SSH" in start(SECONDS_MAX="1") and not painting()
    assert "Log in with SSH" not in start(painter="none")  # without the picture the display is black, and all else goes on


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
    screen.event(window, 0, struct.pack("=iiI", 0, 0, 0))  # no size yet: one black frame, and no picture in a wrong place
    screen.event(role, 0, struct.pack("=I", 4))
    sent = [screen.next() for _ in range(8)]
    assert [(target, code) for target, code, _ in sent[:2]] == [(role, 4), (ids[7], 0)]
    pool, size = struct.unpack("=II", sent[1][2])
    first = [struct.unpack_from("=I", body)[0] for _, _, body in sent[2:4]]
    for number in (pool, *first):
        screen.new(number)
    assert not any(os.pread(screen.files.pop(), size, 0))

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
    shown = [struct.unpack_from("=I", [screen.next() for _ in range(3)][0][2])[0]]
    assert [screen.next()[:2] for _ in first] == [(number, 0) for number in first]
    shown += [struct.unpack_from("=I", [screen.next() for _ in range(3)][0][2])[0] for _ in range(3)]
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


@pytest.fixture
def starting():
    return load("station/starting.py", "starting")


MEMORIES = {  # bits, and place and length of red, green and blue
    "16 bits": (16, ((11, 5), (5, 6), (0, 5))),
    "32 bits": (32, ((16, 8), (8, 8), (0, 8))),
    "32 bits, red first": (32, ((0, 8), (8, 8), (16, 8))),
}


@pytest.mark.parametrize("memory", MEMORIES)
@pytest.mark.parametrize("turned", [False, True])
def test_the_first_picture_is_the_one_of_the_browser_part(starting, monkeypatch, memory, turned):
    bits, colours = MEMORIES[memory]
    width, height, line = 800, 480, 1700 * bits // 16
    shape = [width, height, width, height, 0, 0, bits, 0] + [n for place, length in colours for n in (place, length, 0)]

    def ioctl(_, code, room):
        if code == starting.GET_SIZE:
            return struct.pack("=20I", *shape, *[0] * (20 - len(shape))) + bytes(len(room) - 80)
        return struct.pack("@16sL4I3HI", b"vc4drmfb", 0, 0, 0, 0, 0, 0, 0, 0, line).ljust(len(room), b"\0")

    monkeypatch.setattr(starting.fcntl, "ioctl", ioctl)
    assert starting.layout(0) == (width, height, 0, line, bits, colours)
    name = starting.waiting.read_name(ROOT / "station/name.png")
    wanted, frame = bytearray(width * height * 4), bytearray(line * height)
    picture = starting.waiting.Picture(width, height, turned)
    rows = [*picture.name(*name), *picture.bar(0.3)]
    starting.draw(frame, rows, (width, height), line, bits, colours)
    assert len(frame) == line * height
    for at, row in rows:
        wanted[at:at + len(row)] = row
    lit = 0
    for y in range(height):
        for x in range(width):
            blue, green, red = wanted[(y * width + x) * 4:][:3] if any(wanted[y * width * 4:(y + 1) * width * 4]) else (0, 0, 0)
            at = y * line + x * bits // 8
            pixel = int.from_bytes(frame[at:at + bits // 8], sys.byteorder)
            for value, (place, length) in zip((red, green, blue), colours, strict=True):
                most = (1 << length) - 1
                assert abs((pixel >> place & most) * 255 / most - value) <= 255 / most / 2 + 0.01
            lit += pixel > 0
    assert lit > 1000


def test_a_shifted_or_unknown_display_memory(starting, monkeypatch):
    def memory(bits, left=0, top=0):
        size = struct.pack("=20I", 800, 480, 800, 960, left, top, bits, 0, 11, 5, 0, 5, 6, 0, 0, 5, 0, 0, 0, 0)
        monkeypatch.setattr(starting.fcntl, "ioctl", lambda _, code, room: size.ljust(160, b"\0") if code == starting.GET_SIZE
                            else struct.pack("@16sL4I3HI", b"", 0, 0, 0, 0, 0, 0, 0, 0, 1600).ljust(128, b"\0"))
        return starting.layout(0)

    assert memory(16, left=2, top=480)[2] == 480 * 1600 + 4
    with pytest.raises(OSError, match="8 bits"):
        memory(8)


def test_the_corner_that_a_monitor_shows(starting, tmp_path, monkeypatch):
    monkeypatch.setattr(starting, "MONITORS", tmp_path)
    assert starting.visible(1920, 1080) == (1920, 1080)
    for name, state, modes in (("card0-DSI-1", "disconnected", ""), ("card0-HDMI-A-1", "connected", "1024x768\n800x600\n")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "status").write_text(state + "\n")
        (tmp_path / name / "modes").write_text(modes)
    assert starting.visible(1920, 1080) == (1024, 768)
    assert starting.visible(800, 480) == (800, 480)
    (tmp_path / "card0-HDMI-A-1" / "modes").write_text("3840x2160\n")
    assert starting.visible(1920, 1080) == (1920, 1080)


def test_the_first_bar_never_goes_back_and_goes_on_without_a_display(starting, tmp_path, monkeypatch, capsys):
    class End(Exception):
        pass

    shares, levels, clock = iter((0.1, 0.5, 0.4, 1)), [], iter(range(100))
    monkeypatch.setattr(starting, "progress", lambda: next(shares, 1))
    monkeypatch.setattr(starting.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(starting, "layout", lambda _: (800, 480, 5, 1600, 16, MEMORIES["16 bits"][1]))
    monkeypatch.setattr(starting.waiting.Picture, "bar", lambda _, level: levels.append(level) or iter(()))
    monkeypatch.setattr(starting, "SCREEN", tmp_path / "fb0")
    rounds = []

    def sleep(_):
        rounds.append(1)
        if len(rounds) == 2:
            (tmp_path / "fb0").write_bytes(b"old")  # the driver comes later
        if len(rounds) == 6:
            raise End

    monkeypatch.setattr(starting.time, "sleep", sleep)
    with pytest.raises(End):
        starting.main()
    assert levels == [0.3, 0.6]
    assert len((tmp_path / "fb0").read_bytes()) == 5 + 1600 * 480 and (tmp_path / "fb0").read_bytes().startswith(b"old\0\0")
    assert capsys.readouterr().err.count("No picture yet") == 1


@pytest.mark.parametrize(("answer", "share"), [("5e-05", 5e-05), ("0.735", 0.735), ("1", 1), ("", 0), ("x", 0), ("nan", 0), ("7", 1)])
def test_what_the_system_says_about_its_start(starting, monkeypatch, answer, share):
    monkeypatch.setattr(starting.subprocess, "run", lambda *_, **__: subprocess.CompletedProcess([], 0, answer + "\n", ""))
    assert starting.progress() == share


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
