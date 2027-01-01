"""Mesh monitor station: what AI apps in the home network may read. server.py writes it into one file in memory, and apps.py hands it out.

A model reads every sign, also those that nobody sees on a display. So this cleaning is stricter than plain.py, and
everything here is put together field by field: what is not named here never leaves. Never in it: direct messages, node ids,
keys, the PIN, positions, distances, directions, pictures and what an add-on receives.

The rule (docs/ARCHITECTURE.md): what came over the radio may be shown, counted or start a fixed alert, but it never decides
what an agent does. Names and texts of strangers leave only in `heard`, `texts` and the `names` of an event, and only with the second switch.
"""
import json
import os
import re
import tempfile
import time
import unicodedata

MOST = 200  # stations and messages of one mesh
TROUBLES = ("no new data", "no connection to the node", "no data", "the node has no connection to OpenClaw", "the node is not plugged in", "OpenClaw uses this mesh")
EVENT_TEXTS = (*TROUBLES, "WiFi", "network")
KINDS = {"lost": "connection to the node lost", "start": "the station started", "version": "another version of the station", "new": "new stations heard",
         "power": "power too low", "heat": "computer too hot", "network": "network gone"}
JOINER, PICTURE = "\u200d", "\ufe0f"  # families and other emojis made of several need them. Between letters they only hide something
EMOJI = re.compile("[\u2190-\u2bff\u3030\u303d\u3297\u3299\U0001f000-\U0001faff\u00a9\u00ae]")
BLANK = "\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0"
INDIC = re.compile("[\u0600-\u07ff\u0900-\u0dff]")  # Persian and Indian languages write with joiners inside a word
MARKS = 2  # accents on one letter
WORD = re.compile(r"[A-Za-z][A-Za-z_-]{0,19}")
TIME = re.compile(r"[0-9T:.+Z-]{4,30}")


def clean(text, limit):
    """Only what a person would see, too. One line."""
    if not isinstance(text, str):
        return ""
    kept, marks = [], 0
    for c in unicodedata.normalize("NFC", text[:4000]):
        kind, last = unicodedata.category(c), kept[-1] if kept else ""
        if c in (JOINER, "\u200c"):
            if last and (INDIC.match(last) or c == JOINER and (EMOJI.match(last) or last == PICTURE)):
                kept.append(c)
        elif c == PICTURE:
            if last and EMOJI.match(last):
                kept.append(c)
        elif kind in ("Mn", "Me"):
            marks += 1
            if marks <= MARKS and last.strip() and not "\ufe00" <= c <= "\ufe0e" and not "\u180b" <= c <= "\u180f" and c < "\U000e0000" and c != "\u034f" and c not in BLANK:
                kept.append(c)
        elif c not in BLANK and (c.isprintable() or EMOJI.match(c)):
            kept.append(c)
            marks = 0
        elif kind in ("Cc", "Zs", "Zl", "Zp") and last != " ":
            kept.append(" ")
    whole = " ".join("".join(kept).split())[:limit]
    return whole.rstrip(" \u200c" + JOINER)


def word(value, form=WORD):
    """A kind or a time: one word of a program. A sentence does not fit in, so nobody can say something here."""
    return value if isinstance(value, str) and form.fullmatch(value) else None


def number(value, low=-1e9, high=1e10):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high else None


def moment(at):
    """The time of the station with its offset, so that a model does not have to know the time zone."""
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(at)) if number(at, 0, 4e9) is not None else None


def known(**fields):
    """Without what nobody knows."""
    return {name: value for name, value in fields.items() if value not in (None, "", [], {})}


def battery(told):
    if not isinstance(told, dict):
        return None
    return "on USB power" if told.get("usb") is True else known(percent=number(told.get("percent"), 0, 100), volts=number(told.get("volts"), 0, 100))


def rows(told, key):
    """History: time, noise, stations heard, channel busy."""
    found = told.get(key) if isinstance(told, dict) else None
    names = ("time", "noiseDbm", "stationsHeard", "channelPercent")
    return [{name: word(value, TIME) if name == "time" else number(value) for name, value in zip(names, row, strict=False)} for row in (found if isinstance(found, list) else [])[-31:] if isinstance(row, list)]


