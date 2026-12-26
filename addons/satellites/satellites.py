#!/usr/bin/env python3
"""Add-on of the mesh monitor station: when amateur radio satellites pass over, and where they stand in the sky.

Once a day it loads the orbits from CelesTrak and keeps them on the card. All else it calculates itself, with sgp4.
Nobody outside learns where the station is: the request is the same for everybody. The page never shows the place either.
"""
import csv
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

from sgp4 import omm
from sgp4.api import Satrec

# Number in the catalogue, name, mode, what it sends down and what it listens to, both from and to in MHz, and what one has to know for the way up.
# From amsat.org/live-fm-satellites (17 Dec 2026) and amsat.org/live-linear-satellites (31 Oct 2026). AO-7 has a second mode,
# with its downlink on 29 MHz, which is not here. All the SSB ones turn the band around: the lowest place on the way up is the highest on the way down.
SATELLITES = (
    (25544, "ISS", "FM", (437.800, 437.800), (145.990, 145.990), "Tone 67 Hz"),
    (27607, "SO-50", "FM", (436.795, 436.795), (145.850, 145.850), "Tone 67 Hz, start with 74.4"),
    (40931, "IO-86", "FM", (435.880, 435.880), (145.880, 145.880), "Tone 88.5 Hz"),
    (43017, "AO-91", "FM", (145.960, 145.960), (435.250, 435.250), "Only while it is in sunlight"),
    (61781, "AO-123", "FM", (435.400, 435.400), (145.850, 145.850), "Tone 67 Hz"),
    (7530, "AO-7", "SSB", (145.925, 145.975), (432.125, 432.175), ""),
    (24278, "FO-29", "SSB", (435.800, 435.900), (145.900, 146.000), ""),
    (39444, "AO-73", "SSB", (145.950, 145.970), (435.130, 435.150), ""),
    (43803, "JO-97", "SSB", (145.855, 145.875), (435.100, 435.120), ""),
    (44909, "RS-44", "SSB", (435.610, 435.670), (145.935, 145.995), ""),
)
ISS = 25544
NUMBERS = {s[0] for s in SATELLITES}
SOURCE = "https://celestrak.org/NORAD/elements/gp.php?"
MOST_BYTES = 2_000_000

STATE = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/mesh-station-satellites"))
RUN = Path(os.environ.get("RUNTIME_DIRECTORY", "/run/mesh-station-satellites"))
LOCALTIME = "/etc/localtime"
SYNCED = Path("/run/systemd/timesync/synchronized")

HOUR, DAY = 3600, 86400
OLD_S = 14 * DAY  # then the page says that the times are not exact any more
USELESS_S = 30 * DAY  # then it shows none
AHEAD_S = DAY
LOWEST = 10  # degrees. A pass below that is behind houses and hills
STEP_S = 60
POINTS = 24  # of the way across the sky
SHIFTS = 72  # of the Doppler shift. It changes fast in the middle, and between two points the page draws a line
AGAIN_S = 600  # the passes are calculated anew

EARTH_KM, FLAT = 6378.137, 1 / 298.257223563
TURNS_S = 7.292115e-5  # how fast the Earth turns, radians a second
LIGHT_KM_S = 299792.458

FIELDS = {"MEAN_MOTION": (0.5, 17.5), "ECCENTRICITY": (0, 0.9), "INCLINATION": (0, 180), "RA_OF_ASC_NODE": (0, 360),
          "ARG_OF_PERICENTER": (0, 360), "MEAN_ANOMALY": (0, 360), "BSTAR": (-1, 1), "MEAN_MOTION_DOT": (-1, 1), "MEAN_MOTION_DDOT": (-1, 1)}
WHOLE = ("NORAD_CAT_ID", "ELEMENT_SET_NO", "REV_AT_EPOCH")


def locator(text):
    """The middle of a square of the Maidenhead grid, as latitude and longitude. None if it is no locator."""
    if not isinstance(text, str) or not re.fullmatch(r"[A-Ra-r]{2}[0-9]{2}([A-Xa-x]{2})?", text):
        return None
    text = text.upper()
    lon, lat = (20 * (ord(text[0]) - 65) - 180 + 2 * int(text[2]), 10 * (ord(text[1]) - 65) - 90 + int(text[3]))
    if len(text) == 4:
        return lat + 0.5, lon + 1
    return lat + (ord(text[5]) - 65 + 0.5) / 24, lon + (ord(text[4]) - 65 + 0.5) / 12


