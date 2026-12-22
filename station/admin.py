#!/usr/bin/env python3
"""Mesh monitor station: the settings behind the cog wheel.

Runs as root on the display computer, started by server.py through one
sudo rule. Every action needs the PIN, and this script checks it itself, so the
web page and the server cannot do anything without it.

  sudo mesh-station-admin set-pin     set or change the PIN (6 to 12 digits)
  sudo mesh-station-admin rollback    go back to the version before the last update

For Raspberry Pi OS (NetworkManager, apt, systemd).
"""
import contextlib
import fcntl
import getpass
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ETC = Path(os.environ.get("MESH_STATION_ETC", "/etc/mesh-station"))
OPT = Path(os.environ.get("MESH_STATION_OPT", "/opt/mesh-station"))
STATE = Path(os.environ.get("MESH_STATION_STATE", "/var/lib/mesh-station-admin"))
NM_DIR = Path(os.environ.get("MESH_STATION_NM", "/etc/NetworkManager/system-connections"))
DATA = Path(os.environ.get("MESH_STATION_DATA", "/var/lib/mesh-station/data.json"))
DIRECT_SERVICES = ["mesh-station-direct.service"]
SERVICES = ["mesh-station-server.service", "mesh-station-kiosk.service"]
JOB = "mesh-station-job"
BIND_JOB = "mesh-station-bind"
BIND_PORT = int(os.environ.get("MESH_STATION_BIND_PORT", "8138"))
BIND_S = 5 * 60
SERIAL = Path(os.environ.get("MESH_STATION_SERIAL", "/dev/serial/by-id"))
BIND_TRIES = 3
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0 O 1 I L
HOST_KEY = Path(os.environ.get("MESH_STATION_HOST_KEY", "/etc/ssh/ssh_host_ed25519_key.pub"))
# The only place updates come from. Not a setting, so that nothing on the station can point it elsewhere.
SOURCE = ("fintlp/mesh-monitor-station", "station")
# The maintainer's public key. Every update must be signed with it, see scripts/sign-release.sh.
SIGNERS = Path(__file__).resolve().with_name("release-signers")
MESHES = {"meshtastic": 4403, "meshcore": 5000}
MAX_TRIES = 5
LOCKED_S = 5 * 60
TAG = re.compile(r"v(20\d\d)\.(\d{1,2})\.(\d{1,4})")
USB_NAME = re.compile(r"usb-[A-Za-z0-9_.:+-]{1,200}")
FILE_NAME = re.compile(r"[a-z0-9][a-z0-9.-]{0,60}")


class Problem(Exception):
    """Shown on the panel."""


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


def set_pin():
    pin = getpass.getpass("New PIN (6 to 12 digits): ")
    if not re.fullmatch(r"[0-9]{6,12}", pin):
        sys.exit("The PIN needs 6 to 12 digits.")
    if getpass.getpass("Again: ") != pin:
        sys.exit("The two entries differ.")
    salt = os.urandom(16)
    save(ETC / "pin.json", json.dumps({"salt": salt.hex(), "hash": pin_hash(pin, salt)}))
    (STATE / "tries.json").unlink(missing_ok=True)
    print("PIN saved.")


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
            raise Problem("No PIN set. Run: sudo mesh-station-admin set-pin") from None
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


def wifi_list():
    best = {}
    for line in run("nmcli", "-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID", "device", "wifi", "list", "--rescan", "yes").splitlines():
        parts = split_terse(line)
        if len(parts) < 4 or not parts[3]:
            continue
        ssid = ":".join(parts[3:])
        entry = {"ssid": ssid, "signal": int(parts[1] or 0), "secure": parts[2] not in ("", "--"), "active": parts[0] == "*"}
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
        return wifi_device()[1]
    except Problem:  # a station on a network cable
        return ""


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


def new_code():
    letters = "".join(secrets.choice(CODE_LETTERS) for _ in range(12))
    return "-".join(letters[i:i + 4] for i in (0, 4, 8))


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
    DATA.unlink(missing_ok=True)  # so that a mesh can be read directly from now on
    return {"message": "The gateway can no longer send data"}


