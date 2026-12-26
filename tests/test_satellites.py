"""The add-on Satellites: right times, polite requests, and no word about where the station is."""
import json
import re
import urllib.error

import pytest
from conftest import ROOT, load

ADDON = ROOT / "addons" / "satellites"
DAY, HOUR = 86400, 3600
START = 1798200000  # 25 Dec 2026, 12:00 UTC
PLACE = (51.5, 10.5)
# Invented orbits in the shape of the real ones.
HEAD = ("OBJECT_NAME,OBJECT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,MEAN_ANOMALY,EPHEMERIS_TYPE,"
        "CLASSIFICATION_TYPE,NORAD_CAT_ID,ELEMENT_SET_NO,REV_AT_EPOCH,BSTAR,MEAN_MOTION_DOT,MEAN_MOTION_DDOT\n")
STATION = "ISS (ZARYA),1998-067A,2026-12-25T12:00:00.000000,15.5,.0005,51.6,100,80,20,0,U,25544,999,12345,.1E-3,.1E-3,0\n"
OTHER = "RS-44,2019-096E,2026-12-25T12:00:00.000000,12.79,.021,82.5,40,80,20,0,U,44909,999,1,.1E-3,.1E-3,0\n"
UNKNOWN = "<b>SOMETHING</b>,2019-096F,2026-12-25T12:00:00.000000,12.79,.021,82.5,40,80,20,0,U,99999,999,1,.1E-3,.1E-3,0\n"


@pytest.fixture
def program():
    return load("addons/satellites/satellites.py", "addon_satellites")


