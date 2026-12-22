#!/usr/bin/env python3
"""Mesh monitor station: backs up, updates and restores a node on the USB port.

Started by admin.py as the user mesh-flash, never by the screen itself.

  flash.py backup NODE
  flash.py install NODE FIRMWARE    FIRMWARE is an id from firmware.json
  flash.py restore NODE BACKUP      BACKUP is a file name

Rules this script enforces:
- Only nodes in flash.json can be touched. They are identified by their hardware
  address, which is read from the chip again before anything is written.
- Writing needs "allowed": true for that node. The file belongs to root.
- Only firmware from firmware.json is installed. That list is part of the signed
  station update, and every file in it has a fixed checksum.
- The node must already run the same kind of firmware for the same board.
- A full, verified backup is taken before every write. If the node does not come
  back after an update, the backup is written back.

Backups hold the node's private keys and WiFi password. They stay on this computer.
"""
import asyncio
import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

ETC = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station"))
DATA = Path(os.environ.get("MESH_STATION_FLASH", "/var/lib/mesh-flash"))
SERIAL = Path(os.environ.get("MESH_STATION_SERIAL", "/dev/serial/by-id"))
FIRMWARE = Path(__file__).resolve().with_name("firmware.json")
ESPTOOL = [sys.executable, "-Iu", "-m", "esptool"]

# The only places firmware comes from.
REPOS = {"meshtastic": "meshtastic/firmware", "meshcore": "meshcore-dev/MeshCore"}
FLASH_SIZE = 16 * 1024 * 1024
APP_AT = 0x10000
PARTITIONS_AT = 0x8000
ESP32S3_CHIP_ID = 9
MAX_DOWNLOAD = 400 * 1024 * 1024
ESPTOOL_TIMEOUT = 20 * 60
BEAT_S = 5

OK, FAILED, REFUSED, WENT_BACK, NEEDS_HAND = range(5)


class Refused(Exception):
    """Nothing was written."""


class StepFailed(Exception):
    """A step on the hardware failed."""


def plain(text):
    return re.sub(r"[^0-9a-z]", "", text.lower())


def sha256_file(path):
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


# ---- what is on the chip ---------------------------------------------------

def partitions(flash):
    """The partition table of a full memory image: [(type, subtype, start, size)]."""
    found = []
    for at in range(PARTITIONS_AT, PARTITIONS_AT + 0xC00, 32):
        entry = flash[at:at + 32]
        if entry[:2] != b"\xaa\x50":
            break
        found.append((entry[2], entry[3], int.from_bytes(entry[4:8], "little"), int.from_bytes(entry[8:12], "little")))
    return found


def running_slot(flash, otadata, slots):
    """Which program slot the boot loader starts. An empty record means the first one."""
    best = 0
    for at in (otadata, otadata + 0x1000):
        seq = int.from_bytes(flash[at:at + 4], "little")
        state = int.from_bytes(flash[at + 24:at + 28], "little")
        if seq not in (0, 0xFFFFFFFF) and state not in (3, 4):  # 3 and 4: marked as broken
            best = max(best, seq)
    return (best - 1) % slots if best else 0


def write_plan(flash, image, marker):
    """Where the new program goes, or Refused when this node is not what the firmware was made for."""
    table = partitions(flash)
    slots = {subtype - 0x10: (start, size) for kind, subtype, start, size in table if kind == 0 and 0x10 <= subtype < 0x20}
    otadata = [start for kind, subtype, start, size in table if (kind, subtype, size) == (1, 0, 0x2000)]
    if any(kind == 0 and subtype == 0 for kind, subtype, *_ in table) or len(otadata) != 1 or slots.get(0, (0, 0))[0] != APP_AT:
        raise Refused("the memory of this node is laid out in a way this station does not know")
    running = running_slot(flash, otadata[0], len(slots))
    if running not in slots:
        raise Refused("the memory of this node is laid out in a way this station does not know")
    start, size = slots[running]
    if marker not in flash[start:start + size]:
        raise Refused("this node does not run the same kind of firmware for the same board")
    if len(image) > slots[0][1]:
        raise Refused("the firmware is too big for this node")
    # An empty record makes the boot loader start the first slot, where the new program is.
    return {APP_AT: image, **({otadata[0]: b"\xff" * 0x2000} if running else {})}


