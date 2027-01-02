"""The APRS stations that a radio has heard, ready for the page: what kind, how far away, over whom, and the weather. The messages of ACARS, too.

It takes what a driver has read (DRIVERS.md) and knows no radio. Every station is a stranger, so each text is cleaned.
Written from the public description of APRS 1.0.1.
"""
import math
import re

KEEP_S = 24 * 3600
MOST = 200  # stations
FARTHEST_KM = 1000
WINDS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
PICTURES = {"/>": "car", "/k": "truck", "/u": "truck", "/v": "car", "/j": "car", "/<": "motorbike", "/b": "bicycle", "/[": "on foot", "/-": "house", "/y": "house",
            "/Y": "boat", "/s": "boat", "/'": "aircraft", "/^": "aircraft", "/X": "aircraft", "/g": "aircraft", "/O": "balloon"}
ANY_TABLE = {"#": "digipeater", "&": "gateway", "_": "weather"}  # with these, the first sign is only a letter on the picture
ALIAS = re.compile(r"(WIDE|TRACE|RELAY|ECHO|GATE|TEMP|NOGATE|RFONLY|TCPIP|TCPXX|q[A-Z]{2})[0-9]?(-[0-9]+)?")  # in a path, but not a station
MILE_KM, INCH_MM = 1.609344, 25.4
WEATHER = re.compile(r"(?:c?([0-9. ]{3})[/s]([0-9. ]{3}))?(?:g([0-9. ]{3}))?t([-0-9. ]{3})((?:[rpPLls][0-9. ]{3}|h[0-9. ]{2}|b[0-9. ]{5})*)")


def compass(degrees):
    """One of eight directions. 0 means unknown in APRS, north is 360."""
    return WINDS[round(degrees % 360 / 45) % 8] if 0 < degrees <= 360 else None


def weather(text):
    """The measured values in the fixed order of APRS, and what is written behind them."""
    match = WEATHER.match(text)
    if not match:
        return None, text

    def number(pattern, where):
        found = re.search(pattern, where)
        return int(found[1]) if found else None

    def fast(text):
        return round(int(text) * MILE_KM) if text and text.isdigit() else None

    warmth = int(match[4]) if re.fullmatch(r"-?[0-9]+", match[4]) else None
    humidity, pressure, rain = number(r"h([0-9]{2})", match[5]), number(r"b([0-9]{5})", match[5]), number(r"r([0-9]{3})", match[5])
    warmth = None if warmth is None else round((warmth - 32) * 5 / 9)
    found = {"warmth": warmth if warmth is not None and -90 <= warmth <= 60 else None, "humidity": 100 if humidity == 0 else humidity,
             "pressure": round(pressure / 10) if pressure and 3000 <= pressure <= 11000 else None, "windSpeed": fast(match[2]), "gust": fast(match[3]),
             "windFrom": compass(int(match[1])) if match[1] and match[1].isdigit() else None, "rain": None if rain is None else round(rain / 100 * INCH_MM, 1)}
    return (found if any(v is not None for v in found.values()) else None), text[match.end():]


def sound(place):
    """A place on earth. Zero and zero is a radio that does not know where it is."""
    return bool(place) and abs(place[0]) <= 90 and abs(place[1]) <= 180 and (abs(place[0]) > 0.01 or abs(place[1]) > 0.01)


def away(home, place):
    """Whole km, and one of eight directions."""
    (n1, e1), (n2, e2) = [tuple(map(math.radians, p)) for p in (home, place)]
    half = math.sin((n2 - n1) / 2) ** 2 + math.cos(n1) * math.cos(n2) * math.sin((e2 - e1) / 2) ** 2
    angle = math.degrees(math.atan2(math.sin(e2 - e1) * math.cos(n2), math.cos(n1) * math.sin(n2) - math.sin(n1) * math.cos(n2) * math.cos(e2 - e1)))
    return round(12742 * math.asin(math.sqrt(min(1, half)))), WINDS[round(angle % 360 / 45) % 8]  # 0 is north here


