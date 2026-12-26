"""The name of the station and a progress bar while the system starts, before the display program can run.

It writes the picture of waiting.py straight into the memory of the display (/dev/fb0), so the name has its own typeface
from the first moment and nothing moves when waiting.py takes over. It paints again and again, because the driver of the
display starts in between and clears it. Nothing waits for this: when it fails, the display stays black until the
browser loads. starting.sh starts it and ends it.
"""
import contextlib
import fcntl
import importlib.util
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

GET_SIZE, GET_MEMORY = 0x4600, 0x4602  # FBIOGET_VSCREENINFO, FBIOGET_FSCREENINFO
SCREEN = Path("/dev/fb0")
MONITORS = Path("/sys/class/drm")
PAINT_S, ASK_S = 0.25, 1


def load_waiting():
    spec = importlib.util.spec_from_file_location("waiting", Path(__file__).resolve().with_name("waiting.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


waiting = load_waiting()


def layout(screen):
    """Size, first byte, bytes of a line, bits of a pixel, and the place and length of red, green and blue in it."""
    size = struct.unpack_from("=20I", fcntl.ioctl(screen, GET_SIZE, bytes(160)))
    line = struct.unpack_from("@16sL4I3HI", fcntl.ioctl(screen, GET_MEMORY, bytes(128)))[-1]
    width, height, _, _, left, top, bits = size[:7]
    if bits not in (16, 24, 32) or not width or not height:
        raise OSError(f"a display memory of {width} x {height} with {bits} bits is not known here")
    return width, height, top * line + left * bits // 8, line, bits, (size[8:10], size[11:13], size[14:16])


def visible(width, height):
    """A monitor that does not tell its size for a moment shows only a corner of a bigger picture."""
    seen = []
    for monitor in MONITORS.glob("card*-*"):
        with contextlib.suppress(OSError):
            size = re.match(r"(\d+)x(\d+)", (monitor / "modes").read_text())
            if size and (monitor / "status").read_text().strip() == "connected":
                seen.append((min(width, int(size[1])), min(height, int(size[2]))))
    return max(seen, default=(width, height))


def converted(row, bits, colours):
    """Pixels of waiting.py (blue, green, red, unused) as this display wants them."""
    out = bytearray()
    for at in range(0, len(row), 4):
        blue, green, red = row[at:at + 3]
        pixel = 0
        for value, (place, length) in zip((red, green, blue), colours, strict=True):
            pixel |= round(value * ((1 << length) - 1) / 255) << place
        out += pixel.to_bytes(bits // 8, sys.byteorder)
    return bytes(out)


def draw(frame, rows, shown, line, bits, colours):
    """Rows of a picture of waiting.py into the frame for this display."""
    for at, row in rows:
        y, x = divmod(at // 4, shown[0])
        start, pixels = y * line + x * bits // 8, converted(row, bits, colours)
        frame[start:start + len(pixels)] = pixels


def progress():
    """The system counts what it still has to start: a number from 0 to 1, for example 0.735."""
    try:
        done = subprocess.run(["systemctl", "show", "--property=Progress", "--value"], capture_output=True, text=True, timeout=5, check=False)
        return min(1, max(0, float(done.stdout)))
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def main():
    name = waiting.read_name(Path(__file__).with_name("name.png"))
    turned = waiting.TURNED.exists()
    most, asked, kind, level, frame, said = 0, None, None, None, b"", set()
    while True:
        if asked is None or time.monotonic() >= asked + ASK_S:
            most, asked = max(most, progress()), time.monotonic()  # more work can come up, but a bar never goes back
        try:
            screen = os.open(SCREEN, os.O_RDWR)
            try:
                width, height, first, line, bits, colours = layout(screen)
                now = (visible(width, height), line, bits, colours)
                if now != kind:
                    kind, level, frame = now, None, bytearray(line * now[0][1])
                    picture = waiting.Picture(*now[0], turned)
                    draw(frame, picture.name(*name), *kind)
                if most != level:
                    level = most
                    draw(frame, picture.bar(level * waiting.FROM), *kind)
                os.pwrite(screen, frame, first)
            finally:
                os.close(screen)
        except OSError as error:  # the driver of the display is just being changed, or there is none yet
            if str(error) not in said:
                said.add(str(error))
                print(f"No picture yet: {error}", file=sys.stderr, flush=True)
        time.sleep(PAINT_S)


if __name__ == "__main__":
    main()
