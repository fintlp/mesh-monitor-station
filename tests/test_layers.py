"""The marks that an add-on puts on the map: what of them is taken, and where they stand. Needs Node.js."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from test_panel import part

MAP = Path(__file__).parents[1] / "station/map.js"

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")

# As much of a browser as map.js needs without drawing. `texts` is all that the page says.
STAGE = """
const window = {}, innerHeight = 480, innerWidth = 800, requestAnimationFrame = () => {};
const el = (tag, name, ...children) => ({ tag, name, children: children.flat(9).filter((c) => c !== null && c !== undefined), on: {}, clientWidth: 800, clientHeight: 400, isConnected: true,
  classList: { toggle() {} }, addEventListener(kind, then) { this.on[kind] = then; }, setPointerCapture() {},
  replaceChildren(...found) { this.children = found; } });
const key = (label, action, name) => { const made = el("button", name, label); made.on.click = action; return made; };
const texts = (node) => (typeof node === "string" ? [node] : (node.children || []).flatMap(texts));
const find = (node, label) => (node.children || []).map((c) => (c.tag === "button" && c.children[0] === label ? c : typeof c === "string" ? null : find(c, label))).find(Boolean);
const mesh = (id, centre, stations, more = {}) => ({ id, label: id, map: { ageS: 0, centre, total: stations.length, stations, ...more } });
const layer = (more = {}) => ({ id: "x", label: "Huts", word: "hut", shape: "square", on: true, marks: [{ id: 1, name: "North hut", east: 6, north: 2, ageS: null, blurKm: 0, note: "open",
  lines: [["State", "open"]], keys: [] }], ...more });
