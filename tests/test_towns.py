"""The search for the middle of the map, and the street map of a station that has only the add-on Radio."""
import importlib.util
import json
import lzma
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_streets import feature, layer, own, pmtiles  # noqa: F401  (own is a fixture)

ROOT = Path(__file__).parents[1]


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


towns, cutter, plain = load(ROOT / "station/towns.py"), load(ROOT / "station/street-map.py"), load(ROOT / "station/plain.py").plain


@pytest.fixture
def small(tmp_path):
    file = tmp_path / "towns.xz"
    file.write_bytes(lzma.compress("\n".join(["=Tyrol, Austria", "Hall by the Lake\t4728\t1151\t13", "Innsbruck\t4726\t1139\t17\tinsbruck",
                                              "=England, United Kingdom", "Hall\t5100\t0\t9", "Whitehall\t5100\t0\t12", "Great Hall\t5100\t0\t12", "Münster\t5100\t0\t12\tmunster"]).encode()))
    return [file]


def test_a_town_is_found_without_accents_and_the_whole_name_comes_first(small):
    assert [one["name"] for one in towns.search("HALL", small)] == ["Hall", "Hall by the Lake", "Great Hall"]  # not in the middle of a word
    assert towns.search(" insbruck ", small) == [{"number": 2, "name": "Innsbruck", "where": "Tyrol, Austria"}]  # and no coordinates
    assert [towns.search(text, small)[0]["name"] for text in ("munster", "Münster", "Muenster")] == ["Münster"] * 3
    assert towns.search("h", small) == towns.search("zzz", small) == towns.search("England", small) == []


def test_only_a_line_with_a_town_has_a_place(small):
    assert towns.town(2, small) == ("Innsbruck", 47.26, 11.39)
    assert [towns.town(number, small) for number in (0, -1, 99, None, True, "2")] == [None] * 6


def test_the_list_of_the_station():
    found = towns.search("innsbruck")
    assert found[0]["where"] == "Tyrol, Austria" and towns.town(found[0]["number"]) == ("Innsbruck", 47.26, 11.39)
    assert towns.search("muenchen")[0]["name"] == "Munich"


def test_a_square_of_the_locator():
    assert towns.square(" io91wm ") == ("IO91WM", pytest.approx(51.5208, abs=1e-3), pytest.approx(-0.125))
    assert [towns.square(text) for text in ("IO91", "ZZ91WM", "", None)] == [None] * 4


def test_the_streets_around_a_town(tmp_path):
    tile = (layer("roads", [("name", "High\u202e Street"), ("name", "")], feature(2, [0, 0], (0, 0), (2000, 2000), (4000, 4000)), feature(2, [1, 1], (0, 0), (1, 1)))
            + layer("places", [("name", "Hilltop")], feature(1, [0, 0], (2000, 2000))) + layer("water", [("name", "Brook")], feature(2, [0, 0], (0, 0), (9, 9))))
    found = towns.streets_around(cutter, 51.48, 0, pmtiles(tmp_path / "map", tile), plain)
    assert {(name, part) for name, part, *_ in found} == {("High Street", "Hilltop")}
    assert len(found) == 1  # the same tile everywhere: the pieces are near to each other, so it is one street
    assert all(abs(lat - 51.48) < 0.05 and abs(lon) < 0.08 for _, _, lat, lon in found)
    assert towns.search_streets("str", found) == [{"number": 0, "name": "High Street", "where": "Hilltop"}]
    assert towns.search_streets("brook", found) == []


# ---- a station with only the add-on Radio -------------------------------------------------

