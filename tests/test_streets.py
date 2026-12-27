import gzip
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path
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
    root = gzip.compress(b"".join(map(varint, [1, 0, 4 ** 15, len(packed), 1])))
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


# ---- a node that the station reads itself ---------------------------------------------

@pytest.fixture
def own(direct, tmp_path):
    """direct.py with one node, and the place where it leaves its files."""
    around = direct.around.Around()
    around.set("meshtastic", HOME, [("Hilltop", (HOME[0] + 0.1, HOME[1]), 1, 0, 0)], 1)
    for name in ("run", "card"):
        (tmp_path / name).mkdir()
    streets = direct.StreetMap(tmp_path / "card", tmp_path / "run", around)

    def ask(**told):
        (tmp_path / "run" / "map-ask.json").write_text(json.dumps({"at": time.time(), **told}))
        streets.tick()

    return SimpleNamespace(streets=streets, around=around, ask=ask, card=tmp_path / "card", state=lambda: json.loads((tmp_path / "run" / "streets-state.json").read_text()))


def test_the_station_cuts_with_the_same_program_as_the_gateway():
    assert (ROOT / "station/street-map.py").read_text() == (ROOT / "skills/mesh-station-connect/street-map.py").read_text(), "copy the one of the skill"


def test_the_station_loads_the_streets_itself_when_somebody_asks(direct, server, own, tmp_path, monkeypatch):
    run, source = direct.subprocess.Popen, pmtiles(tmp_path / "map", TILE)
    code = "import importlib.util, sys, pathlib; s = importlib.util.spec_from_file_location('d', sys.argv[1]); d = importlib.util.module_from_spec(s); s.loader.exec_module(d)\n" \
           "problem = d.cut_streets(pathlib.Path(sys.argv[2]), sys.argv[3]); print(problem or '', end=''); sys.exit(1 if problem else 0)"
    seen = []

    def start(cmd, **how):
        seen.append(cmd)
        return run([sys.executable, "-I", "-c", code, cmd[2], str(own.card), source], **how)

    monkeypatch.setattr(direct.subprocess, "Popen", start)
    own.streets.tick()
    assert not seen  # never by itself
    own.ask(do="load")
    assert own.state()["state"] == "loading"
    own.ask(do="load")
    assert len(seen) == 1 and "51." not in " ".join(seen[0])
    own.streets.worker[0].wait(30)
    own.streets.tick()
    assert own.state()["state"] == "done"
    streets = json.loads((own.card / "streets-own.json").read_text())
    assert "51.4" not in json.dumps(streets) and [one["km"] for one in streets["levels"]] == [500, 130, 45, 16, 5]
    assert json.loads((own.card / "streets-own-place.json").read_text()) == {"id": streets["id"], "lat": 51.48, "lon": 0.0, "near": 2}  # rounded
    assert server.streets_near(own.card / "streets-own-place.json") == 2
    assert own.around.view()["maps"]["meshtastic"]["streets"] == [streets["id"], 0.1, 0.23]
    Path(source).write_text("<html>" * 99)
    own.ask(do="load")
    own.streets.worker[0].wait(30)
    own.streets.tick()
    assert own.state()["state"] == "failed" and "not a map file" in own.state()["message"]
    assert json.loads((own.card / "streets-own.json").read_text()) == streets  # the old one stays
    monkeypatch.setattr(server, "TICKER", own.card.parent / "run")
    assert server.streets_job()["state"] == "failed"


def test_the_small_streets_around_the_station(streets, server, tmp_path):
    near = load("station/streets-near.py", "near")
    roads = [("kind", "minor_road"), ("name", "Example Lane"), ("kind", "path"), ("kind_detail", "pedestrian"), ("kind_detail", "footway"), ("name", "Market"), ("name", "SECRET")]
    tile = layer("roads", roads, feature(2, [0, 0, 1, 1], (0, 100), (4096, 100)), feature(2, [2, 2, 3, 3, 5, 5], (100, 4000), (100, 1000)), feature(2, [2, 2, 4, 4, 6, 6], (0, 0), (4096, 4096)))
    one = near.level(streets, *HOME, pmtiles(tmp_path / "map", tile))
    assert set(one) == {"km", "perKm", "names", "titles", "titled", *streets.LINES, "street"} and one["street"] and not one["road"]
    assert one["titles"] == ["Example Lane", "Market"] and "SECRET" not in json.dumps(one)  # footpaths stay out
    called = [one["titles"][number] for number in one["titled"]["street"]]
    assert set(called) == {"Example Lane", "Market"} and called == sorted(called) and len(called) == len(one["street"])
    tiles_wide = 2 * near.REACH_KM / (40075 / 2 ** 14 * 0.6228)
    lane = one["street"][0]
    assert len(lane) == 4 and abs(lane[2]) / one["perKm"] > 0.9 * 2 * near.REACH_KM and called.count("Example Lane") <= tiles_wide + 2  # one line through all tiles
    assert server.streets_level(json.loads(json.dumps(one))) == one
    for odd in ({"perKm": 0}, {"perKm": None}, {"street": [[1, 2, 3]]}, {"titles": 5}, {"titles": []}, {"titled": {}}, {"titled": {"motor": [], "road": [0], "street": []}},
                {"titled": {"motor": [], "road": [], "street": [True]}}):
        with pytest.raises((ValueError, TypeError, KeyError)):
            server.streets_level({**one, **odd})