const open = (list, id, layers) => {
  const map = window.stationMap({ el, key, said: (text) => text, duration: (s) => `${s} s`, redraw: () => map.draw() });
  map.draw = () => { [map.root] = map.render(list, id, {}, layers); return texts(map.root); };
  map.tap = (offsetX, offsetY) => { const { on } = map.root.children[0]; on.pointerdown({ pointerId: 1, offsetX, offsetY }); on.pointerup({ type: "pointerup", pointerId: 1, offsetX, offsetY });
    return texts(map.root); };
  map.draw();
  return map;
};
// Far stations in all directions, so that the start view shows 166 / 16.6 = 10 pixels for a km.
const FAR = [["A", 0, 16.6, 60, 1, 0], ["B", 0, -16.6, 60, 1, 0], ["C", -16.6, 0, 60, 1, 0]];
"""


def look(expression):
    code = "\n".join([STAGE, MAP.read_text().replace('"use strict";', ""), f"console.log(JSON.stringify({expression}))"])
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def checked(pages):
    code = "\n".join(["const isNumber = Number.isFinite, demo = null, inView = (id) => id !== 'other'; console.error = () => {};", part("function layers("),
                      f"const addons = new Map(Object.entries({pages}).map(([id, layers]) => [id, {{ page: {{ layers }}, store: {{ data: 5 }} }}]));", "console.log(JSON.stringify(layers()))"])
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def test_a_broken_add_on_takes_away_only_its_own_marks():
    found = checked("""{ broken: () => { throw new Error("no"); }, odd: () => [{ id: 1 }], none: undefined, empty: () => null,
      good: ({ data }) => [{ id: "huts", label: "Huts", word: "hut", shape: "star", marks: [{ id: data, name: 7, east: 1, north: 2 }] }] }""")
    assert found == [{"id": "good huts", "label": "Huts", "word": "hut", "shape": "triangle", "on": False,
                      "marks": [{"id": 5, "name": "7", "east": 1, "north": 2, "ageS": None, "blurKm": 0, "note": "", "lines": [], "keys": []}]}]


def test_what_is_no_place_is_left_out_and_there_is_a_limit():
    found, = checked("""{ a: () => [{ id: "x", marks: [{ east: "1", north: 1 }, { east: NaN, north: 1 },
      { east: 9999, north: 1 }, { north: 1 }, ...Array(900).fill({ name: "n".repeat(900), east: 1, north: 1, blurKm: -4 })] }] }""")
    assert len(found["marks"]) == 500 and len(found["marks"][0]["name"]) == 40 and found["marks"][0]["blurKm"] == 0


def test_a_mark_opens_its_card_and_a_key_hides_it():
    closed, card, hidden, gone = look("""(() => { const map = open([mesh("one", "own", FAR)], "one", [layer()]); const closed = map.draw(), card = map.tap(460, 180);
      find(map.root, "Close").on.click(); find(map.root, "Huts").on.click(); return [closed, card, map.draw(), map.tap(460, 180)]; })()""")
    assert "hut" in closed and "3 on the map" in " ".join(closed)  # a mark is no station of a mesh
    assert card[-20:].count("North hut") == 1 and "6.3 km east" in card and "open" in card
    assert "Huts" in hidden and "hut" not in hidden and "North hut" not in gone


def test_a_station_wins_over_a_mark_at_the_same_place():
    card = look("""open([mesh("one", "own", [...FAR, ["Hilltop", 6, 2, 60, 0, 0]])], "one", [layer()]).tap(460, 180)""")
    assert "Hilltop" in card and "North hut" not in card


def test_marks_stay_beside_the_first_node_when_the_other_mesh_is_shown():
    """The second node stands 6 km to the east of the first one, so a mark 6 km to the east is right above it."""
    card, alone = look("""(() => { const both = [mesh("one", "own", FAR, { first: ["k", 0, 0] }), mesh("two", "own", FAR, { first: ["k", -6, 0] })];
      return [open(both, "two", [layer()]).tap(400, 168), open([mesh("one", "own", FAR), mesh("two", "own", FAR)], "two", [layer()]).draw()]; })()""")
    assert "North hut" in card and "6.3 km east" in card  # from the first node
    assert "Huts" not in alone  # nobody knows how far the nodes are apart


def test_no_marks_without_a_place_of_the_own_node():
    assert "Huts" not in look("""open([mesh("one", "middle", FAR)], "one", [layer()]).draw()""")


def test_the_time_and_a_rough_place():
    old, rough = look("""(() => { const mark = (more) => layer({ marks: [{ ...layer().marks[0], ...more }] });
      return [open([mesh("one", "own", FAR)], "one", [mark({ ageS: 90000 })]).tap(460, 180), open([mesh("one", "own", FAR)], "one", [mark({ blurKm: 5, ageS: 100 })]).tap(460, 180)]; })()""")
    assert "North hut" not in old
    assert "about 6.3 km east" in rough and "± 5.0 km" in rough and "100 s ago" in rough


def test_marks_have_a_map_without_any_mesh():
    page = look("""open([{ id: "", label: "", alone: true, map: { centre: "own", total: 0, stations: [] } }], "", [layer()]).draw()""")
    assert "Huts" in page and "hut" in page and "north is up" in page and "last hour" not in page
    assert "The station is in the middle" in page


def test_the_map_without_a_mesh_needs_the_switch_and_an_add_on():
    """The owner has not allowed a map as long as the switch is off."""
    code = "\n".join(["let found = [], marks = [1], store = { show: { map: true } }; const mapped = () => found, layers = () => marks;", part("function drawn("),
                      """const seen = [drawn().length]; store = { show: { map: false } }; seen.push(drawn().length); store = {}; seen.push(drawn().length);
      store = { show: { map: true } }; marks = []; seen.push(drawn().length); marks = [1]; found = [{ id: "one" }]; seen.push(drawn()[0].id); console.log(JSON.stringify(seen));"""])
    assert json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout) == [1, 0, 0, 0, "one"]


FAR_HUTS = """layer({ marks: [["Near hut", 6], ["Far hut", 100]].map(([name, east], id) => ({ ...layer().marks[0], id, name, east, north: 0 })) })"""


@pytest.mark.parametrize("station", ['{ id: "", label: "", alone: true, map: { centre: "own", total: 0, stations: [] } }', 'mesh("one", "own", FAR)'])
def test_all_shows_the_marks_too_however_far(station):
    """The nearest one and the last one are both in the picture: the far one at its right edge."""
    before, after, hidden = look(f"""(() => {{ const map = open([{station}], "", [{FAR_HUTS}]); const before = map.tap(766, 222); find(map.root, "All").on.click(); map.draw();
      const after = map.tap(766, 222); map.tap(400, 60); find(map.root, "Huts").on.click(); find(map.root, "All").on.click(); map.draw(); return [before, after, map.tap(766, 222)]; }})()""")
    assert "Far hut" not in before and "Far hut" in after and "Far hut" not in hidden


def test_the_start_view_without_a_mesh_fits_the_marks():
    """166 pixels for 100 km, so the far one is right of the middle and not outside."""
    alone = '{ id: "", label: "", alone: true, map: { centre: "own", total: 0, stations: [] } }'
    assert "Far hut" in look(f"""open([{alone}], "", [{FAR_HUTS}]).tap(566, 200)""")


def test_a_radio_that_is_not_chosen_has_no_marks_on_the_map():
    code = "\n".join(['const isNumber = Number.isFinite, demo = null, inView = (id) => id !== "other"; const layers1 = () => [{ id: "x", marks: [] }];', part("function layers("),
                      'const addons = new Map(["mine", "other", "huts"].map((id) => [id, { page: { layers: layers1, source: id === "huts" ? undefined : "radio" }, store: {} }]));',
                      "console.log(JSON.stringify(layers().map((l) => l.id)))"])
    assert json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout) == ["mine x", "huts x"]
