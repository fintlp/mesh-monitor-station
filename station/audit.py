#!/usr/bin/env python3
"""Mesh monitor station: the security check.

Looks at this computer and changes nothing. admin.py starts it as root:

  sudo mesh-station-admin security-check

It finds settings that were forgotten or changed. It is no virus scanner:
somebody who already has root rights could also change this file.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("/")  # the tests use another one
HERE = Path(__file__).resolve().parent
BIND_PORT, APPS_PORT = 8138, 8139
KNOWN_PORTS = {("udp", 5353): "name service", ("udp", 68): "address from the router", ("udp", 546): "address from the router", ("tcp", BIND_PORT): "pairing", ("tcp", APPS_PORT): "AI apps"}
UNUSED = {"bluetooth.service": "Bluetooth", "ModemManager.service": "ModemManager"}
AGAIN = "Run the installer again"
OK, TIP, BAD = "ok", "tip", "bad"


def run(*cmd):
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    return done.returncode, done.stdout


def output(*cmd):
    code, text = run(*cmd)
    if code != 0:
        raise RuntimeError(f"{cmd[0]} failed")
    return text


def enabled(unit):
    return run("systemctl", "is-enabled", unit)[1].strip() == "enabled"


def active(unit):
    return run("systemctl", "is-active", unit)[1].strip() == "active"


# ---- login ------------------------------------------------------------------

def sshd_settings():
    """What sshd really uses for a normal user, from all its files together."""
    found = {}
    for line in output("sshd", "-T", "-C", "user=root,host=x,addr=192.0.2.1").lower().splitlines():
        name, _, value = line.partition(" ")
        found.setdefault(name, []).append(value)
    return found


def ssh_ports():
    return {int(p) for p in sshd_settings().get("port", ["22"])}


def check_ssh_password():
    ssh = sshd_settings()
    if "yes" in ssh.get("passwordauthentication", ["yes"]) + ssh.get("kbdinteractiveauthentication", ["yes"]):
        return BAD, "SSH accepts a password. Whoever guesses it controls this computer.", "sudo mesh-station-admin ssh-keys-only"
    return OK, "SSH accepts keys only"


def check_ssh_root():
    if sshd_settings().get("permitrootlogin") != ["no"]:
        return BAD, "SSH lets the user root log in", AGAIN
    return OK, "SSH does not let the user root log in"


def check_passwords():
    empty = [line.split(":")[0] for line in (ROOT / "etc/shadow").read_text().splitlines() if line.split(":")[1:2] == [""]]
    if empty:
        return BAD, f"Login without a password: {', '.join(empty)}", f"sudo passwd {empty[0]}"
    return OK, "Every login needs a password or a key"


def check_sudo():
    files = [ROOT / "etc/sudoers", *sorted((ROOT / "etc/sudoers.d").glob("*"))]
    free = [f.name for f in files if f.is_file() and f.name != "mesh-station" and re.search(r"^[^#\n]*NOPASSWD", f.read_text(), re.M)]
    if free:
        return TIP, f"Your login gets root rights without a password ({', '.join(free)}). Protect your SSH key well."
    return OK, "Root rights need your password"


# ---- network ----------------------------------------------------------------

def firewall_ports():
    """The TCP ports our firewall lets in, or None when it is not working."""
    code, text = run("nft", "list", "table", "inet", "mesh_station")
    if code != 0 or not re.search(r"hook input [^\n]*policy drop", text):
        return None
    return {int(p) for part in re.findall(r"tcp dport (\{[^}]*\}|\d+) accept", text) for p in re.findall(r"\d+", part)}


def check_firewall():
    allowed = firewall_ports()
    if allowed is None:
        return BAD, "The firewall is off", AGAIN
    if not enabled("mesh-station-firewall.service"):
        return BAD, "The firewall will be off after the next restart", AGAIN
    if allowed != ssh_ports() | {BIND_PORT, APPS_PORT}:
        return BAD, "The firewall does not match the SSH port", AGAIN
    return OK, "The firewall lets in SSH, pairing, AI apps at home and the name service only"


def listeners():
    """Everything that can be reached from outside: protocol, port, program."""
    found = set()
    for line in output("ss", "-H", "-tulnp").splitlines():
        parts = line.split()
        address, _, port = parts[4].rpartition(":")
        if re.match(r"(127\.|\[?::1\b|\[?::ffff:127\.)", address) or address.endswith("%lo") or not port.isdigit():
            continue
        program = re.search(r'users:\(\("([^"]+)"', line)
        found.add((parts[0], int(port), program[1] if program else "unknown"))
    return sorted(found)


def check_ports():
    known = {**KNOWN_PORTS, **{("tcp", p): "SSH" for p in ssh_ports()}}
    found = listeners()
    other = [f"{program} ({kind} {port})" for kind, port, program in found if (kind, port) not in known and program != "avahi-daemon"]
    if other and firewall_ports() is None:
        return BAD, f"Can be reached from the network: {', '.join(other)[:140]}", AGAIN
    if other:
        return OK, f"The firewall blocks: {', '.join(other)[:140]}"
    names = sorted({known[kind, port] for kind, port, _ in found if (kind, port) in known})
    return OK, f"Open to the network: {', '.join(names) or 'nothing'}"


def check_unused():
    on = [name for unit, name in UNUSED.items() if active(unit)]
    for comm in (ROOT / "proc").glob("[0-9]*/comm"):
        try:
            if comm.read_text().startswith("rpi-connect"):
                on.append("Raspberry Pi Connect")
                break
        except OSError:  # the program ended meanwhile
            continue
    if on:
        return BAD, f"Not needed here, but running: {', '.join(on)}", AGAIN
    return OK, "Bluetooth and remote access through the cloud are off"


# ---- updates ----------------------------------------------------------------

def check_updates():
    try:
        days = (time.time() - (ROOT / "var/lib/apt/periodic/update-stamp").stat().st_mtime) / 86400
    except OSError:
        return TIP, "No automatic look for updates yet. The first one comes within a day."
    if days > 4:
        return BAD, f"The last automatic look for updates was {int(days)} days ago", "Check the network, then use System update"
    waiting = [line for line in output("apt-get", "-s", "-o", "Debug::NoLocking=true", "--with-new-pkgs", "upgrade").splitlines() if line.startswith("Inst ")]
    security = sum("Debian-Security" in line for line in waiting)
    if security:
        return BAD, f"{security} security updates are waiting", "Use System update"
    return OK, f"No security update is waiting. Other updates: {len(waiting)}"


def check_automatic():
    if not enabled("mesh-station-update.timer"):
        return TIP, "The weekly look for updates is off. Debian's security updates still come every day."
    try:
        auto = json.loads((ROOT / "etc/mesh-station/auto-updates.json").read_text())["system"]
    except (OSError, ValueError, KeyError):
        auto = True
    if not auto:
        return TIP, "System updates wait for your tap. Debian's security updates still come every day."
    return OK, "The system updates itself every week"


def restart_needed():
    """True when packages changed after the start. Until a restart, old versions can still be running."""
    started = int(re.search(r"^btime (\d+)", (ROOT / "proc/stat").read_text(), re.M)[1])
    return (ROOT / "var/lib/dpkg/status").stat().st_mtime > started


def check_restart():
    if restart_needed():
        return TIP, "Updates were installed since the last start. A restart puts them to use."
    return OK, "All installed updates are in use"


# ---- this station -----------------------------------------------------------

def only_root_writes(path):
    state = path.stat()
    return state.st_uid == 0 and not state.st_mode & 0o022


def check_program():
    wrong = []
    listed = dict(reversed(line.split()) for line in (HERE / "MANIFEST").read_text().splitlines())
    for name, want in listed.items():
        path = HERE / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != want or not only_root_writes(path):
            wrong.append(name)
    wrong += [p.name for p in HERE.iterdir() if p.name not in listed and p.name not in ("MANIFEST", "__pycache__")]
    # The installer wrote down the system files that it put in place.
    for line in (ROOT / "etc/mesh-station/installed").read_text().splitlines():
        want, name = line.split(maxsplit=1)
        path = ROOT / name.lstrip("/")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != want or not only_root_writes(path):
            wrong.append(name)
    if wrong:
        return BAD, f"Changed since the installation: {', '.join(wrong)[:140]}", AGAIN
    return OK, "The files of this station are unchanged"


def check_private():
    places = [ROOT / p for p in ("etc/mesh-station/pin.json", "etc/mesh-station/apps-keys.json", "etc/mesh-station/apps-name.json", "etc/mesh-station/apps-tls.pem",
                               "var/lib/mesh-station", "var/lib/mesh-station-admin", "var/lib/mesh-flash/backups", "var/lib/mesh-flash/firmware")]
    places += (ROOT / "etc/NetworkManager/system-connections").glob("*.nmconnection")
    places += (ROOT / "etc/ssh").glob("ssh_host_*_key")
    readable = [str(p.relative_to(ROOT)) for p in places if p.exists() and p.stat().st_mode & 0o077]
    if readable:
        return BAD, f"Other users can read: {', '.join(readable)[:140]}", f"sudo chmod go= /{readable[0]}"
    return OK, "PIN, WiFi password, keys and node backups are private"


def check_bound():
    try:
        name = json.loads((ROOT / "etc/mesh-station/binding.json").read_text())["name"]
    except FileNotFoundError:
        return OK, "No other computer may send data here"
    return OK, f"Only {name} may send data here, and nothing else"


def check_apps():
    try:
        on = json.loads((ROOT / "etc/mesh-station/apps.json").read_text())["on"] is True
        count = len(json.loads((ROOT / "etc/mesh-station/apps-keys.json").read_text()))
    except FileNotFoundError:
        on = False
    tls = ROOT / "etc/mesh-station/apps-tls.pem"
    encrypted = tls.exists() and tls.stat().st_size > 0
    running = active("mesh-station-apps.service")
    if running and not on:
        return BAD, "AI apps are switched off, but their program runs", "sudo systemctl disable --now mesh-station-apps.service"
    if not on:
        return OK, "No AI app can read this station"
    return OK, f"{count} AI app{'' if count == 1 else 's'} may read this station, in the home network only, {'encrypted' if encrypted else 'not encrypted'}"


CHECKS = [
    ("Password login", check_ssh_password), ("Root login", check_ssh_root), ("Accounts", check_passwords), ("Root rights", check_sudo),
    ("Firewall", check_firewall), ("Open ports", check_ports), ("Unused services", check_unused),
    ("Security updates", check_updates), ("Weekly update", check_automatic), ("Restart", check_restart),
    ("Station files", check_program), ("Private files", check_private), ("OpenClaw", check_bound), ("AI apps", check_apps),
]


def audit():
    found = []
    for title, check in CHECKS:
        try:
            state, text, *fix = check()
        except Exception as error:  # one broken check must not hide the others
            print(f"{title}: {error!r}", file=sys.stderr)
            state, text, fix = TIP, "Could not be checked", []
        found.append({"title": title, "state": state, "text": text, "fix": fix[0] if fix else ""})
    return sorted(found, key=lambda c: [BAD, TIP, OK].index(c["state"]))


def main():
    found = audit()
    if sys.argv[1:] == ["--json"]:
        print(json.dumps(found))
        return 0
    for check in found:
        print(f"{ {BAD: 'FIX', TIP: 'TIP', OK: 'ok '}[check['state']]}  {check['title']}: {check['text']}")
        if check["fix"]:
            print(f"       -> {check['fix']}")
    return int(any(check["state"] == BAD for check in found))


if __name__ == "__main__":
    sys.exit(main())
