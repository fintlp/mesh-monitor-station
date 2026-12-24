"""The map of the nodes that the station reads itself: how far away the other stations are, and in which direction.

Coordinates go into this file and only km come out. The skill for OpenClaw does the same
at the gateway (mesh-station.py), with the same rules, so both ways give the same map.
"""
import math
import threading

MAP_KM = 1000
MAP_BLUR_KM = 50  # a position less exact than this says nothing
MAP_SHIFT_KM = 50  # two radios further apart do not fit on one map
MAP_STATIONS = 500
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


class Around:
    """The maps of all nodes that this program reads. Positions stay in here."""

    def __init__(self):
        self.meshes, self.lock, self.changed = {}, threading.Lock(), 0

    def set(self, mesh, home, stations, now):
        """home is the place of the own node or None. A station is (name, place or None, when it was heard, hops, blur in km)."""
        usable = [s for s in stations if s[1] and (s[4] is None or s[4] <= MAP_BLUR_KM)]
        centre = home
        if not centre and usable:
            centre = tuple(sorted(s[1][axis] for s in usable)[len(usable) // 2] for axis in (0, 1))
        found = []
        for name, spot, heard, hops, rough in usable:
            east, north = km_from(centre, spot)
            if math.hypot(east, north) <= MAP_KM:
                age = round(max(0, now - heard)) if heard and heard <= now + AHEAD_S else None
                found.append([name, round(east, 1), round(north, 1), age, hops, rough and round(rough, 1)])
        found.sort(key=lambda s: math.inf if s[3] is None else s[3])
        with self.lock:
            self.meshes[mesh] = {"place": centre, "at": now, "centre": "own" if home else "middle", "total": len(stations), "stations": found[:MAP_STATIONS]}
            self.changed += 1

    def drop(self, mesh):
        with self.lock:
            if self.meshes.pop(mesh, None):
                self.changed += 1

    def view(self):
        """What the display gets. With two nodes, first says how far the centre of the first mesh is from each centre, so that both fit on one map."""
        with self.lock:
            places = [self.meshes[mesh]["place"] for mesh in sorted(self.meshes, reverse=True) if self.meshes[mesh]["place"]]
            out = {}
            for mesh, one in self.meshes.items():
                if not one["total"]:
                    continue  # a node that knows nobody yet
                out[mesh] = {key: value for key, value in one.items() if key != "place"}
                shift = [round(km, 2) for km in km_from(one["place"], places[0])] if one["place"] else None
                if shift and math.hypot(*shift) <= MAP_SHIFT_KM:
                    out[mesh]["first"] = shift
            return {"version": 1, "maps": out}
