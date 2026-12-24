import gzip
import io
import json
import os
import shutil
import struct
import subprocess
import sys
from types import SimpleNamespace

import pytest
from conftest import ROOT, load

HOME = (51.4779, -0.0015)


@pytest.fixture
def streets():
    return load("skills/mesh-station-connect/street-map.py", "street_map")


def varint(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes([*out, n])


def field(number, value):
    return varint(number << 3) + varint(value) if isinstance(value, int) else varint(number << 3 | 2) + varint(len(value)) + value


def feature(kind, tags, *points):
    """One line, polygon or point in the steps of the tile."""
    shape, last = [], (0, 0)
    for i, (x, y) in enumerate(points):
        shape += [9] if i == 0 else [(len(points) - 1) << 3 | 2] if i == 1 else []
        shape += [(d << 1) ^ (d >> 31) for d in (x - last[0], y - last[1])]
        last = (x, y)
    return field(2, field(2, b"".join(map(varint, tags))) + field(3, kind) + field(4, b"".join(map(varint, shape))))


def layer(name, pairs, *found):
    """The tags of feature i are key i and value i."""
    return field(3, field(1, name.encode()) + b"".join(found) + b"".join(field(3, k.encode()) for k, _ in pairs)
                 + b"".join(field(4, field(1, v.encode())) for _, v in pairs))


def pmtiles(path, tile):
    """A file with the same tile everywhere."""
    packed = gzip.compress(tile)
    root = gzip.compress(b"".join(map(varint, [1, 0, 4 ** 13, len(packed), 1])))
    head = b"PMTiles\x03" + struct.pack("<8Q", 127, len(root), 0, 0, 0, 0, 127 + len(root), len(packed)) + bytes(24) + bytes([1, 2, 2, 1])
    path.write_bytes(head.ljust(127, b"\0") + root + packed)
    return str(path)


TILE = (layer("roads", [("kind", "highway"), ("kind", "path")], feature(2, [0, 0], (0, 2048), (2000, 2049), (4096, 2048)), feature(2, [1, 1], (0, 0), (4096, 4096)))
        + layer("places", [("kind", "locality"), ("name", "Harbour")], feature(1, [0, 0, 1, 1], (2048, 2048)))
        + layer("buildings", [("kind", "SECRET")], feature(3, [0, 0], (0, 0), (9, 0), (9, 9))))


def test_the_numbers_of_tiles(streets):
    """The examples of the PMTiles specification."""
    assert [streets.tile_number(*t) for t in ((0, 0, 0), (1, 0, 0), (1, 0, 1), (1, 1, 1), (1, 1, 0), (2, 0, 0), (12, 3423, 1763))] == [0, 1, 2, 3, 4, 5, 19078479]


def test_a_region_has_only_lines_and_towns(streets, tmp_path):
    levels = streets.cut(*HOME, pmtiles(tmp_path / "map", TILE))
    assert [one["km"] for one in levels] == [500, 130, 45, 16]
    near = levels[-1]
    assert set(near) == {"km", "names", *streets.LINES}
    assert near["motor"] and not near["road"] and not near["water"]
    assert all(len(line) == 4 for line in near["motor"])  # the point in the middle says nothing new
    assert {name for name, _, _ in near["names"]} == {"Harbour"}
    assert not any(secret in json.dumps(levels) for secret in ("SECRET", "path", "51.4"))


def test_the_place_of_a_town_fits_to_the_stations(streets, gateway, tmp_path):
    """Both programs compute km on their own. The town in the middle of tile 2046/1362 is the check."""
    names = streets.cut(*HOME, pmtiles(tmp_path / "map", TILE))[-1]["names"]
    town = (51.48138, -0.13184)  # the middle of this tile at zoom 12
    east, north = gateway.km_from(HOME, town)
    assert any(abs(e - east) < 0.11 and abs(n - north) < 0.11 for _, e, n in names)


@pytest.mark.parametrize("raw", [b"", b"<html>" * 99, b"PMTiles\x03" + b"\xff" * 119])
def test_a_wrong_file_is_refused(streets, tmp_path, raw):
    (tmp_path / "map").write_bytes(raw)
    with pytest.raises(ValueError):
        streets.cut(*HOME, str(tmp_path / "map"))


def test_a_damaged_or_huge_tile_is_refused(streets, tmp_path):
    for tile in (b"\x1a\xff\xff", bytes(40_000_000)):
        with pytest.raises(ValueError):
            streets.cut(*HOME, pmtiles(tmp_path / "map", tile))


@pytest.fixture
def bound(gateway, tmp_path, monkeypatch):
    sent = []
    folder = tmp_path / "state"
    folder.mkdir()
    monkeypatch.setattr(gateway, "STATE", folder)
    monkeypatch.setattr(gateway, "send", lambda text: sent.append(json.loads(text)))
    (folder / "meshtastic-nodes.json").write_text(json.dumps({"nodes": [
        {"self": True, "lat": HOME[0], "lon": HOME[1]}, {"name": "Hilltop", "lat": HOME[0] + 0.1, "lon": HOME[1]}]}))
    gateway.write_private(gateway.HOME / "config.json", "{}")
    return SimpleNamespace(sent=sent, state=folder, source=pmtiles(tmp_path / "map", TILE))


def test_the_owner_switches_the_streets_on_and_off(gateway, bound, capsys):
    with pytest.raises(SystemExit):
        gateway.switch_ground("streets", True, {}, bound.source)
    assert not bound.sent
    gateway.switch_map("on", {})
    assert "streets" not in bound.sent[-1]["maps"]["meshtastic"]
    assert gateway.switch_ground("streets", True, {}, bound.source) == 0
    streets, stations = bound.sent[-2:]
    assert set(streets) == {"version", "streets"} and set(streets["streets"]) == {"id", "levels"}
    assert stations["maps"]["meshtastic"]["streets"] == [streets["streets"]["id"], 0.0, 0.0]
    assert "51.4" not in json.dumps(bound.sent) + capsys.readouterr().out
    assert (gateway.HOME / "streets.json").stat().st_mode & 0o777 == 0o600
    (bound.state / "meshtastic-map-centre.json").write_text("{}")
    (bound.state / "meshtastic-nodes.json").write_text(json.dumps({"nodes": [{"self": True, "lat": HOME[0] + 0.1, "lon": HOME[1]}, {"name": "a"}]}))
    assert gateway.around("meshtastic", None, 0)["streets"][1:] == [0.0, -11.06]
    gateway.switch_map("off", {})
    assert bound.sent[-1] == {"version": 1, "streets": {}}
    assert gateway.ground_centre("streets") is None


def test_an_old_station_is_named_as_the_reason(gateway, bound, monkeypatch):
    gateway.switch_map("on", {})

    def refuse(text):
        raise OSError("too much data")

    monkeypatch.setattr(gateway, "send", refuse)
    with pytest.raises(SystemExit, match=r"2026\.12\.6"):
        gateway.switch_ground("streets", True, {}, bound.source)
    assert gateway.ground_centre("streets") is None


@pytest.fixture
def receive(server, tmp_path, monkeypatch):
    def one(doc):
        raw = json.dumps(doc, separators=(",", ":")).encode()
        monkeypatch.setattr(server.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw)))
        server.receive(tmp_path / "card" / "data.json")
        file = tmp_path / "card" / "streets.json"
        return json.loads(file.read_text()) if file.exists() else None
    return one