def check_image(image, marker):
    if len(image) < 1024 or image[0] != 0xE9 or int.from_bytes(image[12:14], "little") != ESP32S3_CHIP_ID:
        raise Refused("the file is not an ESP32-S3 program")
    if marker not in image:
        raise Refused("the file is not for this board")


# ---- firmware ----------------------------------------------------------------

def download(url, path, want):
    """Streams to a file and keeps it only when the checksum is right."""
    digest, total = hashlib.sha256(), 0
    request = urllib.request.Request(url, headers={"User-Agent": "mesh-monitor-station"})
    with urllib.request.urlopen(request, timeout=60) as answer, open(path, "wb") as out:
        while block := answer.read(1 << 18):
            total += len(block)
            if total > MAX_DOWNLOAD:
                raise Refused("the download is too big")
            digest.update(block)
            out.write(block)
    if digest.hexdigest() != want:
        raise Refused("the checksum of the download differs")


def fetch(entry, folder, get=download):
    """The program file of one firmware.json entry, from the official release or from the last time."""
    kept = folder / f"{entry['sha256']}.bin"
    if not (kept.is_file() and sha256_file(kept) == entry["sha256"]):
        url = f"https://github.com/{REPOS[entry['mesh']]}/releases/download/{entry['tag']}/{entry['asset']}"
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            file = Path(temp) / "asset"
            get(url, file, entry["assetSha256"])
            if entry.get("member"):
                with zipfile.ZipFile(file) as archive, archive.open(entry["member"]) as source:
                    data = source.read(FLASH_SIZE + 1)
            else:
                data = file.read_bytes()
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise Refused("the checksum of the firmware differs")
            file.write_bytes(data)
            file.replace(kept)
    data = kept.read_bytes()
    check_image(data, entry["marker"].encode())
    return data


# ---- asking a node for its version ---------------------------------------------

def ask_version(mesh, port):
    """Runs in a process of its own, because the libraries can hang on a silent node."""
    if mesh == "meshtastic":
        from meshtastic.serial_interface import SerialInterface

        link = SerialInterface(port, timeout=60)
        try:
            return link.metadata.firmware_version if link.metadata else ""
        finally:
            link.close()

    async def ask():
        from meshcore import EventType, MeshCore, SerialConnection

        node = MeshCore(SerialConnection(port, 115200, cx_dly=0.1))
        try:
            if await asyncio.wait_for(node.connect(), 30) is None:
                return ""
            answer = await node.commands.send_device_query()
            return answer.payload.get("ver", "") if answer.type == EventType.DEVICE_INFO else ""
        finally:
            await node.disconnect()

    return asyncio.run(ask())


def node_version(mesh, port):
    with contextlib.suppress(subprocess.TimeoutExpired):
        done = subprocess.run([sys.executable, "-I", __file__, "version", mesh, port], capture_output=True, text=True, timeout=100, stdin=subprocess.DEVNULL)
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.strip().splitlines()[-1]
    return None


# ---- one job -------------------------------------------------------------------

