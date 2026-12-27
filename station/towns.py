"""The search for the middle of the map: a town from the list on the card, then a street from the file of the street map.

No address service is asked. The towns are in towns-1.xz and so on, a part of the station. The streets come from the
same file as the street map, for 5 km around the chosen town, so its server learns the region and never what somebody types.
"""
import functools
import lzma
import math
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LIST = tuple(Path(__file__).resolve().with_name(f"towns-{n}.xz") for n in (1, 2, 3))  # an update takes at most 1 MB for each file
MOST = 40  # hits. Who sees more writes another letter
STREETS = 20000  # names, more than any town has within 5 km
ZOOM, REACH_KM = 14, 5  # the first zoom with the names of small streets, 1 to 3 MB around a town
SAME_KM = 2  # two streets with one name are the same one when they are not further apart
SQUARE = re.compile(r"[A-R]{2}[0-9]{2}[A-X]{2}")
PLAIN = str.maketrans({"ß": "ss", "ø": "o", "ł": "l", "đ": "d", "æ": "ae", "œ": "oe", "ı": "i", "ð": "d", "þ": "th"})


def fold(text):
    """Small letters without accents, so that a keyboard without them finds every name."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower().translate(PLAIN)) if not unicodedata.combining(c))


def rank(needle, keys):
    """How well a name fits: whole, from its beginning, from the beginning of a word, or not at all."""
    return min((0 if key == needle else 1 if key.startswith(needle) else 2 for key in keys if re.search(rf"(?:^|[ \-/.']){re.escape(needle)}", key)), default=None)


def needles(text):
    """What to look for. Who has no ü writes ue, and that counts only when nothing fits as it stands."""
    first = " ".join(fold(text).split())
    second = re.sub("([aou])e", r"\1", first)
    return [one for one in dict.fromkeys((first, second)) if len(one) >= 2]


def lines(files=LIST):
    return [row for file in files for row in lzma.decompress(file.read_bytes()).decode().split("\n")]


def search(text, files=LIST):
    """The towns with this name, the best and largest first: number, name, region and country. No coordinates."""
    rows = lines(files)
    for needle in needles(text):
        found, region = [], ""
        for number, row in enumerate(rows):
            if row[:1] == "=":
                region = row[1:]
            elif needle in row.lower():
                name, _, _, size, *more = row.split("\t")
                fits = rank(needle, [name.lower(), *(more[0].split(";") if more else [])])
                if fits is not None:
                    found.append((fits, -int(size), name, number, region))
        if found:
            return [{"number": number, "name": name, "where": where} for _, _, name, number, where in sorted(found)[:MOST]]
    return []


def town(number, files=LIST):
    """(name, latitude, longitude) of one line, or None. The list knows places to about 1 km."""
    rows = lines(files)
    row = rows[number] if isinstance(number, int) and not isinstance(number, bool) and 0 <= number < len(rows) else "="
    if row[:1] in ("=", ""):
        return None
    name, lat, lon, *_ = row.split("\t")
    return name, int(lat) / 100, int(lon) / 100


def square(text):
    """The middle of a square of the Maidenhead locator, like IO91WM, or None. It is about 5 km wide."""
    text = text.strip().upper() if isinstance(text, str) else ""
    if not SQUARE.fullmatch(text):
        return None
    a, b, c, d, e, f = text
    lon = (ord(a) - 65) * 20 + int(c) * 2 + (ord(e) - 65 + 0.5) / 12 - 180
    return text, (ord(b) - 65) * 10 + int(d) + (ord(f) - 65 + 0.5) / 24 - 90, lon


def streets_around(cutter, lat, lon, source, plain):
    """The streets within 5 km: [name, the nearest part of the town, latitude, longitude]. cutter is street-map.py."""
    tiles, side = cutter.Tiles(source), 1 << ZOOM
    km_lon = cutter.KM_LON * math.cos(math.radians(lat))

    def tile_at(north, east):
        fair = math.radians(max(-85, min(85, lat + north / cutter.KM_LAT)))
        return (lon + east / km_lon + 180) / 360 * side, (1 - math.asinh(math.tan(fair)) / math.pi) / 2 * side

    (left, top), (right, bottom) = tile_at(REACH_KM, -REACH_KM), tile_at(-REACH_KM, REACH_KM)
    wanted = [(x, y) for x in range(math.floor(left), math.floor(right) + 1) for y in range(max(0, int(top)), min(side - 1, int(bottom)) + 1)]
    if len(wanted) > 400:
        raise ValueError("this is too close to a pole for a map")
    spots = [tiles.find(cutter.tile_number(ZOOM, x % side, y)) for x, y in wanted]
    parts, places = {}, []
    with ThreadPoolExecutor(6) as many:
        for (tx, ty), raw in zip(wanted, many.map(tiles.tile, spots), strict=True):
            for layer, tags, kind, shape, extent in cutter.features(raw):
                named = plain(tags.get("name"), 60)
                if not named or not (layer == "roads" and kind == 2 or layer == "places" and kind == 1):
                    continue
                for path in cutter.paths(shape):
                    x, y = path[len(path) // 2]  # a point that lies on the street
                    at = (((tx + x / extent) / side * 360 - 180 - lon) * km_lon, (math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (ty + y / extent) / side)))) - lat) * cutter.KM_LAT)
                    if layer == "places":
                        places.append((named, at))
                    elif math.hypot(*at) <= REACH_KM and (named in parts or len(parts) < STREETS):
                        parts.setdefault(named, []).append(at)
    found = []
    for name, points in parts.items():
        groups = []
        for at in points:
            near = [group for group in groups if any(math.dist(at, one) <= SAME_KM for one in group)]
            groups = [group for group in groups if group not in near] + [[at, *(one for group in near for one in group)]]
        for group in groups:
            centre = [sum(axis) / len(group) for axis in zip(*group, strict=True)]
            east, north = min(group, key=functools.partial(math.dist, centre))
            part = min(places, key=lambda one: math.dist(one[1], (east, north)), default=("",))[0]
            found.append([name, part, round(lat + north / cutter.KM_LAT, 4), round(lon + east / km_lon, 4)])
    return sorted(found, key=lambda one: (fold(one[0]), one[1]))


def search_streets(text, streets):
    """The same for the streets of one town. An empty text gives the first ones."""
    for needle in needles(text):
        found = sorted((fits, fold(one[0]), number) for number, one in enumerate(streets) if (fits := rank(needle, [fold(one[0])])) is not None)
        if found:
            return [{"number": number, "name": streets[number][0], "where": streets[number][1]} for _, _, number in found[:MOST]]
    return []
