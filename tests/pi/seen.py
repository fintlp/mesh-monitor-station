"""For update.sh, inside the simulated computer: what the page gets, before and after an update."""
import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

DATA = Path("/var/lib/mesh-station")
KEPT = Path("/tmp/seen.json")
HOUR = 3600
STATION = ["runuser", "-u", "mesh-station", "--"]
MESHES = ("meshtastic", "meshcore")


def look():
    """The nodes on the page with their history, and the settings that the settings pages show."""
    with urllib.request.urlopen("http://127.0.0.1:8137/data.json", timeout=10) as answer:
        networks = json.load(answer)["networks"]
    asked = subprocess.run([*STATION, "sudo", "-n", "/usr/local/sbin/mesh-station-admin", "request"], input=json.dumps({"action": "info", "pin": "123456"}), capture_output=True, text=True, check=True)
    info = json.loads(asked.stdout)
    return {"nodes": {one["id"]: {"error": one.get("error"), "connected": one["link"]["connected"], "history": one["history"]} for one in networks if one["id"] in MESHES},
            "settings": {name: info[name] for name in ("sources", "show", "reply", "private", "tools", "autoUpdates", "night")}}


def settled():
    """The station needs a moment to find out that a node does not answer."""
    for _ in range(60):
        found = look()
        if len(found["nodes"]) == len(MESHES) and all(node["history"]["days"] for node in found["nodes"].values()):
            return found
        time.sleep(1)
    raise SystemExit(f"not both nodes with their history: {json.dumps(found)[:600]}")


def missing(before, now, where=""):
    """What is no longer there or has changed. A new version may tell more than the one before."""
    if isinstance(before, dict) and isinstance(now, dict):
        return [line for key, value in before.items() for line in (missing(value, now[key], f"{where}/{key}") if key in now else [f"{where}/{key} is gone"])]
    return [] if before == now else [f"{where}: {json.dumps(before)[:200]} is now {json.dumps(now)[:200]}"]


def last_day(found, now):
    """The page shows the hours of the last day. The test may run past a full hour, so the oldest one may go meanwhile."""
    for node in found["nodes"].values():
        node["history"]["hours"] = [row for row in node["history"]["hours"] if datetime.fromisoformat(row[0]).timestamp() > now - 24 * HOUR]
    return found


def history():
    """Four days of numbers, as direct.py writes them: hour, noise, heard in an hour and in a day, channel, packets, battery."""
    hour = int(time.time() // HOUR)
    for mesh in MESHES:
        path = DATA / f"history-{mesh}.jsonl"
        path.write_text("".join(json.dumps([(hour - ago) * HOUR, -100 - ago % 7, 3 + ago % 4, 20 + ago % 5, 2.5, 40, 4.1]) + "\n" for ago in range(96, 0, -1)))
        subprocess.run(["chown", "mesh-station:mesh-station", str(path)], check=True)


def gateway():
    """One set of numbers from OpenClaw, through the program that its SSH key may start."""
    at = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime((time.time() // HOUR - ago) * HOUR))  # noqa: E731
    rows = [[at(ago), -100, 3, 2.5] for ago in range(20, 0, -1)]
    networks = [{"id": mesh, "label": mesh, "heard1h": 3, "heard24h": 20, "noiseDbm": -100, "channelPercent": 2.5, "botPercent": 0.2, "botLimitPercent": 9, "battery": {"usb": True},
                 "link": {"connected": True, "since": at(48)}, "latest": [], "history": {"hours": rows, "days": rows[:4]}} for mesh in MESHES]
    subprocess.run([*STATION, "python3", "-I", "/opt/mesh-station/current/server.py", "receive"], input=json.dumps({"version": 1, "networks": networks}), text=True, check=True)


def compare():
    found, now = settled(), time.time()
    lines = missing(last_day(json.loads(KEPT.read_text()), now), last_day(found, now))
    print("\n".join(lines))
    return 1 if lines else 0


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "remember":
        KEPT.write_text(json.dumps(settled()))
    else:
        sys.exit({"history": history, "gateway": gateway, "compare": compare}[what]())
