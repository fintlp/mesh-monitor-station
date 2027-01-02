"""Mesh monitor station: the settings as one file on a USB stick, so that a broken memory card is no drama.

A part of admin.py, which hands itself over as `a`. The file is JSON with plain names, so that anybody can read it.

  collect   what goes into the file. No password, no key and no PIN, only a list of what to enter again
  check     reads such a file. Somebody may have changed it, so nothing counts before the whole file is right
  apply     puts it in place, or leaves everything as it was
  stick     the one USB stick that is plugged in

Loading never switches on what sends on the air: the file names it, and somebody at the display decides once more.
"""
import contextlib
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import time
from pathlib import Path

WHAT = "Settings of a Mesh Monitor Station"
FORMAT = 1
MOST = 64 * 1024  # bytes
LISTED = 20
FILE = re.compile(r"mesh-station-settings[A-Za-z0-9 ()._-]{0,60}\.json")
RADIO_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,15}")  # as in radio-install.sh
RADIO_DRIVERS = ("ferrite1", "rfoundry1")  # the first one is not written into the file, so that an older station can read it
WAYS = {"openclaw": "gateway", "network": "direct", "usb": "usb", "off": "off"}
PLACES = ("town", "street", "square", "point")
PIN, WIFI, ADDRESS, PAIRING = "PIN of the station", "WiFi password", "Fixed address of the station", "Pairing with OpenClaw"
# The words of a file reach the display only if they stand here.
ENTER = (PIN, WIFI, ADDRESS, PAIRING, "Keys of the AI apps", "DuckDNS name and token", "Nodes for flashing", "Add-on Satellites", "Add-on Pager")
SWITCH = ("Replies on channels", "Direct messages", "Requests on the air", "AI apps", "ACARS", "Street map")
SENDS = SWITCH[:3]  # off after each loading, also when they were on before
ID = re.compile(r"(\d{1,3}):(.*):(public|private|openclaw)", re.S)


# ---- what goes into the file ----------------------------------------------------

def channel(stored):
    found = ID.fullmatch(stored)
    return {"slot": int(found[1]), "name": found[2], "kind": found[3]} if found else None


def collect(a):
    show, sources, chosen, replies = a.show(), a.sources(), a.ticker_choice(), a.replies()
    zone = a.run("timedatectl", "show", "-p", "Timezone", "--value").strip()
    zone = "UTC" if zone in ("Etc/UTC", "Universal", "Zulu") else zone
    nodes = {}
    for mesh, source in sources.items():
        way = next(name for name, mode in WAYS.items() if mode == source["mode"])
        nodes[mesh] = {"name": a.nodes().label(mesh, source), "from": way}
        if way == "network":
            nodes[mesh] |= {"address": source["host"], "port": source["port"]}
        if way == "usb":
            nodes[mesh]["usbDevice"] = source["device"]
        channels = [c for c in map(channel, chosen[mesh]) if c and way != "off" and (c["kind"] == "openclaw") == (way == "openclaw")]
        nodes[mesh] |= {"numbersOnOverview": [part for part in show["numbers"][mesh] if part != "message"], "channelsShown": channels}
    brightness, night = a.brightness(), a.night()
    levels = {"day": brightness["day"], "night": brightness["night"], "darkerAtNight": brightness["on"]} if brightness else {}
    light = {**levels, "nightFrom": night["from"], "nightTo": night["to"], **({"brighterForNewMessage": brightness["wake"]} if brightness else {})}
    return {
        "file": WHAT,
        "format": FORMAT,
        "station": a.installed().removeprefix("v"),
        "saved": time.strftime("%Y-%m-%d %H:%M"),
        "private": "This file can tell where you live and which nodes you have. Do not post it.",
        "enterAgain": to_enter(a),
        "switchOnAgain": switched_on(a),
        "display": {"look": show["look"], "turned": (a.ETC / "display-turned").exists(), "firstPage": show["first"], "latestMessageOnOverview": "message" in show["overview"],
                    "hideMenuOnMessages": show.get("quiet") is True, "onlyChannel": channel(show.get("channel") or ""), "chineseKeys": show.get("chinese") is True,
                    "largeCardsOnOverview": show.get("large") is True, "brightness": light},
        "time": {**({"zone": zone} if a.ZONES.fullmatch(zone) else {}), "server": a.time_server()},
        "nodes": nodes,
        "radios": {number: {"name": one["name"], "usbDevice": one["device"], "mayTune": one["tune"], "besideTheStation": one["here"],
                            **({"driver": one["driver"]} if one["driver"] != RADIO_DRIVERS[0] else {})} for number, one in a.radios().items()},
        "map": {"shown": show.get("map") is True, "middle": middle(a)},
        "listOfStations": show.get("stations") is True,
        "gpsOfNodes": show.get("gps") is True,
        "quickAnswers": replies["quick"],
        "pinBeforeSending": {"replies": replies["pin"], "requestsOnTheAir": a.tools()["pin"]},
        "updates": {"installSystemUpdates": a.auto_updates()["system"], "installStationUpdates": a.auto_updates()["station"]},
    }