class Source:
    """CelesTrak, as far as we need it."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, query):
        self.asked.append(query)
        answer = self.answers.pop(0) if self.answers else HEAD + STATION
        if isinstance(answer, Exception):
            raise answer
        return answer


def refused(code):
    return urllib.error.HTTPError("https://example.com", code, "no", {}, None)


def test_a_locator_is_the_middle_of_its_square(program):
    assert program.locator("JJ00") == (0.5, 1)
    lat, lon = program.locator("jj00AA")
    assert (round(lat, 4), round(lon, 4)) == (0.0208, 0.0417)
    for wrong in ("", "JJ0", "SS00", "JJ00yy", "JJ00aa\n", "JJ00aa00", None, 5):
        assert program.locator(wrong) is None


def test_the_calculation_agrees_with_an_independent_one(program):
    """The numbers on the right come from Skyfield 1.55, for the same orbits and place."""
    satellites = program.orbits(HEAD + STATION + OTHER)
    for number, moment, expected in KNOWN:
        satellite = program.Satrec()
        program.omm.initialize(satellite, satellites[number])
        azimuth, height, far = program.sky(satellite, PLACE, moment)
        assert azimuth == pytest.approx(expected[0], abs=0.02)
        assert height == pytest.approx(expected[1], abs=0.02)
        assert far == pytest.approx(expected[2], abs=0.2)


KNOWN = [
    (25544, START + 0 * HOUR, (301.691, -19.266, 5268.5)),
    (25544, START + 7 * HOUR, (175.185, -48.314, 10052.1)),
    (25544, START + 31 * HOUR, (355.612, -38.766, 8642.9)),
    (44909, START + 0 * HOUR, (340.494, -8.517, 5161.0)),
    (44909, START + 7 * HOUR, (167.323, -15.366, 6298.7)),
    (44909, START + 31 * HOUR, (186.683, -60.597, 12756.4)),
]


def test_each_pass_rises_culminates_and_sets(program):
    found = program.table(program.orbits(HEAD + STATION + OTHER), PLACE, START)
    assert {p["name"] for p in found} == {"ISS", "RS-44"}
    assert [p["rise"] for p in found] == sorted(p["rise"] for p in found)
    for p in found:
        assert p["rise"] < p["top"] < p["set"] < p["rise"] + HOUR / 2
        assert START < p["set"] and p["rise"] < START + DAY
        heights = [h for _, h, _ in p["way"]]
        assert heights[0] < 0.2 and heights[-1] < 0.2 and max(heights) <= p["highest"] + 1
        assert p["highest"] >= program.LOWEST
        shifts = [s for _, _, s in p["way"]]
        assert all(b < a + 0.1 for a, b in zip(shifts, shifts[1:])) and shifts[0] > 0 > shifts[-1]  # it comes, and it goes


def test_a_pass_that_has_begun_stays_on_the_page(program):
    orbits = program.orbits(HEAD + STATION)
    first = program.table(orbits, PLACE, START)[0]
    during = program.table(orbits, PLACE, (first["rise"] + first["set"]) / 2)[0]
    assert abs(during["rise"] - first["rise"]) <= 1 and abs(during["set"] - first["set"]) <= 1
    assert program.table(orbits, PLACE, first["set"] + 5)[0]["rise"] > first["set"]


def test_only_good_numbers_and_known_satellites_are_taken(program):
    assert set(program.orbits(HEAD + STATION + UNKNOWN)) == {25544}
    assert "SOMETHING" not in json.dumps(program.orbits(HEAD + STATION + UNKNOWN)) and "ZARYA" not in json.dumps(program.orbits(HEAD + STATION))
    for old, new in ((",15.5,", ",nan,"), (",15.5,", ",0,"), (",51.6,", ",1e999,"), (",.0005,", ",1.5,"), (",25544,", ",-25544,"), ("2026-12-25T12:00:00.000000", "soon"),
                     ("2026-12-25T12:00:00.000000", "1026-12-25T12:00:00.000000"), (",12345,", ",x,"), (",12345,.1E-3,.1E-3,0", "")):
        assert old in STATION
        assert program.orbits(HEAD + STATION.replace(old, new)) == {}
    for text in ("", "No GP data found", "<html></html>", HEAD):
        assert program.orbits(text) == {}


def test_it_asks_once_a_day_also_after_a_restart(program, tmp_path):
    source = Source()
    kept = program.Orbits(tmp_path / "orbits.json", source)
    assert kept.refresh(START) and source.asked == ["GROUP=amateur&FORMAT=csv"]
    for hours in range(24):
        again = program.Orbits(tmp_path / "orbits.json", source)
        assert not again.refresh(START + hours * HOUR) and set(again.satellites) == {25544}
    assert len(source.asked) == 1
    assert kept.refresh(START + DAY) and len(source.asked) == 2


def test_the_space_station_is_asked_for_if_the_list_has_it_not(program, tmp_path):
    source = Source(HEAD + OTHER, HEAD + STATION)
    kept = program.Orbits(tmp_path / "orbits.json", source)
    assert kept.refresh(START) and set(kept.satellites) == {25544, 44909}
    assert source.asked == ["GROUP=amateur&FORMAT=csv", "CATNR=25544&FORMAT=csv"]


def test_after_a_refusal_it_asks_later_and_later_and_keeps_what_it_has(program, tmp_path):
    source = Source(HEAD + STATION, *[refused(500)] * 6, refused(403))
    path = tmp_path / "orbits.json"
    program.Orbits(path, source).refresh(START)
    now, waits = START + DAY, []
    for _ in range(7):
        kept = program.Orbits(path, source)
        assert not kept.refresh(now) and set(kept.satellites) == {25544}
        waits.append((kept.next - now) / HOUR)
        now = kept.next
    assert waits == [2, 4, 8, 16, 24, 24, 7 * 24]  # 403 means blocked
    assert program.Orbits(path, source).refresh(now) and len(source.asked) == 9


def test_without_a_network_it_tries_again_soon(program, tmp_path):
    kept = program.Orbits(tmp_path / "orbits.json", Source(urllib.error.URLError("no network"), TimeoutError()))
    for _ in range(2):
        assert not kept.refresh(START) and kept.next == START + HOUR / 4
        kept.next = START
    assert kept.refresh(START)


def test_an_answer_that_makes_no_sense_counts_as_a_refusal(program, tmp_path):
    for answer in ("<html>", UnicodeDecodeError("utf-8", b"x", 0, 1, "no"), ValueError("too long")):
        kept = program.Orbits(tmp_path / "none.json", Source(answer))
        kept.next = 0
        assert not kept.refresh(START) and kept.next >= START + 2 * HOUR


def test_a_broken_file_or_a_wrong_clock_does_not_stop_it(program, tmp_path):
    path = tmp_path / "orbits.json"
    for text in ("", "[]", "{}", '{"at": 1, "next": "x", "refused": 0, "orbits": []}', '{"at": 1, "next": 0, "refused": 0, "orbits": [5]}'):
        path.write_text(text)
        assert program.Orbits(path, Source()).refresh(START)
    kept = program.Orbits(path, Source())
    kept.next = START + 100 * DAY
    assert kept.refresh(START)


def test_old_orbits_are_marked_and_then_hidden(program, tmp_path):
    kept = program.Orbits(tmp_path / "orbits.json", Source())
    assert program.page(kept, PLACE, START, True)["state"] == "waiting"
    kept.refresh(START)
    assert program.page(kept, PLACE, START, False) == {"state": "clock"}
    assert program.page(kept, PLACE, START, True)["state"] == "ok"
    old = program.page(kept, PLACE, START + 15 * DAY, True)
    assert (old["state"], old["days"]) == ("old", 15) and old["passes"]
    assert program.page(kept, PLACE, START + 31 * DAY, True)["state"] == "waiting"


def test_the_place_goes_neither_out_nor_to_the_page(program, tmp_path):
    source = Source(HEAD + OTHER)
    kept = program.Orbits(tmp_path / "orbits.json", source)
    kept.refresh(START)
    page = program.page(kept, PLACE, START, True)
    assert set(page) == {"state", "zone", "days", "count", "passes"}
    assert {k for p in page["passes"] for k in p} == {"id", "name", "mode", "low", "high", "rise", "top", "set", "highest", "way"}
    assert all(re.fullmatch(r"(GROUP=amateur|CATNR=25544)&FORMAT=csv", q) for q in source.asked)
    assert program.SOURCE.startswith("https://")
    installer, service = (ADDON / "install.sh").read_text(), (ADDON / "mesh-station-satellites.service").read_text()
    assert 'install -m 600 /dev/null "$SETTINGS"' in installer
    assert "LoadCredential=place:/etc/mesh-station/satellites.json" in service
    hidden = next(line for line in service.splitlines() if line.startswith("InaccessiblePaths="))
    assert "/etc/mesh-station" in hidden and "/var/lib/mesh-station" in hidden


def test_the_page_asks_for_nothing_and_has_no_way_to_be_asked():
    page = (ADDON / "addon.js").read_text()
    assert "fetch" not in page and "innerHTML" not in page and not re.search(r"#[0-9a-fA-F]{6}\b", page)
    assert '"$PAGE/ask"' not in (ADDON / "install.sh").read_text()


def test_the_tests_use_the_same_library_as_the_add_on():
    wanted = (ADDON / "requirements.in").read_text().strip()
    assert wanted in (ROOT / "requirements-dev.in").read_text().splitlines()
    hashes = set(re.findall(r"sha256:[0-9a-f]{64}", (ADDON / "requirements.txt").read_text()))
    assert hashes and hashes <= set(re.findall(r"sha256:[0-9a-f]{64}", (ROOT / "requirements-dev.txt").read_text()))
