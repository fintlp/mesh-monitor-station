#!/usr/bin/env python3
"""Mesh monitor station: a real certificate for the address that AI apps use, only after somebody has entered a DuckDNS name.

  python3 certificate.py                 looks if the address or the certificate needs something, every ten minutes
  python3 certificate.py hook WHAT ...   dehydrated asks here for the proof that the name is ours

The name points to the address of the station in the home network. Let's Encrypt never connects to the station: it looks for
a word that DuckDNS holds for this name. So no port has to be open. It runs as a user of its own and sees none of the
settings but the name and its token. The certificate goes into its own folder, and admin.py brings it to apps.py.
"""
import contextlib
import functools
import http.client
import importlib.util
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

NAMES = os.environ.get("MESH_STATION_NAMES", "https://www.duckdns.org/update")
AUTHORITY = os.environ.get("MESH_STATION_AUTHORITY", "letsencrypt")
WAIT_S = int(os.environ.get("MESH_STATION_NAMES_WAIT", "30"))  # until every name server of DuckDNS knows the word
STATE = Path(os.environ.get("STATE_DIRECTORY", "/nonexistent"))
CREDENTIAL = Path(os.environ.get("CREDENTIALS_DIRECTORY", "/nonexistent")) / "name"
HOME = [ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]  # privacy-guard: allow
DAY = 24 * 3600
AGAIN_S = (15 * 60, 3600, 6 * 3600, DAY)  # after a fault. Let's Encrypt allows only a few tries in an hour


def part(name):
    """Another file of the station. The programs run isolated, so Python does not look beside them."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


write = functools.partial(part("writer").write, mark=".new-")


class Fault(Exception):
    """One of the words that the display knows: home, names, token, authority."""


def own():
    told = json.loads(CREDENTIAL.read_text())
    return told["name"], told["token"]


def ask_names(**more):
    """Says no word about the fault itself: the address holds the token."""
    name, token = own()
    try:
        with urllib.request.urlopen(f"{NAMES}?{urllib.parse.urlencode({'domains': name, 'token': token, **more})}", timeout=30) as answer:
            if answer.read(100).strip() != b"OK":
                raise Fault("token")
    except (OSError, ValueError, http.client.HTTPException):
        raise Fault("names") from None


def home_address():
    """The address that this computer has in the home network. No packet leaves for it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as way:
        try:
            way.connect(("192.0.2.1", 9))
            found = way.getsockname()[0]
        except OSError:
            raise Fault("home") from None
    if not any(ipaddress.ip_address(found) in net for net in HOME):
        raise Fault("home")
    return found


def times(file):
    """From when until when the certificate counts, or None."""
    done = subprocess.run(["openssl", "x509", "-noout", "-startdate", "-enddate", "-in", str(file)], capture_output=True, text=True, check=False)
    found = re.findall(r"=(.+)", done.stdout)
    return [ssl.cert_time_to_seconds(one) for one in found] if done.returncode == 0 and len(found) == 2 else None


def due(name, now):
    """A third of the time left is the moment to renew. The time gets shorter every year, so no number of days stands here."""
    counts = times(STATE / "certs" / f"{name}.duckdns.org" / "fullchain.pem")
    return counts is None or not (STATE / "live.pem").exists() or counts[1] - now < (counts[1] - counts[0]) / 3


def fetch(name):
    """dehydrated from Debian does the talking with Let's Encrypt. The owner has accepted the terms on the display."""
    hook = STATE / "hook"
    hook.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{Path(__file__).resolve()}" hook "$@"\n')
    hook.chmod(0o700)
    (STATE / "config").write_text(f'BASEDIR="{STATE}"\nCA="{AUTHORITY}"\nCHALLENGETYPE="dns-01"\nHOOK="{hook}"\nKEY_ALGO="prime256v1"\n')
    for what in (["--register", "--accept-terms"], ["--cron", "--force", "--domain", f"{name}.duckdns.org"]):
        for _ in range(3):
            try:
                done = subprocess.run(["dehydrated", *what, "--config", str(STATE / "config")], capture_output=True, text=True, timeout=400, check=False)
            except subprocess.TimeoutExpired:
                raise Fault("authority") from None
            if "acme:error:badNonce" not in done.stderr + done.stdout:  # an old number in the talk. It is meant to be asked again, and dehydrated does not do that
                break
        if done.returncode != 0:
            break
    if done.returncode != 0:
        print((done.stderr or done.stdout).replace(own()[1], "TOKEN")[-1500:], file=sys.stderr, flush=True)
        raise Fault("authority")
    folder = STATE / "certs" / f"{name}.duckdns.org"
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(folder / "fullchain.pem", folder / "privkey.pem")  # they belong together
    write(STATE / "live.pem", (folder / "privkey.pem").read_text() + (folder / "fullchain.pem").read_text())


def look(now):
    for left in STATE.glob(".new-*"):  # of a write that was cut off by a power cut. It can hold the private key. Not in main(): the hook runs while this program works
        with contextlib.suppress(OSError):
            left.unlink()
    try:
        kept = json.loads((STATE / "status.json").read_text())
    except (OSError, ValueError):
        kept = {}
    name, _ = own()
    if kept.get("name") != name:
        kept = {"name": name}
        (STATE / "live.pem").unlink(missing_ok=True)
    if kept.get("next", 0) > now and kept["next"] - now <= AGAIN_S[-1]:
        return
    try:
        address = home_address()
        if kept.get("address") != address or now - kept.get("told", 0) > DAY:
            ask_names(ip=address)
            kept.update(address=address, told=now)
        if due(name, now):
            fetch(name)
        kept.update(until=times(STATE / "certs" / f"{name}.duckdns.org" / "fullchain.pem")[1], fault=None, faults=0, next=0)
    except Fault as fault:
        many = kept.get("faults", 0)
        kept.update(fault=str(fault), faults=many + 1, next=now + (600 if str(fault) == "home" else AGAIN_S[min(many, len(AGAIN_S) - 1)]))
    write(STATE / "status.json", json.dumps(kept))


def hook(what, *more):
    if what == "deploy_challenge":
        ask_names(txt=more[2])
        time.sleep(WAIT_S)
    elif what == "clean_challenge":
        ask_names(txt="", clear="true")


def main():
    os.umask(0o077)
    if sys.argv[1:2] == ["hook"]:
        try:
            return hook(*sys.argv[2:])
        except Fault as fault:
            sys.exit(f"name: {fault}")
    look(time.time())


if __name__ == "__main__":
    main()