def steps(home, place):
    """Km to the east and to the north in steps of 100 m, on a flat map like the one of the station. None when it is too far for that."""
    east, north = ((place[1] - home[1] + 540) % 360 - 180) * 111.32 * math.cos(math.radians(home[0])), (place[0] - home[0]) * 110.574
    return (round(east, 1), round(north, 1)) if math.hypot(east, north) <= FARTHEST_KM else None


def centre(locator):
    """The middle of a square like IO91WM, about 5 km wide."""
    a, b, c, d, e, f = locator
    return ((ord(b) - 65) * 10 + int(d) + (ord(f) - 65 + 0.5) / 24 - 90, (ord(a) - 65) * 20 + int(c) * 2 + (ord(e) - 65 + 0.5) / 12 - 180)


def square(place):
    """The way back: the locator of a place, like IO91WM."""
    east, north = min(place[1] + 180, 359.9999), min(place[0] + 90, 179.9999)
    return "".join((chr(65 + int(east // 20)), chr(65 + int(north // 10)), str(int(east % 20 // 2)), str(int(north % 10)), chr(65 + int(east % 2 * 12)), chr(65 + int(north % 1 * 24))))


def way(path):
    """Heard from the station itself, or the last digipeater that has passed it on: the ones that did carry a star."""
    calls = path.split(",")
    used = [i for i, call in enumerate(calls) if call.endswith("*")]
    if not used:
        return "direct"
    return next((call.rstrip("*") for call in reversed(calls[:used[-1] + 1]) if not ALIAS.fullmatch(call.rstrip("*"))), "relayed")


def rows(stations, home, now, plain, on_map=False):
    """For the page. The places stay here, the page gets only how far away, and the map how many km to the east and to the north."""
    home, found = home if sound(home) else None, []
    for s in stations:
        name, age = plain(s["name"], 12), max(0, round(now - s["at"]))
        if not name or age > KEEP_S:
            continue
        picture = s["symbol"]
        kind = ANY_TABLE.get(picture[1:]) or PICTURES.get(picture)
        measured, text = weather(s["text"]) if kind == "weather" else (None, s["text"])
        moving = s["speed"] is not None and s["speed"] > 0
        height = s.get("height")
        km, wind = away(home, s["place"]) if home and sound(s["place"]) else (None, None)
        found.append({"name": name, "kind": kind, "ageS": age, "times": s["times"], "via": plain(way(s["path"]), 12), "km": km, "wind": wind, "speed": s["speed"],
                      "course": compass(s["course"]) if moving and s.get("course") else None, "height": height if height is not None and -500 <= height <= 50000 else None,
                      "text": plain(text, 60), "weather": measured,
                      **({"at": steps(home, s["place"]) if home and sound(s["place"]) else None} if on_map else {})})
    return {"place": home is not None, "stations": sorted(found, key=lambda s: s["ageS"])[:MOST]}


def letters(messages, now, strict):
    """The messages to and from the owner of the radio, newest first, for the page, and for the chat of the owner when that is switched on. They are cleaned here, because this program has no network."""
    return [{"name": strict(m["name"], 12), "text": strict(m["text"], 80), "incoming": m["incoming"], "state": m["state"], "tries": m["tries"],
             "ageS": None if m["at"] is None else max(0, round(now - m["at"]))} for m in messages]


def air(told, now, plain):
    """ACARS, for the page: whether the radio listens, and the messages that it holds. Every aircraft is a stranger, too."""
    if told is None or told["old"]:
        return {"old": bool(told), "listens": False, "frequency": None, "messages": []}
    return {"old": False, "listens": told["listens"], "frequency": told["frequency"],
            "messages": [{**{key: m[key] for key in ("broken", "ground", "short", "data", "times", "frequency")}, **{key: plain(m[key], 8) for key in ("label", "craft", "flight")},
                          "lines": [line for line in (plain(line, 220) for line in m["text"].splitlines()) if line][:60], "ageS": max(0, round(now - m["at"]))} for m in told["messages"]]}
