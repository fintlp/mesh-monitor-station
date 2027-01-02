"""Keeps a radio that is a network adapter on the USB port out of the network of this computer, and brings it to its program. Runs as root.

A radio with the RadioFoundry firmware can be such an adapter. It passes packets for most addresses on over the air, and a program at the
address that it hands out may press its transmit key. So this adapter must not be a network of this computer, not even for a moment:

- There are closed rooms, each a network of its own with nothing in it: one for each radio, and number 0 for a radio that nobody has added.
  They are made before the computer looks for devices, and they stay, also while no program runs (radio-room.service).
- As soon as such an adapter appears, udev calls "catch", and only when that has ended, it tells others about the adapter (radio-link.rules).
  By then it is in its room, and switched off. If that fails, the adapter is taken from its driver, so that there is none.
- The program of the radio lives in the room of its radio. The adapter gets its address there, and it is not the one that the radio hands
  out. The radio itself then refuses keys and the transmit key, and sends nothing of ours over the air.
- There is a way to one address only, and that is the radio. No other way, no IPv6.

Each radio has an address of its own, made from its DMR number, and tells it to everybody who asks for an address (DHCP). So this program asks,
as a computer would, and takes only the address of the radio from the answer.

  radio-link.py rooms        makes the rooms
  radio-link.py catch NAME   puts this adapter into its room, if it is such a radio
  radio-link.py              catches what is there, and connects each radio that was added
  radio-link.py empty        switches off what belongs to no radio any more. 0 if no adapter is in a room, else 1
"""
import json
import os
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

ETC = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station"))
NET = Path(os.environ.get("MESH_STATION_NET", "/sys/class/net"))
ROOMS = Path(os.environ.get("MESH_STATION_ROOMS", "/run/netns"))
MOST = 3  # radios at one station, as in radio-install.sh
MAKER, KIND = "1fc9", "0096"
DRIVERS = ("rfoundry1",)
NAME = "radio0"  # as in radio-net.py
MINE = "192.0.2.1"  # only for this one cable, an address that no network uses. Never 13.x: that is the one that the radio hands out
ASK_S = 20  # until the radio has told its address
COOKIE = b"\x63\x82\x53\x63"


def run(*words):
    return subprocess.run(words, check=True, capture_output=True, text=True, timeout=ASK_S).stdout.strip()


def room(number):
    return f"mesh-station-radio-{number}"  # as in radio-install.sh


def inside(number, *words):
    return run("nsenter", f"--net={ROOMS / room(number)}", *words)


def about(name):
    """The serial number of this adapter if it is such a radio, else None."""
    try:
        device = (NET / name / "device").resolve(strict=True).parent
        if ((device / "idVendor").read_text().strip(), (device / "idProduct").read_text().strip()) != (MAKER, KIND):
            return None
    except OSError:
        return None
    try:
        return (device / "serial").read_text().strip()
    except OSError:
        return ""


def added():
    """The radios of this station that can be such an adapter: number, and the name of the cable."""
    found = {}
    for number in range(1, MOST + 1):
        try:
            stored = json.loads((ETC / ("radio.json" if number == 1 else f"radio-{number}.json")).read_text())
            if stored["driver"] in DRIVERS and isinstance(stored["device"], str):
                found[number] = stored["device"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return found


def number_of(serial):
    """The radio that was added on its serial port with this number, 0 if nobody has added it. A radio has the same number in both ways."""
    if len(serial) >= 6 and serial.isalnum():
        for number, device in added().items():
            if serial in device:
                return number
    return 0


def rooms():
    for number in range(MOST + 1):
        if not (ROOMS / room(number)).exists():
            run("ip", "netns", "add", room(number))
    return 0


def catch(name):
    """Out of the network of this computer, whatever happens. The kernel switches the adapter off on this way."""
    serial = about(name)
    if serial is None:
        return 0
    number = number_of(serial)
    places = [(number, NAME)] if number else []
    for place, new in (*places, (0, f"rf{os.urandom(5).hex()}")):
        # udev has a view of the folders of its own. Where it does not show the rooms, the one of the first process does.
        for folder in (ROOMS, Path(f"/proc/1/root{ROOMS}")):
            try:
                run("ip", "link", "set", "dev", name, "netns", str(folder / room(place)), "name", new)
                return 0
            except (OSError, subprocess.SubprocessError):
                continue
    try:
        device = (NET / name / "device").resolve(strict=True)
        (device / "driver" / "unbind").write_text(device.name)
        print("The radio could not be put into its room, so it is no network adapter now. Pull its cable and put it in again.", file=sys.stderr)
    except OSError as error:
        print(f"The radio could not be put into its room, and it is still a network adapter of this computer. Pull its cable. {error}", file=sys.stderr)
    return 1


def lives(number):
    """The adapters in this room."""
    return [name for name in (line.partition(":")[0].strip() for line in inside(number, "cat", "/proc/net/dev").splitlines()[2:]) if name != "lo"]


def connect(number):
    """Quiet from the first moment: no IPv6, and up only when everything else is right."""
    if inside(number, "ip", "-4", "route", "show", "dev", NAME):
        return  # it is connected already
    inside(number, "sh", "-c", f"if [ -d /proc/sys/net/ipv6 ]; then echo 1 > /proc/sys/net/ipv6/conf/{NAME}/disable_ipv6; fi")
    inside(number, "ip", "address", "replace", f"{MINE}/32", "dev", NAME)
    inside(number, "ip", "link", "set", "dev", NAME, "multicast", "off", "up")
    radio = inside(number, sys.executable, "-I", __file__, "ask")
    if not own(radio):
        raise OSError("the radio did not tell its address")
    inside(number, "ip", "route", "replace", f"{radio}/32", "dev", NAME, "src", MINE)


def own(text):
    """Can this be the address of a radio: 12, and its number? The two highest ones mean every radio."""
    try:
        packed = socket.inet_aton(text)
    except OSError:
        return False
    return socket.inet_ntoa(packed) == text and packed[0] == 12 and 0 < int.from_bytes(packed[1:], "big") < 0xFFFFFE


def total(data):
    """The check sum of the internet."""
    data += bytes(len(data) % 2)
    value = sum(struct.unpack(f">{len(data) // 2}H", data))
    while value >> 16:
        value = (value & 0xFFFF) + (value >> 16)
    return ~value & 0xFFFF


def question(mac, number):
    """Who gives addresses here? It goes to everybody on this cable, which is the radio alone, and the radio never sends it on."""
    asks = (struct.pack(">BBBBIHH16x", 1, 1, 6, 0, number, 0, 0x8000) + mac + bytes(10 + 192) + COOKIE + bytes([53, 1, 1, 255])).ljust(300, b"\0")
    datagram = struct.pack(">HHHH", 68, 67, 8 + len(asks), 0) + asks
    head = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(datagram), 0, 0, 1, 17, 0, bytes(4), b"\xff" * 4)
    return b"\xff" * 6 + mac + b"\x08\0" + head[:10] + struct.pack(">H", total(head)) + head[12:] + datagram


