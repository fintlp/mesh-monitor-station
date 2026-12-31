#!/usr/bin/env python3
"""Mesh monitor station: the settings behind the cog wheel.

Runs as root on the display computer, started by server.py through one
sudo rule. Every action needs the PIN, and this script checks it itself, so the
web page and the server cannot do anything without it. The exceptions
stand before check_pin() in request(), each with its reason. "pin-first" is one
of them: it sets the first PIN while there is none.

  sudo mesh-station-admin set-pin     change the PIN (6 to 12 digits)
  sudo mesh-station-admin rollback    go back to the version before the last update
  sudo mesh-station-admin security-check    look for weak settings on this computer
  sudo mesh-station-admin ssh-keys-only     switch password login over SSH off
  sudo mesh-station-admin turn-display      turn the picture upside down, or back
  sudo mesh-station-admin flash-node  let the station back up or flash a node on USB
  sudo mesh-station-admin flash-forget NAME    take a node off that list

For Raspberry Pi OS (NetworkManager, apt, systemd).
"""
import contextlib
import fcntl
import getpass
import hashlib
import hmac
import functools
import ipaddress
import importlib.util
import json
import os
import pwd
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ETC = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station"))
OPT = Path(os.environ.get("MESH_STATION_OPT", "/opt/mesh-station"))
STATE = Path(os.environ.get("MESH_STATION_STATE", "/var/lib/mesh-station-admin"))
NM_DIR = Path(os.environ.get("MESH_STATION_NM", "/etc/NetworkManager/system-connections"))
DATA = Path(os.environ.get("MESH_STATION_DATA", "/var/lib/mesh-station/data.json"))
TICKER = Path(os.environ.get("MESH_STATION_TICKER", "/run/mesh-station-direct"))
FLASH = Path(os.environ.get("MESH_STATION_FLASH", "/var/lib/mesh-flash"))
DIRECT_SERVICES = ["mesh-station-direct.service"]
CERTIFICATE = "mesh-station-certificate"  # a service and a timer, only once there is a name
APPS_SERVICE = "mesh-station-apps.service"  # runs only while AI apps are switched on
SERVICES = ["mesh-station-server.service", "mesh-station-kiosk.service"]
JOB = "mesh-station-job"
# What the running job does. The display reads it without the PIN. In /run, so it is gone after a restart.
APPS_RUN = Path(os.environ.get("MESH_STATION_APPS", "/run/mesh-station-apps"))  # apps.py writes there when a key was used
APPS_CERTIFICATE = Path(os.environ.get("MESH_STATION_CERTIFICATE", "/var/lib/private/mesh-station-certificate"))  # certificate.py writes there
PROGRESS = Path(os.environ.get("MESH_STATION_PROGRESS", "/run/mesh-station-job.json"))
UPDATE_TIMER = "mesh-station-update.timer"
SSHD_DIR = Path(os.environ.get("MESH_STATION_SSHD", "/etc/ssh/sshd_config.d"))
TIMESYNC = Path(os.environ.get("MESH_STATION_TIMESYNC", "/etc/systemd/timesyncd.conf.d/mesh-station.conf"))
ZONES = re.compile(r"(Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific)/[A-Za-z0-9_+/-]{1,60}|UTC")
NIGHT = Path(os.environ.get("MESH_STATION_NIGHT", "/etc/systemd/system/mesh-station-brightness.timer.d/night.conf"))
BACKLIGHT = Path(os.environ.get("MESH_STATION_BACKLIGHT", "/sys/class/backlight"))
BIND_JOB = "mesh-station-bind"
FLASH_JOB = "mesh-station-flash"
DIM_JOB = "mesh-station-dim"
WAKE_S = 30
BIND_PORT = int(os.environ.get("MESH_STATION_BIND_PORT", "8138"))
BIND_S = 5 * 60
APPS_PORT = 8139
APPS_MOST = 8
APPS_NAME = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
MEMORY = Path(os.environ.get("MESH_STATION_MEMORY", "/proc/meminfo"))
SERIAL = Path(os.environ.get("MESH_STATION_SERIAL", "/dev/serial/by-id"))
BIND_TRIES = 3
STICK = os.environ.get("MESH_STATION_STICK")  # a folder in the place of a USB stick, for the tests. sudo lets nobody set it
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0 O 1 I L
HOST_NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
HOST_KEY = Path(os.environ.get("MESH_STATION_HOST_KEY", "/etc/ssh/ssh_host_ed25519_key.pub"))
# The only place updates come from. Not a setting, so that nothing on the station can point it elsewhere.
SOURCE = ("fintlp/mesh-monitor-station", "station")
# The maintainer's public key. Every update must be signed with it, see scripts/sign-release.sh.
SIGNERS = Path(__file__).resolve().with_name("release-signers")
MESHES = ("meshtastic", "meshcore")
MOST_RADIOS = 3  # as in radio-install.sh
MOST_SOURCES = 6  # nodes, radios and sticks together
FREE_MB = 150  # of memory, for one more node
OVERVIEW = ("day", "hour", "noise", "channel", "airtime", "battery", "message")  # what a card on the overview can show
MAX_TRIES = 5
REPLY_S = 15  # to wait for the node. direct.py ignores a reply that is older than 20 seconds
MAX_CHANNELS = 8  # through OpenClaw, mesh-station.py sends no more
LOCKED_S = 5 * 60
TAG = re.compile(r"v(20\d\d)\.(\d{1,2})\.(\d{1,4})")
FILE_NAME = re.compile(r"[a-z0-9][a-z0-9.-]{0,60}")
# The installer and the system files. Their list is one of the signed files of the station, so the signature covers them, too.
SETUP_LIST = "setup-files.txt"
SETUP_NAME = re.compile(r"(system/)?[a-z0-9][a-z0-9.-]{0,60}")


class Problem(Exception):
    """Shown on the panel."""


class Unsure(Problem):
    """Nobody knows whether the node has got it."""


def config():
    try:
        return json.loads((ETC / "config.json").read_text())
    except FileNotFoundError:
        return {}


def run(*cmd, timeout=60, check=True):
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    if check and done.returncode != 0:
        raise Problem((done.stderr or done.stdout).strip().splitlines()[-1][:160] if (done.stderr or done.stdout).strip() else f"{cmd[0]} failed")
    return done.stdout


def save(path, text, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}")
    with os.fdopen(os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode), "w") as out:
        out.write(text)
    os.replace(temp, path)


# ---- PIN ---------------------------------------------------------------

def pin_hash(pin, salt):
    return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def save_pin(pin):
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{6,12}", pin):
        raise Problem("The PIN needs 6 to 12 digits")
    salt = os.urandom(16)
    save(ETC / "pin.json", json.dumps({"salt": salt.hex(), "hash": pin_hash(pin, salt)}))
    (STATE / "tries.json").unlink(missing_ok=True)


def set_pin():
    pin = getpass.getpass("New PIN (6 to 12 digits): ")
    if getpass.getpass("Again: ") != pin:
        sys.exit("The two entries differ.")
    try:
        save_pin(pin)
    except Problem as error:
        sys.exit(str(error))
    print("PIN saved.")