def node(network, trouble):
    """The numbers of one node. Its own name on the air is not in it: `name` is what the owner calls it at the station."""
    about, counts = network.get("node") if isinstance(network.get("node"), dict) else {}, (network.get("kinds") or {}).get("counts")
    warnings = (network.get("warnings") or {}).get("open") or []
    age = number(network.get("ageS"), 0)
    return known(
        name=clean(network.get("label"), 32), network=network["id"].partition("-")[0], readBy="the station" if network.get("direct") else "OpenClaw",
        state=(trouble if trouble in TROUBLES else "no connection to the node") if trouble else "ok", numbersAgeSeconds=age,
        stationsHeardLastHour=number(network.get("heard1h"), 0), stationsHeardLastDay=number(network.get("heard24h"), 0), noiseDbm=number(network.get("noiseDbm"), -200, 50),
        channelBusyPercent=number(network.get("channelPercent"), 0, 100), ownAirtimePercent=number(network.get("ownPercent", network.get("botPercent")), 0, 100), battery=battery(network.get("battery")),
        packetsLastDay={kind: number(count, 0) for kind, count in counts.items() if word(kind)} if isinstance(counts, dict) else None,
        model=clean(about.get("model"), 40), firmware=clean(about.get("firmware"), 40), role=clean(about.get("role"), 20), uptimeSeconds=number(about.get("uptimeS"), 0),
        # The words of a warning can hold the name of a station, so only its kind goes out.
        openWarnings=[known(kind=word(w.get("kind")), since=word(w.get("since"), TIME), about="a watched station" if w.get("node") else "the own node", limitDbm=number(w.get("limit")))
                      for w in warnings[:10] if isinstance(w, dict)],
        lastDay=rows(network.get("history"), "hours"), lastMonth=rows(network.get("history"), "days"))


def event(one, names, strangers):
    text = one["text"] if one["kind"] == "version" or one["text"] in EVENT_TEXTS else ""
    if one["kind"] == "lost" and not text:
        text = "no connection to the node"
    return known(what=KINDS.get(one["kind"], word(one["kind"])), node=names.get(one["mesh"]), detail=clean(text, 40), times=one["times"], since=moment(one["since"]), until=moment(one["until"]),
                 stillGoingOn=one["open"] or None, names=[clean(name, 40) for name in one["names"]] if strangers else None)


def station(row, now):
    age, hops = number(row["ageS"], 0), row["hops"]
    return known(name=clean(row["name"], 40), lastHeard=moment(now - age) if age is not None else None, hops="over the internet (MQTT)" if hops == "MQTT" else number(hops, 0, 64), kind=row["kind"],
                 signalDb=number(row["snr"], -50, 50), batteryPercent=number(row["battery"], 0, 101))


def view(networks, wrong, events, lists, messages, computer, version, synced, strangers, now):
    """networks, lists and messages are what the display may show. wrong: why a node has no numbers. strangers: also names and texts that came over the radio."""
    names = {n["id"]: clean(n.get("label"), 32) for n in networks}
    told = {"version": 1, "at": now, "strangers": strangers, "status": known(
        stationVersion=clean(version, 20), clockIsSet=synced, **computer, nodes=[node(n, wrong(n)) for n in networks]),
        "events": [event(one, names, strangers) for one in events[:MOST]]}
    if strangers:
        told["heard"] = [{"node": names[mesh], "total": listed["total"], "stations": [station(row, now) for row in listed["list"][:MOST]]} for mesh, listed in lists.items() if mesh in names]
        told["texts"] = [known(time=moment(m["at"]), node=names.get(m["mesh"]), channel=clean(m["channelName"], 40), sender=clean(m["name"], 40), text=clean(m["text"], 400)) for m in messages[:MOST]]
    return told


def allowed(etc):
    """The two switches of the page AI apps: off, or whether names and texts from the air may go out, too."""
    try:
        stored = json.loads((etc / "apps.json").read_text())
        return {"on": stored["on"] is True, "strangers": stored["strangers"] is True}
    except (OSError, ValueError, KeyError, TypeError):
        return {"on": False, "strangers": False}


def write(file, told):
    """apps.py has a user of its own, so everybody on this computer may read this file."""
    handle, temp = tempfile.mkstemp(dir=file.parent, prefix=".view-")
    try:
        with os.fdopen(handle, "w") as out:
            json.dump(told, out, ensure_ascii=False)
        os.chmod(temp, 0o644)
        os.replace(temp, file)
    except BaseException:
        os.unlink(temp)
        raise
