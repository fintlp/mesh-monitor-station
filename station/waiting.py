"""The name of the station and a progress bar while the browser loads, which takes several seconds on a small computer.

Without this the display is black in that time. It speaks the few words of the Wayland protocol that it needs, so no
further package is necessary. It ends as soon as the window of the browser is in front, and in any case after a while.

The bar goes on where starting.py stopped, and the page finishes it (#start in panel.css): the same places, sizes and
colours in all three. A browser does not tell how far it is. So this part takes the time that the last start of this
station took, and the bar waits before its end until the browser is really there.
"""
import array
import contextlib
import mmap
import os
import select
import socket
import struct
import sys
import time
import zlib
from pathlib import Path

INK, TRACK = 0xF5F3EE, 0x3B3835  # on black
FROM, READY = 0.6, 0.9  # what starting.py leaves, and what the page takes over
BOOT_S, USUAL_S, STEP_S, LIMIT_S = 180, 12, 0.25, 90
WIDE, HIGH, BELOW = 240, 4, 24  # the bar on a display of 800 x 480: size, and its distance from the middle. The name is as far above
FINE = 3  # name.png has this many points for each point of such a display
TURNED = Path(os.environ.get("TURNED", "/etc/mesh-station/display-turned"))
BUFFERS = 2  # one is on the display, the other one is drawn
ACTIVATED = 4
DISPLAY, REGISTRY = 1, 2
WANTED = ("wl_compositor", "wl_shm", "xdg_wm_base")


def grey(share, front=INK, back=0):
    """A pixel between two colours: blue, green, red and an unused byte."""
    return bytes(round((back >> at & 255) + ((front >> at & 255) - (back >> at & 255)) * share) for at in (0, 8, 16)) + b"\0"


def read_name(path):
    """Width, height and the grey points of name.png. It has one byte per point and no filters."""
    data, at, packed = path.read_bytes(), 8, b""
    while at < len(data):
        length, kind = struct.unpack_from(">I4s", data, at)
        if kind == b"IHDR":
            width, height = struct.unpack_from(">II", data, at + 8)
        elif kind == b"IDAT":
            packed += data[at + 8:at + 8 + length]
        at += length + 12
    points = zlib.decompress(packed)
    return width, height, [points[y * (width + 1) + 1:(y + 1) * (width + 1)] for y in range(height)]


