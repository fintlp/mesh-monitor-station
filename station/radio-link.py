"""Puts a radio that is a network adapter on the USB port into the closed room of its program. Runs as root, once for each time it is plugged in.

A radio with the RadioFoundry firmware can be such an adapter. It passes packets for most addresses on over the air, and a program at the
address that it hands out may press its transmit key. So this adapter must not become a network of this computer:

- The service of the radio has a network of its own, and nothing is in it (PrivateNetwork). The adapter goes there, so no other program can reach it.
- Its address there is not the one that the radio hands out. The radio itself then refuses keys and the transmit key, and sends nothing of ours over the air.
- There is a way to one address only, and that is the radio. No other way, no IPv6.

NetworkManager leaves the adapter alone, radio-link.rules says so.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ETC = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station"))
NET = Path(os.environ.get("MESH_STATION_NET", "/sys/class/net"))
MAKER, KIND = "1fc9", "0096"
DRIVERS = ("rfoundry1",)
NAME, RADIO = "radio0", "12.255.255.254"  # as in radio-net.py. privacy-guard: allow, the same in every radio
MINE = "192.0.2.1"  # only for this one cable, an address that no network uses. Never 13.x: that is the one that the radio hands out
WAIT_S = 90  # until the program of the radio runs. After a fault, systemd starts it again after 30 seconds


def run(*words):
    return subprocess.run(words, check=True, capture_output=True, text=True, timeout=20).stdout.strip()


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
    run(*inside, "ip", "route", "add", f"{RADIO}/32", "dev", NAME, "src", MINE)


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
    sys.exit(main())
