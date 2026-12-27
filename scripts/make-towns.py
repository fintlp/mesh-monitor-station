#!/usr/bin/env python3
"""Writes station/towns-1.xz to towns-3.xz, the list of towns and villages for the search of the map. Needs two downloads, see docs/LICENCES.md:

curl -sO https://registry.npmjs.org/cities.json/-/cities.json-1.1.67.tgz
pip download --no-deps geonamescache==3.0.2
Unpack both, then:
python3 scripts/make-towns.py geonamescache/data package/admin1.json
"""
import collections
import importlib.util
import json
import lzma
import math
import re
import sys
from pathlib import Path

STATION = Path(__file__).resolve().parent.parent / "station"
KNOWN = 50000  # people. Only such a town also gets its names in other languages


def main(data, regions):
    spec = importlib.util.spec_from_file_location("towns", STATION / "towns.py")
    towns = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(towns)
    countries = {code: one["name"] for code, one in json.loads((data / "countries.json").read_text()).items()}
    names = {one["code"]: one["name"] for one in json.loads(regions.read_text())}
    found = collections.defaultdict(list)
    for one in json.loads((data / "cities500.json").read_text()).values():
        found[one["countrycode"], one["admin1code"]].append(one)
    lines = []
    for (country, region), group in sorted(found.items()):
        lines.append("=" + ", ".join(filter(None, (names.get(f"{country}.{region}"), countries.get(country, country)))))
        for one in sorted(group, key=lambda one: (one["name"], one["geonameid"])):
            name = " ".join(one["name"].split())
            keys = [] if towns.fold(name) == name.lower() else [towns.fold(name)]
            for other in map(towns.fold, one["alternatenames"] if one["population"] >= KNOWN else []):
                if re.fullmatch(r"[a-z .'-]{3,30}", other) and not any(other.startswith(key) for key in [towns.fold(name), *keys]):
                    keys.append(other)
            lines.append("\t".join([name, f"{one['latitude'] * 100:.0f}", f"{one['longitude'] * 100:.0f}", str(int(math.log2(one["population"] + 1))), ";".join(keys)]).rstrip("\t"))
    each = math.ceil(len(lines) / len(towns.LIST))
    for n, file in enumerate(towns.LIST):
        file.write_bytes(lzma.compress("\n".join(lines[n * each:(n + 1) * each]).encode(), preset=6))


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:3]))