class Picture:
    """What belongs where on a display of this size. Everything grows with the display, like the page."""

    def __init__(self, width, height, turned=False):
        self.width, self.height, self.turned = width, height, turned
        self.scale = width / 480 if height > width else min(width / 800, height / 480)

    def place(self, left, top, rows):
        """Rows of pixels with the place of each in the frame. A turned display shows them from the last to the first."""
        for y, row in enumerate(rows, top):
            x = left
            if self.turned:
                x, y = self.width - left - len(row), self.height - 1 - y
                row = row[::-1]
            if 0 <= y < self.height and x >= 0 and x + len(row) <= self.width:
                yield (y * self.width + x) * 4, b"".join(row)

    def name(self, width, height, points):
        step = FINE / self.scale
        wide, high = int(width / step), int(height / step)
        parts = [range(int(i * step), max(int(i * step) + 1, int((i + 1) * step))) for i in range(max(wide, high))]
        rows = []
        for y in range(high):
            lines = [points[j] for j in parts[y]]
            rows.append([grey(sum(line[i] for line in lines for i in parts[x]) / 255 / len(lines) / len(parts[x])) for x in range(wide)])
        return self.place((self.width - wide) // 2, round(self.height / 2 - BELOW * self.scale - high / 2), rows)

    def filled(self, level):
        """The points of the bar that are filled. Never less than its round end."""
        wide, high = self.bar_size()
        return round(max(high, level * wide))

    def bar_size(self):
        return round(WIDE * self.scale), max(2, round(HIGH * self.scale))

    def bar(self, level):
        wide, high = self.bar_size()
        full, half = self.filled(level), high / 2

        def share(x, y, end):
            nearest = min(max(x, half), end - half)
            return min(1, max(0, half + 0.5 - ((x - nearest) ** 2 + (y - half) ** 2) ** 0.5))

        rows = []
        for y in range(high):
            row = []
            for x in range(wide):
                back = grey(share(x + 0.5, y + 0.5, wide), TRACK)
                row.append(grey(share(x + 0.5, y + 0.5, full), back=back[2] << 16 | back[1] << 8 | back[0]) if x <= full else back)
            rows.append(row)
        return self.place((self.width - wide) // 2, round(self.height / 2 + BELOW * self.scale - half), rows)


def reached(waited, usual, first):
    return first + (READY - first) * min(1, waited / usual)


def text(value):
    raw = value.encode() + b"\0"
    return struct.pack("=I", len(raw)) + raw + bytes(-len(raw) % 4)


class Bar:
    def __init__(self, link, level=0, turned=False):
        self.link, self.data = link, b""
        self.next_id = REGISTRY + 1
        self.buffers, self.size, self.wanted = [], None, (0, 0)
        self.level, self.turned, self.shown, self.front = level, turned, None, 0
        self.picture = self.frames = None
        self.found, self.was_in_front, self.done = {}, False, False
        self.surface = self.role = self.window = None

    def send(self, target, code, *numbers, tail=b"", files=()):
        body = struct.pack(f"={len(numbers)}I", *numbers) + tail
        message = struct.pack("=II", target, (len(body) + 8) << 16 | code) + body
        extra = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", files))] if files else []
        sent = self.link.sendmsg([message], extra)
        if sent < len(message):
            self.link.sendall(message[sent:])

    def new_id(self):
        """The numbers must be used in order, without a gap."""
        self.next_id += 1
        return self.next_id - 1

    def start(self):
        self.send(DISPLAY, 1, REGISTRY)  # get_registry

    def bind(self, body):
        name, length = struct.unpack_from("=II", body)
        interface = body[8:8 + length - 1].decode()
        if interface not in WANTED or interface in self.found:
            return
        self.found[interface] = self.new_id()
        self.send(REGISTRY, 0, name, tail=text(interface) + struct.pack("=II", 1, self.found[interface]))
        if len(self.found) == len(WANTED):
            self.surface, self.role, self.window = self.new_id(), self.new_id(), self.new_id()
            self.send(self.found["wl_compositor"], 0, self.surface)  # create_surface
            self.send(self.found["xdg_wm_base"], 2, self.role, self.surface)  # get_xdg_surface
            self.send(self.role, 1, self.window)  # get_toplevel
            self.send(self.surface, 6)  # commit, the answer is the size

    def draw(self, width, height):
        """Two frames, black at first. Later only the bar changes, always in the frame that is not on the display.

        Without a size, one black frame: the display program tells the size only when it has something to show."""
        known = width > 0 and height > 0
        width, height = (width, height) if known else (800, 480)
        frame = width * height * 4
        file = os.memfd_create("start")
        try:
            os.ftruncate(file, frame * BUFFERS)
            self.frames = mmap.mmap(file, frame * BUFFERS)
            pool = self.new_id()
            self.send(self.found["wl_shm"], 0, pool, tail=struct.pack("=I", frame * BUFFERS), files=[file])  # create_pool
        finally:
            os.close(file)
        old, self.buffers, self.size = self.buffers, [self.new_id() for _ in range(BUFFERS)], (width, height)
        for number, buffer in enumerate(self.buffers):
            self.send(pool, 0, buffer, number * frame, width, height, width * 4, 1)  # create_buffer, XRGB
        self.send(pool, 1)  # destroy, the buffers keep the memory
        if known:
            self.picture = Picture(width, height, self.turned)
            for at, row in self.picture.name(*read_name(Path(__file__).with_name("name.png"))):
                for number in range(BUFFERS):
                    self.frames[number * frame + at:number * frame + at + len(row)] = row
            self.fill()
        self.show()
        for buffer in old:
            self.send(buffer, 0)

    def fill(self):
        self.front = (self.front + 1) % BUFFERS
        self.shown = self.picture.filled(self.level)
        first = self.front * self.size[0] * self.size[1] * 4
        for at, row in self.picture.bar(self.level):
            self.frames[first + at:first + at + len(row)] = row

    def show(self):
        if self.buffers:
            self.send(self.surface, 1, self.buffers[self.front], 0, 0)  # attach
            self.send(self.surface, 2, 0, 0, *self.size)  # damage
            self.send(self.surface, 6)  # commit

    def step(self, level):
        self.level = level
        if self.picture and self.picture.filled(level) != self.shown:
            self.fill()
            self.show()

    def event(self, target, code, body):
        if target == DISPLAY and code == 0:
            raise OSError(f"the display program refused it: {body[12:].rstrip(bytes(1)).decode(errors='replace')}")
        elif target == REGISTRY and code == 0:
            self.bind(body)
        elif target == self.found.get("xdg_wm_base") and code == 0:
            self.send(target, 3, *struct.unpack("=I", body))  # pong
        elif target == self.window and code == 0:
            width, height, length = struct.unpack_from("=iiI", body)
            in_front = ACTIVATED in struct.unpack_from(f"={length // 4}I", body, 12)
            self.wanted = (width, height)
            self.done = self.was_in_front and not in_front
            self.was_in_front = self.was_in_front or in_front
        elif target == self.window and code == 1:
            self.done = True
        elif target == self.role and code == 0:
            self.send(self.role, 4, *struct.unpack("=I", body))  # ack_configure
            if not self.buffers or (min(self.wanted) > 0 and (not self.picture or self.wanted != self.size)):
                self.draw(*self.wanted)
            else:
                self.show()

    def read(self):
        """False when the display program is gone."""
        more = self.link.recv(65536)
        self.data += more
        while len(self.data) >= 8 and not self.done:
            target, word = struct.unpack_from("=II", self.data)
            size = word >> 16
            if size < 8:
                return False
            if len(self.data) < size:
                break
            body, self.data = self.data[8:size], self.data[size:]
            self.event(target, word & 0xFFFF, body)
        return bool(more)


def usual_time(path):
    try:
        return min(LIMIT_S, max(1, float(path.read_text())))
    except (OSError, ValueError):
        return USUAL_S


def main():
    begin = time.monotonic()  # since the computer was switched on
    booting = begin < BOOT_S
    first = FROM if booting else 0
    # The browser needs longer after a start of the computer, so that has a time of its own.
    path = Path.home() / f".cache/mesh-station-{'start' if booting else 'restart'}"
    usual = usual_time(path)
    where = os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"])
    with socket.socket(socket.AF_UNIX) as link:
        link.connect(where)
        bar = Bar(link, first, TURNED.exists())
        bar.start()
        step = begin + STEP_S
        while not bar.done and time.monotonic() < begin + LIMIT_S:
            if select.select([link], [], [], max(0, step - time.monotonic()))[0] and not bar.read():
                return
            if time.monotonic() >= step:
                bar.step(reached(time.monotonic() - begin, usual, first))
                step = time.monotonic() + STEP_S
    if bar.done:
        with contextlib.suppress(OSError):  # only the next bar would be less exact
            path.parent.mkdir(exist_ok=True)
            path.write_text(f"{time.monotonic() - begin:.1f}\n")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError) as error:
        sys.exit(f"No progress bar while the browser loads: {error}")
