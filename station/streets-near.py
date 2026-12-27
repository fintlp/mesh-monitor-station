"""Mesh monitor station: the small streets around the station, for the close view of the map.

street-map.py has the roads between towns, up to 16 km. This adds one level that reaches 5 km, with every street and its name. The display puts the names
along the streets, wherever there is room in the part that it shows.
Both read the same OpenStreetMap file, and this one uses the functions of street-map.py for that.
"""
import math
from concurrent.futures import ThreadPoolExecutor

ZOOM, REACH_KM, OFF_KM = 14, 5, 0.003  # zoom of the source, km to each side, how far a line may be off
PER_KM = 500  # the lines are in steps of 2 m, because here a pixel can be that small
SMALLEST_KM = 0.02
SHARP = 1.2  # radians. A name does not go around such a corner
JOIN_KM = 0.003  # pieces of one street that end so close to each other belong together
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


def inside(path, extent):
    """The parts of a line that lie in its tile. The file has a little more at each side, and there a street would be in two tiles."""
    part = []
    for (ax, ay), (bx, by) in zip(path, path[1:]):
        begin, end = 0, 1
        for at, way in ((ax, bx - ax), (ay, by - ay)):
            if way:
                first, last = sorted((-at / way, (extent - at) / way))
                begin, end = max(begin, first), min(end, last)
            elif not 0 <= at <= extent:
                end = -1
        if begin < end:
            part = part or [(ax + (bx - ax) * begin, ay + (by - ay) * begin)]
            part.append((ax + (bx - ax) * end, ay + (by - ay) * end))
        if part and (begin >= end or end < 1):
            yield part
            part = []
    if part:
        yield part


def joined(lines):
    """The pieces of one street as few long lines, because the file cuts it at crossings and at the edge of each tile. Where it forks, it goes on as straight as it can."""
    left = sorted(lines, key=lambda line: sum(map(math.dist, line, line[1:])))
    while left:
        line = left.pop()
        for _ in range(2):  # first at one end, then at the other
            while True:
                (ax, ay), (bx, by) = line[-2:]
                best = None
                for number, other in enumerate(left):
                    for piece in (other, other[::-1]):
                        if math.dist(piece[0], line[-1]) <= JOIN_KM:
                            (cx, cy), (dx, dy) = piece[:2]
                            turn = abs(math.remainder(math.atan2(dy - cy, dx - cx) - math.atan2(by - ay, bx - ax), math.tau))
                            if turn < SHARP and (best is None or turn < best[0]):
                                best = turn, number, piece
                if not best:
                    break
                line = line + best[2][1:]
                del left[best[1]]
            line = line[::-1]
        yield line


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
    found, names, called = {key: [] for key in LINES}, {}, {}
    with ThreadPoolExecutor(6) as many:
        for (tx, ty), raw in zip(wanted, many.map(tiles.tile, spots)):
            for layer, tags, kind, shape, extent in cutter.features(raw):
                key = what(layer, tags, kind)
                if not key:
                    continue
                name = str(tags.get("name") or "")[:60]
                for path in (part for whole in cutter.paths(shape) for part in (inside(whole, extent) if key in ("river", *KINDS.values()) else [whole])):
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
                    if len(line) > 1:
                        (called.setdefault((key, name), []) if name and key in KINDS.values() else found[key]).append(line)
    places = sorted(names.values(), key=lambda n: -n[3])[:cutter.LEVELS[-1][3]]
    titles, titled = sorted({name for _, name in called}), {}
    numbers = {name: number for number, name in enumerate(titles)}
    for key in KINDS.values():  # the streets with a name come first, and titled has the number of the name for each of them
        lines = [(numbers[name], line) for (kind, name), pieces in called.items() if kind == key for line in joined(pieces)]
        titled[key] = [number for number, _ in lines]
        found[key] = [line for _, line in lines] + found[key]
    lines = {key: [steps(cutter.simpler(line, OFF_KM)) for line in some] for key, some in found.items()}
    return {"km": REACH_KM, "perKm": PER_KM, **lines, "border": [], "names": [n[:3] for n in places], "titles": titles, "titled": titled}
