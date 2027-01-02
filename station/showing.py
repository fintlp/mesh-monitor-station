"""Mesh monitor station: the rules for show.json, the settings of What to show. admin.py writes the file, server.py and direct.py read it, and all three go by this.

A value that is missing or wrong gets its own default, and the others stay as they are. So a file of an earlier or a later version is good, too.
"""
import json

OVERVIEW = ("day", "hour", "noise", "channel", "airtime", "battery", "message")  # what a card on the overview can show
NUMBERS = OVERVIEW[:-1]  # each mesh has its own choice of these. The latest message is there once, for all
USUAL = tuple(part for part in OVERVIEW if part != "battery")
FIRST = ("numbers", "messages", "map")  # the page that comes back by itself. The first one is the default
LOOKS = ("auto", "bright", "dark")
SWITCHES = ("map", "stations", "gps", "quiet", "chinese", "large")  # all off at first


def stored(path):
    """What is in the file, unchecked. Whoever writes the file keeps what it does not know: it can be a setting of a later version, for the way forward again."""
    try:
        found = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def show(path, meshes):
    """What the display shows, with the numbers for each of these meshes."""
    found = stored(path)

    def one_of(name, choices):
        return found[name] if found.get(name) in choices else choices[0]

    def parts(value, choices, usual):
        return [part for part in (value if isinstance(value, list) else usual) if part in choices]

    overview = parts(found.get("overview"), OVERVIEW, USUAL)
    numbers = found["numbers"] if isinstance(found.get("numbers"), dict) else {}
    return {"first": one_of("first", FIRST), "overview": overview, "channel": found["channel"] if isinstance(found.get("channel"), str) else "",
            **{name: found.get(name) is True for name in SWITCHES}, "look": one_of("look", LOOKS),
            # Before 2026.12.6 there was one list for both meshes. It stays, for "message" and for a station that goes back to an earlier version.
            "numbers": {mesh: parts(numbers.get(mesh), NUMBERS, overview) for mesh in meshes}}