class Job:
    def __init__(self, action, name, nodes, sleep=time.sleep, clock=time.monotonic, version=node_version):
        if name not in nodes:
            raise Refused("this node is not on the list")
        self.name, self.node = name, nodes[name]
        if action != "backup" and self.node.get("allowed") is not True:
            raise Refused("writing to this node is not allowed")
        self.sleep, self.clock, self.version = sleep, clock, version
        self.backups, self.kept = DATA / "backups", DATA / "firmware"
        for folder in (self.backups, self.kept):
            folder.mkdir(exist_ok=True, mode=0o700)
        self.state = {"node": name, "action": action, "busy": True, "ok": None, "step": "Starting", "percent": None}
        self.lock = threading.Lock()

    # The screen reads this file. Its age shows whether the job is still alive.
    def save(self, **changes):
        with self.lock:
            self.state.update(changes)
            temp = DATA / ".status"
            temp.write_text(json.dumps(self.state))
            temp.chmod(0o644)
            temp.replace(DATA / "status.json")

    def step(self, text):
        self.save(step=text, percent=None)
        print(text, flush=True)

    @contextlib.contextmanager
    def beating(self):
        done = threading.Event()

        def beat():
            while not done.wait(BEAT_S):
                self.save()

        thread = threading.Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            done.set()
            thread.join()

    def finish(self, ok, text):
        self.save(busy=False, ok=ok, step=text, percent=None)
        print(text, flush=True)

    # ---- hardware

    def port(self, wait=0):
        end = self.clock() + wait
        while True:
            with contextlib.suppress(OSError):
                for link in SERIAL.iterdir():
                    if self.node["serial"] in plain(link.name):
                        return str(link.resolve(strict=True))
            if self.clock() >= end:
                return None
            self.sleep(1)

    def esptool(self, *args, after="no-reset"):
        port = self.port(wait=20)
        if not port:
            raise StepFailed("the node is not on USB")
        env = {"PATH": "/usr/bin:/bin", "HOME": str(DATA), "NO_COLOR": "1", "ESPTOOL_CFGFILE": "/dev/null"}
        proc = subprocess.Popen([*ESPTOOL, "--chip", "esp32s3", "--port", port, "--after", after, *map(str, args)], cwd=DATA, env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        timer = threading.Timer(ESPTOOL_TIMEOUT, proc.kill)
        timer.start()
        lines, rest = [], ""
        try:
            while chunk := proc.stdout.read1(4096):
                *full, rest = re.split(r"[\r\n]+", rest + chunk.decode("utf-8", "replace"))
                for line in full:
                    lines.append(line)
                    percent = re.search(r"(\d+)(?:\.\d+)? ?%", line)
                    if percent and int(percent[1]) != self.state["percent"]:
                        self.save(percent=min(100, int(percent[1])))
            code = proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        lines.append(rest)
        if code != 0:
            print("\n".join(lines), file=sys.stderr, flush=True)
            raise StepFailed(f"{args[0]} did not work")
        return "\n".join(lines)

    def twice(self, *args):
        try:
            return self.esptool(*args)
        except StepFailed as error:
            print(f"{error}. One more try.", flush=True)
            return self.esptool(*args)

    def check_identity(self):
        self.step("Checking which node this is")
        found = {plain(m) for m in re.findall(r"MAC:\s*([0-9a-fA-F:]{17})", self.twice("read-mac"))}
        if self.node["serial"] not in found:
            raise Refused("this is a different node")

    def start_program(self):
        with contextlib.suppress(StepFailed):
            self.esptool("read-mac", after="hard-reset")

    def stays(self, timeout=180, settle=30):
        """True once the node is on USB and was not gone for `settle` seconds. A node that keeps restarting is a new device each time."""
        def seen():
            port = self.port()
            with contextlib.suppress(OSError):
                return (port, os.stat(port).st_ctime_ns) if port else None

        end = self.clock() + timeout
        while self.clock() < end:
            first = seen()
            calm = self.clock() + settle
            while first and seen() == first:
                if self.clock() >= calm:
                    return True
                self.sleep(1)
            self.sleep(1)
        return False

    # ---- the three jobs

    def save_memory(self, label=""):
        if shutil.disk_usage(self.backups).free < 8 * FLASH_SIZE:
            raise Refused("not enough free space for a backup")
        self.check_identity()
        final = self.backups / f"{self.name}-{self.node['serial']}-{datetime.now():%Y%m%d-%H%M%S}{label}.bin"
        part = final.with_suffix(".part")
        try:
            self.step("Saving the full memory")
            self.twice("read-flash", "0x0", hex(FLASH_SIZE), part)
            if part.stat().st_size != FLASH_SIZE:
                raise StepFailed("the backup has the wrong size")
            self.step("Checking the backup")
            self.esptool("verify-flash", "0x0", part)
            part.chmod(0o600)
            with open(part, "rb") as handle:
                os.fsync(handle.fileno())
            final.with_suffix(".sha256").write_text(sha256_file(part) + "\n")
            part.replace(final)
        finally:
            part.unlink(missing_ok=True)
        self.save(backup=final.name)
        return final

    def find_backup(self, filename):
        path = self.backups / filename
        if Path(filename).name != filename or not filename.endswith(".bin") or not path.is_file():
            raise Refused("there is no such backup")
        if not filename.startswith(f"{self.name}-{self.node['serial']}-"):
            raise Refused("this backup belongs to another node")
        if path.stat().st_size != FLASH_SIZE or sha256_file(path) != path.with_suffix(".sha256").read_text().strip():
            raise Refused("the backup file is damaged")
        return path

    def write_back(self, path):
        """Writes a full backup. True when the node runs again."""
        for attempt in (1, 2):
            try:
                self.step("Writing the backup back" + (", second try" if attempt == 2 else ""))
                self.esptool("write-flash", "--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep", "0x0", path, after="hard-reset")
                self.step("Waiting for the node")
                if self.stays():
                    return True
            except StepFailed as error:
                print(error, flush=True)
        return False

    def needs_hand(self):
        self.finish(False, "The node needs a hand: hold PRG, press RST, release PRG. Then restore the last backup.")
        return NEEDS_HAND

    def backup(self):
        try:
            self.save_memory()
        finally:
            self.start_program()
        self.finish(True, "Backup saved")
        return OK

    def install(self, firmware):
        entry = next((f for f in json.loads(FIRMWARE.read_text()) if f["id"] == firmware), None)
        if entry is None or entry["mesh"] != self.node["mesh"]:
            raise Refused("this firmware is not approved for this node")
        self.step("Getting the firmware")
        try:
            image = fetch(entry, self.kept)
        except OSError:
            raise Refused("the firmware could not be downloaded") from None
        try:
            saved = self.save_memory()
            plan = write_plan(saved.read_bytes(), image, entry["marker"].encode())
        except BaseException:
            self.start_program()
            raise
        problem = self.write_new(plan, entry)
        if not problem:
            told = "The node confirms it." if entry["answersOnUsb"] else "This build cannot tell its version over USB, so check it in the app."
            self.finish(True, f"{entry['version']} is installed. {told}")
            return OK
        print(f"{problem}. Going back.", flush=True)
        if self.write_back(saved):
            self.finish(False, f"The update did not work: {problem}. The old firmware runs again.")
            return WENT_BACK
        return self.needs_hand()

    def write_new(self, plan, entry):
        """None when the new firmware runs, otherwise what went wrong."""
        with tempfile.TemporaryDirectory(dir=self.kept) as folder:
            args = []
            for at, data in plan.items():
                file = Path(folder) / f"{at:x}.bin"
                file.write_bytes(data)
                args += [hex(at), file]
            try:
                self.step("Writing the new firmware")
                self.esptool("write-flash", "--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep", *args)
                self.step("Checking the new firmware")
                self.esptool("verify-flash", "--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep", *args, after="hard-reset")
            except StepFailed as error:
                return str(error)
        self.step("Waiting for the node")
        if not self.stays():
            return "the node did not come back"
        if entry["answersOnUsb"]:
            self.step("Asking the node for its version")
            for _ in range(3):
                if (port := self.port(wait=20)) and self.version(self.node["mesh"], port) == entry["version"]:
                    return None
                self.sleep(10)
            return "the node does not report the new version"
        return None

    def restore(self, filename):
        path = self.find_backup(filename)
        try:
            self.save_memory("-before-restore")
        except BaseException:
            self.start_program()
            raise
        if not self.write_back(path):
            return self.needs_hand()
        self.finish(True, "The backup is restored and the node runs")
        return OK


def work(job, action, args):
    with job.beating():
        try:
            job.save()
            return getattr(job, action)(*args)
        except Refused as error:
            job.finish(False, f"Nothing was changed: {error}")
            return REFUSED
        except StepFailed as error:
            job.finish(False, f"Nothing was changed: {error}")
            return FAILED
        except BaseException as error:
            job.finish(False, f"The job stopped: {type(error).__name__}")
            raise


def main():
    os.umask(0o077)
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "version" and args[1] in REPOS:
        print(ask_version(args[1], args[2]))
        return OK
    if args[:1] not in (["backup"], ["install"], ["restore"]) or len(args) != (2 if args[0] == "backup" else 3):
        sys.exit(__doc__)
    # A stop request must not cut a write in half.
    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, signal.SIG_IGN)
    try:
        job = Job(args[0], args[1], json.loads((ETC / "flash.json").read_text()))
    except Refused as error:
        sys.exit(str(error))
    return work(job, args[0], args[2:])


if __name__ == "__main__":
    sys.exit(main())
