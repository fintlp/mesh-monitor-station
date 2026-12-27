#!/usr/bin/env python3
"""Mesh monitor station: the serial devices on USB, each with a name that stays the same.

Most devices have a serial number, and Linux makes a name of it, which goes with them into every socket. Some cables have
none. Then two of them get the same name, and nobody can say which one it means. Such a device is named after its socket,
together with the maker and the product, so that something else in this socket is not taken for it.

  python3 -I usb.py               lists the names
  python3 -I usb.py pick NAME     says under which name to remember a device, or why that is not possible.
                                  With the files sources.json, more-sources.json and radio.json behind it, a device that is in use is not possible
"""
import collections
import json
import os
import re
import sys
from pathlib import Path

SERIAL = Path(os.environ.get("MESH_STATION_SERIAL", "/dev/serial/by-id"))  # the names by socket are in by-path beside it
TTYS = Path(os.environ.get("MESH_STATION_TTYS", "/sys/class/tty"))
NAME = re.compile(r"usb-[A-Za-z0-9_.:+-]{1,200}")
BY_PATH = re.compile(r"[a-z][A-Za-z0-9_.:+-]{1,200}")
SOCKET = re.compile(rf"({BY_PATH.pattern})@([0-9a-f]{{4}}:[0-9a-f]{{4}})")
SHORTEST = 6  # a shorter serial number, like 0001, is the same in all devices of its kind

Device = collections.namedtuple("Device", "id name socket tty shaky")  # shaky: the name alone does not say which device it is


def links(folder, right):
    """Where each name leads to. A device can have two names by socket, the shorter one is the usual one."""
    found = {}
    try:
        for link in sorted(folder.iterdir(), key=lambda link: (len(link.name), link.name), reverse=True):
            if right.fullmatch(link.name):
                found[os.path.realpath(link)] = link.name
    except OSError:
        pass
    return found


def about(tty):
    """What the device says about itself: (maker and product, serial number, part of the device), or None if that is unknown."""
    read = lambda place, what: (place / what).read_text().strip()  # noqa: E731
    try:
        place = (TTYS / os.path.basename(tty) / "device").resolve(strict=True)
        part = next(p for p in (place, *place.parents) if (p / "bInterfaceNumber").exists())
        device = next(p for p in part.parents if (p / "idVendor").exists())
        serial = read(device, "serial") if (device / "serial").exists() else ""
        return f"{read(device, 'idVendor')}:{read(device, 'idProduct')}".lower(), serial, read(part, "bInterfaceNumber")
    except (OSError, ValueError, StopIteration):
        return None


def devices():
    names, sockets = links(SERIAL, NAME), links(SERIAL.with_name("by-path"), BY_PATH)
    known = {tty: about(tty) for tty in {*names, *sockets}}
    alike = lambda tty: (*known[tty], re.sub(r"^.*(-port\d+)$|^.*$", r"\1", sockets.get(tty, ""))) if known[tty] else tty  # noqa: E731
    count = collections.Counter(map(alike, known))
    called = {alike(tty): name for tty, name in names.items()}
    found = []
    for tty, facts in known.items():
        name = called.get(alike(tty))
        if not name:
            continue
        shaky = bool(facts) and (len(facts[1]) < SHORTEST or count[alike(tty)] > 1)
        socket = sockets.get(tty) if facts else None
        found.append(Device(f"{socket}@{facts[0]}" if shaky and socket else name, name, socket, tty, shaky))
    return sorted(found)


def right(name):
    return isinstance(name, str) and bool(NAME.fullmatch(name) or SOCKET.fullmatch(name))


def path(name):
    """The file behind a name that somebody has chosen. It is there while something is plugged in."""
    socket = SOCKET.fullmatch(name)
    return str(SERIAL.with_name("by-path") / socket[1] if socket else SERIAL / name)


def trouble(name):
    """Why the file behind a name must not be opened, or nothing: "other" is another device in this socket, "twins" are two
    devices with this name. An older version of the station has remembered only the name."""
    socket = SOCKET.fullmatch(name)
    if socket:
        facts = about(os.path.realpath(path(name)))
        return "other" if not facts or facts[0] != socket[2] else ""
    return "twins" if sum(d.name == name for d in devices()) > 1 else ""


def means(stored, device):
    """Is this the device that somebody has chosen under the name `stored`?"""
    return stored == device.id or stored == device.name and sum(d.name == stored for d in devices()) == 1


def taken(files):
    """The devices that the meshes and the radios use, each with who uses it."""
    found = []
    for file in files:
        try:
            stored = json.loads(Path(file).read_text())
            found += [("Another radio", stored["device"])] if isinstance(stored.get("device"), str) else [("A mesh", source.get("device")) for source in stored.values() if source.get("mode") == "usb"]
        except (OSError, ValueError, AttributeError):
            pass  # there need not be such a file
    return found


def main():
    found = devices()
    if sys.argv[1:2] != ["pick"]:
        print("\n".join(d.id for d in found) or "(no USB device found)")
        return None
    asked = sys.argv[2] if len(sys.argv) > 2 else ""
    fitting = [d for d in found if asked in (d.id, d.name)]
    if len(fitting) == 1:
        who = next((who for who, stored in taken(sys.argv[3:]) if means(stored, fitting[0])), None)
        if who:
            return f"{who} uses this USB device." + (" Choose another one under Mesh setup first." if who == "A mesh" else "")
        return print(fitting[0].id)
    if fitting:
        return "Several USB devices have this name. Pull one out to see which one is which, and use one of these:\n" + "\n".join(d.id for d in fitting)
    return "This USB device is not connected."


if __name__ == "__main__":
    sys.exit(main())