# ---- where the numbers come from ----------------------------------------------

def sources():
    """Per mesh: through the gateway (default), from the node over the network or USB, or off."""
    try:
        stored = json.loads((ETC / "sources.json").read_text())
    except (OSError, ValueError):
        stored = {}
    return {mesh: {"mode": "gateway", "host": "", "port": port, **stored.get(mesh, {})} for mesh, port in MESHES.items()}


def usb_list():
    """Serial devices by their fixed name, so that a node keeps its place when cables are moved."""
    try:
        names = sorted(p.name for p in SERIAL.iterdir() if USB_NAME.fullmatch(p.name))
    except OSError:
        names = []
    used = {s["device"]: mesh for mesh, s in sources().items() if s["mode"] == "usb"}
    return {"devices": [{"id": n, "usedBy": used.get(n)} for n in names[:10]]}


def source_set(mesh, mode, host="", port=None, device=None):
    if mesh not in MESHES or mode not in ("gateway", "direct", "usb", "off"):
        raise Problem("Bad request")
    entry = {"mode": mode}
    if mode == "direct":
        if not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", host):
            raise Problem("The address is not valid")
        if re.fullmatch(r"[0-9.]+", host):
            try:
                ipaddress.IPv4Address(host)
            except ValueError:
                raise Problem("The IP address is not valid") from None
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise Problem("The port must be between 1 and 65535")
        entry.update(host=host, port=port)
    if mode == "usb":
        found = {d["id"]: d["usedBy"] for d in usb_list()["devices"]}
        if device not in found:
            raise Problem("This USB device is not connected")
        if found[device] not in (None, mesh):
            raise Problem("The other mesh uses this USB device")
        entry["device"] = device
    if mode in ("direct", "usb") and mesh in gateway_meshes():
        raise Problem("OpenClaw uses this mesh. A node serves one connection, so read it through OpenClaw.")
    stored = {name: {k: v for k, v in s.items()} for name, s in sources().items()}
    stored[mesh] = entry
    save(ETC / "sources.json", json.dumps(stored), 0o644)
    run("systemctl", "restart", *DIRECT_SERVICES)
    return {"message": "Saved"}


