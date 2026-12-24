"""The map of the nodes that the station reads itself: how far away the other stations are, and in which direction.

Coordinates go into this file and only km come out. The skill for OpenClaw does the same
at the gateway (mesh-station.py), with the same rules, so both ways give the same map.
"""
import json
import math
import threading

MAP_KM = 1000
MAP_BLUR_KM = 50  # a position less exact than this says nothing
MAP_SHIFT_KM = 50  # two radios further apart do not fit on one map
MAP_STATIONS = 500
HOME_FILE = "map-place.json"  # the place that somebody has shown on the map, for a node that does not know its own
REGION_FILE = "streets-own-place.json"  # the middle of the street map that this station has loaded, and the number of that map
REGION_STEP = 0.02  # degrees, about 2 km: the server of the map need not know it better
AHEAD_S = 5 * 60  # a clock that runs ahead tells nothing, but this much counts as now


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def place(lat, lon):
    """Latitude and longitude, or None. 0, 0 is how a node says that it does not know."""
    lat, lon = number(lat), number(lon)
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return lat, lon


def blur(bits):
    """How rough a position of Meshtastic is, in km. The sender can cut it on purpose."""
    bits = number(bits)
    return None if bits is None or not 0 < bits else 0 if bits >= 32 else 2 ** (32 - bits) * 1e-7 * 111.32 / 2


def km_from(centre, spot):
    """How far east and north a place is."""
    return ((spot[1] - centre[1] + 540) % 360 - 180) * 111.32 * math.cos(math.radians(centre[0])), (spot[0] - centre[0]) * 110.574


def km_to(centre, east, north):
    """The way back: the place that is so many km away."""
    return centre[0] + north / 110.574, (centre[1] + east / (111.32 * math.cos(math.radians(centre[0]))) + 540) % 360 - 180


def middle(stations):
    """The middle of the stations with a usable position. Half of them are further north, half further east."""
    spots = [s[1] for s in stations]
    return tuple(sorted(spot[axis] for spot in spots)[len(spots) // 2] for axis in (0, 1)) if spots else None


def stored(file):
    """A place from the card, or None. direct.py has written it."""
    try:
        told = json.loads(file.read_text())
        spot = place(told["lat"], told["lon"])
        return spot and (str(told.get("id", "")), *spot)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


class Around:
    """The maps of all nodes that this program reads. Positions stay in here."""

    def __init__(self):
        self.meshes, self.lock, self.changed = {}, threading.Lock(), 0
        self.hand = self.region = None

    def look(self, folder):
        """What is on the card: the place that somebody has shown, and the region of the street map. admin.py can delete both."""
        found = [stored(folder / name) for name in (HOME_FILE, REGION_FILE)]
        with self.lock:
            if found != [self.hand, self.region]:
                self.hand, self.region = found
                self.changed += 1

    def set(self, mesh, home, stations, now):
        """home is the place of the own node or None. A station is (name, place or None, when it was heard, hops, blur in km)."""
        with self.lock:
            self.meshes[mesh] = {"home": home, "at": now, "total": len(stations), "usable": [s for s in stations if s[1] and (s[4] is None or s[4] <= MAP_BLUR_KM)]}
            self.changed += 1

    def drop(self, mesh):
        with self.lock:
            if self.meshes.pop(mesh, None):
                self.changed += 1

    def centre(self, mesh):
        """What the node says counts first, then the place that somebody has shown."""
        one = self.meshes[mesh]
        return one["home"] or (self.hand and self.hand[1:]) or middle(one["usable"])

    def cut_here(self):
        """The middle of a new street map: an own radio first, else the middle of the stations. Rounded."""
        with self.lock:
            order = sorted(self.meshes, reverse=True)
            known = [mesh for mesh in order if self.meshes[mesh]["home"] or self.hand]
            spot = next(filter(None, map(self.centre, known + order)), None)
        return spot and tuple(round(round(degrees / REGION_STEP) * REGION_STEP, 2) for degrees in spot)

    def shown(self, region, east, north):
        """The place that somebody has shown on the street map with this number, or None if there is another one now."""
        with self.lock:
            spot = km_to(self.region[1:], east, north) if self.region and self.region[0] == region else None
        return spot and place(*spot)

    def rows(self, one, centre):
        found = []
        for name, spot, heard, hops, rough in one["usable"]:
            east, north = km_from(centre, spot)
            if math.hypot(east, north) <= MAP_KM:
                age = round(max(0, one["at"] - heard)) if heard and heard <= one["at"] + AHEAD_S else None
                found.append([name, round(east, 1), round(north, 1), age, hops, rough and round(rough, 1)])
        return sorted(found, key=lambda s: math.inf if s[3] is None else s[3])[:MAP_STATIONS]

    def view(self):
        """What the display gets. With two nodes, first says how far the centre of the first mesh is from each centre, so that both fit on one map.
        streets says the same for the middle of the street map."""
        with self.lock:
            centres = {mesh: self.centre(mesh) for mesh in sorted(self.meshes, reverse=True)}
            first, out = next(filter(None, centres.values()), None), {}
            for mesh, one in self.meshes.items():
                if not one["total"]:
                    continue  # a node that knows nobody yet
                centre, known = centres[mesh], one["home"] or self.hand
                out[mesh] = {"at": one["at"], "centre": "own" if known else "middle", "total": one["total"], "stations": self.rows(one, centre)}
                if known and not one["home"]:
                    out[mesh]["byHand"] = True
                for key, spot in (("first", first), ("streets", self.region and self.region[1:])):
                    shift = [round(km, 2) for km in km_from(centre, spot)] if centre and spot else None
                    if shift and math.hypot(*shift) <= MAP_SHIFT_KM:
                        out[mesh][key] = [self.region[0], *shift] if key == "streets" else shift
            return {"version": 1, "maps": out}
