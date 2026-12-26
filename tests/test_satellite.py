import array
import base64
import io
import json
import struct
import zlib
from types import SimpleNamespace

import pytest
from conftest import load

HOME = (47.27, 11.39)


@pytest.fixture
def satellite():
    return load("skills/mesh-station-connect/satellite.py", "satellite")


def tiff(colour_at, side=64, block=32):
    """One file of one degree with one copy inside, as WorldCover has it."""
    blocks = []
    for top in range(0, side, block):
        for left in range(0, side, block):
            raw = array.array("H")
            for y in range(block):
                last = [0] * 4
                for x in range(block):
                    now = [*colour_at((left + x) / side, (top + y) / side), 7]
                    raw.extend((a - b) & 0xFFFF for a, b in zip(now, last))
                    last = now
            blocks.append(zlib.compress(raw.tobytes()))
    count = len(blocks)
    data = 1024
    places = [data + sum(map(len, blocks[:i])) for i in range(count)]
    head = bytearray(data)
    struct.pack_into("<4sI", head, 0, b"II*\0", 8)
    struct.pack_into("<4H", head, 500, 16, 16, 16, 16)
    struct.pack_into(f"<{count}I", head, 520, *places)
    struct.pack_into(f"<{count}I", head, 600, *map(len, blocks))
    tags = [(256, 3, 1, side), (257, 3, 1, side), (258, 3, 4, 500), (259, 3, 1, 8), (277, 3, 1, 4), (284, 3, 1, 1), (317, 3, 1, 2),
            (322, 3, 1, block), (323, 3, 1, block), (324, 4, count, 520), (325, 4, count, 600)]
    struct.pack_into("<H", head, 8, len(tags))
    for i, tag in enumerate(tags):
        struct.pack_into("<HHII", head, 10 + 12 * i, *tag)
    return bytes(head) + b"".join(blocks)


def files(found):
    """A reader like the one in street-map.py, for files in memory."""
    def reader(source, most):
        name = source.rsplit("_", 2)[1]

        def read(start, length):
            if name not in found:
                raise FileNotFoundError
            assert length <= most
            return found[name][start:start + length].ljust(length, b"\0")
        return read
    return reader


def test_the_names_of_the_files(satellite):
    assert [satellite.file_name(*spot) for spot in ((47, 11), (-18, 179), (-18, 180), (0, -1))] == [("N47", "E011"), ("S18", "E179"), ("S18", "W180"), ("N00", "W001")]


def test_north_is_up_and_the_middle_is_in_the_middle(satellite):
    """West of the centre is red, the north is green. The file in the east is missing, as in the sea."""
    west = (HOME[1] - 11)
    found = files({"N47E011": tiff(lambda x, y: (4000 if x < west else 0, 3000 if y < 1 - (HOME[0] - 47) else 0, 100))})
    rows = satellite.picture(found, *HOME, 15, 32, 0)
    assert len(rows) == 32 and all(len(line) == 32 for row in rows for line in row)
    assert (rows[2][0][2], rows[2][1][2]) == (4000, 3000)
    assert (rows[-3][0][-3], rows[-3][1][-3]) == (0, 0)
    assert abs(sum(1 for n in rows[0][0] if n) - 16) <= 2
    far = satellite.picture(found, 47.5, 11.99, 15, 32, 0)
    assert far[16][2][0] == 100 and far[16][2][-1] == 0


def mosaic(zone_colour, pixel=6000):
    """The files of the mosaic for red, green and blue: 100 x 160 pixels, one block, in metres of the grid."""
    def reader(source, most):
        zone, band = source.split("/")[-2][:2], source.split("/")[-2][2:]
        if band != "T" or zone not in zone_colour:
            def read(*_):
                raise FileNotFoundError
            return read
        value = zone_colour[zone]
        colour = value["B04 B03 B02".split().index(source[-7:-4])]
        # The first 100 km in the west are empty, as in the real files.
        raw = zlib.compress(array.array("H", [colour if 16 <= x < 100 and y < 160 else 0 for y in range(256) for x in range(256)]).tobytes())
        head = bytearray(10240)
        struct.pack_into("<4sI", head, 0, b"II*\0", 8)
        struct.pack_into("<3d", head, 600, pixel, pixel, 0)
        struct.pack_into("<6d", head, 700, 0, 0, 0, 200000, 5301000, 0)
        tags = [(256, 3, 1, 100), (257, 3, 1, 160), (258, 3, 1, 16), (259, 3, 1, 8), (277, 3, 1, 1), (317, 3, 1, 1), (322, 3, 1, 256), (323, 3, 1, 256),
                (324, 4, 1, 10240), (325, 4, 1, len(raw)), (33550, 12, 3, 600), (33922, 12, 6, 700)]
        struct.pack_into("<H", head, 8, len(tags))
        for i, tag in enumerate(tags):
            struct.pack_into("<HHII", head, 10 + 12 * i, *tag)
        return lambda start, length: (bytes(head) + raw)[start:start + length]
    return reader


def test_the_grid_of_the_mosaic(satellite):
    """Known places: the middle of a zone, the equator, a place in the south, and one in the west."""
    for spot, zone, wanted in (((0, 15), 33, (500000, 0)), ((48, 15), 33, (500000, 5316300.5)), ((-33.8568, 151.2153), 56, (334900.6, 6252265.1)), ((40, 12), 33, (243900.4, 4432069.1))):
        assert satellite.grid(*spot, zone) == pytest.approx(wanted, abs=60)


