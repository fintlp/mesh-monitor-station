"""The add-on Satellites: right times, polite requests, and no word about where the station is."""
import json
import re
import shutil
import subprocess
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
    assert (round(lat * 48), round(lon * 24)) == (1, 1)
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
        heights = [h for _, h in p["way"]]
        assert heights[0] < 0.2 and heights[-1] < 0.2 and max(heights) <= p["highest"] + 1
        assert p["highest"] >= program.LOWEST
        shifts = p["shift"]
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
    assert {k for p in page["passes"] for k in p} == {"id", "name", "mode", "down", "up", "hint", "rise", "top", "set", "highest", "way", "shift"}
    assert all(re.fullmatch(r"(GROUP=amateur|CATNR=25544)&FORMAT=csv", q) for q in source.asked)
    assert program.SOURCE.startswith("https://")
    installer, service = (ADDON / "install.sh").read_text(), (ADDON / "mesh-station-satellites.service").read_text()
    assert 'install -m 600 /dev/null "$SETTINGS"' in installer
    assert "LoadCredential=place:/etc/mesh-station/satellites.json" in service
    hidden = next(line for line in service.splitlines() if line.startswith("InaccessiblePaths="))
    assert "/etc/mesh-station" in hidden and "/var/lib/mesh-station" in hidden


def test_the_page_talks_to_nobody_but_the_page_radio():
    page = (ADDON / "addon.js").read_text()
    assert page.count("fetch(") == 2 and "fetch(RADIO," in page and "fetch(`${RADIO}.json`" in page and 'RADIO = "/addon";' in page
    assert page.count("do:") == 1 and 'do: "follow"' in page and "innerHTML" not in page and not re.search(r"#[0-9a-fA-F]{6}\b", page)
    assert '"$PAGE/ask"' not in (ADDON / "install.sh").read_text()


def test_the_tests_use_the_same_library_as_the_add_on():
    wanted = (ADDON / "requirements.in").read_text().strip()
    assert wanted in (ROOT / "requirements-dev.in").read_text().splitlines()
    hashes = set(re.findall(r"sha256:[0-9a-f]{64}", (ADDON / "requirements.txt").read_text()))
    assert hashes and hashes <= set(re.findall(r"sha256:[0-9a-f]{64}", (ROOT / "requirements-dev.txt").read_text()))


# As much of a browser as addon.js needs. `texts` is all that the page says.
STAGE = """
const node = (tag, name, ...children) => ({ tag, name, style: {}, on: {}, isConnected: true, children: children.flat(9).filter((c) => c !== null && c !== undefined),
  addEventListener(kind, then) { this.on[kind] = then; }, append(...more) { this.children.push(...more); }, setAttribute() {}, querySelector: () => null, replaceChildren(...found) { this.children = found; } });
const texts = (one) => (typeof one === "string" ? [one] : one.children.flatMap(texts));
const find = (one, label) => (typeof one === "string" ? null : one.tag === "button" && texts(one)[0] === label ? one : one.children.map((c) => find(c, label)).find(Boolean));
const document = { createElement: node, createElementNS: (_, tag) => node(tag, "") }, timers = [], setInterval = (then) => timers.push(then), sent = [];
let radio = null;
const fetch = async (address, asked) => { if (asked.method) sent.push([address, JSON.parse(asked.body)]); return { ok: Boolean(radio), json: async () => ({ ageS: 0, data: radio }) }; };
let page;
const window = { addEventListener() {}, statusPanelAddon: (given) => { page = given; } };
Date.now = () => NOW * 1000;
const show = (...passes) => page.render({ ageS: 1, data: { state: "ok", zone: "UTC", passes } }, { el: node, head: (title, state) => node("div", "", title, state) })[0];
const pass = (more) => ({ id: 1, name: "One", mode: "FM", down: [437.8, 437.8], up: [145.99, 145.99], hint: "Tone 67 Hz", rise: 1000, top: 1300, set: 1600, highest: 40,
  way: [[350, 0], [10, 40], [30, 0]], shift: [20, 20, 0, -20, -20], ...more });
const LINEAR = { mode: "SSB", down: [435.61, 435.67], up: [145.935, 145.995], hint: "" };
"""


def page_says(now, expression):
    code = STAGE.replace("NOW", str(now)) + (ADDON / "addon.js").read_text() + f"\n(async () => console.log(JSON.stringify({expression})))()"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