@pytest.fixture
def radio(own, direct, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(direct.around, "RADIO_FILE", tmp_path / "radio" / "place.json")
    for name in ("radio", "radio-2"):
        (tmp_path / name).mkdir()
    own.around.drop("meshtastic")
    asked = []
    monkeypatch.setattr(own.streets, "load", lambda: asked.append(own.around.cut_here()))

    def says(lat, lon, fixed, name="radio"):
        (tmp_path / name / "place.json").write_text(json.dumps({"lat": lat, "lon": lon, "fixed": fixed}))
        own.streets.tick()
    return SimpleNamespace(says=says, asked=asked, station=lambda: own.around.view()["station"], **vars(own))


def region(radio, lat, lon):
    (radio.card / "streets-own-place.json").write_text(json.dumps({"id": "0a1b2c3d", "lat": lat, "lon": lon}))
    radio.streets.tick()


def test_the_gps_of_the_radio_is_the_middle(radio):
    assert radio.around.cut_here() is None and radio.station()["place"] == "none"
    radio.says(51.4779, -0.0015, True)
    assert radio.around.cut_here() == (51.48, 0.0)
    region(radio, 51.48, 0)
    here = radio.station()
    assert here["place"] == "radio" and here["away"] is None and here["streets"] == ["0a1b2c3d", 0.1, 0.23] and "51.4" not in json.dumps(here)


def test_a_station_that_has_moved_says_so_and_loads_nothing_by_itself(radio):
    region(radio, 51.48, 0)
    radio.says(51.75, 0, True)
    assert radio.station()["away"] == 30 and radio.station()["streets"][2] == pytest.approx(-29.86, abs=0.02)  # still at its true place
    radio.says(47.27, 11.39, True)
    assert radio.station()["away"] > 900 and radio.station()["streets"] is None
    assert not radio.asked


def test_two_radios_have_one_place(radio):
    radio.says(51.75, 0, False)
    radio.says(51.4779, -0.0015, True, "radio-2")
    assert radio.station()["place"] == "radio" and radio.around.cut_here() == (51.48, 0.0)  # the one whose GPS knows it
    radio.says(51.75, 0, True)
    assert radio.around.cut_here()[0] == pytest.approx(51.75, abs=0.011)


def test_what_somebody_chooses(radio):
    town = towns.search("innsbruck")[0]["number"]
    radio.ask(do="choose", town=town)
    assert json.loads((radio.card / "map-place.json").read_text()) == {"lat": 47.26, "lon": 11.39, "name": "Innsbruck", "sort": "town"}
    assert radio.asked == [(47.26, 11.4)] and radio.station()["name"] == "Innsbruck"
    region(radio, 47.26, 11.4)
    (radio.card.parent / "run/streets-near.json").write_text(json.dumps({"town": town, "streets": [["High Street", "Hilltop", 47.27, 11.4]]}))
    radio.ask(do="choose", town=town, street=0)
    assert json.loads((radio.card / "map-place.json").read_text())["name"] == "High Street, Innsbruck"
    assert len(radio.asked) == 1  # the street map is of this place already
    for odd in ({"street": 1}, {"street": -1}, {"street": "0"}, {"town": 1, "street": 0}, {"town": 0}, {"town": None}):
        radio.ask(do="choose", **{"town": town, **odd})
        assert json.loads((radio.card / "map-place.json").read_text())["name"] == "High Street, Innsbruck"
    radio.ask(do="choose", square="IO91WM")
    assert radio.asked[1:] == [(51.52, -0.12)]
    radio.says(51.4779, -0.0015, True)  # the GPS counts more
    assert radio.station()["place"] == "radio" and radio.around.cut_here() == (51.48, 0.0)


def test_the_streets_come_from_another_process(direct, own, tmp_path, monkeypatch):  # noqa: F811
    run, asked = direct.subprocess.Popen, []

    def start(cmd, **how):
        asked.append(cmd)
        answer = '[["High Street", "", 1, 2]]' if len(asked) == 1 else "null"
        return run([sys.executable, "-c", f"import sys; sys.stdin.read(); print({answer!r})"], **how)

    monkeypatch.setattr(direct.subprocess, "Popen", start)
    town, file = towns.search("innsbruck")[0]["number"], tmp_path / "run/streets-near.json"
    for expected in ([["High Street", "", 1, 2]], None):
        file.unlink(missing_ok=True)
        own.ask(do="streets", town=town)
        for _ in range(100):
            if file.exists():
                break
            time.sleep(0.05)
        assert json.loads(file.read_text())["streets"] == expected
    assert "47." not in " ".join(asked[0]) and asked[0][-1] == "--streets"


def test_the_settings_search_and_tell_the_radio(admin, monkeypatch):
    with pytest.raises(admin.Problem, match="reads itself"):
        admin.own_map("towns", text="innsbruck")
    (admin.ETC / "radio.json").write_text('{"here": false}')
    assert not admin.radio_on_map()
    (admin.ETC / "radio-2.json").write_text('{"here": true}')
    found = admin.own_map("towns", text="innsbruck")["found"]
    assert found[0]["name"] == "Innsbruck" and set(found[0]) == {"number", "name", "where"}
    assert admin.own_map("towns", text="io91wm")["found"][0]["square"] == "IO91WM"
    for bad in ({"do": "towns"}, {"do": "towns", "text": "x" * 61}, {"do": "choose"}, {"do": "choose", "square": "../../x"}, {"do": "choose", "town": -1}, {"do": "choose", "town": True}, {"do": "streets"},
                {"do": "choose", "town": 1, "street": "0"}):
        with pytest.raises(admin.Problem, match="Bad request"):
            admin.own_map(**bad)
    near, place = admin.TICKER / "streets-near.json", admin.DATA.with_name("map-place.json")

    def answer(streets):
        def sleep(_):
            (admin.TICKER / "map-ask.json").unlink(missing_ok=True)
            near.write_text(json.dumps({"town": 5, "streets": streets}))
            place.write_text('{"lat": 51.5, "lon": -0.12, "sort": "town"}')
        monkeypatch.setattr(admin.time, "sleep", sleep)

    answer(None)
    with pytest.raises(admin.Problem, match="did not load"):
        admin.own_map("streets", town=5)
    answer([["High Street", "Hilltop", 51.5, -0.12]])
    assert admin.own_map("streets", town=5)["count"] == 1
    assert admin.own_map("streets-find", town=5, text="high")["found"] == [{"number": 0, "name": "High Street", "where": "Hilltop"}]
    assert admin.own_map("streets-find", town=6, text="high")["found"] == []
    admin.own_map("choose", town=5, street=0)
    told = admin.ETC / "radio-place.json"
    assert json.loads(told.read_text()) == {"lat": 51.5, "lon": -0.12, "blurKm": 2} and told.stat().st_mode & 0o777 == 0o640
    admin.own_map("forget-place")
    assert not told.exists() and not place.exists()


def test_the_display_gets_only_what_makes_sense(server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "TICKER", tmp_path)
    assert server.map_place() is None
    good = {"place": "hand", "name": "Innsbruck\u202e", "away": 30, "streets": ["0a1b2c3d", 1, -30]}
    for change, expected in (({}, {}), ({"place": "odd"}, {"from": "none"}), ({"away": "x"}, {"away": None}), ({"streets": ["a", 1, 1e9]}, {"streets": None}), ({"streets": None}, {"streets": None})):
        (tmp_path / "map-direct.json").write_text(json.dumps({"version": 1, "maps": {}, "station": {**good, **change}}))
        assert server.map_place() == {"from": "hand", "name": "Innsbruck", "away": 30, "streets": ["0a1b2c3d", 1, -30], **expected}