def test_zones_of_the_mosaic_fill_the_gaps_of_each_other(satellite):
    """At 12 degrees east zone 33 begins, but its file is empty there. The one of zone 32 goes further."""
    found = mosaic({"32": (4000, 100, 100), "33": (100, 4000, 100)})
    rows = satellite.wide_picture(found, 44, 12, 150, 64, 0)
    red, green, _ = rows[32]
    assert 0 not in red and list(red).count(4000) + list(green).count(4000) == 64
    assert red[0] == 4000 and red[33] == 4000 and green[-1] == 4000
    alone = satellite.wide_picture(mosaic({"33": (100, 4000, 100)}), 44, 12, 150, 64, 0)
    assert alone[32][1][0] == 0 and alone[32][1][-1] == 4000


def test_the_far_picture_has_a_sea_and_a_soft_end(satellite):
    rows = [[array.array("H", [0 if x < 20 else 5000 for x in range(100)]) for _ in range(3)] for _ in range(100)]
    satellite.soften(rows, 0.1)
    assert [line[10] for line in rows[50]] == list(satellite.SEA) and [line[20] for line in rows[50]] == list(satellite.SEA)
    assert [line[50] for line in rows[50]] == [5000] * 3
    assert all(abs(line[50] - page) < 600 for line, page in zip(rows[0], satellite.EMPTY)) and rows[0][0][50] < rows[2][0][50] < 5000


def test_only_the_sea_is_no_picture(satellite, monkeypatch):
    monkeypatch.setattr(satellite, "PICTURES", ((15, 32, 0),))
    monkeypatch.setattr(satellite, "WIDE", ())
    with pytest.raises(ValueError, match="no satellite picture"):
        satellite.pictures(*HOME, files({}))
    with pytest.raises(ValueError):
        satellite.pictures(*HOME, files({"N47E011": b"<html>" * 99}))
    with pytest.raises(ValueError):
        satellite.pictures(89, 0, files({}))


def test_small_holes_are_filled(satellite):
    row = [array.array("H", [9, 0, 0, 5]) for _ in range(3)]
    satellite.fill([row])
    assert list(row[0]) == [9, 9, 9, 5]


def test_the_best_code_is_valid(satellite):
    """Also for numbers that would need more than 16 bits, and for only one number."""
    for numbers in ([5], [n for n in range(24) for _ in range(2 ** min(n, 17))]):
        lengths, values, codes = satellite.huffman(numbers)
        assert sorted(values) == sorted(set(numbers)) and sum(lengths) == len(values)
        words = [format(code, f"0{size}b") for code, size in codes.values()]
        assert not any(a != b and b.startswith(a) for a in words for b in words)
        assert not any(set(word) == {"1"} for word in words)


def test_the_jpeg_can_be_opened(satellite, server):
    image = pytest.importorskip("PIL.Image")
    rows = [[array.array("H", [3000 if x < 16 else 200 for x in range(48)]), array.array("H", [40 * y] * 48), array.array("H", [900] * 48)] for y in range(48)]
    raw = satellite.compress(rows)
    picture = image.open(io.BytesIO(raw)).convert("RGB")
    assert picture.size == (48, 48)
    shade = satellite.tone()
    for x, y in ((4, 4), (40, 4), (4, 40), (40, 40)):
        wanted = [shade[line[x]] for line in rows[y]]
        assert all(abs(a - b) < 14 for a, b in zip(picture.getpixel((x, y)), wanted, strict=True))
    assert server.satellite_picture([20, base64.b64encode(raw).decode()])


def small(satellite, pixels=16):
    return base64.b64encode(satellite.compress([[array.array("H", [500] * pixels)] * 3] * pixels)).decode()


def test_the_way_to_the_station_and_back(satellite, server, gateway, tmp_path, monkeypatch, capsys):
    def send(text):
        monkeypatch.setattr(server.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(text.encode())))
        server.receive(tmp_path / "card" / "data.json")

    monkeypatch.setattr(server, "TICKER", tmp_path)
    monkeypatch.setattr(gateway, "STATE", tmp_path)
    monkeypatch.setattr(gateway, "send", send)
    (tmp_path / "meshtastic-nodes.json").write_text(json.dumps({"nodes": [{"self": True, "lat": HOME[0], "lon": HOME[1]}, {"name": "Hilltop", "lat": 47.3, "lon": 11.4}]}))
    gateway.write_private(gateway.HOME / "config.json", "{}")
    gateway.switch_map("on", {})
    picture = small(satellite)
    monkeypatch.setattr(gateway, "load_ground", lambda *_: {"pictures": [[20, picture]]})
    assert gateway.switch_ground("satellite", True, {}) == 0
    file = tmp_path / "card" / "satellite.json"
    stored = json.loads(file.read_text())
    assert stored["pictures"] == [[20, picture]]
    assert server.maps()["meshtastic"]["satellite"] == [stored["id"], 0.0, 0.0]
    assert "47.2" not in file.read_text() + capsys.readouterr().out
    assert gateway.switch_ground("satellite", False, {}) == 0
    assert not file.exists() and gateway.ground_centre("satellite") is None


def test_a_wrong_picture_is_refused(satellite, server):
    good = small(satellite)
    raw = bytearray(base64.b64decode(good))
    size = raw.index(b"\xff\xc0") + 5
    raw[size:size + 4] = struct.pack(">HH", 9000, 9000)
    for bad in ([20, "%%"], [20, base64.b64encode(b"<svg onload=1>").decode()], [20, base64.b64encode(raw).decode()], ["x", good], [20, base64.b64encode(b"\xff\xd8\xff").decode()], [20], 5):
        with pytest.raises((ValueError, TypeError, struct.error)):
            server.satellite_picture(bad)


def test_unbind_deletes_the_picture(admin):
    file = admin.DATA.with_name("satellite.json")
    file.write_text("{}")
    admin.unbind()
    assert not file.exists()
