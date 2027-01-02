"""A whole station for the click tests: the real server, the real settings helper and the real program of the radio.

Invented are only the mesh, which "OpenClaw" sends every second, and the radio at the other end of its cable.
Every folder is a temporary one, and the programs find no command of this computer, so a wrong tap can switch nothing off.
"""
import contextlib
import importlib.util
import json
import os
import pty
import select
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import tty
import urllib.request
from pathlib import Path

import ferrite_example as ferrite
import rfoundry_example as rfoundry

ROOT = Path(__file__).resolve().parents[2]
PIN = "123456"
MINUTE, HOUR, DAY = 60, 3600, 86400
RADIO = "usb-Example_Radio-if00-port0"

# Name, seconds since it was heard, hops, kind, signal, battery, km to the east and to the north.
STATIONS = {
    "meshtastic": [("Hilltop Router", 40, 0, "router", 6.5, 101, 3.2, 4.4), ("Harbour", 300, 1, "client", None, 88, -6.4, -1.4), ("Garden Weather", 420, 0, "sensor", 4.25, 64, 0.8, -1.9),
                   ("Quarry", 900, 2, "repeater", None, 97, 1.6, -6.9), ("Red Bike", 1100, 0, "tracker", -3.5, 55, -1.7, 1.2), ("Lake House", 1500, 1, "client", None, 73, 5.1, -2.6),
                   ("Old Mill", 1900, 3, "client", None, 42, -3, 5.5), ("Lighthouse", 2900, 2, "router", None, 100, 7.7, -3.3), ("Far Ridge", 41000, 4, "router", None, 100, 34.6, 29.7)],
    "meshcore": [("Summit Repeater", 120, 0, "repeater", None, None, -2.4, 6.1), ("Valley Room", 1500, 1, "room", None, None, 5.8, 1.2), ("Allotment", 3300, 1, "client", None, None, -0.9, -3.4),
                 ("Water Tower", 9800, 1, "repeater", None, None, -5.6, -5.2)]}
GPS = {"meshtastic": {"state": "on", "stored": False, "lat": 51.4779, "lon": -0.0015, "height": 46, "blurKm": 0, "used": 11, "spread": 1.4, "speed": 0, "course": None, "ageS": 90},
       "meshcore": {"state": "on", "stored": False, "lat": 51.4779, "lon": -0.0015, "height": 47, "ageS": 60}}
CHANNELS = {"meshtastic": [(0, "LongFast"), (1, "Family")], "meshcore": [(0, "Public")]}
MESSAGES = {"meshtastic": [(3 * MINUTE, 1, "Sam", "Dinner is ready!"), (9 * MINUTE, 0, "Harbour", "Good reception down here today"), (21 * MINUTE, 1, "Alex", "Train is late"),
                           *((HOUR + n * MINUTE, 0, "Old Mill", f"Test number {n}") for n in range(12))],
            "meshcore": [(34 * MINUTE, 0, "Allotment", "Blue sky up here")]}

# More zones than fit into the line, so that the last ones have to be reached. All invented.
MORE_ZONES = {10 + n: name for n, name in enumerate(("Mountain Huts", "Lake District", "North Coast", "South Coast", "Islands", "Old Railway", "River Valley", "Last Zone"))}
MORE_CHANNELS = {100 + n: (zone, 14500000 + 2500 * n, f"{name[:11]} 1") for n, (zone, name) in enumerate(MORE_ZONES.items())}
MORE_CHANNELS[120] = (11, 14560000, "Hillside")  # on the frequency of Hilltop, too