def middle(a):
    try:
        told = json.loads(a.DATA.with_name("map-place.json").read_text())
        return {"name": str(told.get("name") or ""), "kind": told["sort"] if told.get("sort") in PLACES else "point", "latitude": float(told["lat"]), "longitude": float(told["lon"])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def to_enter(a):
    network, there = a.connections(), lambda name: (a.ETC / name).exists()
    facts = {PIN: True, WIFI: bool(a.wifi_name()), ADDRESS: any(one.get("manual") for one in network.values()), PAIRING: there("binding.json"), "Keys of the AI apps": bool(a.apps_keys()),
             "DuckDNS name and token": there("apps-name.json"), "Nodes for flashing": bool(a.flash_nodes()), "Add-on Satellites": there("satellites.json"), "Add-on Pager": there("sdr.json")}
    return [words for words in ENTER if facts[words]]


def switched_on(a):
    facts = {"Replies on channels": a.replies()["on"], "Direct messages": a.private()["on"], "Requests on the air": a.tools()["on"], "AI apps": a.apps()["on"],
             "ACARS": bool((a.experimental() or {}).get("acars")), "Street map": a.DATA.with_name("streets-own.json").exists()}
    return [words for words in SWITCH if facts[words]]


def as_text(content):
    return json.dumps(content, indent=2, ensure_ascii=False) + "\n"


# ---- reading a file --------------------------------------------------------------

def check(a, raw):
    """The changes that this file asks for, all checked. A part that is not in the file stays as it is."""
    def wrong(where, why="this value is not possible"):
        return a.Problem(f"{re.sub(r'[^A-Za-z0-9 ,-]', '', where)[:60]}: {why}.")

    def part(told, where, names, needed=()):
        if not isinstance(told, dict):
            raise wrong(where)
        for name in told:
            if name not in names:
                raise wrong(f"{where}, {name}" if where else name, "the station does not know this. Is the file from a newer version")
        for name in needed:
            if name not in told:
                raise wrong(f"{where}, {name}", "this is missing")
        return told

    def one_of(told, where, right):
        if not any(told is value or type(told) is type(value) and told == value for value in right):  # 1 is not true
            raise wrong(where)
        return told

    def yes_no(told, where):
        return one_of(told, where, (True, False))

    def text(told, where, most):
        if not isinstance(told, str) or len(told) > most:
            raise wrong(where)
        return a.sibling("plain").plain(told, most)

    def whole(told, where, low, high):
        if type(told) is not int or not low <= told <= high:
            raise wrong(where, f"a number from {low} to {high} is needed")
        return told

    def several(told, where, most):
        if not isinstance(told, list) or len(told) > most:
            raise wrong(where)
        return told

    def device(told, where):
        if not a.sibling("usb").right(told):
            raise wrong(where)
        return told

    def channel_id(told, where, kinds):
        told = part(told, where, ("slot", "name", "kind"), ("slot", "name", "kind"))
        name = told["name"]
        if not isinstance(name, str) or len(name) > 60:
            raise wrong(where)
        return f"{whole(told['slot'], where, 0, 999)}:{name}:{one_of(told['kind'], where, kinds)}"

    if len(raw) > MOST:
        raise a.Problem("This file is too big for the settings of a station.")
    try:
        told = json.loads(raw.decode("utf-8-sig"))  # some editors put a mark at the start
    except (ValueError, RecursionError):
        raise a.Problem("The station cannot read this file. If somebody has changed it, a comma or a quotation mark may be missing.") from None
    if not isinstance(told, dict) or told.get("file") != WHAT:
        raise a.Problem("This is not a file with the settings of a station.")
    if told.get("format") != FORMAT:
        raise a.Problem("This file is from a newer version of the station. Update this one first." if type(told.get("format")) is int and told["format"] > FORMAT else "This file has an unknown format.")
    part(told, "", ("file", "format", "station", "saved", "private", "enterAgain", "switchOnAgain", "display", "time", "nodes", "radios", "map", "listOfStations", "gpsOfNodes",
                    "quickAnswers", "pinBeforeSending", "updates"))
    plan = {"files": {}, "radios": [], "gone": [], "todo": [], "about": {"saved": text(told.get("saved", ""), "saved", 20), "station": text(told.get("station", ""), "station", 20)}}
    show, now = a.show(), a.sources()
    known_radios = a.radios()

    # ---- the nodes and the radios. No two of them may use the same address or cable
    used, addresses, stored = {}, set(), None
    if "nodes" in told:
        names, chosen, numbers = set(), {}, {}
        stored = {mesh: {"mode": "off"} for mesh in a.MESHES}
        for mesh, node in part(told["nodes"], "nodes", [m for m in told["nodes"] if a.nodes().right(m)] if isinstance(told["nodes"], dict) else ()).items():
            where = f"nodes, {mesh}"
            part(node, where, ("name", "from", "address", "port", "usbDevice", "numbersOnOverview", "channelsShown"), ("from",))
            way = WAYS[one_of(node["from"], f"{where}, from", WAYS if a.nodes().first(mesh) else ("network", "usb"))]
            entry = {"mode": way}
            if way == "direct":
                a_port = whole(node.get("port", a.nodes().PORTS[a.nodes().kind(mesh)]), f"{where}, port", 1, 65535)
                try:
                    a.right_host(node.get("address"))
                except a.Problem as error:
                    raise wrong(f"{where}, address", str(error)) from None
                entry |= {"host": node["address"], "port": a_port}
                if (place := (entry["host"].lower(), a_port)) in addresses:
                    raise wrong(where, "another node has this address")
                addresses.add(place)
            if way == "usb":
                entry["device"] = device(node.get("usbDevice"), f"{where}, usbDevice")
                if entry["device"] in used:
                    raise wrong(where, "another node has this USB device")
                used[entry["device"]] = mesh
            if way in a.nodes().READ_HERE and mesh in a.gateway_meshes():
                raise wrong(where, "OpenClaw uses this mesh now. Unbind it first, or ask your agent to leave this mesh out")
            name = text(node.get("name", ""), f"{where}, name", a.nodes().NAME)
            if way != "off" and name and name != a.nodes().label(mesh):
                entry["name"] = name
            called = a.nodes().label(mesh, entry).casefold()
            if called in names:
                raise wrong(where, "another node has this name")
            names.add(called)
            kinds = ("openclaw",) if way == "gateway" else ("public", "private")
            chosen[mesh] = sorted({channel_id(c, f"{where}, channelsShown", kinds) for c in several(node.get("channelsShown", []), f"{where}, channelsShown", 40 if way != "off" else 0)})
            parts = several(node.get("numbersOnOverview", show["numbers"].get(mesh, [])), f"{where}, numbersOnOverview", len(a.OVERVIEW))
            right = [p for p in a.OVERVIEW if p != "message"]
            for p in parts:
                one_of(p, f"{where}, numbersOnOverview", right)
            numbers[mesh] = [p for p in right if p in parts]
            stored[mesh] = entry
        if sum(c.endswith(":openclaw") for ids in chosen.values() for c in ids) > a.MAX_CHANNELS:
            raise wrong("nodes", f"at most {a.MAX_CHANNELS} channels through OpenClaw")
        show["numbers"] = {mesh: numbers.get(mesh, show["numbers"].get(mesh, [])) for mesh in stored}
        plan["files"] |= {"sources.json": {mesh: s for mesh, s in stored.items() if a.nodes().first(mesh)}, a.nodes().MORE: {mesh: s for mesh, s in stored.items() if not a.nodes().first(mesh)},
                          "ticker.json": {mesh: chosen.get(mesh, []) for mesh in stored}}
        plan["gone"] = [mesh for mesh in now if mesh not in stored]
        more = [mesh for mesh in stored if mesh not in now]
        if more and (memory := a.memory_free()) is not None and memory < a.FREE_MB:
            raise a.Problem(f"This computer has only {memory} MB of memory left, too little for more nodes.")
    if "radios" in told:
        for number, radio in part(told["radios"], "radios", [str(n) for n in range(1, a.MOST_RADIOS + 1)]).items():
            where = f"radios, {number}"
            part(radio, where, ("name", "usbDevice", "mayTune", "besideTheStation", "driver"), ("usbDevice",))
            name = radio.get("name", "")
            if name != "" and not (isinstance(name, str) and RADIO_NAME.fullmatch(name)):
                raise wrong(f"{where}, name")
            if radio.get("driver", RADIO_DRIVERS[0]) not in RADIO_DRIVERS:
                raise wrong(f"{where}, driver")
            cable = device(radio["usbDevice"], f"{where}, usbDevice")
            if cable in used:
                raise wrong(where, "something else in this file has this USB device")
            used[cable] = "radio"
            plan["radios"].append({"device": cable, "name": name, "tune": yes_no(radio.get("mayTune", False), f"{where}, mayTune"),
                                   "here": yes_no(radio.get("besideTheStation", False), f"{where}, besideTheStation"), "driver": radio.get("driver", RADIO_DRIVERS[0])})
    tuned = {one["device"] for one in known_radios.values() if one["tune"]}
    plan["tunes"] = sum(one["tune"] and one["device"] not in tuned for one in plan["radios"])  # the question before names them
    for one in known_radios.values():
        if used.get(one["device"], "radio") != "radio":
            raise a.Problem("A radio of this station uses the USB device of a node in this file. Remove the radio first.")
    bound = (a.ETC / "binding.json").exists()
    cables = {one["device"] for one in [*known_radios.values(), *plan["radios"]]}
    count = sum(s["mode"] in a.nodes().READ_HERE or s["mode"] == "gateway" and bound for s in (stored or now).values()) + len(cables) + (a.ETC / "sdr.json").exists()
    if count > a.MOST_SOURCES:
        raise a.Problem(f"At most {a.MOST_SOURCES} nodes, radios and sticks at one station.")

    # ---- what the display shows
    display = part(told.get("display", {}), "display", ("look", "turned", "firstPage", "latestMessageOnOverview", "hideMenuOnMessages", "onlyChannel", "chineseKeys", "largeCardsOnOverview", "brightness"))
    if "look" in display:
        show["look"] = one_of(display["look"], "display, look", ("auto", "bright", "dark"))
    if "firstPage" in display:
        show["first"] = one_of(display["firstPage"], "display, firstPage", ("numbers", "messages", "map"))
    if "latestMessageOnOverview" in display:
        show["overview"] = [p for p in show["overview"] if p != "message"] + ["message"] * yes_no(display["latestMessageOnOverview"], "display, latestMessageOnOverview")
    for name, inside in (("hideMenuOnMessages", "quiet"), ("chineseKeys", "chinese"), ("largeCardsOnOverview", "large")):
        if name in display:
            show[inside] = yes_no(display[name], f"display, {name}")
    channels = plan["files"].get("ticker.json", a.ticker_choice())
    if "onlyChannel" in display:
        show["channel"] = "" if display["onlyChannel"] is None else channel_id(display["onlyChannel"], "display, onlyChannel", ("public", "private", "openclaw"))
        if show["channel"] and all(show["channel"] not in ids for ids in channels.values()):
            raise wrong("display, onlyChannel", "this channel is not among the channels that are shown")
    elif show.get("channel") and all(show["channel"] not in ids for ids in channels.values()):
        show["channel"] = ""
    if "turned" in display:
        plan["files"]["display-turned"] = "" if yes_no(display["turned"], "display, turned") else None
    if "brightness" in display:
        light = part(display["brightness"], "display, brightness", ("day", "night", "darkerAtNight", "nightFrom", "nightTo", "brighterForNewMessage"))
        new = {**(a.brightness() or a.night())}
        for name, inside in (("day", "day"), ("night", "night")):
            if name in light:
                new[inside] = whole(light[name], f"display, brightness, {name}", 10, 100)
        for name, inside in (("darkerAtNight", "on"), ("brighterForNewMessage", "wake")):
            if name in light:
                new[inside] = yes_no(light[name], f"display, brightness, {name}")
        for name, inside in (("nightFrom", "from"), ("nightTo", "to")):
            new[inside] = light.get(name, new[inside])
        if not a.are_times(new):
            raise wrong("display, brightness, night", "two different times like 22:00 are needed")
        plan["files"]["brightness.json"] = new
    around = part(told.get("map", {}), "map", ("shown", "middle"))
    if "shown" in around:
        show["map"] = yes_no(around["shown"], "map, shown")
    for name, inside in (("listOfStations", "stations"), ("gpsOfNodes", "gps")):
        if name in told:
            show[inside] = yes_no(told[name], name)
    if "middle" in around:
        plan["place"] = None
        if around["middle"] is not None:
            spot = part(around["middle"], "map, middle", ("name", "kind", "latitude", "longitude"), ("latitude", "longitude"))
            for name, most in (("latitude", 90), ("longitude", 180)):
                if type(spot[name]) not in (int, float) or not -most <= spot[name] <= most:
                    raise wrong(f"map, middle, {name}")
            kind = one_of(spot.get("kind", "point"), "map, middle, kind", PLACES)
            plan["place"] = {"lat": round(spot["latitude"], 4), "lon": round(spot["longitude"], 4), **({"name": text(spot.get("name", ""), "map, middle, name", 80), "sort": kind} if kind != "point" else {})}
    plan["files"]["show.json"] = show

    # ---- sending: only the words and the PIN come back, and the switches are off
    replies, tools = a.replies(), a.tools()
    if "quickAnswers" in told:
        answers = several(told["quickAnswers"], "quickAnswers", len(a.QUICK))
        if len(answers) != len(a.QUICK):
            raise wrong("quickAnswers", f"{len(a.QUICK)} answers are needed")
        replies["quick"] = [" ".join(text(q, "quickAnswers", 40).split()) for q in answers]
    asked = part(told.get("pinBeforeSending", {}), "pinBeforeSending", ("replies", "requestsOnTheAir"))
    for name, rules in (("replies", replies), ("requestsOnTheAir", tools)):
        if name in asked:
            rules["pin"] = yes_no(asked[name], f"pinBeforeSending, {name}")
    here = switched_on(a)
    replies |= {"on": False, "channels": {mesh: [] for mesh in stored or now}}
    tools["on"] = False
    plan["files"] |= {"reply.json": replies, "tools.json": tools, "private.json": {**a.private(), "on": False, "reply": False, "first": False}}

    # ---- the computer
    clock = part(told.get("time", {}), "time", ("zone", "server"))
    if "zone" in clock:
        plan["zone"] = one_of(clock["zone"], "time, zone", a.zones()["zones"])
    if "server" in clock:
        if clock["server"] != "" and not (isinstance(clock["server"], str) and a.HOST_NAME.fullmatch(clock["server"])):
            raise wrong("time, server")
        plan["server"] = clock["server"]
    updates = part(told.get("updates", {}), "updates", ("installSystemUpdates", "installStationUpdates"))
    if updates:
        auto = a.auto_updates()
        for name, inside in (("installSystemUpdates", "system"), ("installStationUpdates", "station")):
            if name in updates:
                auto[inside] = yes_no(updates[name], f"updates, {name}")
        plan["files"]["auto-updates.json"] = auto

    # ---- what is left to do by hand. Words of the file count only when the station knows them
    for name, right in (("enterAgain", ENTER), ("switchOnAgain", SWITCH)):
        listed = several(told.get(name, []), name, 40)
        plan["todo"] += [words for words in right if words in listed or words in SENDS and words in here]
    done = {PIN: True, WIFI: bool(a.wifi_name()), PAIRING: (a.ETC / "binding.json").exists(), "Add-on Satellites": (a.ETC / "satellites.json").exists(), "Add-on Pager": (a.ETC / "sdr.json").exists(),
            "AI apps": a.apps()["on"], "Keys of the AI apps": bool(a.apps_keys()), "DuckDNS name and token": (a.ETC / "apps-name.json").exists()}
    plan["todo"] = [words for words in plan["todo"] if not done.get(words)]
    there = [d["id"] for d in a.usb_list()["devices"]]
    plan["todo"] += [f"USB cable of {a.nodes().label(mesh, s)}: plug it in, or choose it again" for mesh, s in (stored or {}).items() if s["mode"] == "usb" and s["device"] not in there]
    plan["count"] = {"nodes": sum(s["mode"] != "off" for s in (stored or {}).values()), "radios": len(plan["radios"])}
    return plan


# ---- putting it in place -----------------------------------------------------------

def apply(a, plan):
    """All files, then the system. When something fails, the settings from before come back."""
    paths = {a.ETC / name: content for name, content in plan["files"].items()}
    if "place" in plan:
        paths[a.DATA.with_name("map-place.json")] = plan["place"]
    before = {path: path.read_bytes() if path.exists() else None for path in (*paths, a.TIMESYNC, a.NIGHT)}
    zone = a.run("timedatectl", "show", "-p", "Timezone", "--value").strip() if "zone" in plan else ""

    def put_to_use():
        if "brightness.json" in plan["files"]:
            a.night_timer(a.brightness() or {"on": False})
            a.brightness_apply()
        if "auto-updates.json" in plan["files"]:
            a.run("systemctl", "enable", "--now", a.UPDATE_TIMER)
        a.radio_place()
        a.run("systemctl", "restart", *a.DIRECT_SERVICES)

    try:
        for path, content in paths.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                a.save(path, content if content == "" else json.dumps(content), 0o644)
        if "zone" in plan:
            a.zone_set(plan["zone"])
        if "server" in plan:
            a.time_server_set(plan["server"])
        put_to_use()
    except Exception as error:
        for path, content in before.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                a.save(path, content.decode(), 0o644)
        for again in (lambda: zone and a.run("timedatectl", "set-timezone", zone), lambda: a.run("systemctl", "daemon-reload"), lambda: a.run("systemctl", "restart", "systemd-timesyncd.service"), put_to_use):
            with contextlib.suppress(Exception):
                again()
        reason = str(error) if isinstance(error, a.Problem) else type(error).__name__
        raise a.Problem(f"That did not work, so the old settings are back: {reason}"[:200]) from None
    for mesh in plan["gone"]:
        a.DATA.with_name(f"history-{mesh}.jsonl").unlink(missing_ok=True)  # the next node with this id is another one
    return plan["todo"] + [left for radio in plan["radios"] if (left := connect(a, radio))]


def connect(a, radio):
    """A radio that is here gets its settings, a new one is added if its cable is plugged in. Returns what is left to do."""
    number = next((int(n) for n, one in a.radios().items() if one["device"] == radio["device"]), None)
    left = f"Radio {radio['name']}".strip() + ": plug it in and add it in Mesh setup"
    try:
        if number is None:
            free = next((n for n in range(1, a.MOST_RADIOS + 1) if not a.radio_file(n).exists()), None)
            if not free or radio["device"] not in [d["id"] for d in a.usb_list()["devices"]]:
                return left
            a.step("Adding a radio")
            a.radio_script(radio["device"], "number", str(free), *([] if radio["tune"] else ["show"]), *(["beside"] if radio["here"] else []), *(["name", radio["name"]] if radio["name"] else []),
                           *(["driver", radio["driver"]] if radio["driver"] != RADIO_DRIVERS[0] else []))
        else:
            file = a.radio_file(number)
            here = json.loads(file.read_text())
            a.save(file, json.dumps({**here, **radio, "driver": here.get("driver", RADIO_DRIVERS[0])}) + "\n", 0o644)  # what kind of radio is on this cable was said when it was added
            a.run("systemctl", "restart", "mesh-station-radio.service" if number == 1 else f"mesh-station-radio-{number}.service")
        a.radio_place()
    except Exception as error:  # the rest of the settings is in place
        print(repr(error), file=sys.stderr)
        return left
    return None


# ---- the stick -----------------------------------------------------------------------

ESP = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"  # a small hidden part that a Mac makes on each stick


def find(a, told):
    """The part of the one USB stick that is plugged in, from the answer of lsblk: (path, file system, in use by a desktop)."""
    sticks, other = [], False
    for disk in told.get("blockdevices", []):
        if disk.get("type") != "disk" or disk.get("tran") != "usb":
            continue
        parts = [disk, *(disk.get("children") or [])]
        places = [place for one in parts for place in one.get("mountpoints") or [] if place]
        if any(not place.startswith(("/media/", "/run/media/")) for place in places):
            continue  # this computer runs from it
        right = [one for one in parts if one.get("fstype") in ("vfat", "exfat") and str(one.get("parttype")).lower() != ESP]
        if right:
            best = max(right, key=lambda one: one.get("size") or 0)
            sticks.append((best["path"], best["fstype"], bool(places)))
        elif any(one.get("size") for one in parts):  # an empty card reader has no size
            other = True
    if len(sticks) > 1:
        raise a.Problem("There are several USB sticks. Leave only one plugged in.")
    if not sticks:
        raise a.Problem("The station cannot read this USB stick. Format it as FAT32 or exFAT on a computer." if other else "There is no USB stick. Plug it in, wait five seconds and try again.")
    return sticks[0]


@contextlib.contextmanager
def stick(a, write=False):
    """The folder of the stick. Only this program sees it, and it is gone with it, so that somebody can pull the stick out afterwards."""
    if a.STICK:  # in a test
        yield Path(a.STICK)
        return
    path, kind, busy = find(a, json.loads(a.run("lsblk", "--json", "--bytes", "--output", "PATH,TYPE,TRAN,FSTYPE,PARTTYPE,SIZE,MOUNTPOINTS")))
    os.unshare(os.CLONE_NEWNS)
    a.run("mount", "--make-rprivate", "/")
    folder = tempfile.mkdtemp(dir="/run", prefix="mesh-station-stick-")
    try:
        try:
            a.run("mount", "-t", kind, "-o", ("rw" if write or busy else "ro") + ",nosuid,nodev,noexec", path, folder)
        except a.Problem as error:
            print(repr(error), file=sys.stderr)
            raise a.Problem("The station cannot open this USB stick. Check it on a computer.") from None
        try:
            yield Path(folder)
        finally:
            a.run("umount", folder)  # writes what is left, too
    finally:
        with contextlib.suppress(OSError):
            os.rmdir(folder)  # only an empty folder: whatever happens, nothing on the stick is deleted


def write(a):
    """Saves, and reads it again from the stick. Returns the name of the file."""
    content = as_text(collect(a)).encode()
    with stick(a, write=True) as folder:
        start = f"mesh-station-settings-{time.strftime('%Y%m%d-%H%M')}"
        file = next(file for n in range(1, 100) if not (file := folder / (f"{start}.json" if n == 1 else f"{start}-{n}.json")).exists())
        try:
            with open(file, "xb") as out:
                out.write(content)
                out.flush()
                os.fsync(out.fileno())
            if file.read_bytes() != content:
                raise OSError("differs")
        except OSError as error:
            print(repr(error), file=sys.stderr)
            with contextlib.suppress(OSError):
                file.unlink()
            raise a.Problem("The station cannot write on this USB stick. It may be full or locked.") from None
        return file.name


def content(file):
    with open(os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as opened:
        if not stat.S_ISREG(os.fstat(opened.fileno()).st_mode):
            raise OSError("no file")
        return opened.read(MOST + 1)


def found(a):
    """The files on the stick, the newest name first, each with what the station thinks of it."""
    files = []
    with stick(a) as folder:
        try:
            for name in sorted((name for name in os.listdir(folder) if FILE.fullmatch(name)), reverse=True)[:LISTED]:
                raw = content(folder / name)
                try:
                    plan = check(a, raw)
                    files.append({"name": name, "mark": hashlib.sha256(raw).hexdigest(), "gone": len(plan["gone"]), "tunes": plan["tunes"], **plan["about"], **plan["count"]})
                except a.Problem as error:
                    files.append({"name": name, "fault": str(error)})
        except OSError as error:
            print(repr(error), file=sys.stderr)
            raise a.Problem("The station cannot read this USB stick. Check it on a computer.") from None
    if not files:
        raise a.Problem("There are no saved settings on this stick. The name of the file begins with mesh-station-settings.")
    return files


def load(a, name, mark):
    """Only the file that somebody has seen and confirmed."""
    if not FILE.fullmatch(name):
        raise a.Problem("Bad request")
    try:
        with stick(a) as folder:
            raw = content(folder / name)
    except OSError:
        raise a.Problem("The file is no longer on the stick. Nothing was changed.") from None
    if hashlib.sha256(raw).hexdigest() != mark:
        raise a.Problem("The file has changed meanwhile. Nothing was changed.")
    try:
        plan = check(a, raw)
    except a.Problem as error:
        raise a.Problem(f"{error} Nothing was changed.") from None
    return apply(a, plan)