def orbit(row):
    """One line of the list, if every number in it makes sense. The name from the list is not used."""
    clean = {"CLASSIFICATION_TYPE": "U", "EPHEMERIS_TYPE": "0", "OBJECT_ID": "2000-001A"}
    try:
        for field, (low, high) in FIELDS.items():
            if not low <= float(row[field]) <= high:
                return None
            clean[field] = float(row[field])
        for field in WHOLE:
            clean[field] = int(row[field])
            if not 0 <= clean[field] <= 999_999_999:
                return None
        moment = datetime.fromisoformat(row["EPOCH"])
        if moment.tzinfo or not 2000 <= moment.year < 2100:
            return None
        clean["EPOCH"] = moment.isoformat(timespec="microseconds")
    except (KeyError, TypeError, ValueError):
        return None
    return clean


def orbits(text):
    """The satellites of our list that are in the text."""
    found = {}
    for row in csv.DictReader(io.StringIO(text)):
        clean = orbit(row)
        if clean and clean["NORAD_CAT_ID"] in NUMBERS:
            found[clean["NORAD_CAT_ID"]] = clean
    return found


class NoOtherAddress(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def load(query):
    request = urllib.request.Request(SOURCE + query, headers={"User-Agent": "mesh-monitor-station", "Accept-Encoding": "gzip"})
    with urllib.request.build_opener(NoOtherAddress).open(request, timeout=30) as answer:
        raw = answer.read(MOST_BYTES + 1)
        if answer.headers.get("Content-Encoding") == "gzip":
            unzip = zlib.decompressobj(31)
            raw = unzip.decompress(raw, MOST_BYTES + 1)
    if len(raw) > MOST_BYTES:
        raise ValueError("the list is too long")
    return raw.decode("utf-8")


class Orbits:
    """The orbits on the card, and when to ask for new ones.

    CelesTrak has new data every two hours, and blocks who asks too often. We ask once a day, and after a refusal later
    and later. The time of the next request is on the card before the request goes out, so a restart changes nothing.
    """

    def __init__(self, path, load=load):
        self.path, self.load = path, load
        self.satellites, self.at, self.next, self.refused = {}, 0, 0, 0
        try:
            kept = json.loads(path.read_text())
            self.at, self.next, self.refused = float(kept["at"]), float(kept["next"]), int(kept["refused"])
            self.satellites = {o["NORAD_CAT_ID"]: o for o in map(orbit, kept["orbits"]) if o}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def save(self):
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps({"at": self.at, "next": self.next, "refused": self.refused, "orbits": list(self.satellites.values())}))
        new.replace(self.path)

    def refresh(self, now):
        """True if there are new ones. The clock was once wrong if the next request is more than a week away."""
        if now < self.next <= now + 8 * DAY:
            return False
        self.next = now + min(DAY, 2 * HOUR * 2 ** min(self.refused, 4))
        self.refused += 1
        self.save()
        try:
            found = orbits(self.load("GROUP=amateur&FORMAT=csv"))
            if found and ISS not in found:
                found |= orbits(self.load(f"CATNR={ISS}&FORMAT=csv"))
            if not found:
                raise ValueError("no known satellite in the list")
        except urllib.error.HTTPError as error:
            if error.code == 403:  # blocked: asking again soon makes it worse
                self.next = now + 7 * DAY
            print(f"CelesTrak refused with {error.code}", file=sys.stderr, flush=True)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            # Nobody was reached, so nobody was bothered. After a start the network may need a moment.
            self.refused, self.next = self.refused - 1, now + HOUR / 4
            print(f"CelesTrak was not reached: {type(error).__name__}", file=sys.stderr, flush=True)
        except (OSError, ValueError, zlib.error) as error:
            print(f"The answer of CelesTrak was not usable: {type(error).__name__}", file=sys.stderr, flush=True)
        else:
            self.satellites, self.at, self.next, self.refused = found, now, now + DAY, 0
            self.save()
            return True
        self.save()
        return False


def sky(satellite, place, moment):
    """Where it stands: direction from north over east, height above the horizon, in degrees, and distance in km."""
    lat, lon = map(math.radians, place)
    days = moment / DAY + 2440587.5
    whole = math.floor(days)
    error, spot, _ = satellite.sgp4(whole, days - whole)
    if error:
        raise ValueError("the orbit does not hold any more")
    # How far the Earth has turned since the point where the orbits are measured from.
    centuries = (days - 2451545.0) / 36525
    turned = math.radians((67310.54841 + (876600 * 3600 + 8640184.812866) * centuries + 0.093104 * centuries**2) / 240 % 360)
    x = spot[0] * math.cos(turned) + spot[1] * math.sin(turned)
    y = spot[1] * math.cos(turned) - spot[0] * math.sin(turned)
    bulge = FLAT * (2 - FLAT)
    round_km = EARTH_KM / math.sqrt(1 - bulge * math.sin(lat) ** 2)
    dx = x - round_km * math.cos(lat) * math.cos(lon)
    dy = y - round_km * math.cos(lat) * math.sin(lon)
    dz = spot[2] - round_km * (1 - bulge) * math.sin(lat)
    outward = dx * math.cos(lon) + dy * math.sin(lon)
    east = dy * math.cos(lon) - dx * math.sin(lon)
    north = dz * math.cos(lat) - outward * math.sin(lat)
    up = outward * math.cos(lat) + dz * math.sin(lat)
    far = math.sqrt(dx * dx + dy * dy + dz * dz)
    return math.degrees(math.atan2(east, north)) % 360, math.degrees(math.asin(up / far)), far