@needs_node
def test_fm_is_corrected_both_ways_in_steps_of_5_khz():
    for now, down, up in ((1000, "437.810", "145.985"), (1300, "437.800", "145.990"), (1599, "437.790", "145.995"), (1225, "437.805", "145.990")):
        said = page_says(now, "texts(show(pass()))")
        assert down in said and up in said and "Tone 67 Hz" in said
    assert "Listen FM, at first" in page_says(500, "texts(show(pass()))") and "437.810" in page_says(500, "texts(show(pass()))")


@needs_node
def test_ssb_turns_the_band_around_and_is_corrected_both_ways():
    said = page_says(1300, "texts(show(pass(LINEAR)))")
    assert {"435.6400", "145.9650", "Listen USB", "Send LSB", "Middle of the band"} <= set(said)
    said = page_says(1000, "texts(show(pass(LINEAR)))")
    assert {"435.6487", "145.9621"} <= set(said)
    # Higher on the way down is lower on the way up, and it ends at the edge of the band.
    said = page_says(1300, "((root) => { for (let i = 0; i < 9; i += 1) find(root, '+').on.click(); return texts(root); })(show(pass(LINEAR)))")
    assert {"435.6700", "145.9350", "100 % of the band"} <= set(said)


@needs_node
def test_the_way_across_north_takes_the_short_side():
    assert any(text.startswith("Now north, 20° high") for text in page_says(1150, "texts(show(pass()))"))


def test_the_shift_is_the_speed_along_the_line_of_sight(program):
    """Over a tenth of the time, so that a coarse calculation would show."""
    orbits = program.orbits(HEAD + STATION)
    satellite = program.Satrec()
    program.omm.initialize(satellite, orbits[25544])
    for one in program.table(orbits, PLACE, START)[:3]:
        for k in (0, 20, 36, 50, 72):
            moment = one["rise"] + (one["set"] - one["rise"]) * k / 72
            speed = (program.sky(satellite, PLACE, moment + 0.05)[2] - program.sky(satellite, PLACE, moment - 0.05)[2]) / 0.1
            assert one["shift"][k] == pytest.approx(-speed / 299792.458 * 1e6, abs=0.15)
        assert 15 < one["shift"][0] < 26  # at 437.8 MHz, that is 7 to 11 kHz


RECEIVERS = [{"number": 0, "label": "A", "locked": "", "sends": False, "tone": ""}, {"number": 1, "label": "B", "locked": "The radio holds this receiver for APRS.", "sends": False, "tone": ""}]
READY = {"state": "ready", "tune": True, "can": {"follow": True}, "receivers": RECEIVERS, "follows": None, "message": ""}


def with_radio(now, radio, then, given="pass()"):
    """The page once it has looked for the radio."""
    return page_says(now, f"await (async () => {{ radio = {json.dumps(radio)}; let root = show({given}); for (const one of timers) await one(); root = show({given}); {then} }})()")


@needs_node
def test_a_tap_hands_one_pass_to_the_radio():
    sent = with_radio(900, READY, "find(root, 'Tune radio').on.click(); const off = find(root, 'B').disabled; find(root, 'A').on.click(); return [off, ...sent];")
    assert sent[0] is True and len(sent) == 2 and sent[1][0] == "/addon"
    wish = sent[1][1]
    assert (wish["do"], wish["receiver"], wish["name"]) == ("follow", 0, "One")
    times, hertz = zip(*wish["steps"])
    assert list(times) == sorted(set(times)) and times[0] == 900 and times[-1] == 1600
    assert hertz == (437_810_000, 437_805_000, 437_800_000, 437_795_000, 437_790_000, 0)
    assert len(json.dumps(wish)) < 4096


@needs_node
def test_only_a_radio_that_can_listen_is_offered():
    offered = "return texts(root).includes('Tune radio');"
    assert with_radio(1100, READY, offered) is True
    for other in (None, {**READY, "state": "resting"}, {**READY, "tune": False}, {**READY, "can": {}}, {**READY, "receivers": []}):
        assert with_radio(1100, other, offered) is False
    assert with_radio(300, READY, offered) is False  # more than ten minutes before
    assert with_radio(1100, READY, offered, "pass(LINEAR)") is False  # it has no SSB there


@needs_node
def test_a_receiver_that_follows_can_be_stopped():
    follows = {**READY, "follows": {"receiver": 0, "name": "One", "until": 1600}}
    said, sent = with_radio(1100, follows, "find(root, 'Stop').on.click(); return [texts(root), sent];")
    assert "Receiver A follows" in said and sent == [["/addon", {"do": "follow", "receiver": 0, "steps": []}]]
    toned = {**follows, "receivers": [{**RECEIVERS[0], "tone": "88.5"}]}
    assert "A follows, silent without tone 88.5" in with_radio(1100, toned, "return texts(root);")