def level(**more):
    return {"km": 16, "water": [], "river": [], "motor": [[1, 2, 3, 4]], "road": [], "border": [], "names": [["Harbour", 1.5, 2]], **more}


def test_the_station_stores_and_deletes_the_streets(receive, server, tmp_path):
    found = receive({"version": 1, "streets": {"id": "a1", "levels": [level(names=[["\u202eevil\x1b", 1, 1], ["far", 1e9, 0], ["Harbour", 1.5, 2]], more="SECRET")]}})
    assert found == {"id": "a1", "levels": [level(names=[["evil", 1, 1], ["Harbour", 1.5, 2]])]}
    assert server.ground_sent(tmp_path / "card" / "streets.json")
    big = level(road=[[7] * 100] * 3000)
    assert receive({"version": 1, "streets": {"id": "a2", "levels": [big]}})["id"] == "a2"
    assert receive({"version": 1, "streets": {}}) is None


@pytest.mark.parametrize("bad", [level(road=[["1", 2]]), level(road=[[1]]), level(road=[[1e9, 0.5]]), level(km="x"), level(motor="odd"), {}, "odd"])
def test_a_wrong_street_map_is_refused(receive, bad):
    with pytest.raises(SystemExit):
        receive({"version": 1, "streets": {"id": "a1", "levels": [bad]}})


def test_only_a_street_map_may_be_large(receive):
    for doc in ({"version": 1, "networks": ["x" * 300_000]}, {"version": 1, "streets": {}, "networks": ["x" * 2_200_000]}):
        with pytest.raises(SystemExit, match="too much data"):
            receive(doc)


def test_unbind_deletes_the_streets(admin):
    file = admin.DATA.with_name("streets.json")
    file.write_text("{}")
    admin.unbind()
    assert not file.exists()


def test_loading_a_part_leaves_nothing_in_the_folder_of_the_skill(tmp_path):
    """OpenClaw compares the whole folder before an update."""
    folder = tmp_path / "skill"
    shutil.copytree(ROOT / "skills/mesh-station-connect", folder, ignore=shutil.ignore_patterns("__pycache__"))
    before = sorted(path.name for path in folder.rglob("*"))
    code = "import runpy, sys; part = runpy.run_path(sys.argv[1])['skill_part']; part('street-map'); part('satellite')"
    env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
    subprocess.run([sys.executable, "-c", code, folder / "mesh-station.py"], check=True, env=env)
    assert sorted(path.name for path in folder.rglob("*")) == before
