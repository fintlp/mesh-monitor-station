"""Puts a radio that is a network adapter on the USB port into the closed room of its program. Runs as root, once for each time it is plugged in.

A radio with the RadioFoundry firmware can be such an adapter. It passes packets for most addresses on over the air, and a program at the
address that it hands out may press its transmit key. So this adapter must not become a network of this computer:

- The service of the radio has a network of its own, and nothing is in it (PrivateNetwork). The adapter goes there, so no other program can reach it.
- Its address there is not the one that the radio hands out. The radio itself then refuses keys and the transmit key, and sends nothing of ours over the air.
- There is a way to one address only, and that is the radio. No other way, no IPv6.

Each radio has an address of its own, made from its DMR number, and tells it to everybody who asks for an address (DHCP). So this program asks,
as a computer would, and takes only the address of the radio from the answer.

NetworkManager leaves the adapter alone, radio-link.rules says so.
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
MAKER, KIND = "1fc9", "0096"
DRIVERS = ("rfoundry1",)
NAME = "radio0"  # as in radio-net.py
MINE = "192.0.2.1"  # only for this one cable, an address that no network uses. Never 13.x: that is the one that the radio hands out
ASK_S = 20  # until the radio has told its address
COOKIE = b"\x63\x82\x53\x63"
WAIT_S = 90  # until the program of the radio runs. After a fault, systemd starts it again after 30 seconds


def run(*words):
    return subprocess.run(words, check=True, capture_output=True, text=True, timeout=ASK_S).stdout.strip()


def adapters():
    """The radios among the network adapters: name and serial number."""
    for one in sorted(NET.iterdir()):
        try:
            device = (one / "device").resolve(strict=True).parent
            if ((device / "idVendor").read_text().strip(), (device / "idProduct").read_text().strip()) == (MAKER, KIND):
                yield one.name, (device / "serial").read_text().strip()
        except OSError:
            continue


def service(serial):
    """The service of the radio that was added on its serial port with this number. A radio has the same number in both ways."""
    for file, unit in [(ETC / "radio.json", "mesh-station-radio.service"), *((ETC / f"radio-{n}.json", f"mesh-station-radio-{n}.service") for n in range(2, 10))]:
        try:
            stored = json.loads(file.read_text())
            if stored["driver"] in DRIVERS and len(serial) >= 6 and serial.isalnum() and serial in stored["device"]:
                return unit
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def network(pid):
    return os.readlink(f"/proc/{pid}/ns/net")


def room(unit):
    """The process of the service, once it runs and has a network of its own."""
    until = time.monotonic() + WAIT_S
    while time.monotonic() < until:
        pid = run("systemctl", "show", "--property", "MainPID", "--value", unit)
        if pid.isdigit() and pid != "0":
            try:
                if network(pid) != network("self"):
                    return pid
            except OSError:
                pass  # it has just ended
        time.sleep(1)
    return None


def move(adapter, pid):
    """Quiet from the first moment: no IPv6, and up only when everything else is right."""
    inside = ("nsenter", f"--net=/proc/{pid}/ns/net")
    run("ip", "link", "set", "dev", adapter, "down")
    run("ip", "link", "set", "dev", adapter, "netns", pid, "name", NAME)
    run(*inside, "sh", "-c", f"if [ -d /proc/sys/net/ipv6 ]; then echo 1 > /proc/sys/net/ipv6/conf/{NAME}/disable_ipv6; fi")
    run(*inside, "ip", "address", "add", f"{MINE}/32", "dev", NAME)
    run(*inside, "ip", "link", "set", "dev", NAME, "multicast", "off", "up")
    radio = run(*inside, sys.executable, "-I", __file__, "ask")
    if not own(radio):
        raise OSError("the radio did not tell its address")
    run(*inside, "ip", "route", "add", f"{radio}/32", "dev", NAME, "src", MINE)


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


def main():
    wrong = 0
    for adapter, serial in list(adapters()):
        unit = service(serial)
        if not unit:
            print("A radio is plugged in as a network adapter, and no radio of this station has its number. It stays off.")
            continue
        try:
            pid = room(unit)
            if not pid:
                raise OSError("the program of the radio does not run")
            if not (NET / adapter).exists():  # pulled out meanwhile
                continue
            move(adapter, pid)
            print(f"The radio is connected with {unit}.")
        except (OSError, subprocess.SubprocessError) as error:
            print(f"The radio could not be connected: {getattr(error, 'stderr', '') or error}", file=sys.stderr)
            wrong = 1
    return wrong


if __name__ == "__main__":
    sys.exit(ask() if sys.argv[1:] == ["ask"] else main())