def offered(frame, mac, number):
    """The address of the radio in its answer, or None for everything else."""
    ip = frame[14:]
    if frame[12:14] != b"\x08\0" or len(ip) < 20 or ip[0] >> 4 != 4 or ip[9] != 17:
        return None
    datagram = ip[(ip[0] & 15) * 4:]
    told = datagram[8:]
    if datagram[:4] != struct.pack(">HH", 67, 68) or len(told) < 240 or told[0] != 2 or told[4:8] != struct.pack(">I", number) or told[28:34] != mac or told[236:240] != COOKIE:
        return None
    options, rest = {}, told[240:]
    while len(rest) > 1 and rest[0] != 255:
        if rest[0] == 0:
            rest = rest[1:]
            continue
        options[rest[0]] = rest[2:2 + rest[1]]
        rest = rest[2 + rest[1]:]
    radio = options.get(54, b"")
    if options.get(53) != b"\x02" or len(radio) != 4 or told[16:20] != b"\x0d" + radio[1:]:  # the radio is 12 and its number, and hands out 13 and its number
        return None
    text = socket.inet_ntoa(radio)
    return text if own(text) else None


def ask():
    """Runs in the room of the program. Asks until the radio answers, and prints its address."""
    until = time.monotonic() + ASK_S - 5
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0800)) as line:
        line.bind((NAME, 0x0800))
        mac, number = line.getsockname()[4], int.from_bytes(os.urandom(4), "big")
        while time.monotonic() < until:
            again = time.monotonic() + 1
            try:
                line.send(question(mac, number))
                while (left := again - time.monotonic()) > 0:
                    line.settimeout(left)
                    if radio := offered(line.recv(2048), mac, number):
                        print(radio)
                        return 0
            except OSError:  # nothing came, or the cable is not ready yet
                time.sleep(max(0, again - time.monotonic()))
    return 1


def empty():
    left = 0
    for number in range(MOST + 1):
        if (ROOMS / room(number)).exists():
            for name in lives(number):
                left = 1
                if number not in added():
                    inside(number, "ip", "link", "set", "dev", name, "down")
    return 1 if left or any(about(one.name) is not None for one in NET.iterdir()) else 0


def main():
    wrong = 0
    for one in sorted(NET.iterdir()):  # plugged in before this was here
        if about(one.name) is not None:
            wrong |= catch(one.name)
    if lives(0):
        print("A radio is plugged in as a network adapter, and no radio of this station has its number. It stays off.")
    for number in added():
        try:
            if NAME in lives(number):
                connect(number)
                print(f"Radio {number} is connected.")
        except (OSError, subprocess.SubprocessError) as error:
            print(f"Radio {number} could not be connected: {getattr(error, 'stderr', '') or error}", file=sys.stderr)
            wrong = 1
    return wrong


def caught(name):
    """What udev calls. The address comes after it, from the service."""
    if about(name) is None:
        return 0
    wrong = catch(name)
    try:
        run("systemctl", "--no-block", "restart", "mesh-station-radio-link.service")
    except (OSError, subprocess.SubprocessError) as error:
        print(f"The radio is in its room, but nothing connects it: {error}", file=sys.stderr)
        wrong = 1
    return wrong


if __name__ == "__main__":
    if sys.argv[1:2] == ["catch"] and len(sys.argv) == 3:
        sys.exit(caught(sys.argv[2]))
    sys.exit({(): main, ("ask",): ask, ("rooms",): rooms, ("empty",): empty}[tuple(sys.argv[1:])]())