def test_the_pieces_of_a_street_become_one_line():
    near = load("station/streets-near.py", "near")
    assert list(near.inside([(-50, 10), (50, 10), (150, 10)], 100)) == [[(0, 10), (50, 10), (100, 10)]]
    assert list(near.inside([(10, 10), (10, 150), (60, 150), (60, 10)], 100)) == [[(10, 10), (10, 100)], [(60, 100), (60, 10)]]
    assert list(near.inside([(-9, -9), (-5, -5)], 100)) == []
    pieces = [[(1, 0), (2, 0.1)], [(1, 0), (0, 0)], [(2, 0.1), (3, 0)], [(2, 0.1), (2, 1)], [(7, 7), (8, 8)]]  # one forks off, one lies elsewhere
    found = sorted((sorted(line) for line in near.joined(pieces)), key=lambda line: (len(line), line))
    assert found == [[(2, 0.1), (2, 1)], [(7, 7), (8, 8)], [(0, 0), (1, 0), (2, 0.1), (3, 0)]]
    assert [len(line) for line in near.joined([[(0, 0), (1, 0), (1, 1), (0, 0)]])] == [4]  # a round one ends


def test_a_street_map_from_before_the_names(server, tmp_path):
    file = tmp_path / "place.json"
    for told, near in (('{"near": true}', 1), ('{"near": 2}', 2), ("{}", 0), ("[]", 0), ('{"near": "x"}', 0)):
        file.write_text(told)
        assert server.streets_near(file) == near


def test_an_old_or_odd_request_is_dropped(own):
    for told in ({"do": "load", "at": 1}, {"do": "place"}, {"do": "place", "id": "a", "east": "x", "north": 0}, {"do": "odd"}):
        own.ask(**told)
        assert not own.streets.worker and not list(own.card.iterdir())


def test_somebody_shows_where_the_node_is(own):
    (own.card / "streets-own-place.json").write_text(json.dumps({"id": "0a1b2c3d", "lat": HOME[0], "lon": HOME[1]}))
    own.around.set("meshtastic", None, [("Hilltop", (HOME[0] + 0.1, HOME[1]), 1, 0, 0)], 1)
    own.streets.tick()
    assert own.around.view()["maps"]["meshtastic"]["centre"] == "middle"
    own.ask(do="place", id="ffffffff", east=0, north=0)  # another street map than the one on the display
    assert not (own.card / "map-place.json").exists()
    own.ask(do="place", id="0a1b2c3d", east=2, north=-1)
    one = own.around.view()["maps"]["meshtastic"]
    assert (one["centre"], one["byHand"], one["streets"]) == ("own", True, ["0a1b2c3d", pytest.approx(-2, abs=0.02), pytest.approx(1, abs=0.02)])
    assert (own.card / "map-place.json").stat().st_mode & 0o777 == 0o600
    own.around.set("meshtastic", HOME, [("Hilltop", HOME, 1, 0, 0)], 1)  # what the node says counts more
    assert "byHand" not in own.around.view()["maps"]["meshtastic"]


def test_the_settings_pass_on_only_what_makes_sense(admin, monkeypatch):
    with pytest.raises(admin.Problem, match="reads itself"):
        admin.own_map("load")
    (admin.ETC / "sources.json").write_text(json.dumps({"meshtastic": {"mode": "usb"}}))
    for bad in ({"do": "odd"}, {"do": "place"}, {"do": "place", "id": "0a1b2c3d", "east": 1e9, "north": 0}, {"do": "place", "id": "../../x", "east": 1, "north": 0},
                {"do": "place", "id": "0a1b2c3d", "east": True, "north": 0}):
        with pytest.raises(admin.Problem, match="Bad request"):
            admin.own_map(**bad)
    box, seen = admin.TICKER / "map-ask.json", []

    def sleep(_):
        seen.append(json.loads(box.read_text()))
        box.unlink()
        admin.DATA.with_name("map-place.json").write_text('{"lat": 51.5, "lon": -0.12}')

    monkeypatch.setattr(admin.time, "sleep", sleep)
    admin.own_map("place", id="0a1b2c3d", east=1.5, north=-2)
    assert {k: v for k, v in seen[0].items() if k != "at"} == {"do": "place", "id": "0a1b2c3d", "east": 1.5, "north": -2}
    monkeypatch.setattr(admin.time, "sleep", lambda _: None)
    with pytest.raises(admin.Problem, match="does not read a node"):
        admin.own_map("load")
    assert not box.exists()


def test_the_own_street_map_goes_with_the_last_node(admin):
    files = [admin.DATA.with_name(name) for name in ("streets-own.json", "streets-own-place.json", "map-place.json")]
    for file in files:
        file.write_text("{}")
    admin.source_set("meshtastic", "direct", "192.0.2.31", 4403)
    admin.unbind()
    assert all(file.exists() for file in files)
    admin.source_set("meshtastic", "off")
    assert not any(file.exists() for file in files)
