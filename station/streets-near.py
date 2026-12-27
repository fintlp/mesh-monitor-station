"""Mesh monitor station: the small streets around the station, for the close view of the map.

street-map.py has the roads between towns, up to 16 km. This adds one level that reaches 5 km, with every street and its name.
Both read the same OpenStreetMap file, and this one uses the functions of street-map.py for that.
"""
import math
from concurrent.futures import ThreadPoolExecutor

ZOOM, REACH_KM, OFF_KM = 14, 5, 0.003  # zoom of the source, km to each side, how far a line may be off
PER_KM = 500  # the lines are in steps of 2 m, because here a pixel can be that small
SMALLEST_KM = 0.02
SIGNS = 1500  # names of streets
SIGN_KM = 0.8  # a long street has its name again after this
AROUND_KM = 0.04  # a name lies along the street as it runs so far to each side
LINES = ("water", "river", "motor", "road", "street")
KINDS = {"highway": "motor", "major_road": "road", "minor_road": "street"}


def what(layer, tags, kind):
    sort = tags.get("kind")
    if layer == "roads":
        old_town = tags.get("kind_detail") in ("pedestrian", "living_street")  # they are filed with the footpaths, and those would double the size
        return "street" if old_town and kind == 2 else KINDS.get(sort) if kind == 2 else None
    if layer == "water":
        return "water" if kind == 3 else "river" if kind == 2 and sort in ("river", "stream", "canal") else None
    return "names" if layer == "places" and kind == 1 and sort in ("locality", "neighbourhood") else None


def sign(line):
    """How long a street is, the place in its middle, and its direction there in degrees, so that its name is never upside down."""
    ways = [math.dist(a, b) for a, b in zip(line, line[1:])]
    whole = sum(ways)

    def at(way):
        for (ax, ay), (bx, by), length in zip(line, line[1:], ways):
            if way <= length and length:
                return ax + (bx - ax) * way / length, ay + (by - ay) * way / length
            way -= length
        return line[-1]

    (ax, ay), (bx, by) = at(max(0, whole / 2 - AROUND_KM)), at(min(whole, whole / 2 + AROUND_KM))
    turn = math.degrees(math.atan2(by - ay, bx - ax))
    return whole, at(whole / 2), round(turn - 180 if turn > 90 else turn + 180 if turn <= -90 else turn)


def steps(line):
    flat, before = [], (0, 0)
    for east, north in line:
        now = round(east * PER_KM), round(north * PER_KM)
        flat += [now[0] - before[0], now[1] - before[1]]
        before = now
    return flat


def level(cutter, lat, lon, source):
    """One more level like those of street-map.py. cutter is that file."""
    tiles, side = cutter.Tiles(source), 1 << ZOOM
    km_lon = cutter.KM_LON * math.cos(math.radians(lat))

    def tile_at(north, east):
        fair = math.radians(max(-85, min(85, lat + north / cutter.KM_LAT)))
        return (lon + east / km_lon + 180) / 360 * side, (1 - math.asinh(math.tan(fair)) / math.pi) / 2 * side

    def km(x, y):
        return (x / side * 360 - 180 - lon) * km_lon, (math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / side)))) - lat) * cutter.KM_LAT

    (left, top), (right, bottom) = tile_at(REACH_KM, -REACH_KM), tile_at(-REACH_KM, REACH_KM)
    wanted = [(x, y) for x in range(math.floor(left), math.floor(right) + 1) for y in range(max(0, int(top)), min(side - 1, int(bottom)) + 1)]
    if len(wanted) > 400:
        raise ValueError("this is too close to a pole for a map")
    spots = [tiles.find(cutter.tile_number(ZOOM, x % side, y)) for x, y in wanted]
    found, names, signs = {key: [] for key in LINES}, {}, []
    with ThreadPoolExecutor(6) as many:
        for (tx, ty), raw in zip(wanted, many.map(tiles.tile, spots)):
            for layer, tags, kind, shape, extent in cutter.features(raw):
                key = what(layer, tags, kind)
                if not key:
                    continue
                name = str(tags.get("name") or "")[:60]
                for path in cutter.paths(shape):
                    line = [km(tx + x / extent, ty + y / extent) for x, y in path]
                    if key == "names":
                        east, north = line[0]
                        if name and max(abs(east), abs(north)) <= REACH_KM:
                            names[name, round(east), round(north)] = [name[:40], round(east, 2), round(north, 2), tags.get("population_rank") or 0]
                        continue
                    easts, norths = zip(*line)
                    if min(easts) > REACH_KM or max(easts) < -REACH_KM or min(norths) > REACH_KM or max(norths) < -REACH_KM:
                        continue
                    if key in ("water", "river") and max(easts) - min(easts) + max(norths) - min(norths) < SMALLEST_KM:
                        continue
                    line = cutter.simpler(line, OFF_KM)
                    if len(line) < 2:
                        continue
                    found[key].append(steps(line))
                    if name and key in KINDS.values():
                        signs.append((name, *sign(line)))
    places, chosen, count = sorted(names.values(), key=lambda n: -n[3])[:cutter.LEVELS[-1][3]], {}, 0
    for name, long, at, turn in sorted(signs, key=lambda one: -one[1]):
        same = chosen.setdefault(name, [])
        if count < SIGNS and max(map(abs, at)) <= REACH_KM and all(math.dist(at, one[1:3]) > SIGN_KM for one in same):
            same.append([name, round(at[0], 3), round(at[1], 3), turn, round(long, 2)])
            count += 1
    return {"km": REACH_KM, "perKm": PER_KM, **found, "border": [], "names": [n[:3] for n in places],
            "signs": sorted((one for same in chosen.values() for one in same), key=lambda one: -one[4])}