NMCLI = """#!/bin/sh
case "$*" in
  *"DEVICE,TYPE,STATE,CON-UUID device") echo wlan0:wifi:connected:00000000-0000-4000-8000-000000000001 ;;
  *"DEVICE,TYPE,STATE device") echo wlan0:wifi:connected ;;
  *"DEVICE,TYPE,CONNECTION device") echo wlan0:wifi:Example ;;
  *"TYPE,STATE device") echo wifi:connected ;;
  *"UUID,TYPE connection") echo 00000000-0000-4000-8000-000000000001:802-11-wireless ;;
  *"IN-USE,SIGNAL device wifi list"*) echo "*:72" ;;
  *"IN-USE,SIGNAL,SSID device wifi list"*) echo "*:72:Example WiFi" ;;
  *"IN-USE,SIGNAL,SECURITY,SSID device wifi list"*) echo "*:72:WPA2:Example WiFi" ;;
  *"IP4.ADDRESS,IP4.GATEWAY,IP4.DNS device show"*) printf '192.0.2.10/24\\n192.0.2.1\\n192.0.2.1\\n' ;;
  *"IP4.ADDRESS,IP4.GATEWAY device show"*) echo "IP4.ADDRESS[1]:192.0.2.10/24"; echo "IP4.GATEWAY:192.0.2.1" ;;
  *"802-11-wireless.ssid"*) echo "Example WiFi" ;;
  *"ipv4.method"*) echo auto ;;
esac
"""
COMMANDS = {"sudo": '#!/bin/sh\nshift\nexec "$@"\n', "nmcli": NMCLI, "ip": '#!/bin/sh\necho "default via 192.0.2.1 dev wlan0"\n', "hostname": "#!/bin/sh\necho 192.0.2.10\n",
            "aplay": '#!/bin/sh\necho "$@" >> "$MESH_STATION_ETC/aplay.log"\nexec /bin/cat > /dev/null\n',
            "systemctl": '#!/bin/sh\necho "$@" >> "$MESH_STATION_ETC/systemctl.log"\n',
            "timedatectl": '#!/bin/sh\n[ "$1" = show ] && echo Europe/London\n[ "$1" = list-timezones ] && printf "Europe/London\\nUTC\\n"\nexit 0\n'}


# The installer of the radio needs a real system, and tests/test_radios.py runs it. This one only notes its words, and then does what the page sees of it.
INSTALLER = """#!{python}
import json, os, pathlib, sys
etc, words = pathlib.Path(os.environ["MESH_STATION_ETC"]), sys.argv[2:]
with open(etc / "installer.log", "a") as log:
    log.write(json.dumps(words) + "\\n")
stored, page = etc / "radio.json", etc / "addon"
if words[0] == "remove":
    stored.unlink()
    [file.unlink() for file in page.iterdir()]
else:
    stored.write_text(json.dumps({{"device": words[0], "driver": "ferrite1", "tune": "show" not in words, "locator": "", "here": "beside" in words, "name": ""}}))
    run = pathlib.Path(os.environ["RUNTIME_DIRECTORY"])
    for name, target in {{"addon.js": "{root}/station/radio.js", "addon.json": run / "radio.json", "ask": run}}.items():
        (page / name).symlink_to(target)
"""
# A job runs at once: admin.py starts it as "systemd-run OPTIONS /usr/bin/python3 -I admin.py job NAME WORDS".
JOBS = """#!/bin/sh
while [ "$1" != /usr/bin/python3 ]; do shift; done
shift
exec "{python}" "$@" >> "$MESH_STATION_ETC/jobs.log" 2>&1
"""