def first_pin(pin):
    """Needs no PIN, and works only as long as there is none. The page is not reachable from the network."""
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(STATE / "pin.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (ETC / "pin.json").exists():
            raise Problem("There is a PIN already")
        save_pin(pin)
    return {"message": ""}


def check_pin(pin):
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(STATE / "pin.lock", "w") as lock:  # parallel guesses count one by one
        fcntl.flock(lock, fcntl.LOCK_EX)
        tries_file = STATE / "tries.json"
        try:
            tries = json.loads(tries_file.read_text())
        except (OSError, ValueError):
            tries = {"count": 0, "at": 0}
        if tries["count"] >= MAX_TRIES:
            wait = LOCKED_S - abs(time.time() - tries["at"])
            if wait > 0:
                raise Problem(f"Too many wrong PINs. Try again in {int(wait // 60) + 1} min.")
            tries["count"] = 0
        try:
            stored = json.loads((ETC / "pin.json").read_text())
        except FileNotFoundError:
            raise Problem("No PIN yet. Choose one on the display.") from None
        # Count first, so that a killed check still counts.
        save(tries_file, json.dumps({"count": tries["count"] + 1, "at": time.time()}))
        good = isinstance(pin, str) and len(pin) <= 12 and hmac.compare_digest(
            pin_hash(pin, bytes.fromhex(stored["salt"])), stored["hash"])
        if not good:
            raise Problem("Wrong PIN")
        tries_file.unlink(missing_ok=True)


# ---- one thing at a time -------------------------------------------------

@contextlib.contextmanager
def exclusive():
    """Our own lock, plus the lock of another job on this computer if the config names one."""
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    handles = []
    try:
        for path in [STATE / "job.lock", config().get("lockFile")]:
            if not path or not Path(path).parent.is_dir():
                continue
            handle = open(path, "a")
            handles.append(handle)
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Problem("Another job is running. Try again when it is done.") from None
        yield
    finally:
        for handle in handles:
            handle.close()


# ---- WiFi ------------------------------------------------------------------

def split_terse(line):
    """nmcli -t escapes ':' and backslash."""
    parts, part, escaped = [], "", False
    for char in line:
        if escaped:
            part, escaped = part + char, False
        elif char == "\\":
            escaped = True
        elif char == ":":
            parts, part = [*parts, part], ""
        else:
            part += char
    return [*parts, part]


def saved_wifi():
    """The networks this computer knows, as (id of the profile, name of the network)."""
    found = []
    for line in run("nmcli", "-t", "-f", "UUID,TYPE", "connection").splitlines():
        uid, kind = (split_terse(line) + [""])[:2]
        if kind == "802-11-wireless":
            ssid = run("nmcli", "-g", "802-11-wireless.ssid", "-e", "no", "connection", "show", "uuid", uid, check=False)
            found.append((uid, ssid.removesuffix("\n")))
    return found


def wifi_list():
    best = {}
    known = {ssid for _, ssid in saved_wifi()}
    for line in run("nmcli", "-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID", "device", "wifi", "list", "--rescan", "yes").splitlines():
        parts = split_terse(line)
        if len(parts) < 4 or not parts[3]:
            continue
        ssid = ":".join(parts[3:])
        entry = {"ssid": ssid, "signal": int(parts[1] or 0), "secure": parts[2] not in ("", "--"), "active": parts[0] == "*", "known": ssid in known}
        if ssid not in best or entry["active"] or (entry["signal"] > best[ssid]["signal"] and not best[ssid]["active"]):
            best[ssid] = entry
    return {"networks": sorted(best.values(), key=lambda n: (not n["active"], -n["signal"]))[:20]}


def wifi_device():
    for line in run("nmcli", "-t", "-f", "DEVICE,TYPE,CONNECTION", "device").splitlines():
        parts = split_terse(line)
        if len(parts) >= 3 and parts[1] == "wifi":
            return parts[0], parts[2]
    raise Problem("No WiFi adapter found")


def wifi_name():
    try:
        name = wifi_device()[1]
    except Problem:  # a station on a network cable
        return ""
    # The profile has a name of its own when the network was chosen at the display.
    ssid = run("nmcli", "-g", "802-11-wireless.ssid", "-e", "no", "connection", "show", "id", name, check=False).removesuffix("\n") if name else ""
    return ssid or name


def keyfile_text(name, uid, ssid, password):
    ssid_bytes = "".join(f"{b};" for b in ssid.encode())
    lines = ["[connection]", f"id={name}", f"uuid={uid}", "type=wifi", "autoconnect-priority=10", "",
             "[wifi]", "mode=infrastructure", f"ssid={ssid_bytes}", ""]
    if password:
        escaped = password.replace("\\", "\\\\")
        if escaped.startswith(" "):
            escaped = "\\s" + escaped[1:]
        lines += ["[wifi-security]", "key-mgmt=wpa-psk", f"psk={escaped}", ""]
    return "\n".join([*lines, "[ipv4]", "method=auto", "", "[ipv6]", "method=auto", ""])


def wifi_join(ssid):
    """Use a network again that this computer knows, with the password it has."""
    uid = next((uid for uid, name in saved_wifi() if name == ssid), None)
    if not uid:
        raise Problem("This network is not known yet. Enter its password.")
    _, old = wifi_device()
    try:
        run("nmcli", "-w", "45", "connection", "up", "uuid", uid, timeout=60)
    except (Problem, subprocess.TimeoutExpired):
        if old:
            run("nmcli", "-w", "45", "connection", "up", "id", old, timeout=60, check=False)
        raise Problem("Could not connect with the saved password. Enter it again.") from None
    return {"message": f"Connected to {ssid}"}


def wifi_again():
    """server.py asks for this without the PIN when the WiFi is gone. It only tries the networks that are saved here.

    When a router refuses the login once, NetworkManager takes the saved password for wrong, waits
    for somebody to enter a new one and never tries again by itself.
    """
    if wifi_device()[1]:
        return {"message": "The WiFi is in use or about to connect"}
    # The system log is in memory only and gone after a restart, so the reason is kept here. For root only: it names networks.
    with contextlib.suppress(OSError, Problem, subprocess.TimeoutExpired):
        save(STATE / "wifi-lost.log", run("journalctl", "-b", "-n", "150", "--no-pager", "-u", "NetworkManager", "-u", "wpa_supplicant", timeout=20))
    for uid, ssid in saved_wifi():
        with contextlib.suppress(Problem, subprocess.TimeoutExpired):
            run("nmcli", "-w", "25", "connection", "up", "uuid", uid, timeout=40)
            return {"message": f"Connected to {ssid}"}
    raise Problem("No known network answers")


def wifi_set(ssid, password):
    if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32:
        raise Problem("The network name is not valid")
    if not isinstance(password, str) or (password and not re.fullmatch(r"[ -~]{8,63}", password)):
        raise Problem("The password needs 8 to 63 characters")
    _, old = wifi_device()
    uid = str(uuid.uuid4())
    name = f"panel-{uid[:8]}"
    path = NM_DIR / f"{name}.nmconnection"
    # A file, not a command line, so that the password never shows in the process list.
    save(path, keyfile_text(name, uid, ssid, password))
    try:
        run("nmcli", "connection", "load", str(path))
        run("nmcli", "-w", "45", "connection", "up", "uuid", uid, timeout=60)
    except (Problem, subprocess.TimeoutExpired):
        run("nmcli", "connection", "delete", "uuid", uid, check=False)
        path.unlink(missing_ok=True)
        if old:
            run("nmcli", "-w", "45", "connection", "up", "id", old, timeout=60, check=False)
        raise Problem("Could not connect. The old network is in use again.") from None
    # Profiles made here earlier are replaced. The one from the first setup stays as a fallback.
    for other in NM_DIR.glob("panel-*.nmconnection"):
        if other != path and re.fullmatch(r"panel-[0-9a-f]{8}", other.stem):
            run("nmcli", "connection", "delete", "id", other.stem, check=False)
            other.unlink(missing_ok=True)
    return {"message": f"Connected to {ssid}"}


# ---- the address of this station ----------------------------------------------

IPV4 = ("ipv4.method", "ipv4.addresses", "ipv4.gateway", "ipv4.dns")


KINDS = {"ethernet": "wired", "wifi": "wifi"}


def devices():
    """{"wired": (device, profile), "wifi": ...}. The profile is empty when it is not connected."""
    found = {}
    for line in run("nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CON-UUID", "device").splitlines():
        device, kind, state, uid = (split_terse(line) + [""] * 4)[:4]
        if kind in KINDS and state != "unmanaged" and not found.get(KINDS[kind], ("", ""))[1]:
            found[KINDS[kind]] = (device, uid)
    return found


def used_device():
    """What this computer sends with. Without other settings, Linux prefers the cable."""
    best = []
    for line in run("ip", "-4", "route", "show", "default", check=False).splitlines():
        words = line.split()
        if "dev" in words[:-1]:
            metric = words[words.index("metric") + 1] if "metric" in words[:-1] else "0"
            best.append((int(metric) if metric.isdigit() else 0, words[words.index("dev") + 1]))
    return min(best)[1] if best else None


def values(text):
    return [part.strip() for part in text.replace("|", ",").split(",") if part.strip()]


def address(device, uid):
    """How a connection got its address, and what it uses now."""
    now = (run("nmcli", "-e", "no", "-g", "IP4.ADDRESS,IP4.GATEWAY,IP4.DNS", "device", "show", device).split("\n") + ["", "", ""])[:3]
    manual = run("nmcli", "-g", "ipv4.method", "connection", "show", "uuid", uid).strip() == "manual"
    own = values(now[0])
    net = ipaddress.IPv4Interface(own[0]) if own else None
    return {"manual": manual, "ip": str(net.ip) if net else "", "mask": str(net.netmask) if net else "", "router": now[1].strip(), "dns": (values(now[2]) or [""])[0]}


def connections():
    """The cable and the WiFi of this computer, as far as it has them."""
    try:
        used = used_device()
        return {kind: {"on": bool(uid), "used": bool(uid) and device == used, **(address(device, uid) if uid else {})} for kind, (device, uid) in devices().items()}
    except (Problem, ValueError, OSError, subprocess.TimeoutExpired):
        return {}


def router_answers(device, router):
    """Some routers do not answer a ping, but every one must tell its hardware address."""
    run("ip", "neigh", "flush", "to", router, "dev", device, check=False)
    for _ in range(3):
        run("ping", "-c", "1", "-W", "2", "-I", device, router, check=False, timeout=10)
        if "lladdr" in run("ip", "-4", "neigh", "show", "to", router, "dev", device, check=False):
            return True
    return False


def one_ip(text, what):
    try:
        return ipaddress.IPv4Address(text if isinstance(text, str) else "")
    except ValueError:
        raise Problem(f"{what} is not valid") from None


def address_set(kind, manual, ip="", mask="", router="", dns=""):
    """Changes the profile that the cable or the WiFi uses now. When the router does not answer afterwards, the old settings come back."""
    if not isinstance(manual, bool) or kind not in KINDS.values():
        raise Problem("Bad request")
    new = ["ipv4.method", "auto", "ipv4.addresses", "", "ipv4.gateway", "", "ipv4.dns", ""]
    if manual:
        ip, router, dns = one_ip(ip, "The address"), one_ip(router, "The address of the router"), one_ip(dns, "The name server")
        try:
            net = ipaddress.IPv4Network(f"{ip}/{one_ip(mask, 'The network mask')}", strict=False)
        except ValueError:
            raise Problem("The network mask is not valid") from None
        if not 8 <= net.prefixlen <= 30:
            raise Problem("The network mask is not valid")
        if ip in (net.network_address, net.broadcast_address) or ip.is_loopback or ip.is_multicast:
            raise Problem("The address is not valid")
        if router not in net or router in (ip, net.network_address, net.broadcast_address):
            raise Problem("The router must be in the same network as the address")
        # With this waiting time, the system refuses an address that another device already uses.
        new = ["ipv4.addresses", f"{ip}/{net.prefixlen}", "ipv4.gateway", str(router), "ipv4.dns", str(dns), "ipv4.method", "manual", "ipv4.dad-timeout", "2000"]
    device, uid = devices().get(kind, ("", ""))
    if not uid:
        raise Problem("Connect to a network first")
    before = [(name, ",".join(values(run("nmcli", "-e", "no", "-g", name, "connection", "show", "uuid", uid)))) for name in IPV4]
    old = [part for name, value in before[1:] + before[:1] for part in (name, value)]
    try:
        run("nmcli", "connection", "modify", "uuid", uid, *new)
        run("nmcli", "-w", "45", "connection", "up", "uuid", uid, timeout=60)
        if manual and not router_answers(device, str(router)):
            raise Problem("no answer")
    except (Problem, OSError, subprocess.TimeoutExpired):
        run("nmcli", "connection", "modify", "uuid", uid, *old, check=False)
        run("nmcli", "-w", "45", "connection", "up", "uuid", uid, timeout=60, check=False)
        raise Problem("That did not work, so the old settings are back. The address may be in use, or the router did not answer.") from None
    return {"message": f"The address is {ip} now" if manual else "The router gives the address now"}


# ---- binding to a gateway ---------------------------------------------------
#
# The display shows a code that is valid once and for five minutes. Whoever
# types it on the gateway machine proves with it that both keys are genuine:
#
#   gateway -> station   {key, nonce, name, proof}    proof = HMAC(code, "gateway", key, nonce, name)
#   station -> gateway   {hostKey, proof}             proof = HMAC(code, "station", hostKey, key, nonce)
#
# The code has 59 random bits, so recording the exchange does not help to guess
# it. The key that is stored can hand over panel data and nothing else (sshd
# forces the command, see install.sh).

def bind_proof(code, *parts):
    clean = re.sub(r"[^A-Z0-9]", "", code.upper()).encode()
    secret = hashlib.pbkdf2_hmac("sha256", clean, b"mesh-monitor-station bind 1", 200_000)
    return hmac.new(secret, json.dumps(parts).encode(), hashlib.sha256).hexdigest()


def new_code(groups=3):
    letters = "".join(secrets.choice(CODE_LETTERS) for _ in range(4 * groups))
    return "-".join(letters[i:i + 4] for i in range(0, 4 * groups, 4))


def is_public_key(text):
    return isinstance(text, str) and re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]{68}", text) is not None


def bind_state():
    """Who is bound, and whether a code is waiting."""
    try:
        bound = json.loads((ETC / "binding.json").read_text())
    except (OSError, ValueError):
        bound = None
    try:
        waiting = json.loads((STATE / "bind.json").read_text())
        left = int(waiting["until"] - time.time())
    except (OSError, ValueError, KeyError):
        left = 0
    return {"bound": bound, "waitingS": max(0, min(BIND_S, left)), "port": BIND_PORT}


def bind_start():
    code = new_code()
    save(STATE / "bind.json", json.dumps({"code": code, "until": time.time() + BIND_S}))
    run("systemctl", "stop", BIND_JOB, check=False)  # a new code ends the old one
    run("systemd-run", f"--unit={BIND_JOB}", "--collect", f"--property=RuntimeMaxSec={BIND_S + 10}",
        "--property=NoNewPrivileges=yes", "--property=ProtectSystem=strict", "--property=ProtectHome=yes", "--property=PrivateTmp=yes",
        "--property=CapabilityBoundingSet=", f"--property=ReadWritePaths={ETC} {STATE}",
        "/usr/bin/python3", "-I", str(Path(__file__).resolve()), "bind-listen")
    return {"code": code, "message": ""}


def bind_stop():
    (STATE / "bind.json").unlink(missing_ok=True)
    run("systemctl", "stop", BIND_JOB, check=False)
    return {"message": ""}