def gateway_meshes():
    """Meshes the bound gateway reported in the last day."""
    try:
        if time.time() - DATA.stat().st_mtime > 24 * 3600:
            return set()
        return {n.get("id") for n in json.loads(DATA.read_text())["networks"]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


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
    tag = json.loads(download(f"https://api.github.com/repos/{repo}/releases/latest")).get("tag_name")
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        raise Problem("The latest release has an unknown version")
    return tag, f"https://raw.githubusercontent.com/{repo}/{tag}/{folder}"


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


def panel_update():
    tag, base = latest_release()
    before = installed()
    if version_key(tag) <= version_key(before):
        return f"The station is up to date ({before})"
    try:
        manifest = download(f"{base}/MANIFEST")
        signature = download(f"https://github.com/{SOURCE[0]}/releases/download/{tag}/MANIFEST.sig", 10_000)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise Problem(f"Release {tag} has no signed station files") from None
        raise
    check_signature(tag, manifest, signature)
    new = OPT / "releases" / f".{tag}"
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    try:
        for line in manifest.decode().splitlines():
            want, name = line.split()
            if not FILE_NAME.fullmatch(name):
                raise Problem("The file list is not valid")
            data = download(f"{base}/{name}")
            if hashlib.sha256(data).hexdigest() != want:
                raise Problem(f"Checksum differs: {name}")
            (new / name).write_bytes(data)
            os.chmod(new / name, 0o644)
        for name in ("server.py", "admin.py"):
            compile((new / name).read_bytes(), name, "exec")
        os.chmod(new, 0o755)  # noqa: S103, the station user must read it
        final = OPT / "releases" / tag
        shutil.rmtree(final, ignore_errors=True)
        new.rename(final)
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    activate(tag, before)
    for old in (OPT / "releases").iterdir():
        if old.name not in (tag, before):
            shutil.rmtree(old, ignore_errors=True)
    return f"Station updated to {tag}"


def activate(version, before):
    switch_to(version)
    save(OPT / "previous", before, 0o644)
    run("systemctl", "restart", *DIRECT_SERVICES, *SERVICES)
    if not panel_answers():
        switch_to(before)
        run("systemctl", "restart", *DIRECT_SERVICES, *SERVICES)
        raise Problem(f"{version} did not start. {before} is running again.")


def rollback():
    try:
        before = (OPT / "previous").read_text().strip()
    except OSError:
        before = ""
    if not before or not (OPT / "releases" / before).is_dir():
        raise Problem("There is no earlier version")
    activate(before, installed())
    return f"Back on {before}"


def system_update():
    env = ["env", "DEBIAN_FRONTEND=noninteractive", "NEEDRESTART_MODE=l"]
    run(*env, "apt-get", "update", timeout=15 * 60)
    # Adds packages a new kernel needs, never removes one.
    run(*env, "apt-get", "-y", "-o", "Dpkg::Options::=--force-confold", "--with-new-pkgs", "upgrade", timeout=2 * 60 * 60)
    return "System updated. Restart to use a new kernel."


JOBS = {"system-update": system_update, "station-update": panel_update, "station-rollback": rollback}


def job_state():
    try:
        state = json.loads((STATE / "job.json").read_text())
    except (OSError, ValueError):
        return None
    if state.get("busy") and run("systemctl", "is-active", JOB, check=False).strip() not in ("active", "activating"):
        state.update(busy=False, ok=False, message="The job was interrupted. Start it again.")
    return state


def start_job(name):
    with exclusive():  # only a check; the job takes the locks itself
        pass
    save(STATE / "job.json", json.dumps({"name": name, "busy": True, "message": "Working"}))
    # Its own unit, because an update restarts the panel that asked for it.
    run("systemd-run", f"--unit={JOB}", "--collect", "/usr/bin/python3", "-I", str(Path(__file__).resolve()), "job", name)
    return {"message": "Started"}


def run_job(name):
    try:
        with exclusive():
            ok, message = True, JOBS[name]()
    except Problem as error:
        ok, message = False, str(error)
    except Exception as error:  # the panel must always get an answer
        ok, message = False, f"Failed: {type(error).__name__}"
        print(repr(error), file=sys.stderr)
    save(STATE / "job.json", json.dumps({"name": name, "busy": False, "ok": ok, "message": message}))
    return 0 if ok else 1


def info():
    disk = shutil.disk_usage("/")
    return {
        "panel": installed(),
        "address": run("hostname", "-I", check=False).split()[:1],
        "freeGb": round(disk.free / 1e9, 1),
        "wifi": wifi_name(),
        "job": job_state(),
        "binding": bind_state(),
        "sources": sources(),
        "setUp": (ETC / "setup-done").exists(),
    }


def setup_done():
    save(ETC / "setup-done", "", 0o644)
    return {"message": "You find the assistant here when you need it again"}


def restart():
    with exclusive():
        run("systemctl", "--no-block", "reboot")
    return {"message": "Restarting"}


def request(raw):
    try:
        ask = json.loads(raw)
        action = ask.get("action")
    except (ValueError, AttributeError):
        raise Problem("Bad request") from None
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
    if action in JOBS:
        return start_job(action)
    if action == "restart":
        return restart()
    if action == "bind-start":
        return bind_start()
    if action == "bind-stop":
        return bind_stop()
    if action == "unbind":
        return unbind()
    if action == "source-set":
        return source_set(ask.get("mesh"), ask.get("mode"), ask.get("host", ""), ask.get("port"), ask.get("device"))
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
    if len(args) == 2 and args[0] == "job" and args[1] in JOBS:
        return run_job(args[1])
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
