#!/usr/bin/env python3
"""Keeps the settings of the radio in a file, and puts them back. Only by hand, with sudo. The page and the station never start this.

    sudo python3 -I radio-settings.py keep             reads the settings, and changes nothing
    sudo python3 -I radio-settings.py back FILE        puts them back, after a question

The file holds the call sign, so only root can read it, and nothing of it is shown. It has the one record that the choice for
receiver C writes. Channels, messages and the settings of APRS are not in it, because the station never writes them.
"""
import hashlib
import importlib.util
import json
import os
import select
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLDER = Path("/root/radio-settings")


class Trouble(Exception):
    pass


def part(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Link:
    """One question, one answer. Only the requests in `asked` leave: hello, reading the settings, and writing exactly the file."""

    def __init__(self, driver, port, back=b""):
        self.driver, self.port, self.number, self.frames = driver, port, 0, driver.Frames()
        self.version = None  # which one the radio has, once it has answered
        self.writes = [struct.pack("<BHHH", driver.SETTINGS, 0, at, len(back)) + back[at:at + driver.PART] for at in range(0, len(back), driver.PART)]

    def allowed(self, kind, payload):
        d = self.driver
        return (kind, payload) == d.hello() or kind == d.READ and payload in d.SETTINGS_PARTS or kind == d.WRITE and payload in self.writes

    def ask(self, kind, payload, seconds=2):
        if not self.allowed(kind, payload):
            raise Trouble("This request is not allowed.")
        data, self.number = self.driver.frame(kind, payload, self.number + 1)
        os.write(self.port, data)
        until = time.monotonic() + seconds
        while (left := until - time.monotonic()) > 0:
            if select.select([self.port], [], [], left)[0]:
                for answer, number, body in self.frames.feed(os.read(self.port, 4096)):
                    if number == self.number and answer & 0x7F == kind and body:
                        return body[0], body[1:]
        return None, b""

    def hello(self):
        for _ in range(4):
            status, payload = self.ask(*self.driver.hello())
            if status == self.driver.OK:
                self.version = self.driver.read_hello(payload)["firmware"].lstrip("v")
                if self.version not in self.driver.SETTINGS_OF:
                    raise Trouble(f"The radio has version {self.version}. This program knows the settings of {' and '.join(self.driver.SETTINGS_OF)} only.")
                return
        raise Trouble("The radio does not answer. Is it switched on, and is the cable in?")

    def read(self):
        d, whole, long = self.driver, b"", self.driver.SETTINGS_OF[self.version]
        for request in d.SETTINGS_PARTS:
            for _ in range(5):
                status, payload = self.ask(d.READ, request)
                if status == d.OK:
                    break
                time.sleep(0.5)
            if status != d.OK or payload[:2] != struct.pack("<H", long):
                raise Trouble("The radio did not give its settings.")
            whole += payload[2:]
        if len(whole) != long:
            raise Trouble("The settings of the radio are not as long as expected.")
        return whole

    def write(self):
        for request in self.writes:
            status, _ = self.ask(self.driver.WRITE, request)
            if status != self.driver.OK:
                raise Trouble("The radio has not taken the settings. Nothing changes before it has the last part, so they are as before.")


def digest(whole):
    return hashlib.sha256(whole).hexdigest()


def keep(link, folder):
    link.hello()
    whole = link.read()
    if link.read() != whole:
        raise Trouble("The settings changed while they were read. Try again, and leave the radio alone meanwhile.")
    folder.mkdir(mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    file = folder / f"settings-{time.strftime('%Y%m%d-%H%M%S')}.json"
    with open(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        json.dump({"version": link.version, "settings": whole.hex(), "sha256": digest(whole)}, out)
        out.flush()
        os.fsync(out.fileno())
    if stored(link.driver, file) != whole:
        raise Trouble("The file is not what the radio has said. Do not use it.")
    return file


def stored(driver, file):
    try:
        told = json.loads(Path(file).read_text())
        whole = bytes.fromhex(told["settings"])
        if len(whole) != driver.SETTINGS_OF.get(told["version"], 0) or told["sha256"] != digest(whole):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise Trouble("This file does not hold the settings of the radio, or it is damaged.") from None
    return whole


def back(link, whole, sure):
    """How many bytes were different before. None if somebody has said no."""
    link.hello()
    if len(whole) != link.driver.SETTINGS_OF[link.version]:
        raise Trouble(f"The file comes from another version of the firmware. The radio has {link.version} now, and its settings are longer or shorter.")
    now = link.read()
    different = sum(a != b for a, b in zip(now, whole, strict=True))
    if different and not sure(different):
        return None
    if different:
        link.write()
        time.sleep(1)
        if link.read() != whole:
            raise Trouble("The radio has kept something else than the file. Look at its settings.")
    return different


def transmits(driver, whole):
    """What is on in these settings, and lets the radio transmit without its transmit key."""
    names = {driver.APRS_ON: "APRS", driver.TRACKER_ON: "Tracker, which sends your position", driver.KISS_ON: "KISS, with which an app transmits"}
    return " and ".join(name for at, name in names.items() if whole[at])


def really(different, sends):
    print(f"{different} of the settings' bytes are different now. All of them go back to the file, also what you have changed on the radio since.")
    if sends:
        print(f"On in the file: {sends}. With that, the radio can transmit by itself again.")
    return input("Type yes to go on: ").strip() == "yes"


def main():
    asked = sys.argv[1:]
    if not (asked == ["keep"] or len(asked) == 2 and asked[0] == "back"):
        sys.exit(__doc__)
    if os.geteuid() != 0:
        sys.exit("Run this with sudo.")
    radio = part(HERE / "radio.py")
    device, name, *_ = radio.settings()
    if name != "ferrite1":
        sys.exit("This is for a radio with the Ferrite firmware.")
    driver = radio.part(f"radio-{name}")
    unit = "mesh-station-radio.service"
    whole = b""
    try:
        if asked[0] == "back":
            whole = stored(driver, asked[1])
        subprocess.run(["systemctl", "stop", unit], check=True)  # one program at a time on the cable
        try:
            port = radio.open_port(radio.usb.path(device), driver.BAUD)
            try:
                link = Link(driver, port, whole)
                if asked[0] == "keep":
                    print(f"Kept in {keep(link, FOLDER)}")
                else:
                    done = back(link, whole, lambda different: really(different, transmits(driver, whole)))
                    print("Nothing was changed." if done is None else "The settings were the same already." if done == 0 else "The settings are back, and the radio has confirmed them.")
            finally:
                os.close(port)
        finally:
            subprocess.run(["systemctl", "start", unit], check=True)
    except Trouble as why:
        sys.exit(str(why))
    except OSError:
        sys.exit("The station cannot open the cable of the radio.")


if __name__ == "__main__":
    main()