def bind_answer(raw, code):
    """The answer for a gateway that knows the code, or None."""
    try:
        ask = json.loads(raw)
        key, nonce, proof, name = ask["key"], ask["nonce"], ask["proof"], ask.get("name", "")
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if not is_public_key(key) or not all(isinstance(x, str) for x in (nonce, proof, name)):
        return None
    if not hmac.compare_digest(bind_proof(code, "gateway", key, nonce, name).encode(), proof.encode()):
        return None
    name = re.sub(r"[^A-Za-z0-9 ._-]", "", name)[:30] or "gateway"
    host_key = " ".join(HOST_KEY.read_text().split()[:2])
    save(ETC / "authorized_keys", f"restrict {key}\n", 0o644)
    save(ETC / "binding.json", json.dumps({"name": name, "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}), 0o644)
    return {"hostKey": host_key, "proof": bind_proof(code, "station", host_key, key, nonce)}


def bind_listen():
    waiting = json.loads((STATE / "bind.json").read_text())
    tries = 0
    try:
        with socket.create_server(("", BIND_PORT)) as server:
            while tries < BIND_TRIES and time.time() < waiting["until"]:
                server.settimeout(max(0.1, waiting["until"] - time.time()))
                try:
                    peer, _ = server.accept()
                except TimeoutError:
                    break
                with peer, contextlib.suppress(OSError):
                    peer.settimeout(5)
                    raw = peer.makefile("rb").readline(2048)
                    if not raw:
                        continue  # a port scan is not a try
                    answer = bind_answer(raw, waiting["code"])
                    peer.sendall(json.dumps(answer or {"error": "wrong code"}).encode() + b"\n")
                    if answer:
                        break
                    tries += 1
    finally:
        (STATE / "bind.json").unlink(missing_ok=True)


def unbind():
    for name in ("authorized_keys", "binding.json"):
        (ETC / name).unlink(missing_ok=True)
    for mesh, source in sources().items():
        (TICKER / f"gateway-{mesh}.json").unlink(missing_ok=True)
        if source["mode"] == "gateway":
            ticker_forget(mesh)
    for name in ("map-gateway.json", "stations-gateway.json", "gps-gateway.json"):
        (TICKER / name).unlink(missing_ok=True)
    for name in ("streets.json", "satellite.json"):
        DATA.with_name(name).unlink(missing_ok=True)
    DATA.unlink(missing_ok=True)  # so that a mesh can be read directly from now on
    return {"message": "The gateway can no longer send data"}


# ---- where the numbers come from ----------------------------------------------

@functools.lru_cache
def nodes():
    return sibling("nodes")


def sources():
    """Per node: through the gateway (default for the first one of a mesh), from the node over the network or USB, or off."""
    stored = nodes().stored(ETC / "sources.json")
    return {mesh: {"mode": "gateway", "host": "", "port": nodes().PORTS[nodes().kind(mesh)], **stored.get(mesh, {})} for mesh in sorted({*MESHES, *stored}, key=nodes().order)}


def save_sources(stored):
    """The first nodes and the others have a file each, see nodes.py."""
    save(ETC / "sources.json", json.dumps({mesh: s for mesh, s in stored.items() if nodes().first(mesh)}), 0o644)
    more = {mesh: s for mesh, s in stored.items() if not nodes().first(mesh)}
    if more or (ETC / nodes().MORE).exists():
        save(ETC / nodes().MORE, json.dumps(more), 0o644)


def called(mesh):
    return nodes().label(mesh, sources().get(mesh))


def usb_list():
    """Serial devices by a name that stays the same, so that a node keeps its place when cables are moved. Without a serial number it is the socket, see usb.py."""
    usb = sibling("usb")
    usb.SERIAL = SERIAL
    used = {mesh: s.get("device") for mesh, s in sources().items() if s["mode"] == "usb"}
    radios = [one.get("device") for one in radio_settings()]
    found = []
    for device in usb.devices()[:10]:
        socket = re.search(r"usb-[0-9]+:([0-9.]+):", device.id) if device.id != device.name else None
        found.append({"id": device.id, "usedBy": next((who for who, stored in used.items() if usb.means(stored, device)), "radio" if any(usb.means(one, device) for one in radios) else None),
                      **({"name": device.name, "socket": socket[1] if socket else ""} if device.id != device.name else {})})
    return {"devices": found}


def right_host(host):
    if not isinstance(host, str) or not HOST_NAME.fullmatch(host):
        raise Problem("The address is not valid")
    if re.fullmatch(r"[0-9.]+", host):
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            raise Problem("The IP address is not valid") from None


def source_entry(mesh, mode, host="", port=None, device=None):
    """The settings of one node, checked. A node serves one connection, so no two of them may lead to the same one."""
    if mode not in (("gateway", "direct", "usb", "off") if nodes().first(mesh) else nodes().READ_HERE):
        raise Problem("Bad request")
    entry = {"mode": mode}
    if mode == "direct":
        right_host(host)
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise Problem("The port must be between 1 and 65535")
        other = next((one for one, s in sources().items() if one != mesh and s["mode"] == "direct" and (s["host"].lower(), s["port"]) == (host.lower(), port)), None)
        if other:
            raise Problem(f"{called(other)} has this address")
        entry.update(host=host, port=port)
    if mode == "usb":
        found = {d["id"]: d["usedBy"] for d in usb_list()["devices"]}
        if device not in found:
            raise Problem("This USB device is not connected")
        if found[device] not in (None, mesh):
            raise Problem("The radio uses this USB device" if found[device] == "radio" else f"{called(found[device])} uses this USB device")
        entry["device"] = device
    if mode in nodes().READ_HERE and mesh in gateway_meshes():
        raise Problem("OpenClaw uses this mesh. A node serves one connection, so read it through OpenClaw. For a node of its own, ask your agent to leave this mesh out first.")
    return entry


def source_change(mesh, entry):
    """Another node: what was switched on for the one before does not count for it. entry: None takes the node away."""
    asked = bool(entry) and (private()["on"] or tools()["on"])
    ticker_forget(mesh)  # another node has other channels
    reply_forget(mesh, bool(entry))
    stored = {name: s for name, s in {**sources(), mesh: entry}.items() if s}
    save_sources(stored)
    if not any(s["mode"] in nodes().READ_HERE for s in stored.values()) and not radio_on_map():  # nobody could see or delete them any more
        own_map("forget-streets")
        own_map("forget-place")
    run("systemctl", "restart", *DIRECT_SERVICES)
    return "Saved. Direct messages and requests on the air are off again." if asked else "Saved"


def source_set(mesh, mode, host="", port=None, device=None):
    now = sources().get(mesh) if nodes().right(mesh) else None
    if not now:
        raise Problem("Bad request")
    entry = source_entry(mesh, mode, host, port, device)
    return {"message": source_change(mesh, {**entry, **({"name": now["name"]} if now.get("name") and mode != "off" else {})})}


def room_for_one_more(free):
    """Nodes, radios and sticks share the line at the top and the memory. `free`: there is a number left for it."""
    bound = (ETC / "binding.json").exists()
    count = sum(s["mode"] in nodes().READ_HERE or s["mode"] == "gateway" and bound for s in sources().values()) + len(radio_settings()) + (ETC / "sdr.json").exists()
    if not free or count >= MOST_SOURCES:
        raise Problem(f"At most {MOST_SOURCES} nodes, radios and sticks at one station")
    if (memory := memory_free()) is not None and memory < FREE_MB:
        raise Problem(f"This computer has only {memory} MB of memory left, too little for one more")


def source_add(mesh, mode, host="", port=None, device=None):
    """One more node of a mesh. The first one has priority, because only that one can come through OpenClaw."""
    if mesh not in MESHES:
        raise Problem("Bad request")
    now = sources()
    free = [mesh] if now[mesh]["mode"] == "off" else [one for one in (f"{mesh}-{n}" for n in range(2, nodes().EACH + 1)) if one not in now]
    room_for_one_more(bool(free))
    return {"message": source_change(free[0], source_entry(free[0], mode, host, port, device)), "mesh": free[0]}


def source_remove(mesh):
    """Takes away one more node, with its history: the next one that gets this id is another node."""
    if not nodes().right(mesh) or nodes().first(mesh) or mesh not in sources():
        raise Problem("Bad request")
    numbers = show()
    message = source_change(mesh, None)
    if mesh in numbers["numbers"]:
        save(ETC / "show.json", json.dumps({**numbers, "numbers": {one: parts for one, parts in numbers["numbers"].items() if one != mesh}}), 0o644)
    DATA.with_name(f"history-{mesh}.jsonl").unlink(missing_ok=True)
    return {"message": message.replace("Saved", "Removed")}


def source_name(mesh, name):
    """What the display calls a node. An empty name brings back the usual one."""
    if not nodes().right(mesh) or mesh not in sources() or not isinstance(name, str) or len(name) > 60:
        raise Problem("Bad request")
    name = sibling("plain").plain(name)
    if len(name) > nodes().NAME:
        raise Problem(f"At most {nodes().NAME} signs")
    stored = sources()
    stored[mesh] = {k: v for k, v in stored[mesh].items() if k != "name"} | ({"name": name} if name else {})
    wanted = nodes().label(mesh, stored[mesh]).casefold()
    if any(nodes().label(one, s).casefold() == wanted for one, s in stored.items() if one != mesh):
        raise Problem("Another node has this name")
    save_sources(stored)
    return {"message": "Saved"}


def memory_free():
    """In MB, or None where the system does not say it."""
    try:
        return int(re.search(r"^MemAvailable:\s+(\d+) kB", MEMORY.read_text(), re.M)[1]) // 1024
    except (OSError, TypeError):
        return None


def known_node(mesh):
    return isinstance(mesh, str) and mesh in sources()


def ticker_choice():
    """Per mesh the ids of the channels whose messages the display shows."""
    try:
        stored = json.loads((ETC / "ticker.json").read_text())
        return {mesh: [c for c in stored.get(mesh, []) if isinstance(c, str)] for mesh in sources()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {mesh: [] for mesh in sources()}


def ticker_channels(mesh):
    """What the node told direct.py, or what the owner allowed on the gateway. None: nothing yet. OpenClaw does not say which channels are public."""
    file = "gateway" if sources()[mesh]["mode"] == "gateway" else "ticker"
    try:
        told = json.loads((TICKER / f"{file}-{mesh}.json").read_text())["channels"]
        return [{"id": str(c["id"]), "name": str(c["name"]), "public": c.get("public") is not False} for c in told]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def ticker_info():
    chosen = ticker_choice()
    return {mesh: None if (found := ticker_channels(mesh)) is None else [{**c, "on": c["id"] in chosen[mesh]} for c in found]
            for mesh, source in sources().items() if source["mode"] != "off"}


def through_openclaw():
    """Per mesh that comes through OpenClaw: may the channels be chosen here, and does the plugin store messages at all?"""
    out = {}
    for mesh, source in sources().items():
        if source["mode"] == "gateway":
            try:
                told = json.loads((TICKER / f"gateway-{mesh}.json").read_text())
                out[mesh] = {"choose": told.get("choose") is True, "stored": told.get("stored") is not False}
            except (OSError, ValueError, AttributeError):
                out[mesh] = {"choose": False, "stored": True}
    return out


def ticker_set(mesh, channel, on):
    if not known_node(mesh) or not isinstance(channel, str) or not isinstance(on, bool):
        raise Problem("Bad request")
    known = {c["id"] for c in ticker_channels(mesh) or []}
    if on and channel not in known:
        raise Problem("The node does not have this channel")
    chosen = ticker_choice()
    if on and channel.endswith(":openclaw") and sum(c.endswith(":openclaw") for ids in chosen.values() for c in ids if c != channel) >= MAX_CHANNELS:
        raise Problem(f"At most {MAX_CHANNELS} channels through OpenClaw. Switch one off first.")
    chosen[mesh] = sorted({c for c in chosen[mesh] if c in known and c != channel} | ({channel} if on else set()))
    save(ETC / "ticker.json", json.dumps(chosen), 0o644)
    if not on and channel in replies()["channels"][mesh]:
        reply_set(mesh=mesh, channel=channel, allowed=False)
    return {"message": ""}


def show():
    """What the display shows. server.py knows the same standard."""
    try:
        now = json.loads((ETC / "show.json").read_text())
    except (OSError, ValueError):
        now = {"first": "numbers", "overview": [part for part in OVERVIEW if part != "battery"], "channel": "", "map": False, "stations": False, "gps": False, "quiet": False, "chinese": False}
    numbers = now.get("numbers") or {}
    # Before 2026.12.6 there was one list for both meshes. It stays, for "message" and for a station that goes back to an earlier version.
    usual = [part for part in now["overview"] if part != "message"]
    return {**now, "look": now["look"] if now.get("look") in ("bright", "dark") else "auto", "numbers": {mesh: numbers.get(mesh, [*usual]) for mesh in sources()}}


def show_set(first=None, part=None, on=None, channel=None, around=None, quiet=None, mesh=None, stations=None, look=None, chinese=None, gps=None):
    """One change: the page that comes back by itself, one number of a mesh on the overview, the latest message there,
    the channel of the page Messages (empty for all), the map, the list of stations, the GPS of the nodes of OpenClaw, the page Messages without the menu, a bright or dark display, or the Chinese keys."""
    now = show()
    if first is not None:
        if first not in ("numbers", "messages", "map"):
            raise Problem("Bad request")
        now["first"] = first
    if part is not None:
        if part not in OVERVIEW or not isinstance(on, bool) or (part != "message" and not known_node(mesh)):
            raise Problem("Bad request")
        shown = now["overview"] if part == "message" else now["numbers"][mesh]
        shown[:] = [p for p in OVERVIEW if (on if p == part else p in shown)]
    if channel is not None:
        if channel != "" and channel not in [c for ids in ticker_choice().values() for c in ids]:
            raise Problem("This channel is not switched on")
        now["channel"] = channel
    if around is not None:
        if not isinstance(around, bool):
            raise Problem("Bad request")
        now["map"] = around
    if stations is not None:
        if not isinstance(stations, bool):
            raise Problem("Bad request")
        now["stations"] = stations
    if gps is not None:
        if not isinstance(gps, bool):
            raise Problem("Bad request")
        now["gps"] = gps
    if quiet is not None:
        if not isinstance(quiet, bool):
            raise Problem("Bad request")
        now["quiet"] = quiet
    if look is not None:
        if look not in ("auto", "bright", "dark"):
            raise Problem("Bad request")
        now["look"] = look
    if chinese is not None:
        if not isinstance(chinese, bool):
            raise Problem("Bad request")
        now["chinese"] = chinese
    save(ETC / "show.json", json.dumps(now), 0o644)
    return {"message": "", "show": now}


def sibling(name):
    """Another file of the station. Python does not look in this folder by itself (-I), so it is named here."""
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def radio_settings():
    """What the installer of the add-on Radio has stored, for each radio."""
    found = []
    for file in (ETC / "radio.json", *sorted(ETC.glob("radio-[2-9].json"))):
        with contextlib.suppress(OSError, ValueError):
            found.append(json.loads(file.read_text()))
    return [one for one in found if isinstance(one, dict)]


def radio_file(number):
    return ETC / ("radio.json" if number == 1 else f"radio-{number}.json")


def radios():
    """For the page Mesh setup: each amateur radio, by its number."""
    found = {}
    for number in range(1, MOST_RADIOS + 1):
        with contextlib.suppress(OSError, ValueError, AttributeError):
            one = json.loads(radio_file(number).read_text())
            found[str(number)] = {"name": sibling("plain").plain(one.get("name") or "")[:16], "device": str(one.get("device")), "tune": one.get("tune") is True, "here": one.get("here") is True}
    return found


def right_radio(number):
    if type(number) is not int or not 1 <= number <= MOST_RADIOS or not radio_file(number).exists():
        raise Problem("There is no such radio")
    return number


def radio_add(device, tune):
    """One more amateur radio. The device has to be one that the station itself has just found, and that nothing uses."""
    if not isinstance(tune, bool):
        raise Problem("Bad request")
    one = next((d for d in usb_list()["devices"] if d["id"] == device), None)
    if not one:
        raise Problem("This USB device is not connected")
    if one["usedBy"]:
        raise Problem("Something uses this USB device already")
    free = [n for n in range(1, MOST_RADIOS + 1) if not radio_file(n).exists()]
    room_for_one_more(bool(free))
    # A node that is read over the network or through OpenClaw can stand elsewhere. Without one, the radio is where the station is, and its
    # stations can go on the map. Somebody can change that on the page of the radio.
    bound = (ETC / "binding.json").exists()
    elsewhere = any(s["mode"] == "direct" or s["mode"] == "gateway" and bound for s in sources().values())
    return start_job("radio-add", str(free[0]), one["id"], *([] if tune else ["show"]), *([] if elsewhere else ["beside"]))


def radio_remove(number):
    return start_job("radio-remove", str(right_radio(number)))


def radio_set(number, tune=None, here=None):
    """Whether the display may tune this radio, or whether it stands beside this station, so that its stations can go on the map."""
    new = {name: value for name, value in (("tune", tune), ("here", here)) if value is not None}
    if len(new) != 1 or not all(isinstance(value, bool) for value in new.values()):
        raise Problem("Bad request")
    file = radio_file(right_radio(number))
    try:
        stored = {**json.loads(file.read_text()), **new}
    except (ValueError, TypeError):
        raise Problem("The settings of this radio are damaged. Remove it and add it again.") from None
    save(file, json.dumps(stored) + "\n", 0o644)
    if here:
        radio_place()
    run("systemctl", "restart", "mesh-station-radio.service" if number == 1 else f"mesh-station-radio-{number}.service")
    return {"message": "Saved", "radios": radios()}


def radio_script(*words):
    """The installer of the add-on Radio, from the signed files of this version. It gets words that were checked before, and no shell sees them."""
    done = subprocess.run(["bash", str(Path(__file__).resolve().with_name("radio-install.sh")), *words, "quiet"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace", timeout=5 * 60)
    print(done.stdout, end="")  # the system log
    if done.returncode:
        raise Problem(([line.strip() for line in done.stdout.splitlines() if line.strip()] or ["The installer stopped"])[-1][:160])


def radio_add_job(number, device, *words):
    step("Adding the radio")
    radio_script(device, "number", number, *words)
    radio_place()  # chosen before there was a radio
    return "The radio has a page now"


def radio_remove_job(number):
    step("Removing the radio")
    radio_script("remove", number)
    return "The radio is gone from this station"


def radio_on_map():
    """The add-on Radio may put its stations on the map, so the map has a middle without a node, too."""
    return any(one.get("here") is True for one in radio_settings())


def radio_place():
    """Tells the add-on Radio the place that somebody has chosen. Its program is not allowed to look into the folder of the station."""
    file = ETC / "radio-place.json"
    try:
        told = json.loads(DATA.with_name("map-place.json").read_text())
        lat, lon = float(told["lat"]), float(told["lon"])
        if not (radio_on_map() and -90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        return file.unlink(missing_ok=True)
    save(file, json.dumps({"lat": lat, "lon": lon, "blurKm": {"town": 2, "square": 5}.get(told.get("sort"), 0)}), 0o640)
    with contextlib.suppress(LookupError, PermissionError):  # without this user there is no add-on to read it
        shutil.chown(file, group="mesh-station")


def near_streets(town):
    """The streets that direct.py has loaded for this town, or None while there are none."""
    try:
        told = json.loads((TICKER / "streets-near.json").read_text())
        return told if told["town"] == town else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def map_search(do, text, town):
    """The search for the middle of the map. Numbers and names go to the display, never coordinates."""
    towns = sibling("towns")
    if not isinstance(text, str) or len(text) > 60:
        raise Problem("Bad request")
    if do == "towns":
        square = towns.square(text)
        return {"message": "", "found": [{"square": square[0], "name": square[0], "where": "square of the locator"}] if square else towns.search(text)}
    near = near_streets(town)
    return {"message": "", "found": towns.search_streets(text, (near or {}).get("streets") or [])}


def own_map(do, **content):
    """The map of a node that the station reads itself, or of the add-on Radio. direct.py knows the positions, so it does the work. Deleting always works."""
    if do == "forget-streets":
        for name in ("streets-own.json", "streets-own-place.json"):
            DATA.with_name(name).unlink(missing_ok=True)
        return {"message": "Deleted"}
    if do == "forget-place":
        DATA.with_name("map-place.json").unlink(missing_ok=True)
        radio_place()
        return {"message": "Deleted"}
    whole = {name: content.get(name) for name in ("town", "street")}
    if any(number is not None and (not isinstance(number, int) or isinstance(number, bool) or not 0 <= number < 1e6) for number in whole.values()):
        raise Problem("Bad request")
    if do == "place":
        numbers = [content.get("east"), content.get("north")]
        if not re.fullmatch(r"[0-9a-f]{8}", str(content.get("id"))) or not all(isinstance(km, (int, float)) and not isinstance(km, bool) and -100 <= km <= 100 for km in numbers):
            raise Problem("Bad request")
    elif do == "choose":
        if whole["town"] is None and not re.fullmatch(r"[A-R]{2}[0-9]{2}[A-X]{2}", str(content.get("square"))):
            raise Problem("Bad request")
    elif do in ("streets", "streets-find"):
        if whole["town"] is None:
            raise Problem("Bad request")
    elif do not in ("load", "towns"):
        raise Problem("Bad request")
    if not TICKER.is_dir() or not (radio_on_map() or any(source["mode"] in nodes().READ_HERE for source in sources().values())):
        raise Problem("Only for a node or a radio that this station reads itself.")
    if do in ("towns", "streets-find"):
        return map_search(do, content.get("text"), whole["town"])
    box, place = TICKER / "map-ask.json", DATA.with_name("map-place.json")
    with exclusive():
        asked = time.time()
        if do == "streets":
            (TICKER / "streets-near.json").unlink(missing_ok=True)
        save(box, json.dumps({"do": do, "at": asked, **{key: content[key] for key in ("id", "east", "north", "town", "street", "square") if content.get(key) is not None}}), 0o644)
        for _ in range(700 if do == "streets" else 50):
            time.sleep(0.1)
            if box.exists():
                continue
            if do == "load":
                return {"message": ""}
            if do == "streets":
                near = near_streets(whole["town"])
                if near and near["streets"] is None:
                    raise Problem("The streets did not load. Check the internet, or take the middle of the town.")
                if near:
                    return {"message": "", "count": len(near["streets"])}
            elif place.exists() and place.stat().st_mtime >= asked - 0.1:
                radio_place()
                return {"message": "Saved"}
        if box.exists():
            box.unlink(missing_ok=True)
            raise Problem("The station does not read a node now. Try again in a minute.")
    raise Problem("That did not work. Try again.")


def ticker_forget(mesh):
    chosen = ticker_choice()
    if chosen.get(mesh):
        save(ETC / "ticker.json", json.dumps({**chosen, mesh: []}), 0o644)


# ---- replies ----------------------------------------------------------------------

QUICK = ["Yes", "No", "On my way", "Thank you"]


def replies():
    """Whether the display may answer on a channel, and on which. direct.py reads the same file and checks it once more."""
    try:
        stored = json.loads((ETC / "reply.json").read_text())
        channels = {mesh: [c for c in stored["channels"].get(mesh, []) if isinstance(c, str)] for mesh in sources()}
        return {"on": stored["on"] is True, "pin": stored["pin"] is not False, "quick": [str(q) for q in stored["quick"]][:len(QUICK)], "channels": channels}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"on": False, "pin": False, "quick": QUICK, "channels": {mesh: [] for mesh in sources()}}


def reply_set(on=None, pin=None, mesh=None, channel=None, allowed=None, quick=None):
    """One change: the switch, the PIN before each message, a channel to write on, or the quick answers."""
    now = replies()
    for name, value in (("on", on), ("pin", pin)):
        if value is not None:
            if not isinstance(value, bool):
                raise Problem("Bad request")
            now[name] = value
    if channel is not None:
        if not known_node(mesh) or not isinstance(channel, str) or not isinstance(allowed, bool):
            raise Problem("Bad request")
        if allowed and (channel not in ticker_choice()[mesh] or sources()[mesh]["mode"] not in nodes().READ_HERE):
            raise Problem("Only for a channel that is switched on, of a node that this station reads itself")
        now["channels"][mesh] = sorted(set(now["channels"][mesh]) - {channel} | ({channel} if allowed else set()))
    if quick is not None:
        if not isinstance(quick, list) or len(quick) != len(QUICK) or not all(isinstance(q, str) and len(q) <= 40 for q in quick):
            raise Problem("Bad request")
        now["quick"] = [" ".join(q.split()) for q in quick]
    save(ETC / "reply.json", json.dumps(now), 0o644)
    return {"message": "", "reply": now}


def private():
    """Direct messages: shown at all, with the text hidden until the PIN is entered, and with answers. For the nodes that this station reads itself."""
    try:
        stored = json.loads((ETC / "private.json").read_text())
        return {"on": stored["on"] is True, "hide": stored["hide"] is not False, "reply": stored["reply"] is True,
                "first": stored.get("first") is True, "ask": stored.get("ask") is not False}  # these two since 2026.12.9
    except (OSError, ValueError, KeyError, TypeError):
        return {"on": False, "hide": True, "reply": False, "first": False, "ask": True}


def private_set(on=None, hide=None, reply=None, first=None, each=None):
    """first: write to somebody who has not written. Without the messages and the answers it makes no sense, so it goes off with them. each: the PIN before each of these."""
    now = private()
    for name, value in (("on", on), ("hide", hide), ("reply", reply), ("first", first), ("ask", each)):
        if value is not None:
            if not isinstance(value, bool):
                raise Problem("Bad request")
            now[name] = value
    if not (now["on"] and now["reply"]):
        if first:
            raise Problem("Switch on the direct messages and the replies to them first.")
        now["first"] = False
    save(ETC / "private.json", json.dumps(now), 0o644)
    if now["reply"]:
        reply_set()  # server.py finds the quick answers there
    return {"message": "", "private": now}


def private_read(ask):
    """The text of one direct message. It is not in the numbers for the page while it is hidden."""
    rules = private()
    if not rules["on"]:
        raise Problem("Direct messages are switched off.")
    if rules["hide"]:
        check_pin(ask.get("pin"))
    mesh = ask.get("mesh")
    if not known_node(mesh):
        raise Problem("Bad request")
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        for message in json.loads((TICKER / f"private-{mesh}.json").read_text())["messages"]:
            if message["id"] == ask.get("id") and message["at"] > time.time() - 24 * 3600:
                return {"message": "", "text": str(message["text"])}
    raise Problem("The station no longer has this message.")


def reply_forget(mesh, another=True):
    """Another node: neither its channels nor its direct messages nor requests on the air are switched on by themselves."""
    if another and private()["on"]:
        private_set(on=False)
    if another and tools()["on"]:
        tools_set(on=False)
    now = replies()
    if now["channels"].get(mesh):
        save(ETC / "reply.json", json.dumps({**now, "channels": {**now["channels"], mesh: []}}), 0o644)


def reply(ask):
    """Hands one text to direct.py and waits until it is sent. This works without the PIN, unless the settings ask for it:
    the switch behind the PIN is the permission."""
    rules, mesh, text, to, first = replies(), ask.get("mesh"), ask.get("text"), ask.get("private"), ask.get("first")
    direct = private()
    if first is not None:  # to somebody from the list of direct.py, without a message to answer
        if not (direct["on"] and direct["reply"] and direct["first"]):
            raise Problem("Writing first is switched off.")
    elif not (direct["on"] and direct["reply"] if to is not None else rules["on"]):
        raise Problem("Replies are switched off.")
    if rules["pin"] or (direct["ask"] if first is not None else to is not None and direct["hide"]):
        check_pin(ask.get("pin"))
    if not known_node(mesh) or not isinstance(text, str) or not text.strip() or len(text) > 240 or not isinstance(ask.get("answers", ""), str):
        raise Problem("Bad request")
    if not isinstance(to, (str, type(None))) or not isinstance(first, (str, type(None))) or to is not None and first is not None:
        raise Problem("Bad request")
    if sources()[mesh]["mode"] not in nodes().READ_HERE or to is None and first is None and ask.get("channel") not in rules["channels"][mesh]:
        raise Problem("Replies are not switched on for this channel.")
    hand_over(mesh, {"text": text, **({"private": to} if to is not None else {"first": first} if first is not None else {"channel": ask["channel"], "answers": ask.get("answers", "")})}, "message")
    return {"message": ""}


def tools():
    """Requests on the air from the page Tools. direct.py reads the same file and checks it once more."""
    try:
        stored = json.loads((ETC / "tools.json").read_text())
        return {"on": stored["on"] is True, "pin": stored["pin"] is not False}
    except (OSError, ValueError, KeyError, TypeError):
        return {"on": False, "pin": False}


def tools_set(on=None, pin=None):
    now = tools()
    for name, value in (("on", on), ("pin", pin)):
        if value is not None:
            if not isinstance(value, bool):
                raise Problem("Bad request")
            now[name] = value
    save(ETC / "tools.json", json.dumps(now), 0o644)
    return {"message": "", "tools": now}


def experimental():
    """What somebody has switched on at their own risk, or None while nothing here could use it. The add-on Radio reads the same file."""
    if not radio_settings():
        return None
    try:
        return {"acars": json.loads((ETC / "experimental.json").read_text())["acars"] is True}
    except (OSError, ValueError, KeyError, TypeError):
        return {"acars": False}


def experimental_set(acars):
    if not isinstance(acars, bool):
        raise Problem("Bad request")
    if experimental() is None:
        raise Problem("This needs the add-on Radio.")
    save(ETC / "experimental.json", json.dumps({"acars": acars}), 0o644)
    return {"message": "", "experimental": experimental()}


# ---- AI apps in the home network ---------------------------------------------
#
# Each app gets a key of its own. The display shows it once, and only its fingerprint is stored. apps.py answers the apps
# and cannot read or change anything here: systemd hands it the fingerprints when it starts.

def apps_keys():
    try:
        return [{name: str(one[name]) for name in ("id", "name", "since", "hash")} for one in json.loads((ETC / "apps-keys.json").read_text())]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def from_sandbox(file, most=65536):
    """A file of a program that talks to the network. It may be anything, so no link is followed and nothing long is read."""
    with open(os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)) as opened:
        return opened.read(most)


def apps_used():
    """When each key was used last. The program that writes this talks to the network, so nothing in it is trusted."""
    try:
        told = json.loads(from_sandbox(APPS_RUN / "used.json"))
        return {str(key): {"at": one["at"], "app": re.sub(r"[^A-Za-z0-9 ._-]", "", str(one["app"]))[:30]} for key, one in told.items() if type(one["at"]) is int and 0 < one["at"] < 4e9}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}


def apps():
    try:
        stored = json.loads((ETC / "apps.json").read_text())
        now = {name: stored[name] is True for name in ("on", "strangers")}
    except (OSError, ValueError, KeyError, TypeError):
        now = {"on": False, "strangers": False}
    used = apps_used()
    return {**now, "name": apps_name(), "host": f"{socket.gethostname().partition('.')[0]}.local", "port": APPS_PORT,
            "keys": [{"id": one["id"], "name": one["name"], "since": one["since"], "used": used.get(one["id"])} for one in apps_keys()]}


def apps_set(on=None, strangers=None):
    before = apps()
    after = {name: before[name] if value is None else value for name, value in (("on", on), ("strangers", strangers))}
    if not all(isinstance(value, bool) for value in after.values()):
        raise Problem("Bad request")
    if not after["on"]:
        after["strangers"] = False  # switched on again, it starts with the numbers only
    for name, empty in (("apps-keys.json", "[]"), ("apps-tls.pem", "")):
        if after["on"] and not (ETC / name).exists():
            save(ETC / name, empty)
    save(ETC / "apps.json", json.dumps(after), 0o644)
    if after["on"] != before["on"]:
        try:
            run("systemctl", "enable" if after["on"] else "disable", "--now", APPS_SERVICE)
        except Problem:
            if after["on"]:  # nobody shall believe that it is on. Off stays off in any case
                save(ETC / "apps.json", json.dumps({"on": False, "strangers": False}), 0o644)
            raise
        if (ETC / "apps-name.json").exists():
            run("systemctl", "enable" if after["on"] else "disable", "--now", f"{CERTIFICATE}.timer")
    return {"message": "", "apps": apps()}


def apps_name():
    """The DuckDNS name and how it goes with the certificate, never the token. encrypted: what apps.py does now."""
    try:
        name = json.loads((ETC / "apps-name.json").read_text())["name"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    try:
        told = json.loads(from_sandbox(APPS_CERTIFICATE / "status.json"))
        told = told if told["name"] == name else {}
        until, fault = told.get("until"), told.get("fault")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        until = fault = None
    with contextlib.suppress(OSError):
        encrypted = (ETC / "apps-tls.pem").stat().st_size > 0
        return {"host": f"{name}.duckdns.org", "encrypted": encrypted, "until": until if type(until) in (int, float) and 0 < until < 4e9 else None,
                "fault": fault if fault in ("home", "names", "token", "authority") else None}
    return None


def apps_router():
    """Does the router hand out a public name that points to an address at home? Some drop such answers, and then no computer here finds the station by its name.
    Before there is a name, two public services help that answer for any address in the name. They get an example, never the address of this station."""
    def finds(host):
        try:
            told = run("getent", "ahostsv4", host, timeout=15, check=False).split()
        except subprocess.TimeoutExpired:
            return ""
        return told[0] if told else ""

    if any(finds(f"192-168-1-10.{service}") == "192.168.1.10" for service in ("sslip.io", "nip.io")):
        return {"message": "", "router": "works"}
    return {"message": "", "router": "blocks" if finds("www.duckdns.org") else "offline"}


def apps_name_set(name, token, accepted):
    """The tap on the display accepts the terms of Let's Encrypt, so without it nothing is asked for."""
    name = name.lower().removesuffix(".duckdns.org") if isinstance(name, str) else ""
    digits = re.sub(r"[^0-9a-f]", "", token.lower()) if isinstance(token, str) and len(token) < 60 else ""
    if not APPS_NAME.fullmatch(name):
        raise Problem("The name has letters, digits and - only")
    if len(digits) != 32:
        raise Problem("The token has 32 digits and letters from a to f")
    if accepted is not True:
        raise Problem("Accept the terms first")
    if not apps()["on"]:
        raise Problem("Switch it on first")
    apps_name_remove()
    save(ETC / "apps-name.json", json.dumps({"name": name, "token": "-".join(digits[a:b] for a, b in ((0, 8), (8, 12), (12, 16), (16, 20), (20, 32)))}))
    run("systemctl", "enable", "--now", f"{CERTIFICATE}.timer")
    run("systemctl", "start", "--no-block", f"{CERTIFICATE}.service")
    return {"message": "", "apps": apps()}


def apps_name_remove():
    """The apps go on without encryption, at the other address."""
    if (ETC / "apps-name.json").exists():
        run("systemctl", "disable", "--now", f"{CERTIFICATE}.timer")
        run("systemctl", "stop", f"{CERTIFICATE}.service")
        (ETC / "apps-name.json").unlink()
        run("systemctl", "clean", "--what=state", f"{CERTIFICATE}.service", check=False)  # the certificate, its key and the account
        save(ETC / "apps-tls.pem", "")
        run("systemctl", "try-restart", APPS_SERVICE)
    return {"message": "", "apps": apps()}


def apps_certificate():
    """After each look of certificate.py: a new certificate goes to apps.py, which reads it when it starts."""
    try:
        new = from_sandbox(APPS_CERTIFICATE / "live.pem")
    except (OSError, ValueError):
        return 0  # there is none yet
    file = ETC / "apps-tls.pem"
    if new.startswith("-----BEGIN") and (ETC / "apps-name.json").exists() and (not file.exists() or file.read_text() != new):
        save(file, new)
        run("systemctl", "try-restart", APPS_SERVICE)
    return 0


def apps_save(keys):
    save(ETC / "apps-keys.json", json.dumps(keys))
    run("systemctl", "try-restart", APPS_SERVICE)  # it reads the keys when it starts


def apps_add():
    if not apps()["on"]:
        raise Problem("Switch it on first")
    keys = apps_keys()
    if len(keys) >= APPS_MOST:
        raise Problem(f"There are {APPS_MOST} already. Remove one first.")
    number = next(n for n in range(1, APPS_MOST + 1) if all(one["name"] != f"App {n}" for one in keys))
    key = new_code(4)
    apps_save([*keys, {"id": secrets.token_hex(6), "name": f"App {number}", "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "hash": hashlib.sha256(key.replace("-", "").encode()).hexdigest()}])
    return {"message": "", "key": key, "apps": apps()}


def apps_remove(name):
    keys = apps_keys()
    if all(one["id"] != name for one in keys):
        raise Problem("This app is gone already")
    apps_save([one for one in keys if one["id"] != name])
    return {"message": "Removed. Its key no longer works.", "apps": apps()}


def tool(ask):
    """One request on the air: the way to a station, or who is around. The answers come later, in the file of direct.py."""
    rules, mesh, station = tools(), ask.get("mesh"), ask.get("station")
    if not rules["on"]:
        raise Problem("Requests on the air are switched off.")
    if rules["pin"]:
        check_pin(ask.get("pin"))
    if not known_node(mesh) or ask.get("tool") not in ("trace", "around") or not isinstance(station, (str, type(None))):
        raise Problem("Bad request")
    if sources()[mesh]["mode"] not in nodes().READ_HERE:
        raise Problem("Only for a node that this station reads itself.")
    return {"message": "", "id": hand_over(mesh, {"tool": ask["tool"], "station": station, "near": ask.get("near") is True}, "request")}


def addon_wish(name, wish):
    """A wish that an add-on fulfils only behind the PIN. Its folder belongs to the program without rights, so nothing there is followed."""
    if not isinstance(name, str) or not re.fullmatch(r"([a-z][a-z0-9-]{0,19})?", name) or not isinstance(wish, dict) or len(json.dumps(wish)) > 2000:
        raise Problem("Bad request")
    try:
        place = (ETC / "addons" / name if name else ETC / "addon").joinpath("ask").resolve(strict=True)
        save(place / "allowed.json", json.dumps(wish), 0o644)
    except OSError:
        raise Problem("The program of this page is not running.") from None
    return {"message": ""}


def hand_over(mesh, content, what):
    """Gives direct.py one thing to send and waits until it is sent or refused. Returns the number of the letter."""
    if not TICKER.is_dir():
        raise Problem("The station is not connected to this node. Nothing was sent.")
    letter, box, answer = secrets.token_hex(8), TICKER / f"send-{mesh}.json", TICKER / f"answer-{mesh}.json"
    with exclusive():
        save(box, json.dumps({"id": letter, "at": time.time(), **content}), 0o644)
        for _ in range(REPLY_S * 5):
            time.sleep(0.2)
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
                told = json.loads(answer.read_text())
                if told["id"] == letter:
                    if told["sent"] is not True:
                        raise Problem(str(told["message"])[:160])
                    return letter
        try:
            box.unlink()  # whoever takes the file away decides: from here on it can not be sent any more
        except FileNotFoundError:
            raise Unsure(f"The node has not answered. The {what} may have been sent.") from None
        raise Problem("The node does not answer. Nothing was sent.")


def gateway_meshes():
    """Meshes the bound gateway reported in the last day."""
    try:
        if time.time() - DATA.stat().st_mtime > 24 * 3600:
            return set()
        return {n.get("id") for n in json.loads(DATA.read_text())["networks"]} & set(MESHES)  # one node of each
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


# ---- nodes on USB: backup, firmware, restore ------------------------------------
#
# flash.py does the work, as its own user. This part keeps the list of nodes,
# which only root can change: being on the list is the permission.

def flash_ready():
    """Only there when the station was installed with --flash."""
    return FLASH.is_dir() and (OPT / "venv/bin/esptool").exists()


def flash_nodes():
    try:
        return json.loads((ETC / "flash.json").read_text())
    except (OSError, ValueError):
        return {}


def flash_backups(name, serial):
    """Newest first. The name holds the time: NAME-SERIAL-20261201-120000.bin"""
    try:
        found = [p.name for p in (FLASH / "backups").iterdir() if re.fullmatch(rf"{name}-{serial}-\d{{8}}-\d{{6}}(-before-restore)?\.bin", p.name)]
    except OSError:
        return []
    return sorted(found, key=lambda n: n.split(f"{serial}-", 1)[1], reverse=True)


def flash_info():
    if not flash_ready():
        return None
    plugged = [plain(d["id"]) for d in usb_list()["devices"]]
    firmware = json.loads(Path(__file__).resolve().with_name("firmware.json").read_text())
    return {
        "nodes": [{"name": name, "mesh": n["mesh"], "allowed": n["allowed"], "usb": any(n["serial"] in d for d in plugged),
                   "backups": flash_backups(name, n["serial"])[:12]} for name, n in flash_nodes().items()],
        "firmware": [{key: f[key] for key in ("id", "mesh", "name", "board")} for f in firmware],
    }


def plain(text):
    return re.sub(r"[^0-9a-z]", "", text.lower())


def flash_start(task, name, item):
    known = flash_info()
    node = next((n for n in known["nodes"] if n["name"] == name), None) if known else None
    if not node:
        raise Problem("This node is not on the list")
    if not node["usb"]:
        raise Problem("The node is not on USB")
    if task != "backup" and not node["allowed"]:
        raise Problem("Writing to this node is not allowed")
    items = {"backup": [None], "restore": node["backups"], "install": [f["id"] for f in known["firmware"] if f["mesh"] == node["mesh"]]}
    if item not in items.get(task, []):
        raise Problem("Bad request")
    return start_job("flash", *(x for x in (task, name, item) if x))


def flash_job(*args):
    """Nothing else may use the serial port meanwhile, so the reader of the nodes stops."""
    (FLASH / "status.json").unlink(missing_ok=True)
    run("systemctl", "stop", *DIRECT_SERVICES)
    try:
        run("systemd-run", f"--unit={FLASH_JOB}", "--collect", "--wait", "--quiet", "--property=User=mesh-flash", "--property=SupplementaryGroups=dialout",
            "--property=NoNewPrivileges=yes", "--property=CapabilityBoundingSet=", "--property=ProtectSystem=strict", "--property=ProtectHome=yes",
            "--property=PrivateTmp=yes", "--property=TimeoutStopSec=15min", f"--property=ReadWritePaths={FLASH}", "--property=DevicePolicy=closed",
            "--property=DeviceAllow=char-ttyACM rw", "--property=DeviceAllow=char-ttyUSB rw",
            str(OPT / "venv/bin/python"), "-I", str(Path(__file__).resolve().with_name("flash.py")), *args, timeout=3 * 60 * 60, check=False)
    finally:
        run("systemctl", "start", *DIRECT_SERVICES)
    try:
        state = json.loads((FLASH / "status.json").read_text())
        ok, text = state["ok"], str(state["step"])[:200]
    except (OSError, ValueError, KeyError, TypeError):
        raise Problem("The job did not start") from None
    if ok is not True:
        raise Problem(text)
    return text


def flash_node():
    """Asks on the command line, because this is the permission to touch a node."""
    if not flash_ready():
        sys.exit("Flashing is not installed. Run: sudo bash install.sh --flash")
    devices = [d["id"] for d in usb_list()["devices"] if re.search(r"[0-9a-f]{12}", plain(d["id"]))]
    if not devices:
        sys.exit("No node found on USB. Use a cable that carries data.")
    print("Never add a node that OpenClaw or anything else depends on.\n")
    for number, device in enumerate(devices, 1):
        print(f"  {number}  {device}")
    choice = input("Which one? Number: ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= len(devices):
        sys.exit("Not on the list.")
    serial = re.findall(r"(?=([0-9a-f]{12}))", plain(re.sub(r"-(if|port)\d+$", "", devices[int(choice) - 1])))[-1]
    name = input("A short name for it, for example test-1: ").strip().lower()
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,18}[a-z0-9])?", name):
        sys.exit("Use up to 20 letters, digits and hyphens.")
    mesh = input("Its firmware, meshtastic or meshcore: ").strip().lower()
    if mesh not in MESHES:
        sys.exit("Type meshtastic or meshcore.")
    allowed = input("May this station write to it? Type yes to allow, anything else allows backups only: ").strip().lower() == "yes"
    nodes = {n: v for n, v in flash_nodes().items() if n != name and v["serial"] != serial}
    nodes[name] = {"mesh": mesh, "serial": serial, "allowed": allowed}
    save(ETC / "flash.json", json.dumps(nodes, indent=1), 0o644)
    print(f"Saved. {name}: {'backup, update and restore' if allowed else 'backup only'}")


def flash_forget(name):
    nodes = flash_nodes()
    if name not in nodes:
        sys.exit(f"No such node. Known: {', '.join(nodes) or 'none'}")
    del nodes[name]
    save(ETC / "flash.json", json.dumps(nodes, indent=1), 0o644)
    print("Removed. Its backups are still in " + str(FLASH / "backups"))


# ---- updates ---------------------------------------------------------------

def version_key(tag):
    found = TAG.fullmatch(tag or "")
    return tuple(int(x) for x in found.groups()) if found else (0, 0, 0)


def installed():
    try:
        return (OPT / "current").resolve(strict=True).name
    except OSError:
        return ""


def download(url, limit=1024 * 1024):
    request = urllib.request.Request(url, headers={"User-Agent": "mesh-monitor-station"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        data = answer.read(limit + 1)
    if len(data) > limit:
        raise Problem("The download is too big")
    return data


def latest_release():
    repo, folder = SOURCE
    try:
        release = json.loads(download(f"https://api.github.com/repos/{repo}/releases/latest"))
    except urllib.error.HTTPError as error:
        raise Problem("There is no release yet" if error.code == 404 else f"GitHub answers with error {error.code}. Try again later.") from None
    except OSError:
        raise Problem("No answer from GitHub. Is the station connected to the internet?") from None
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        raise Problem("The latest release has an unknown version")
    return tag, f"https://raw.githubusercontent.com/{repo}/{tag}/{folder}", summary(release.get("body"))


def summary(notes):
    """The first paragraph of the release notes as plain text. It is not signed, so it is only shown."""
    first = str(notes or "").replace("\r", "").strip().split("\n\n")[0]
    first = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", first)
    first = " ".join("".join(c if c.isprintable() else " " for c in re.sub(r"[*`#]", "", first)).split())
    return first if len(first) <= 300 else first[:299].rstrip() + "…"


def station_check():
    """Only looks. The signature is checked before the installation."""
    tag, _, notes = latest_release()
    newer = version_key(tag) > version_key(installed()) or (tag == installed() and setup_waits(tag))
    remember(station=tag if newer else None)
    return {"installed": installed(), "latest": tag, "newer": newer, "notes": notes}


def check_signature(tag, manifest, signature):
    """The signature covers the version too, so an old signed file list cannot return under a new number."""
    if not any(line.startswith("release ") for line in SIGNERS.read_text().splitlines()):
        raise Problem("This version has no release key yet, so it cannot check updates")
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "sig"
        file.write_bytes(signature)
        done = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(SIGNERS), "-I", "release", "-n", "mesh-monitor-station", "-s", str(file)],
                              input=f"{tag}\n".encode() + manifest, capture_output=True, timeout=30)
    if done.returncode != 0:
        raise Problem(f"The signature of {tag} is not valid. Nothing was installed.")


def switch_to(version):
    temp = OPT / ".current"
    temp.unlink(missing_ok=True)
    temp.symlink_to(OPT / "releases" / version)
    os.replace(temp, OPT / "current")


def panel_answers():
    port = config().get("port", 8137)
    for _ in range(15):
        time.sleep(1)
        with contextlib.suppress(OSError):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as answer:
                if answer.status == 200:
                    return True
    return False


def nightly_update():
    return panel_update(alone=True)


def checksum(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def setup_waits(version):
    """True when this version brings system files other than those in place, or when their installation was cut off."""
    want = checksum(OPT / "releases" / version / SETUP_LIST)
    return want not in ("", checksum(ETC / SETUP_LIST))


def fetch(base, manifest, folder, names, start, share):
    """Downloads every file of a list and compares it with its checksum."""
    lines = manifest.decode().splitlines()
    for i, line in enumerate(lines):
        step(f"Downloading file {i + 1} of {len(lines)}", start + share * i // len(lines))
        want, _, name = line.partition(" ")
        if not names.fullmatch(name):
            raise Problem("The file list is not valid")
        data = download(f"{base}/{name}")
        if hashlib.sha256(data).hexdigest() != want:
            raise Problem(f"Checksum differs: {name}")
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_bytes(data)
        os.chmod(folder / name, 0o644)


def fetch_setup(base, tag, listed):
    """The installer of this version in a folder of its own, as install.sh expects it."""
    new, final = OPT / "setup" / f".{tag}", OPT / "setup" / tag
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    try:
        fetch(base, listed, new, SETUP_NAME, 40, 30)
        (new / "VERSION").write_text(tag[1:] + "\n")
        (new / "station").symlink_to(OPT / "releases" / tag)
        shutil.rmtree(final, ignore_errors=True)
        new.rename(final)
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise


RADIO_LEFT = "The page of the radio was not updated."  # as install.sh says it


def run_setup(version):
    """Runs the installer of a version that is already checked. Its lines with == are the steps on the display. False when a radio keeps its earlier program."""
    last, renewed = "", True
    process = subprocess.Popen(["bash", str(OPT / "setup" / version / "install.sh"), "--update"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    limit = threading.Timer(2 * 60 * 60, process.kill)
    limit.start()
    try:
        with process.stdout as lines:
            for line in lines:
                print(line, end="")  # the system log
                last = line.strip() or last
                renewed = renewed and last != RADIO_LEFT
                if line.startswith("== "):
                    step(line[3:].strip())
        if process.wait() != 0:
            raise Problem(f"The installer stopped: {last}"[:160])
    finally:
        limit.cancel()
    return renewed


def panel_update(alone=False):
    """alone: in the night, when nobody watches. Then a version that changes system files waits for a tap."""
    step("Looking for the latest version", 0)
    tag, base, _ = latest_release()
    before = installed()
    if version_key(tag) <= version_key(before) and not (tag == before and setup_waits(tag)):
        return f"The station is up to date ({before})"
    try:
        manifest = download(f"{base}/MANIFEST")
        signature = download(f"https://github.com/{SOURCE[0]}/releases/download/{tag}/MANIFEST.sig", 10_000)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise Problem(f"Release {tag} has no signed station files") from None
        raise
    step("Checking the signature", 5)
    check_signature(tag, manifest, signature)
    listed = re.search(rf"^(\S+) {re.escape(SETUP_LIST)}$", manifest.decode(), re.M)
    setup = bool(listed) and listed[1] != checksum(ETC / SETUP_LIST)
    if setup and alone:
        remember(station=tag)
        return f"{tag} also changes system files. Start it on the display."
    new = OPT / "releases" / f".{tag}"
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    try:
        fetch(base, manifest, new, FILE_NAME, 10, 30 if setup else 60)
        (new / "MANIFEST").write_bytes(manifest)  # for the installer and the security check
        os.chmod(new / "MANIFEST", 0o644)
        for path in {new / "server.py", new / "admin.py", *new.glob("*.py")}:
            compile(path.read_bytes(), path.name, "exec")
        os.chmod(new, 0o755)  # noqa: S103, the station user must read it
        if setup:
            fetch_setup(base.removesuffix(f"/{SOURCE[1]}"), tag, (new / SETUP_LIST).read_bytes())
        final = OPT / "releases" / tag
        shutil.rmtree(final, ignore_errors=True)
        new.rename(final)
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    note = activate(tag, before)
    remember(station=None)
    keep = {tag, before, earlier()}  # after a repair, tag and before are the same, and the way back must stay
    for old in [*(OPT / "releases").iterdir(), *(OPT / "setup").glob("*")]:
        if old.name not in keep:
            shutil.rmtree(old, ignore_errors=True)
    return f"Station updated to {tag}{note}"


def earlier():
    """The version that the button Earlier version goes back to."""
    try:
        return (OPT / "previous").read_text().strip()
    except OSError:
        return ""


def put_in_place(version):
    """With the system files of that version, if they are others than now and its installer is here. False when a radio keeps its earlier program."""
    if setup_waits(version) and (OPT / "setup" / version / "install.sh").is_file():
        return run_setup(version)
    switch_to(version)
    renewed = renew_radios(version)
    restart_station()
    return renewed


def restart_station():
    run("systemctl", "restart", *DIRECT_SERVICES, *SERVICES, timeout=4 * 60)  # systemd itself waits up to 90 seconds for a program to end
    run("systemctl", "--no-block", "try-restart", APPS_SERVICE, check=False)  # does nothing while it is off, and never holds up an update


def renew_radios(version):
    """The radios get the program of the version that runs. A version without one leaves them as they are. The meshes go on in any case. False when it did not work."""
    script = OPT / "releases" / version / "radio-install.sh"
    if script.is_file() and radio_settings():
        try:
            run("bash", str(script), "refresh", "quiet", timeout=5 * 60)
        except (Problem, subprocess.TimeoutExpired) as error:
            print(f"radio: {error}", file=sys.stderr)
            return False
    return True


def activate(version, before):
    """Starts a version, or goes back to the one before. Returns what the display must add to its message."""
    step(f"Starting {version}", 75)
    reason, renewed = f"{version} did not start", True
    try:
        renewed = put_in_place(version)
        step(f"Checking that {version} runs", 90)
        works = panel_answers()
    except Problem as error:
        works, reason = False, str(error)
    except (subprocess.TimeoutExpired, OSError) as error:
        works = False
        print(repr(error), file=sys.stderr)
    if not works and before == version:  # only the system files were missing, so there is nothing to go back to
        raise Problem(reason)
    if not works:
        try:
            put_in_place(before)
        except (Problem, subprocess.TimeoutExpired, OSError) as error:  # its program still runs, also with the newer system files
            print(repr(error), file=sys.stderr)
            switch_to(before)
            try:
                restart_station()
            except (Problem, subprocess.TimeoutExpired) as again:  # panel_answers() tells
                print(repr(again), file=sys.stderr)
        raise Problem(f"{reason}. {before} is running again." if panel_answers() else f"{reason}. {before} is back in place, but does not answer yet. Restart the station.")
    if before != version:
        save(OPT / "previous", before, 0o644)
    return "" if renewed else ". The radio still has its earlier program."


def rollback():
    before = earlier()
    if not before or not (OPT / "releases" / before).is_dir():
        raise Problem("There is no earlier version")
    note = activate(before, installed())
    if auto_updates()["station"]:  # or the version you left would come back by itself
        auto_update_set("station", False)
        return f"Back on {before}. New versions wait for your tap now{note or '.'}"
    return f"Back on {before}{note}"


APT_STATUS = re.compile(r"(dl|pm)status:([^:]*):([0-9.]+):(.*)")


def apt(*args, base, download, install, timeout):
    """apt-get reports its progress on a pipe. base, download and install are the parts of the whole bar, in percent."""

    def follow(read):
        shown = None
        with open(read, errors="replace") as pipe:
            for line in pipe:
                found = APT_STATUS.match(line)
                if not found:
                    continue
                kind, package, percent, text = found.groups()
                if kind == "dl":
                    count = re.search(r"file \d+ of \d+", text)
                    now = ("Downloading" + (f" {count.group()}" if count and install else ""), base + float(percent) * download / 100)
                else:
                    now = (f"Installing {package}" if package != "dpkg-exec" else "Installing", base + download + float(percent) * install / 100)
                now = (now[0] if install else "Looking for updates", min(100, int(now[1])))
                if now != shown:
                    step(*now)
                    shown = now

    read, write = os.pipe()
    with tempfile.TemporaryFile("w+", errors="replace") as log:
        try:
            process = subprocess.Popen([*APT_ENV, "apt-get", "-o", f"APT::Status-Fd={write}", *args],
                                       pass_fds=[write], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        except BaseException:
            os.close(read)
            raise
        finally:
            os.close(write)
        # In its own thread: a program that a package starts can keep the pipe open after apt-get is done.
        reader = threading.Thread(target=follow, args=(read,), daemon=True)
        reader.start()
        try:
            code = process.wait(timeout)
        except BaseException:
            process.kill()
            process.wait()
            raise
        reader.join(5)
        if code != 0:
            log.seek(0)
            lines = [line.strip() for line in log if line.strip()]
            errors = [line for line in lines if line.startswith("E: ")]
            raise Problem((errors or lines or ["apt-get failed"])[-1][:160])


APT_ENV = ["env", "DEBIAN_FRONTEND=noninteractive", "NEEDRESTART_MODE=l"]


def system_update():
    if run("dpkg", "--audit", check=False).strip():  # an earlier update was cut off, for example by a power cut
        step("Repairing an earlier update", 0)
        run(*APT_ENV, "dpkg", "--force-confold", "--configure", "-a", timeout=60 * 60)
    step("Looking for updates", 0)
    apt("update", base=0, download=10, install=0, timeout=15 * 60)
    # Adds packages a new kernel needs, never removes one.
    apt("-y", "-o", "DPkg::Lock::Timeout=900", "-o", "Dpkg::Options::=--force-confold", "--with-new-pkgs", "upgrade", base=10, download=30, install=60, timeout=2 * 60 * 60)
    remember(system=0)
    return "System updated. Restart to put it to use." if audit().restart_needed() else "The system is up to date"


def remember(**found):
    """Updates that wait: a version of the station, a number of system packages. The display shows them without the PIN."""
    file = ETC / "updates-found.json"
    try:
        known = json.loads(file.read_text())
    except (OSError, ValueError):
        known = {}
    save(file, json.dumps({**known, **found}), 0o644)


def auto_updates():
    """What the weekly job installs by itself. The rest it only reports."""
    choice = {"system": run("systemctl", "is-enabled", UPDATE_TIMER, check=False).strip() == "enabled", "station": False}
    with contextlib.suppress(OSError, ValueError):
        choice.update(json.loads((ETC / "auto-updates.json").read_text()))
    return choice


def auto_update_set(what, on):
    if what not in ("system", "station") or not isinstance(on, bool):
        raise Problem("Bad request")
    save(ETC / "auto-updates.json", json.dumps({**auto_updates(), what: on}), 0o644)
    run("systemctl", "enable", "--now", UPDATE_TIMER)  # earlier versions switched the timer off
    return {"message": "Installs in the night to Sunday" if on else "The display tells you when there is something new"}


def system_check():
    step("Looking for updates", 0)
    apt("update", base=0, download=100, install=0, timeout=15 * 60)
    waiting = run("apt-get", "-s", "--with-new-pkgs", "upgrade", timeout=5 * 60)
    remember(system=sum(line.startswith("Inst ") for line in waiting.splitlines()))
    return "Looked for updates"


def weekly():
    """Both parts run, also when one of them fails."""
    auto = auto_updates()
    parts = [("System", system_update if auto["system"] else system_check), ("Station", nightly_update if auto["station"] else station_check)]
    failed = []
    for name, part in parts:
        try:
            part()
        except Exception as error:
            print(repr(error), file=sys.stderr)
            failed.append(f"{name}: {error if isinstance(error, Problem) else type(error).__name__}")
    if auto["system"] and audit().restart_needed():
        run("systemctl", "--no-block", "reboot")
    if failed:
        raise Problem(". ".join(failed))
    return "Done"


# ---- security ----------------------------------------------------------------

def audit():
    return sibling("audit")


def ssh_keys_only():
    """Refuses when the caller has no key here, because that would lock them out."""
    try:
        user = pwd.getpwnam(os.environ.get("SUDO_USER") or "root")
        keys = (Path(user.pw_dir) / ".ssh/authorized_keys").read_text()
    except (KeyError, OSError):
        keys = ""
    if not re.search(r"^(?!\s*#).*\b(ssh-(ed25519|rsa)|ecdsa-sha2-\S+|sk-\S+) AAAA", keys, re.M):
        sys.exit("Your login has no SSH key on this station yet, so this would lock you out.\n"
                 "On your own computer run: ssh-copy-id YOUR-NAME@ADDRESS-OF-THE-STATION")
    path = SSHD_DIR / "00-keys-only.conf"
    save(path, "PasswordAuthentication no\nKbdInteractiveAuthentication no\n", 0o644)
    try:
        run("sshd", "-t")
        if audit().check_ssh_password()[0] != "ok":
            raise Problem("Another file in /etc/ssh still allows passwords")
        run("systemctl", "reload", "ssh")
    except Problem as error:
        path.unlink()
        sys.exit(f"Nothing was changed: {error}")
    print("SSH accepts keys only now. Keep this window open until a second login has worked.")
    print(f"To undo it: sudo rm {path} && sudo systemctl reload ssh")


# ---- all settings as a file on a USB stick -------------------------------------
#
# settings-file.py does the work. What is left to do by hand after loading stays in a file of its own, until somebody has read it.

def settings_file():
    return sibling("settings-file"), types.SimpleNamespace(**globals())


def settings_save_job():
    step("Saving the settings on the USB stick")
    part, here = settings_file()
    return f"Saved as {part.write(here)}. You can pull the stick out now."


def settings_found():
    part, here = settings_file()
    with exclusive():
        return {"message": "", "files": part.found(here)}


def settings_load(name, mark):
    part, _ = settings_file()
    if not isinstance(name, str) or not part.FILE.fullmatch(name) or not isinstance(mark, str) or not re.fullmatch(r"[0-9a-f]{64}", mark):
        raise Problem("Bad request")
    return start_job("settings-load", name, mark)


def settings_load_job(name, mark):
    step("Loading the settings. Leave the stick in")
    part, here = settings_file()
    todo = part.load(here, name, mark)
    save(ETC / "settings-todo.json", json.dumps(todo), 0o644)
    setup_done()
    return "The settings are loaded. " + ("What is left to do: Settings, Save and load." if todo else "You can pull the stick out now.")


def settings_todo():
    try:
        return [str(one) for one in json.loads((ETC / "settings-todo.json").read_text())]
    except (OSError, ValueError, TypeError):
        return []


def settings_seen():
    (ETC / "settings-todo.json").unlink(missing_ok=True)
    return {"message": "", "settingsTodo": []}


JOBS = {"system-update": system_update, "auto-update": weekly, "station-update": panel_update, "station-rollback": rollback, "flash": flash_job,
        "radio-add": radio_add_job, "radio-remove": radio_remove_job, "settings-save": settings_save_job, "settings-load": settings_load_job}


running = None  # the name of the job in this process


def step(text, percent=None):
    if running:
        save(PROGRESS, json.dumps({"action": running, "busy": True, "step": text, "percent": percent}), 0o644)


@contextlib.contextmanager
def shown(name):
    """Keeps the file fresh while a long step runs, so that the display can tell a slow job from a dead one."""
    global running
    done = threading.Event()

    def beat():
        while not done.wait(5):
            with contextlib.suppress(OSError):
                os.utime(PROGRESS)

    running = name
    step("Starting")
    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()
        running = None


def job_state():
    try:
        state = json.loads((STATE / "job.json").read_text())
    except (OSError, ValueError):
        return None
    if state.get("busy") and run("systemctl", "is-active", JOB, check=False).strip() not in ("active", "activating"):
        state.update(busy=False, ok=False, message="The job was interrupted. Start it again.")
    return state


def start_job(name, *args):
    with exclusive():  # only a check; the job takes the locks itself
        pass
    save(STATE / "job.json", json.dumps({"name": name, "busy": True, "message": "Working"}))
    # Its own unit, because an update restarts the panel that asked for it.
    # If a job is cut off, the reader of the nodes must come back.
    run("systemd-run", f"--unit={JOB}", "--collect", f"--property=ExecStopPost=/usr/bin/systemctl --no-block start {DIRECT_SERVICES[0]}",
        "/usr/bin/python3", "-I", str(Path(__file__).resolve()), "job", name, *args)
    return {"message": "Started"}


def run_job(name, *args):
    try:
        with exclusive():
            with shown(name) if name != "flash" else contextlib.nullcontext():  # flash.py has its own file
                ok, message = True, JOBS[name](*args)
    except Problem as error:
        ok, message = False, str(error)
    except Exception as error:  # the panel must always get an answer
        ok, message = False, f"Failed: {type(error).__name__}"
        print(repr(error), file=sys.stderr)
    save(STATE / "job.json", json.dumps({"name": name, "busy": False, "ok": ok, "message": message}))
    if name != "flash":
        save(PROGRESS, json.dumps({"action": name, "busy": False, "ok": ok, "step": message, "percent": None}), 0o644)
    return 0 if ok else 1


PRESETS = ("LONG_FAST", "MEDIUM_SLOW", "MEDIUM_FAST", "SHORT_SLOW", "SHORT_FAST")  # direct.py knows the same ones, and checks it once more
PRESET_S = 180  # a node that restarts is back long before


def orders_in(file):
    """Per mesh the last order for its node, from preset.json or slots.json."""
    try:
        stored = json.loads(file.read_text())
        return {mesh: order for mesh, order in stored.items() if isinstance(order, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


def usb_nodes():
    """The Meshtastic nodes on the USB cable. Only these can be changed."""
    return {mesh: source for mesh, source in sources().items() if source["mode"] == "usb" and nodes().kind(mesh) == "meshtastic"}


def order_state(order, source, read, done):
    """What has become of an order. None: it was for another node, or it is an old story."""
    if not order or order["device"] != source["device"] or time.time() - order["at"] >= 24 * 3600:
        return None
    return ("done" if done(order["to"]) else "same") if read > order["at"] else "waiting" if 0 <= time.time() - order["at"] < PRESET_S else "gone"


def give_order(file, mesh, order, letter):
    """Puts an order where only root can write, and tells direct.py. What was not sent leaves nothing behind."""
    if any(known.get(mesh, {}).get("change") and known[mesh]["change"]["state"] == "waiting" for known in (presets(), slots())):
        raise Problem("The last change is not finished yet")
    before, token = orders_in(file), secrets.token_hex(8)
    save(file, json.dumps({**before, mesh: {"id": token, "at": time.time(), "device": sources()[mesh]["device"], **order}}), 0o644)
    try:
        hand_over(mesh, {letter: token}, "change")
    except Unsure:
        raise
    except Problem:
        save(file, json.dumps(before), 0o644)
        raise


def presets():
    """Per Meshtastic node on the USB cable: its preset, why it can not be changed here, and what has become of the last change."""
    orders, found = orders_in(ETC / "preset.json"), {}
    for mesh, source in usb_nodes().items():
        try:
            told = json.loads((TICKER / f"preset-{mesh}.json").read_text())
            now, trouble, read, since = str(told["now"]), str(told["trouble"]), float(told["read"]), told["since"]
        except (OSError, ValueError, KeyError, TypeError):
            now, trouble, read, since = "", "The node has not told its settings yet.", 0, None
        order, change = orders.get(mesh), None
        if state := order_state(order, source, read, lambda to, now=now: to == now):
            change = {**{key: order[key] for key in ("from", "to", "at", "before")}, "state": state, "since": since if state == "done" else None}
        found[mesh] = {"now": now, "trouble": trouble, "choices": PRESETS, "change": change}
    return found


def preset_set(mesh, to):
    """Another radio preset for a node on the USB cable. The node then hears only those with the same one. Nothing is sent over the network for it, and never through OpenClaw."""
    known = presets().get(mesh) if isinstance(mesh, str) else None
    if known is None or to not in PRESETS:
        raise Problem("Only for a Meshtastic node on the USB cable of this station")
    if known["trouble"]:
        raise Problem(known["trouble"])
    if to == known["now"]:
        raise Problem("The node has this preset already")
    heard = None
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        heard = next((n.get("heard1h") for n in json.loads(DATA.with_name("direct.json").read_text())["networks"] if n["id"] == mesh), None)
    try:
        give_order(ETC / "preset.json", mesh, {"from": known["now"], "to": to, "before": heard}, "preset")
    except Unsure:
        channels_follow(mesh, known["now"], to)
        raise
    channels_follow(mesh, known["now"], to)
    return {"message": ""}


def channels_follow(mesh, old, new):
    """A channel without a name of its own is called after the preset, and a channel with another name counts as a new one, which is off.
    So what was switched on for it is now switched on for the new name, too. The old one stays, for the way back and for a change that has not worked."""
    old, new = ("".join(word.capitalize() for word in name.split("_")) for name in (old, new))

    def follow(channels):
        parts = [channel.split(":") for channel in channels]
        return sorted({*channels, *(f"{one[0]}:{new}:{one[2]}" for one in parts if len(one) == 3 and one[1] == old)})

    chosen, answers = ticker_choice(), replies()
    if follow(chosen[mesh]) != sorted(chosen[mesh]):
        save(ETC / "ticker.json", json.dumps({**chosen, mesh: follow(chosen[mesh])}), 0o644)
    if follow(answers["channels"][mesh]) != sorted(answers["channels"][mesh]):
        save(ETC / "reply.json", json.dumps({**answers, "channels": {**answers["channels"], mesh: follow(answers["channels"][mesh])}}), 0o644)
    board = show()
    if board["channel"] in chosen[mesh] and board["channel"].split(":")[1:2] == [old] and not any(board["channel"] in ids for one, ids in chosen.items() if one != mesh):
        save(ETC / "show.json", json.dumps({**board, "channel": board["channel"].replace(f":{old}:", f":{new}:")}), 0o644)


SLOT_BYTES = 11
SLOTS = 8


def slots():
    """Per Meshtastic node on the USB cable: its channels, which of them this station can take away again, and what has become of the last change. Never a key."""
    orders, found = orders_in(ETC / "slots.json"), {}
    for mesh, source in usb_nodes().items():
        try:
            told = json.loads((TICKER / f"slots-{mesh}.json").read_text())
            channels, trouble, why, read = [(str(c["name"]), str(c["kind"])) for c in told["channels"]], str(told["trouble"]), str(told["why"]), float(told["read"])
        except (OSError, ValueError, KeyError, TypeError):
            channels, trouble, why, read = [], "The node has not told its channels yet.", "", 0
        order, change, public = orders.get(mesh), None, {name for name, kind in channels if kind == "public"}
        added = order["added"] if order and order["device"] == source["device"] else []
        if state := order_state(order, source, read, lambda to, order=order, public=public: (to in public) == (order["do"] == "add")):
            change = {"do": order["do"], "to": order["to"], "state": state, "why": why if state == "same" else ""}
        found[mesh] = {"channels": [{"name": name, "kind": kind, "mine": kind == "public" and name in added, "last": at == len(channels) - 1} for at, (name, kind) in enumerate(channels)],
                       "free": max(0, SLOTS - len(channels)), "trouble": trouble, "change": change}
    return found


def slot_set(mesh, do, name):
    """One more public channel for a node on the USB cable, or one that this station has added away again. The others are never written."""
    known = slots().get(mesh) if isinstance(mesh, str) else None
    if known is None or do not in ("add", "remove") or not isinstance(name, str):
        raise Problem("Only for a Meshtastic node on the USB cable of this station")
    if known["trouble"]:
        raise Problem(known["trouble"])
    there = {c["name"]: c for c in known["channels"]}
    if do == "add":
        if not name or name != " ".join(name.split()) or not name.isprintable():
            raise Problem("Type a name, without a space at its ends")
        if len(name.encode()) > SLOT_BYTES:
            raise Problem(f"The name is too long. {SLOT_BYTES} bytes fit, and letters like ä need two")
        if name.casefold() in ("admin", "gpio", "serial", "mqtt"):
            raise Problem("Meshtastic uses this name for something else")
        if name in there:
            raise Problem("The node has a channel with this name already")
        if not known["free"]:
            raise Problem("The node has no free place for one more channel")
    elif not there.get(name, {}).get("mine") or not there[name]["last"]:
        raise Problem("Only the last channel can be removed here, and only if this station has added it. Use the app")
    order = orders_in(ETC / "slots.json").get(mesh)
    added = order["added"] if order and order["device"] == sources()[mesh]["device"] else []
    give_order(ETC / "slots.json", mesh, {"do": do, "to": name, "added": sorted({c for c in added if c in there} | {name})}, "slot")
    if do == "add":
        forget_channel(mesh, name)
    return {"message": ""}


def forget_channel(mesh, name):
    """A new channel is off, also when there was one with the same name before."""
    old = {f"{index}:{name}:public" for index in range(SLOTS)}
    chosen, answers = ticker_choice(), replies()
    if old & set(chosen[mesh]):
        save(ETC / "ticker.json", json.dumps({**chosen, mesh: [c for c in chosen[mesh] if c not in old]}), 0o644)
    if old & set(answers["channels"][mesh]):
        save(ETC / "reply.json", json.dumps({**answers, "channels": {**answers["channels"], mesh: [c for c in answers["channels"][mesh] if c not in old]}}), 0o644)


def info():
    network = connections()
    used = [c["ip"] for c in network.values() if c["used"] and c["ip"]]
    disk = shutil.disk_usage("/")
    return {
        "panel": installed(),
        "address": used or run("hostname", "-I", check=False).split()[:1],
        "freeGb": round(disk.free / 1e9, 1),
        "wifi": wifi_name(),
        "network": network,
        "job": job_state(),
        "binding": bind_state(),
        "sources": {mesh: {**source, "label": nodes().label(mesh, source)} for mesh, source in sources().items()},
        "radios": radios(),
        "ticker": ticker_info(),
        "throughOpenClaw": through_openclaw(),
        "show": show(),
        "reply": replies(),
        "private": private(),
        "tools": tools(),
        "presets": presets(),
        "slots": slots(),
        "experimental": experimental(),
        "apps": apps(),
        "flash": flash_info(),
        "autoUpdates": auto_updates(),
        "timeServer": time_server(),
        "brightness": brightness(),
        "night": night(),
        "settingsTodo": settings_todo(),
        "setUp": (ETC / "setup-done").exists(),
    }


def setup_done():
    save(ETC / "setup-done", "", 0o644)
    return {"message": "You find the assistant here when you need it again"}


def display_set(turned):
    """Many stands hold the display the other way round. server.py tells the panel, which turns picture and touch."""
    if not isinstance(turned, bool):
        raise Problem("Bad request")
    if turned:
        save(ETC / "display-turned", "", 0o644)
    else:
        (ETC / "display-turned").unlink(missing_ok=True)
    return {"turned": turned, "message": "Picture turned"}


def backlight():
    """The brightness file of the display and its highest value. HDMI displays have none."""
    for folder in sorted(BACKLIGHT.glob("*")):
        with contextlib.suppress(OSError, ValueError):
            return folder / "brightness", int((folder / "max_brightness").read_text())
    return None, 0


def night():
    """The two times of the night. A display without a brightness setting has them, too, to be dark at night."""
    times = {"from": "22:00", "to": "07:00"}
    with contextlib.suppress(OSError, ValueError):
        plan = json.loads((ETC / "brightness.json").read_text())
        times.update({name: plan[name] for name in times if name in plan})
    return times


def night_set(ask):
    times = {name: ask.get(name, value) for name, value in night().items()}
    if brightness():
        return brightness_set(times)
    if not are_times(times):
        raise Problem("Bad request")
    save(ETC / "brightness.json", json.dumps(times), 0o644)
    return {"brightness": None, "night": times, "message": ""}


def are_times(plan):
    return all(isinstance(plan[n], str) and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", plan[n]) for n in ("from", "to")) and plan["from"] != plan["to"]


def brightness():
    """Day and night level in percent, or nothing for a display without this setting."""
    file, top = backlight()
    if not file or top <= 0:
        return None
    plan = {"day": max(10, round(100 * int(file.read_text()) / top)), "night": 20, "on": False, "from": "22:00", "to": "07:00", "wake": False}
    with contextlib.suppress(OSError, ValueError):
        plan.update(json.loads((ETC / "brightness.json").read_text()))
    return plan


def is_night(plan, now):
    """now is "HH:MM". The night usually crosses midnight."""
    if plan["from"] <= plan["to"]:
        return plan["from"] <= now < plan["to"]
    return now >= plan["from"] or now < plan["to"]


def brightness_apply():
    """The timer runs this at both ends of the night, after a start and when the clock was set."""
    file, top = backlight()
    if file and top > 0 and (ETC / "brightness.json").exists():
        plan = brightness()
        night = plan["on"] and is_night(plan, time.strftime("%H:%M"))
        file.write_text(str(max(1, round(top * plan["night" if night else "day"] / 100))))


def wake():
    """A new message at night: as bright as on the day for half a minute. The way back is arranged first, so that it never stays bright."""
    plan = brightness()
    if plan and plan["on"] and plan["wake"] and is_night(plan, time.strftime("%H:%M")):
        run("systemctl", "stop", f"{DIM_JOB}.timer", check=False)
        run("systemd-run", f"--unit={DIM_JOB}", "--collect", f"--on-active={WAKE_S}", "--timer-property=AccuracySec=1",
            "systemctl", "start", "mesh-station-brightness.service")
        file, top = backlight()
        file.write_text(str(max(1, round(top * max(plan["day"], plan["night"]) / 100))))
    return {"message": ""}


def night_timer(plan):
    lines = [f"OnCalendar=*-*-* {plan[n]}:00\n" for n in ("from", "to")] if plan["on"] else []
    save(NIGHT, "[Timer]\n" + "".join(lines), 0o644)
    run("systemctl", "daemon-reload")
    run("systemctl", "restart", "mesh-station-brightness.timer")


def brightness_set(ask):
    before = brightness()
    if before is None:
        raise Problem("This display has no brightness setting")
    plan = {name: ask.get(name, value) for name, value in before.items()}
    levels = all(type(plan[n]) is int and 10 <= plan[n] <= 100 for n in ("day", "night"))  # never dark, or nobody finds the way back
    if not levels or not are_times(plan) or not all(isinstance(plan[n], bool) for n in ("on", "wake")):
        raise Problem("Bad request")
    save(ETC / "brightness.json", json.dumps(plan), 0o644)
    if [plan[n] for n in ("on", "from", "to")] != [before[n] for n in ("on", "from", "to")]:
        night_timer(plan)
    brightness_apply()
    return {"brightness": plan, "night": night(), "message": ""}


# ---- time ---------------------------------------------------------------------

def time_server():
    """The server that somebody chose, or nothing: then the system uses its own."""
    try:
        found = re.search(r"^NTP=(\S+)$", TIMESYNC.read_text(), re.M)
    except OSError:
        return ""
    return found.group(1) if found else ""


def zones():
    """Daylight saving comes with the zone, so there is no setting for it."""
    return {"zones": [z for z in run("timedatectl", "list-timezones").split() if ZONES.fullmatch(z)]}


def zone_set(zone):
    if zone not in zones()["zones"]:
        raise Problem("This time zone is not known")
    run("timedatectl", "set-timezone", zone)
    return {"message": "Time zone saved"}


def time_server_set(host):
    if host == "":
        TIMESYNC.unlink(missing_ok=True)
    elif isinstance(host, str) and HOST_NAME.fullmatch(host):
        save(TIMESYNC, f"[Time]\nNTP={host}\n", 0o644)
    else:
        raise Problem("The address is not valid")
    run("systemctl", "restart", "systemd-timesyncd.service")
    return {"message": "Saved. It can take a minute until the server answers."}


def restart():
    with exclusive():
        run("systemctl", "--no-block", "reboot")
    return {"message": "Restarting"}


def shut_down():
    """Only somebody at the power supply can start it again, so nothing but a person at the display asks for this."""
    with exclusive():
        run("systemctl", "--no-block", "poweroff")
    return {"message": "Shutting down"}


def request(raw):
    try:
        ask = json.loads(raw)
        action = ask.get("action")
    except (ValueError, AttributeError):
        raise Problem("Bad request") from None
    if action == "pin-first":
        return first_pin(ask.get("pin"))
    if action == "wifi-again":  # without the PIN: it changes no setting and does nothing while the WiFi works
        with exclusive():
            return wifi_again()
    if action == "wake":  # the same: it does nothing unless the owner has switched it on
        return wake()
    if action == "reply":  # it checks the PIN itself, when the settings ask for it before each message
        return reply(ask)
    if action == "tool":  # the same, before each request on the air
        return tool(ask)
    if action == "private-read":  # the same, while the texts are hidden
        return private_read(ask)
    check_pin(ask.get("pin"))
    if action == "info":
        return info()
    if action == "wifi-list":
        return wifi_list()
    if action == "usb-list":
        return usb_list()
    if action == "wifi-set":
        with exclusive():
            return wifi_set(ask.get("ssid"), ask.get("password", ""))
    if action == "wifi-join":
        with exclusive():
            return wifi_join(ask.get("ssid"))
    if action == "address-set":
        with exclusive():
            return address_set(ask.get("kind"), ask.get("manual"), ask.get("ip"), ask.get("mask"), ask.get("router"), ask.get("dns"))
    if action == "flash-start":
        return flash_start(ask.get("task"), ask.get("node"), ask.get("item"))
    if action == "station-check":
        return station_check()
    if action == "security-check":
        return {"checks": audit().audit()}
    if action == "auto-update-set":
        return auto_update_set(ask.get("what"), ask.get("on"))
    if action == "night-set":
        return night_set(ask)
    if action == "brightness-set":
        return brightness_set(ask)
    if action == "zone-list":
        return zones()
    if action == "zone-set":
        return zone_set(ask.get("zone"))
    if action == "time-server-set":
        return time_server_set(ask.get("host"))
    if action == "display-set":
        return display_set(ask.get("turned"))
    if action == "radio-add":
        return radio_add(ask.get("device"), ask.get("tune"))
    if action == "radio-remove":
        return radio_remove(ask.get("radio"))
    if action == "radio-set":
        with exclusive():
            return radio_set(ask.get("radio"), ask.get("tune"), ask.get("here"))
    if action == "settings-find":
        return settings_found()
    if action == "settings-load":
        return settings_load(ask.get("file"), ask.get("mark"))
    if action == "settings-seen":
        return settings_seen()
    if action in JOBS and action not in ("flash", "auto-update"):
        return start_job(action)
    if action == "restart":
        return restart()
    if action == "shut-down":
        return shut_down()
    if action == "bind-start":
        return bind_start()
    if action == "bind-stop":
        return bind_stop()
    if action == "unbind":
        return unbind()
    if action == "source-set":
        with exclusive():  # it restarts the reader, which must stay off while a node is flashed
            return source_set(ask.get("mesh"), ask.get("mode"), ask.get("host", ""), ask.get("port"), ask.get("device"))
    if action == "source-add":
        with exclusive():
            return source_add(ask.get("mesh"), ask.get("mode"), ask.get("host", ""), ask.get("port"), ask.get("device"))
    if action == "source-remove":
        with exclusive():
            return source_remove(ask.get("mesh"))
    if action == "source-name":
        return source_name(ask.get("mesh"), ask.get("name"))
    if action == "ticker-set":
        return ticker_set(ask.get("mesh"), ask.get("channel"), ask.get("on"))
    if action == "show-set":
        return show_set(ask.get("first"), ask.get("part"), ask.get("on"), ask.get("channel"), ask.get("map"), ask.get("quiet"), ask.get("mesh"), ask.get("stations"),
                        **{part: ask.get(part) for part in ("look", "chinese", "gps")})
    if action == "own-map":
        return own_map(ask.get("do"), **{key: ask.get(key) for key in ("id", "east", "north", "text", "town", "street", "square")})
    if action == "reply-set":
        return reply_set(ask.get("on"), ask.get("pinEach"), ask.get("mesh"), ask.get("channel"), ask.get("allowed"), ask.get("quick"))
    if action == "private-set":
        return private_set(ask.get("on"), ask.get("hide"), ask.get("reply"), ask.get("first"), ask.get("pinEach"))
    if action == "preset-set":
        return preset_set(ask.get("mesh"), ask.get("to"))
    if action == "slot-set":
        return slot_set(ask.get("mesh"), ask.get("do"), ask.get("name"))
    if action == "tools-set":
        return tools_set(ask.get("on"), ask.get("pinEach"))
    if action == "experimental-set":
        return experimental_set(ask.get("acars"))
    if action == "apps-set":
        return apps_set(ask.get("on"), ask.get("strangers"))
    if action == "apps-add":
        return apps_add()
    if action == "apps-name-set":
        return apps_name_set(ask.get("name"), ask.get("token"), ask.get("accepted"))
    if action == "apps-router":
        return apps_router()
    if action == "apps-name-remove":
        return apps_name_remove()
    if action == "apps-remove":
        return apps_remove(ask.get("app"))
    if action == "addon-wish":
        return addon_wish(ask.get("addon"), ask.get("wish"))
    if action == "setup-done":
        return setup_done()
    raise Problem("Unknown action")


def main():
    if os.geteuid() != 0 and "MESH_STATION_ETC" not in os.environ:
        sys.exit("Run this with sudo.")
    os.umask(0o022)
    args = sys.argv[1:]
    if args == ["set-pin"]:
        return set_pin()
    if args == ["rollback"]:
        try:
            with exclusive():
                print(rollback())
        except Problem as error:
            sys.exit(str(error))
        return 0
    if args == ["security-check"]:
        return audit().main()
    if args == ["ssh-keys-only"]:
        return ssh_keys_only()
    if args == ["turn-display"]:
        display_set(not (ETC / "display-turned").exists())
        print("Picture turned. The display follows within ten seconds.")
        return 0
    if args == ["brightness"]:
        return brightness_apply()
    if args == ["auto-update"]:
        try:
            print(start_job("auto-update")["message"])
        except Problem as error:
            sys.exit(str(error))
        return 0
    if args == ["flash-node"]:
        return flash_node()
    if len(args) == 2 and args[0] == "flash-forget":
        return flash_forget(args[1])
    if len(args) >= 2 and args[0] == "job" and args[1] in JOBS:
        return run_job(*args[1:])
    if args == ["apps-certificate"]:
        return apps_certificate()
    if args == ["bind-listen"]:
        return bind_listen()
    if args == ["request"]:
        try:
            answer = {"ok": True, **request(sys.stdin.read(4096))}
        except Problem as error:
            answer = {"ok": False, "message": str(error)}
        except Exception as error:
            print(repr(error), file=sys.stderr)
            answer = {"ok": False, "message": f"Failed: {type(error).__name__}"}
        print(json.dumps(answer))
        return 0
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