def shift(satellite, place, moment):
    """The Doppler shift, in millionths of the frequency. Above zero while it comes closer."""
    return round((sky(satellite, place, moment - 0.5)[2] - sky(satellite, place, moment + 0.5)[2]) / LIGHT_KM_S * 1e6, 2)


def passes(satellite, place, start, end):
    """Each time that it comes up and goes down again. One that has begun already is there, too."""
    def height(moment):
        return sky(satellite, place, moment)[1]

    def crossing(below, above):
        while abs(above - below) > 0.5:
            middle = (below + above) / 2
            below, above = (below, middle) if height(middle) > 0 else (middle, above)
        return above

    found, rise = [], None
    before, was_up = start - 40 * 60, True  # what is up at the first look has no known beginning, and is left out
    while before < end or rise is not None:
        moment = before + STEP_S
        up = height(moment) > 0
        if up and not was_up:
            rise = crossing(before, moment)
        elif was_up and not up and rise is not None:
            down = crossing(moment, before)
            low, high = rise, down
            while high - low > 1:
                third = (high - low) / 3
                low, high = (low + third, high) if height(low + third) < height(high - third) else (low, high - third)
            top = (low + high) / 2
            if down > start and height(top) >= LOWEST:
                found.append((rise, top, down))
            rise = None
        elif moment > end + 6 * HOUR:
            break
        before, was_up = moment, up
    return [p for p in found if p[0] < end]


def table(satellites, place, now):
    """All passes of the next day for the page, the next one first."""
    found = []
    for number, name, mode, down_mhz, up_mhz, hint in SATELLITES:
        if number not in satellites:
            continue
        satellite = Satrec()
        try:
            omm.initialize(satellite, satellites[number])
            for rise, top, down in passes(satellite, place, now, now + AHEAD_S):
                way = [[round(a, 1), round(max(0, h), 1)] for k in range(POINTS + 1) for a, h, _ in [sky(satellite, place, rise + (down - rise) * k / POINTS)]]
                shifts = [shift(satellite, place, rise + (down - rise) * k / SHIFTS) for k in range(SHIFTS + 1)]
                found.append({"id": number, "name": name, "mode": mode, "down": down_mhz, "up": up_mhz, "hint": hint, "rise": round(rise), "top": round(top), "set": round(down),
                              "highest": round(sky(satellite, place, top)[1]), "way": way, "shift": shifts})
        except (ValueError, ZeroDivisionError, OverflowError):
            continue
    return sorted(found, key=lambda p: (p["rise"], p["id"]))


def current(satellites, now):
    """Without those whose orbit was measured too long ago."""
    age = {n: now - datetime.fromisoformat(o["EPOCH"]).replace(tzinfo=timezone.utc).timestamp() for n, o in satellites.items()}
    fresh = {n: o for n, o in satellites.items() if -2 * DAY < age[n] < USELESS_S}
    return fresh, max((age[n] for n in fresh), default=0)


def zone():
    """The time zone by name, as the station has it."""
    return os.path.realpath(LOCALTIME).partition("/zoneinfo/")[2] or "UTC"


def page(kept, place, now, synced):
    if not synced:
        return {"state": "clock"}
    fresh, age = current(kept.satellites, now)
    if not fresh:
        return {"state": "waiting"}
    return {"state": "old" if age > OLD_S else "ok", "zone": zone(), "days": round(age / DAY), "count": len(fresh), "passes": table(fresh, place, now)}


def main():
    place = locator(json.loads((Path(os.environ["CREDENTIALS_DIRECTORY"]) / "place").read_text())["locator"])
    if not place:
        sys.exit("The locator in satellites.json is not valid.")
    kept = Orbits(STATE / "orbits.json")
    while True:
        synced = SYNCED.exists()
        if synced:
            kept.refresh(time.time())
        new = RUN / "satellites.new"
        new.write_text(json.dumps(page(kept, place, time.time(), synced), separators=(",", ":")))
        new.replace(RUN / "satellites.json")
        time.sleep(AGAIN_S if synced else 10)


if __name__ == "__main__":
    main()
