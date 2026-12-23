"""Three dots on the display while the browser loads, which takes several seconds on a small computer.

Without this the display is black in that time. It speaks the few words of the Wayland protocol that it needs, so no
further package is necessary. It ends as soon as the window of the browser is in front, and in any case after a while.
"""
import array
import os
import select
import socket
import struct
import sys
import time

BACK, DARK, LIGHT = (0x0D, 0x11, 0x14), (0x2A, 0x31, 0x36), (0x2D, 0xD4, 0xBF)  # --bg, --line and --accent in panel.css
RADIUS, GAP, STEP_S, LIMIT_S = 9, 44, 0.5, 90
DOTS = 3
ACTIVATED = 4
DISPLAY, REGISTRY = 1, 2
WANTED = ("wl_compositor", "wl_shm", "xdg_wm_base")


def pixel(colour):
    red, green, blue = colour
    return bytes((blue, green, red, 0))


def picture(width, height, lit):
    """One frame, four bytes per pixel. Only the lines with the dots are drawn, the rest is background."""
    empty = pixel(BACK) * width
    lines = [empty] * height
    middle = height // 2
    for y in range(max(0, middle - RADIUS - 1), min(height, middle + RADIUS + 2)):
        line = bytearray(empty)
        for dot in range(DOTS):
            centre = width // 2 + (dot - DOTS // 2) * GAP
            for x in range(max(0, centre - RADIUS - 1), min(width, centre + RADIUS + 2)):
                share = min(1, max(0, RADIUS + 0.5 - ((x - centre) ** 2 + (y - middle) ** 2) ** 0.5))
                colour = LIGHT if dot == lit else DARK
                line[x * 4:x * 4 + 4] = pixel(round(b + (c - b) * share) for b, c in zip(BACK, colour, strict=True))
        lines[y] = bytes(line)
    return b"".join(lines)


def text(value):
    raw = value.encode() + b"\0"
    return struct.pack("=I", len(raw)) + raw + bytes(-len(raw) % 4)


class Dots:
    def __init__(self, link):
        self.link, self.data = link, b""
        self.next_id = REGISTRY + 1
        self.buffers, self.size, self.wanted, self.lit = [], None, (0, 0), 0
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
        """All frames are drawn once, later only the number of the frame changes."""
        frame = width * height * 4
        file = os.memfd_create("dots")
        try:
            with open(file, "wb", closefd=False) as out:
                for lit in range(DOTS):
                    out.write(picture(width, height, lit))
            pool = self.new_id()
            self.send(self.found["wl_shm"], 0, pool, tail=struct.pack("=I", frame * DOTS), files=[file])  # create_pool
        finally:
            os.close(file)
        old, self.buffers, self.size = self.buffers, [self.new_id() for _ in range(DOTS)], (width, height)
        for number, buffer in enumerate(self.buffers):
            self.send(pool, 0, buffer, number * frame, width, height, width * 4, 1)  # create_buffer, XRGB
        self.send(pool, 1)  # destroy, the buffers keep the memory
        self.show()
        for buffer in old:
            self.send(buffer, 0)

    def show(self):
        if self.buffers:
            self.send(self.surface, 1, self.buffers[self.lit], 0, 0)  # attach
            self.send(self.surface, 2, 0, 0, *self.size)  # damage
            self.send(self.surface, 6)  # commit

    def step(self):
        self.lit = (self.lit + 1) % DOTS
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
            size = self.wanted if min(self.wanted) > 0 else self.size or (800, 480)
            if size != self.size:
                self.draw(*size)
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


def main():
    where = os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"])
    with socket.socket(socket.AF_UNIX) as link:
        link.connect(where)
        dots = Dots(link)
        dots.start()
        end = time.monotonic() + LIMIT_S
        step = time.monotonic() + STEP_S
        while not dots.done and time.monotonic() < end:
            if select.select([link], [], [], max(0, step - time.monotonic()))[0] and not dots.read():
                return
            if time.monotonic() >= step:
                dots.step()
                step = time.monotonic() + STEP_S


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError) as error:
        sys.exit(f"No dots while the browser loads: {error}")