def driver():
    spec = importlib.util.spec_from_file_location("click_driver", ROOT / "station/radio-ferrite1.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LiveRadio(ferrite.Pretend):
    """The pretend radio of the other tests on a cable of its own. Its signals change all the time, and it can be tuned."""

    def __init__(self, folder, name=RADIO):
        super().__init__(driver())
        self.zones, self.channels = {**ferrite.ZONES, **MORE_ZONES}, {**ferrite.CHANNELS, **MORE_CHANNELS}
        self.at, self.vfo = {0: 0, 1: 11}, {}
        self.cable, port = pty.openpty()
        tty.setraw(port)
        folder.mkdir(exist_ok=True)
        (folder / name).symlink_to(os.ttyname(port))
        self.port = port  # held open, or the cable counts as pulled whenever the program is not there
        self.on, self.sounding, self.percent, self.version = True, True, 84, b"v0.9.21"
        self.settings += bytes(2)  # two more than 0.9.18 has
        self.thread = threading.Thread(target=self.live, daemon=True)
        self.thread.start()

    def answer(self, kind, payload):
        if kind == 0x35 and payload[1] == 1:
            self.at[payload[0]] = struct.unpack("<H", payload[2:])[0]
            self.vfo.pop(payload[0], None)
        if kind == 0x16 and len(payload) == 6:
            self.vfo[payload[0]] = struct.unpack("<I", payload[2:])[0]
        return super().answer(kind, payload)

    def now(self, count):
        def one(number, signal):
            if number in self.vfo:
                return ferrite.slot(None, self.vfo[number], signal)
            zone, frequency, name = self.channels[self.at[number]]
            head = struct.pack("<BHHIBBh", 1 | 4 * (signal is not None), self.at[number], 0xFFFF if zone is None else zone, frequency, 1, 0, -32768 if signal is None else signal)
            return head + ferrite.name(name)
        c, pager = ferrite.slot(None, 14480000, flags=16), self.settings[376]
        if pager:
            c = ferrite.slot(None, struct.unpack("<I", self.settings[377:381])[0], flags=16)
        elif not self.settings[304]:
            c = ferrite.slot(None, 14550000)
        if self.mode == "fm":
            c = ferrite.slot(None, 10050000, flags=32)
        return {"radio": ferrite.radio(self.active, percent=self.percent, flags=16 * pager | 2 * self.dry), 0: one(0, -90 + count % 7 * 6), 1: one(1, None if count % 9 else -100), 2: c}

    def band(self, count):
        """Noise, a repeater that is always there, and somebody who talks now and then."""
        centre, step, bars = self.sweep
        levels = [-121 + (i * 7 + count * 5) % 6 for i in range(bars)]
        for frequency, strength, width in ((14572500, -72, 600), (14550000, -95 if count // 12 % 2 else -121, 500), (14480000, -104 if count % 9 < 3 else -121, 500), (14502500, -88, 500)):
            for i in range(bars):
                away = abs(centre + (i - bars // 2) * step - frequency)
                levels[i] = max(levels[i], round(strength - 30 * max(0, away - width / 2) / width))
        return levels

    def live(self):
        count, last, swept = 0, 0, 0
        while self.on:
            if select.select([self.cable], [], [], 0.05)[0]:
                os.write(self.cable, self.feed(os.read(self.cable, 4096)))
            if self.listened and self.sounding:
                os.write(self.cable, b"".join(self.sound(0) for _ in range(3)))
            if self.sweep and time.monotonic() - swept > 0.3:
                swept = time.monotonic()
                os.write(self.cable, self.swept(self.band(round(swept * 3))))
            if self.heard and time.monotonic() - last > 0.25:
                count, last = count + 1, time.monotonic()
                os.write(self.cable, self.tell(self.now(count)))

    def close(self):
        self.on = False
        self.thread.join()
        os.close(self.cable)
        os.close(self.port)


class LiveFoundry(rfoundry.Pretend):
    """The pretend radio with RadioFoundry on a cable of its own. Somebody calls on it now and then, and its display changes."""

    def __init__(self, folder, name=RADIO):
        super().__init__()
        self.cable, port = pty.openpty()
        tty.setraw(port)
        folder.mkdir(exist_ok=True)
        (folder / name).symlink_to(os.ttyname(port))
        self.port, self.on, self.start = port, True, time.monotonic()
        self.thread = threading.Thread(target=self.live, daemon=True)
        self.thread.start()

    def live(self):
        left = b""
        while self.on:
            now = time.monotonic() - self.start
            self.clock, hears = 100_000 + int(now * 1000), int(now) % 6 < 3
            caller = 1234567, 91, "N0CALL Example", "Worldwide"
            self.core.update(state="rx" if hears else "idle", rssi_dbm=-83 if hears else -127)
            self.call = {**rfoundry.call("call", *caller), "call.rssi_dbm": -83} if hears else {**rfoundry.call("call"), **rfoundry.call("last", *caller), "last.ms": self.clock - 1000}
            self.shown, self.drawn = rfoundry.picture(int(now)), int(now)
            if select.select([self.cable], [], [], 0.05)[0]:
                left += os.read(self.cable, 4096)
                while len(left) >= 6 and len(left) >= (whole := 8 + struct.unpack("<H", left[4:6])[0]):
                    os.write(self.cable, self.feed(left[:whole]))
                    left = left[whole:]

    close = LiveRadio.close


class Station:
    """What is connected, and how.

    `meshes`: through OpenClaw. `direct`: nodes that the station reads itself. `radio`: how many. `foundry`: they have the RadioFoundry firmware.
    `off`: what is not connected is switched off in the settings, too. `cable`: a radio is on its cable, and nobody has added it.
    `new`: nobody has chosen a PIN yet."""

    stood_still = []  # when a round of new numbers took this long, the computer of the tests was the slow one, and a failed test says so

    def __init__(self, folder, meshes=("meshtastic", "meshcore"), radio=1, new=False, direct=(), off=False, cable=False, foundry=False):
        self.foundry = foundry
        self.folder, self.meshes, self.direct, self.count, self.extra = folder, meshes, direct, 0, []
        self.programs, self.radios, self.running = [], [], True
        self.etc, self.ticker, self.run = (folder / name for name in ("etc", "ticker", "run"))
        commands = folder / "commands"
        # The program of the radio believes only files of its own owner. On a station, that is root for both. Here the repository can belong to somebody else, for example in a container.
        self.program = folder / "program"
        self.program.mkdir()
        for file in ROOT.glob("station/*.py"):
            shutil.copyfile(file, self.program / file.name)
        for place in (self.etc, self.ticker, self.run, commands):
            place.mkdir()
        self.log = open(folder / "programs.log", "wb")
        self.env = {"PATH": str(commands), "LANG": "C.UTF-8", "RUNTIME_DIRECTORY": str(self.run), "STATE_DIRECTORY": str(folder), "MESH_STATION_ADMIN": str(commands / "admin"),
                    "https_proxy": "http://127.0.0.1:9"}  # nobody listens there, so the page Connection gets a quick no instead of asking GitHub
        for name in ("etc", "ticker", "serial", "opt", "state", "nm", "flash", "backlight", "stick"):
            self.env[f"MESH_STATION_{name.upper()}"] = str(folder / name)
        self.env["MESH_STATION_RADIO"] = str(self.run)
        self.env["MESH_STATION_SOUND"] = str(folder / "sound")
        for number, (name, words) in enumerate((("Headphones", "bcm2835_headpho - bcm2835 Headphones"), ("Speaker", "USB-Audio - Example Speaker"))):
            (folder / "sound" / f"card{number}" / "pcm0p").mkdir(parents=True)
            with open(folder / "sound" / "cards", "a") as cards:
                cards.write(f" {number} [{name:15}]: {words}\n                      {words}\n")
        self.env["MESH_STATION_APPS"] = str(folder / "apps")  # apps.py runs there only when a test starts it
        self.env["MESH_STATION_VIEW"] = str(folder / "view")
        self.env["MESH_STATION_CERTIFICATE"] = str(folder / "certificate")
        for name in ("apps", "view", "certificate", "stick"):
            (folder / name).mkdir()
        self.env["MESH_STATION_PROGRESS"] = str(folder / "data" / "progress.json")
        for name in ("sshd", "timesync", "night"):
            self.env[f"MESH_STATION_{name.upper()}"] = str(folder / "unused" / name)
        self.env["MESH_STATION_DATA"] = str(folder / "data" / "data.json")
        for name, text in {**COMMANDS, "admin": f'#!/bin/sh\nexec "{sys.executable}" "{ROOT}/station/admin.py" "$@"\n',
                           "bash": INSTALLER.format(python=sys.executable, root=ROOT), "systemd-run": JOBS.format(python=sys.executable)}.items():
            (commands / name).write_text(text)
            (commands / name).chmod(0o755)
        if not new:
            assert self.admin(action="pin-first", pin=PIN)["ok"]
            self.settings("setup-done", "")
        if meshes:
            self.settings("binding.json", {"name": "Example computer", "since": "2026-12-01T12:00:00+00:00"})
            self.settings("ticker.json", {mesh: [f"{index}:{name}:openclaw" for index, name in CHANNELS[mesh]] for mesh in meshes})
        parts = ["day", "hour", "noise", "channel", "airtime"]
        self.settings("show.json", {"first": "numbers", "overview": [*parts, "message"], "channel": "", "map": True, "stations": True, "gps": True, "quiet": False, "look": "bright",
                                    "numbers": dict.fromkeys(("meshtastic", "meshcore", *direct), parts)})
        if direct or off:
            self.settings("sources.json", {mesh: {"mode": "direct", "host": "192.0.2.20", "port": 4403} if mesh in direct else {"mode": "gateway" if mesh in meshes else "off"} for mesh in STATIONS})
        if direct:
            self.connect_nodes()
        self.addon = self.etc / "addon"
        self.addon.mkdir()
        if cable:
            self.radios.append(LiveRadio(self.folder / "serial", RADIO))
        for number in range(1, 1 if cable else radio + 1):
            self.connect_radio(number)
        self.send()
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        self.address = f"http://127.0.0.1:{self.port}"
        self.start("station/server.py", "serve", "--settings", "--data", self.env["MESH_STATION_DATA"], "--addon-dir", self.addon, "--port", self.port)
        self.wait(lambda: self.read("/data.json"), "the server")
        self.thread = threading.Thread(target=self.keep_sending, daemon=True)
        self.thread.start()

    def command(self, name, script):
        """A command of the computer that says what the test needs."""
        file = self.folder / "commands" / name
        file.write_text(f"#!/bin/sh\n{script}\n")
        file.chmod(0o755)

    def settings(self, name, content):
        (self.etc / name).write_text(content if isinstance(content, str) else json.dumps(content))

    def start(self, program, *args, **more):
        self.programs.append(subprocess.Popen([sys.executable, str(ROOT / program), *map(str, args)], env={**self.env, **more}, stdout=self.log, stderr=self.log))

    def admin(self, **ask):
        done = subprocess.run([self.env["MESH_STATION_ADMIN"], "request"], input=json.dumps(ask), env=self.env, capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def read(self, path):
        with contextlib.suppress(OSError), urllib.request.urlopen(self.address + path, timeout=5) as answer:
            return json.load(answer)

    def wait(self, ready, what):
        end = time.monotonic() + 20
        while time.monotonic() < end:
            if found := ready():
                return found
            time.sleep(0.05)
        raise AssertionError(f"{what} does not start: {Path(self.log.name).read_text()[-2000:]}")

    def start_apps(self):
        """What systemd would do: the program gets the fingerprints of the keys and two folders."""
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        credentials = self.folder / "credentials"
        credentials.mkdir()
        (credentials / "keys").write_text((self.etc / "apps-keys.json").read_text())
        self.start("station/apps.py", CREDENTIALS_DIRECTORY=str(credentials), RUNTIME_DIRECTORY=str(self.folder / "apps"), MESH_STATION_APPS_PORT=str(port))
        self.wait(lambda: self.reached(port), "the program for the apps")
        return port

    @staticmethod
    def reached(port):
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=1):
            return True

    @staticmethod
    def ask_apps(port, key, tool):
        def send(method, params):
            request = urllib.request.Request(f"http://127.0.0.1:{port}/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(), {"Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(request, timeout=5) as answer:
                return json.load(answer)["result"]
        send("initialize", {"protocolVersion": "2025-11-25", "clientInfo": {"name": "click-test"}})
        time.sleep(0.5)  # it allows 30 questions in a minute
        return send("tools/call", {"name": tool, "arguments": {}})["content"][0]["text"]

    @property
    def radio(self):
        return self.radios[0]

    def connect_radio(self, number):
        """The first one has the folders without a number, as after the installation."""
        more, device = f"-{number}" if number > 1 else "", RADIO.replace("Radio", f"Radio{number}")
        run, album = self.folder / f"run{more}", self.folder / f"album{more}"
        page = self.etc / "addons" / f"radio{more}" if more else self.addon
        for place in (run, album, page):
            place.mkdir(parents=True, exist_ok=True)
        self.radios.append((LiveFoundry if self.foundry else LiveRadio)(self.folder / "serial", device))
        self.settings(f"radio{more}.json", {"device": device, "driver": "rfoundry1" if self.foundry else "ferrite1", "tune": True, "locator": "", "here": number == 1, "name": "Shack" if more else "Radio"})
        for name, target in {"addon.js": ROOT / "station/radio.js", "addon.json": run / "radio.json", "ask": run}.items():
            (page / name).symlink_to(target)
        self.start_radio(number)

    def start_radio(self, number=1):
        more = f"-{number}" if number > 1 else ""
        run = self.folder / f"run{more}"
        self.start(self.program / "radio.py", *([number] if more else []), RUNTIME_DIRECTORY=str(run), STATE_DIRECTORY=str(self.folder / f"album{more}"))
        self.wait(lambda: (run / "radio.json").exists() and json.loads((run / "radio.json").read_text())["complete"], "the radio")

    def connect_nodes(self):
        """What direct.py would write for its nodes. The settings are those of a station where everything is switched on."""
        self.settings("more-sources.json", {mesh: {"mode": "direct", "host": "192.0.2.21", "port": 4403} for mesh in self.direct if mesh not in STATIONS})
        chosen = {mesh: [f"{index}:{name}:private" for index, name in CHANNELS[mesh.partition("-")[0]]] for mesh in self.direct}
        told = json.loads((self.etc / "ticker.json").read_text()) if self.meshes else {}
        self.settings("ticker.json", {**told, **chosen})
        self.settings("reply.json", {"on": True, "pin": False, "quick": ["Yes", "No", "On my way", "Thank you"], "channels": chosen})
        self.settings("private.json", {"on": True, "hide": False, "reply": True, "first": True, "ask": False})
        self.settings("tools.json", {"on": True, "pin": False})

    def tell_nodes(self):
        now, networks = time.time(), []
        (self.folder / "data").mkdir(exist_ok=True)
        for mesh in self.direct:
            kind = mesh.partition("-")[0]
            about = {"name": "Example node", "model": "Example board", "firmware": "2.7.0", "uptimeS": 3 * DAY, "powerDbm": 14, "spreadingFactor": 8}
            networks.append({**self.network(kind), "id": mesh, "direct": True, "readAt": now, "node": about, "packets1h": 143, "ownPercent": 0.8, "warnings": None,
                             **({"packets": {"received": 1840, "sent": 96, "damaged": 74, "repeated": 61, "doubled": 310, "dropped": 0}} if kind == "meshtastic" else {})})
            stations = [[name, *rest] for name, *rest in (one[:6] for one in STATIONS[kind])]
            channels = [{"id": f"{index}:{name}:private", "name": name, "public": index == 0} for index, name in CHANNELS[kind]]
            messages = [{"id": f"{mesh}-{text}", "channel": f"{index}:{dict(CHANNELS[kind])[index]}:private", "channelName": dict(CHANNELS[kind])[index], "name": name, "text": text, "at": now - ago}
                        for ago, index, name, text in MESSAGES[kind]]
            people = [[f"p{n}", name, hops, now - age, n == 1, n == 2, n != 3] for n, (name, age, hops, *_) in enumerate(stations)]
            for name, content in {"stations": {"total": len(stations), "list": stations, "weather": [["Garden Weather", 420, 18.4, 61, 1016]]},
                                  "ticker": {"channels": channels, "messages": messages, "send": {"name": "Example node", "limit": 200}},
                                  "private": {"messages": [{"id": f"{mesh}-direct", "name": "Lake House", "text": "Are you coming to the lake?", "at": now - 900, "weak": False, "state": None}],
                                              "send": {"name": "Example node", "limit": 200}},
                                  "people": {"people": people},
                                  "tools": {"stations": [[f"p{n}", name, station, hops, now - age] for n, (name, age, hops, station, *_) in enumerate(stations)],
                                            "samples": {"p0": [[now - 60 * n, 6 - n % 4, -90 - n % 4] for n in range(20, 0, -1)]}, "asked": None}}.items():
                self.put(self.ticker / f"{name}-{mesh}.json", content)
        self.put(self.folder / "data" / "direct.json", {"version": 1, "networks": networks})

    def put(self, path, content):
        new = path.with_suffix(".new")
        new.write_text(json.dumps(content))
        new.replace(path)

    # What "OpenClaw" sends, over the same way as the real one: the program that its SSH key may start.

    def receive(self, **told):
        subprocess.run([sys.executable, str(ROOT / "station/server.py"), "receive", "--data", self.env["MESH_STATION_DATA"]], input=json.dumps({"version": 1, **told}).encode(),
                       env=self.env, stdout=self.log, stderr=self.log, check=True)

    def say(self, text, name="Sam"):
        self.extra.append((time.time(), 1, name, text))
        self.send_messages()

    def send_messages(self):
        now = time.time()
        told = {}
        for mesh in self.meshes:
            messages = [(now - ago, *rest) for ago, *rest in MESSAGES[mesh]] + (self.extra if mesh == "meshtastic" else [])
            told[mesh] = {"channels": [{"index": index, "name": name} for index, name in CHANNELS[mesh]],
                          "messages": [{"id": f"{mesh}-{text}", "channel": channel, "name": name, "text": text, "at": at} for at, channel, name, text in messages]}
        self.receive(messages=told)

    def network(self, mesh):
        now = time.time()
        iso = lambda at: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))  # noqa: E731
        stations = STATIONS[mesh]
        rows = lambda many, step: [[iso((now // step - left) * step), -112 + left % 5, 3 + left % 4, 1.5 + left % 3] for left in reversed(range(many))]  # noqa: E731
        noise = {"kind": "noise", "node": False, "since": iso(now - 3 * HOUR), "limit": -105, "text": "Noise is higher than usual"}
        return {"id": mesh, "label": {"meshtastic": "Meshtastic", "meshcore": "MeshCore"}[mesh], "heard1h": sum(s[1] < HOUR for s in stations), "heard24h": len(stations), "noiseDbm": -98 - self.count % 5,
                "channelPercent": round(3 + self.count % 7 / 10, 1), "botPercent": 0.2, "botLimitPercent": 9, "battery": {"usb": True}, "link": {"connected": True, "since": iso(now - DAY)},
                "latest": [{"name": name, "ageS": age, "hops": hops, "snr": snr} for name, age, hops, _, snr, *_ in stations[:5]], "history": {"hours": rows(24, HOUR), "days": rows(30, DAY)},
                "kinds": {"sinceS": DAY, "counts": {"position": 120, "name": 96, "text": 22 + self.count}},
                "warnings": {"enabled": True, "checks": {}, "checkedAt": iso(now), "nodes": [], "open": [noise] if mesh == "meshcore" else [], "past": []}}

    def send(self):
        self.count += 1
        if self.direct:
            self.tell_nodes()
        if not self.meshes:
            return
        self.receive(networks=[self.network(mesh) for mesh in self.meshes])
        if self.count % 60 == 1:
            self.send_messages()
            self.receive(maps={mesh: {"centre": "own", "first": [0, 0], "total": len(STATIONS[mesh]),
                                      "stations": [[name, east, north, age, hops, 0] for name, age, hops, *_, east, north in STATIONS[mesh]]} for mesh in self.meshes})
            self.receive(stations={mesh: {"total": len(STATIONS[mesh]), "list": [list(one[:6]) for one in STATIONS[mesh]]} for mesh in self.meshes})
            self.receive(gps={mesh: GPS[mesh] for mesh in self.meshes})

    def keep_sending(self):
        while self.running:
            time.sleep(1)
            began = time.monotonic()
            self.put(self.folder / "round.json", self.count)  # also where nothing is sent
            self.send()
            if (took := time.monotonic() - began) > 3:
                self.stood_still.append(f"{time.strftime('%H:%M:%S')} {self.folder.name}: {took:.1f} s")

    def close(self):
        self.running = False
        self.thread.join()
        for program in reversed(self.programs):
            program.terminate()
            program.wait(10)
        for radio in self.radios:
            radio.close()
        self.log.close()
