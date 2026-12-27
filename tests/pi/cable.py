"""For radio.sh, inside the simulated computer: pretend radios on pretend USB cables, until somebody stops this.

  python3 cable.py usb-NAME...     one radio for each name, in /dev/serial/by-id
"""
import fcntl
import importlib.util
import os
import pty
import select
import shutil
import struct
import sys
import termios
import time
import tty
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERIAL = Path("/dev/serial/by-id")
sys.path.insert(0, str(ROOT / "tests"))
import ferrite_example as ferrite  # noqa: E402


def driver():
    spec = importlib.util.spec_from_file_location("cable_driver", ROOT / "station/radio-ferrite1.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Cable(ferrite.Pretend):
    def __init__(self, name, number):
        super().__init__(driver())
        self.unit = bytes([number]) * 12  # another radio on each cable
        self.end, port = pty.openpty()
        tty.setraw(port)
        self.port = port  # held open, or the cable counts as pulled whenever the program is not there
        device = os.ttyname(port)
        shutil.chown(device, "root", "dialout")  # as udev does it for a real one
        os.chmod(device, 0o660)
        (SERIAL / name).unlink(missing_ok=True)
        (SERIAL / name).symlink_to(device)

    def news(self):
        zone, frequency, name = self.channels[0]
        slot = struct.pack("<BHHIBBh", 5, 0, zone, frequency, 1, 0, -80) + ferrite.name(name)
        return self.tell({"radio": ferrite.radio(), 0: slot, 1: ferrite.slot(None, 14550000), 2: ferrite.slot(None, 14480000, flags=16)})


def main():
    SERIAL.mkdir(parents=True, exist_ok=True)
    cables = {cable.end: cable for cable in (Cable(name, number) for number, name in enumerate(sys.argv[1:], 1))}
    last = 0
    while True:
        for cable in cables.values():
            fcntl.ioctl(cable.port, termios.TIOCNXCL)  # who had it alone may be gone. A real port forgets that, but this one is held open here
        for end in select.select(list(cables), [], [], 0.1)[0]:
            os.write(end, cables[end].feed(os.read(end, 4096)))
        if time.monotonic() - last > 0.5:
            last = time.monotonic()
            for end, cable in cables.items():
                if cable.heard and select.select([], [end], [], 0)[1]:
                    os.write(end, cable.news())


if __name__ == "__main__":
    main()
