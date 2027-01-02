"""Small calculations of the display. They need Node.js, which the station itself does not."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PANEL = (Path(__file__).parents[1] / "station/panel.js").read_text()

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


def part(start):
    """One function or constant of the display, up to the line that ends it."""
    end = r";$" if start.startswith("const") else r"^  }$"
    return re.search(f"^  {re.escape(start)}.*?{end}", PANEL, re.M | re.S)[0]


def run(parts, expression):
    code = "\n".join(["const isNumber = Number.isFinite;", *map(part, parts), f"console.log(JSON.stringify({expression}))"])
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def test_the_word_for_a_signal_counts_the_settings_of_the_radio():
    networks = '{long: {node: {preset: "Long fast"}}, short: {node: {preset: "Short fast"}}, own: {node: {spreadingFactor: 8}}, gateway: {spreadingFactor: 11}, silent: {}}'
    words = run(["const PRESETS", "function strength("], f"Object.entries({networks}).map(([, n]) => [6.5, 0, -8, -17].map((snr) => strength(snr, n)))")
    assert words == [
        ["strong", "strong", "good", "weak"],
        ["good", "good", "weak", "weak"],
        ["strong", "good", "weak", "weak"],
        ["strong", "strong", "good", "weak"],
        ["", "", "", ""]]  # never a guess


def test_each_emoji_is_one_character_and_arrives_as_it_is(server):
    """DELETE takes away one character, and a sign out of two would leave half of it. The keys look like the others: 4 rows of 10."""
    rows = run(["const WORDS"], "WORDS.emojis.map((row) => [...row])")
    signs = [sign for row in rows for sign in row]
    assert [len(row) for row in rows] == [10] * 4 and len(set(signs)) == 40
    assert all(len(sign) == 1 and server.plain(sign) == sign for sign in signs)


COPIES = ["const kindOf", "const sameChannel", "const copiesOf", "const heardBy ", "const heardHere"]


def test_the_choice_on_the_page_messages():
    """A channel stays reachable next to direct messages, and nobody has to choose when there is only one of them."""
    setup = """
      const said = (text) => text, inView = (mesh) => !shown || mesh === shown, onlyBoard = () => quiet;
      let shown = "", quiet = false, thread = "";
      const channels = [{ id: "0", mesh: "meshtastic", name: "Family" }, { id: "0", mesh: "meshcore", name: "Hikers" }];
      const store = { channels, private: {} };
      const channelsOn = () => store.channels, boardChannels = () => store.channels;
      const board = () => [{ id: 1, mesh: "meshtastic", direct: true }, { id: 2, mesh: "meshtastic", channel: "0", channelName: "Family" }, { id: 3, mesh: "meshcore", channel: "0", channelName: "Hikers" }];
      const names = () => threads().map(([, label]) => label), ids = () => boardHere().map((m) => m.id);
    """
    steps = """(() => { const seen = [names(), ids()];
      for (const [name] of threads().slice(1)) { thread = name; seen.push(ids()); }
      thread = "direct"; quiet = true; seen.push(names(), ids()); quiet = false;
      shown = "meshcore"; thread = "meshtastic Family"; seen.push(names(), ids()); shown = "";
      store.private = null; store.channels = channels.slice(0, 1); thread = "direct"; seen.push(names(), ids());
      return seen; })()"""
    code = "\n".join([setup, *map(part, COPIES), part("function threads("), part("function boardHere("), f"console.log(JSON.stringify({steps}))"])
    seen = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert seen == [["All", "Direct", "Family", "Hikers"], [1, 2, 3], [1], [2], [3], [], [1, 2, 3], ["All", "Direct", "Hikers"], [3], [], [1, 2, 3]]


def test_bright_by_day_and_dark_at_night():
    setup = "let now = ''; const store = {}; const timeOfDay = () => now;"
    steps = """(() => { const seen = [];
      const at = (show, night, times) => { store.show = show; store.night = night; seen.push(times.map((t) => { now = t; return isDark(); })); };
      at({ look: "auto" }, { from: "22:00", to: "07:00" }, ["06:59", "07:00", "21:59", "22:00", "00:00", "--:--"]);
      at({ look: "auto" }, { from: "01:00", to: "06:00" }, ["00:59", "01:00", "05:59", "06:00"]);
      at({ look: "bright" }, { from: "22:00", to: "07:00" }, ["23:00", "--:--"]);
      at({ look: "dark" }, { from: "22:00", to: "07:00" }, ["12:00"]);
      at(undefined, undefined, ["12:00", "23:00"]);
      return seen; })()"""
    code = "\n".join([setup, part("function isDark("), f"console.log(JSON.stringify({steps}))"])
    seen = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert seen == [[True, False, False, True, True, True], [False, True, True, False], [False, False], [True], [False, True]]


def test_the_empty_page_says_what_a_restart_does():
    """Only a gateway sends its messages again. A page without messages must not look like a fault."""
    setup = """
      const inView = () => true, boardChannels = () => channels, networks = () => nets, channelsOn = () => channels;
      let nets, channels, store;
      nets = [{ id: "a", direct: true }, { id: "b", direct: false }];
      const says = (direct, priv) => { channels = direct.map((mesh) => ({ mesh })); store = { private: priv }; return emptyBoard().split("After a restart, ")[1]; };
    """
    steps = 'says(["a"], null), says(["b"], null), says(["a", "b"], null), says(["b"], { send: {} }), says([], { send: { a: {} } })'
    code = "\n".join([setup, part("function emptyBoard("), f"console.log(JSON.stringify([{steps}]))"])
    own, sent, both, private, only = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert own == only == "this page starts empty."
    assert sent == "they come back in about a minute."
    assert both == private and "starts empty, and those through OpenClaw" in both


def what_to_show(pages, meshes='["a"]', addons="{}"):
    """The page What to show as its lines, for each call of page(first, map, on)."""
    setup = f"const meshesIn = () => {meshes}, addons = new Map(Object.entries({addons}));" + """
      const demo = null, real = {}, isEmpty = () => false, NUMBERS = [1, 2], meshName = () => "A", helpers = () => ({}), store = { mapSent: true, gpsSent: [] };
      const el = (tag, name, ...children) => ({ name, text: children.flat().filter((c) => typeof c === "string").join(""), children: children.flat().filter(Boolean) });
      const key = (label, action, name) => ({ name, text: label }), wideKey = (s, label, detail) => ({ name: "wide", text: label, detail }), switchKey = (s, label) => ({ name: "switch", text: label });
      const head = () => null, sources = () => [], back = () => null, readHere = meshesIn, writeOn = () => [], throughOpenClaw = () => true, said = (text) => text, setShow = () => {};
      const page = (first, map, on) => {
        const info = { ticker: { a: [{ id: "f", name: "Family", on }] }, show: { first, map, numbers: { a: [1] }, channel: "" }, reply: {}, private: {}, tools: {}, sources: { a: { mode: "gateway" } } };
        const lines = showScreen({ info }, back, null)[2].children;
        const [title, keys] = lines[0].children;
        return { lines: lines.filter((l) => l.name !== "text").map((l) => l.text), off: lines.filter((l) => l.disabled).map((l) => l.text),
                 says: title.children[1].text, keys: keys.children.map((k) => [k.text, !!k.disabled]) };
      };
    """
    code = "\n".join([setup, *map(part, ("function tell(", "const nameOf", "const shownIn", "function showScreen(")), f"console.log(JSON.stringify([{pages}]))"])
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def test_no_line_moves_when_the_first_page_changes():
    numbers, messages, on_map, empty = what_to_show('page("numbers", true, true), page("messages", true, true), page("map", true, true), page("messages", false, false)')
    assert numbers["lines"] == messages["lines"] == on_map["lines"] == empty["lines"] and "Hide the menu on Messages" in numbers["lines"]
    assert numbers["off"] == on_map["off"] == ["Hide the menu on Messages"] and messages["off"] == []
    assert numbers["says"] == messages["says"] == on_map["says"] == "The display returns here after two minutes"
    assert empty["says"] == "Its channel is off, so you see the numbers"
    assert [off for _, off in numbers["keys"]] == [False] * 3 and empty["keys"][2] == ["Map", True]


def test_the_page_live_has_the_newest_message_on_top():
    setup = """
      const el = (tag, name, ...children) => ({ name, children: children.flat().filter((c) => c !== null) });
      const row = () => null, value = () => null, warned = () => null, botAirtime = () => null, batteryValue = () => null, timeOfMessage = (m) => String(m.at), said = (text) => text;
      let channel = "";
      const messagesOf = () => [["Hill", 9], ["Hill", 8], ["Garden", 7]].map(([name, at]) => ({ name, at, text: `text ${at}`, channelName: "Family" }));
      const list = livePage({}).children[1].children[1];
    """
    code = "\n".join([setup, part("function livePage("), "console.log(JSON.stringify([list.name, list.children.map((b) => [b.name, b.children.length, b.children.at(-2)])]))"])
    name, shown = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert name == "list chat"
    assert shown == [["bubble", 3, "text 9"], ["bubble same", 2, "text 8"], ["bubble", 3, "text 7"]]


def test_a_heading_never_takes_the_whole_page():
    """The rules of the map centre once moved the choice of Messages to the middle, because both had the same class."""
    css = (Path(__file__).parents[1] / "station/panel.css").read_text()
    names = {name for more in re.findall(r'el\("div", "head ([a-z ]+)"', PANEL) for name in more.split()}
    assert "chooser" in names
    assert not [name for name in names if re.search(rf"^\.{name} \{{[^}}]*\bflex: 1", css, re.M)]


def test_the_words_of_what_happened():
    """Every entry says since when or how often, and no entry says a time that nobody knows."""
    setup = """
      const said = (text) => text, meshName = (id) => ({ meshtastic: "Meshtastic", meshcore: "MeshCore" }[id] || "");
      const inZone = () => ({ timeZone: "Europe/Vienna" });
      const at = (text) => Date.parse(text) / 1000;
      const lost = { kind: "lost", mesh: "meshcore", text: "the node is not plugged in", times: 1 };
      const list = [
        { ...lost, open: true, since: at("2026-12-23T10:00Z"), until: null },
        { ...lost, times: 3, since: at("2026-12-23T10:00Z"), until: at("2026-12-23T10:20Z") },
        { ...lost, end: "removed", since: at("2026-12-23T22:50Z"), until: at("2026-12-23T23:10Z") },
        { kind: "power", times: 2, end: "restart", since: at("2026-12-23T10:00Z"), until: at("2026-12-23T10:00Z") },
        { kind: "start", times: 1, since: null, until: null },
        { kind: "version", times: 1, text: "v2026.12.10", since: at("2026-12-23T10:00:05Z"), until: at("2026-12-23T10:00:05Z") },
        { kind: "new", mesh: "meshtastic", times: 1, names: [], since: at("2026-12-23T10:00Z"), until: at("2026-12-23T10:00Z") },
        { kind: "new", mesh: "meshtastic", times: 4, names: ["Harbour", "Quarry"], since: at("2026-12-22T10:00Z"), until: at("2026-12-23T10:00Z") }];
    """
    parts = ["function moment(", "const number", "function span(", "function eventText(", "function eventWhen("]
    code = "\n".join([setup, *map(part, parts), "console.log(JSON.stringify([list.map((e) => [eventText(e).flat(9).join(''), eventWhen(e)]), eventText({ kind: 'later' })]))"])
    seen, unknown = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert seen == [
        ["No data from MeshCore: the node is not plugged in", "since 23 Dec, 11:00"],
        ["No data from MeshCore: the node is not plugged in", "23 Dec, 11:00 to 11:20, 3 times"],
        ["No data from MeshCore: the node is not plugged in", "23 Dec, 23:50 to 24 Dec, 00:10, then taken off this display"],
        ["Low power: the power supply is too weak", "23 Dec, 11:00, 2 times, then this computer started again"],
        ["This computer started again", "Time not known, the clock was not set"],
        ["Version 2026.12.10 of the station was installed", "23 Dec, 11:00"],
        ["New station on Meshtastic", "23 Dec, 11:00"],
        ["4 new stations on Meshtastic: Harbour, Quarry and 2 more", "22 Dec, 11:00 to 23 Dec, 11:00"]]
    assert unknown is None


def test_orange_in_a_chart_is_only_over_the_limit_of_a_warning():
    setup = """
      const range = "hours", inZone = () => ({});
      const svg = (tag, attributes, text) => ({ tag, ...attributes, text, inside: [], append(...more) { this.inside.push(...more); } });
      const rows = (...noise) => noise.map((v, i) => [new Date(i * 36e5).toISOString(), v]);
      const drawn = (noise, warnAt) => {
        const { inside } = chart(rows(...noise), 1, "line", { warnAt });
        const over = inside.find((n) => n.tag === "svg"), limit = inside.find((n) => n.class === "limit");
        const marks = inside.filter((n) => n.class === "grid").map((n) => n.y1);
        return { orange: over ? over.inside.map((n) => n.class) : [], cut: over ? over.height === limit.y1 : null, inside: limit ? limit.y1 >= Math.min(...marks) && limit.y1 <= Math.max(...marks) : null,
          black: inside.filter((n) => n.class === "line" || n.class === "dot").length };
      };"""
    parts = [setup, part("function niceStep("), part("function chart(")]
    code = "\n".join(["const isNumber = Number.isFinite;", *parts, """console.log(JSON.stringify([
      drawn([-112, -111, -98], undefined), drawn([-112, -98, null, -97], -100), drawn([-90, -91], -100), drawn([-112, -111], -80)]))"""])
    none, over, all_over, far = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert none == {"orange": [], "cut": None, "inside": None, "black": 1}
    assert over == {"orange": ["line over", "dot over"], "cut": True, "inside": True, "black": 2}  # cut off at the limit, and a gap stays a gap
    assert all_over["inside"] and far["inside"]  # the limit never lies outside the picture


def test_the_limit_comes_from_the_open_warning_about_the_own_radio():
    setup = """const network = (open, enabled = true) => ({ noiseDbm: -98, warnings: { enabled, open } });
      const noise = (more) => ({ kind: "noise", node: false, limit: -100, ...more });"""
    code = "\n".join(["const isNumber = Number.isFinite;", setup, *map(part, ["const openWarnings", "const warned", "const limitOf"]), """console.log(JSON.stringify([
      network([noise()]), network([]), network([noise()], false), network([noise({ limit: null })]), network([noise({ node: true })]), {}].map((n) => limitOf(n, "noise") ?? null)))"""])
    assert json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout) == [-100, None, None, None, None, None]


def test_the_focus_of_a_keyboard_stays_when_the_page_is_drawn_again():
    setup = """
      let page = [];
      const node = (name, keyboard = true) => ({ textContent: name, isConnected: true, getAttribute: () => null, matches: () => keyboard, focus() { document.activeElement = this; } });
      const document = { body: {}, activeElement: null, querySelectorAll: () => page };
      const after = (names, at, next, keyboard) => { page = names.map((name) => node(name, keyboard)); document.activeElement = page[at];
        steady(() => { page.forEach((old) => { old.isConnected = false; }); page = next.map((name) => node(name)); document.activeElement = document.body; }); return page.indexOf(document.activeElement); };
    """
    code = "\n".join([setup, part("function steady("), """console.log(JSON.stringify([after(["Back", "A", "B"], 2, ["Back", "A", "New", "B"]), after(["Back", "145.600"], 1, ["Back", "145.625"]),
      after(["Back", "On", "On"], 2, ["Back", "On", "On"]), after(["Back", "A"], 1, ["Back"]), after(["Back", "A"], 1, ["Back", "A"], false)]));"""])
    found = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert found == [3, 1, 2, -1, -1]  # the last one was a finger or a mouse, so no key gets a frame


def test_nothing_is_drawn_while_a_key_is_held():
    """Else the browser does not count the click, because the key at its end is another one."""
    code = "\n".join(["let pressed = false, late = false, lifted = 0, drawn = 0, lastTouch = Date.now(); const drawAll = () => { drawn += 1; }, steady = (change) => change();",
                      part("function letGo("), part("function draw("), "const seen = [];",
                      "draw(); pressed = true; draw(); draw(); seen.push(drawn); letGo(); seen.push(drawn); letGo(); seen.push(drawn);",
                      "pressed = true; lastTouch -= 11_000; draw(); seen.push(drawn); console.log(JSON.stringify(seen));"])
    assert json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout) == [1, 2, 2, 3]


def test_the_light_counts_a_radio_like_a_mesh():
    setup = """
      const meshName = () => "Meshtastic", networks = () => store.networks, offline = () => "", openWarnings = () => [], trouble = (n) => n.wrong || null;
      let store, addons; console.error = () => {};
      const light = (fault, state = {}, seen = true) => { store = { networks: [], settings: true, configured: { direct: [], gateway: false }, ...state };
        addons = new Map(fault === null ? [] : [["", { seen, store: {}, page: { label: "Radio", fault: typeof fault === "function" ? fault : () => fault } }],
          ["x", { seen: true, page: { label: "Clock" } }]]); return overall().join(" "); };
      const weak = (fault, state = {}) => { light(fault, state); addons.get("").page.warning = () => "battery 27 %"; return overall().join(" "); };
      const mesh = (wrong) => ({ networks: [{ id: "meshtastic", label: "Meshtastic", link: {}, wrong }] });
    """
    code = "\n".join([setup, part("const nameOf"), part("const silent"), part("function receiving("), part("function overall("), """console.log(JSON.stringify([light(null), light("", {}, false), light(""),
      light("not connected"), light(() => { throw new Error(); }),
      light("", mesh()), light("not connected", mesh()), light("", mesh("No link")), light("no answer", mesh("No link")), light(null, mesh("No link")),
      light("", { configured: { direct: ["meshtastic"], gateway: false } }), light("", { configured: { direct: [], gateway: true } }), light(null, { configured: { direct: [], gateway: true } }),
      weak(""), weak("", mesh()), weak("no answer", mesh()), weak("no answer"), weak("", mesh("No link"))]));"""])
    found = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert found == [" Not set up", " Not set up", "ok All OK", "bad Radio: not connected", "bad Radio: no data",
                     "ok All OK", "some Radio: not connected", "some Meshtastic: no link", "bad No data", "bad No data",
                     "some Meshtastic: no data", "some OpenClaw: no data", "bad No data",
                     "some Radio: battery 27 %", "some Radio: battery 27 %", "some Radio: no answer", "bad Radio: no answer", "some Meshtastic: no link"]


SOURCES = ["const nameOf", "const sources", "const several", "function heard(", "function tell(", "const inView"]


def sources(expression, networks="[]", addons="{}", mesh=""):
    """The display's own rules for the line at the top, with pretend meshes and add-ons."""
    code = "\n".join([f'let mesh = "{mesh}"; const helpers = () => ({{}}), networks = () => {networks}, addons = new Map(Object.entries({addons})); console.error = () => {{}};',
                      *(part(p) if p != "const sources" else re.search(r"^  const sources = .*?\)\)\];$", PANEL, re.M | re.S)[0] for p in SOURCES),
                      f"console.log(JSON.stringify({expression}))"])
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


RADIOS = '{ "addon-satellites": { page: { label: "Satellites" } }, "addon-second": { page: { source: "radio", label: "Radio 2" } }, "addon-radio": { page: { source: "radio", label: "Radio" } } }'
ONE_RADIO = '{ "addon-radio": { page: { source: "radio", label: "Radio" } } }'
MESHES = '[{ id: "meshcore", label: "MeshCore" }, { id: "meshtastic", label: "Meshtastic" }]'


def test_the_line_at_the_top_has_the_meshes_and_then_each_radio_under_its_own_name():
    found = sources("sources().map((s) => [s.id, s.kind, s.label])", MESHES, RADIOS)
    assert found == [["meshcore", "mesh", "MeshCore"], ["meshtastic", "mesh", "Meshtastic"], ["addon-radio", "radio", "Radio"], ["addon-second", "radio", "Radio 2"]]


def test_a_single_radio_is_home_and_needs_no_line():
    ask = "[several(), heard() && heard().id, inView('addon-radio')]"
    assert sources(ask, "[]", ONE_RADIO) == [False, "addon-radio", True]
    assert sources(ask, "[]", ONE_RADIO, "gone") == [False, "addon-radio", True]
    assert sources(ask, "[]", RADIOS) == [True, None, True]  # two radios: the overview of both
    assert sources(ask, MESHES, ONE_RADIO) == [True, None, True]
    assert sources(ask, MESHES, ONE_RADIO, "meshcore") == [True, None, False]
    assert sources(ask, MESHES, ONE_RADIO, "addon-radio") == [True, "addon-radio", True]
    assert sources(ask) == [False, None, True]


def test_a_mistake_in_a_radio_takes_away_only_what_it_was_asked_for():
    page = '{ page: { news: () => { throw new Error("no"); }, card: () => null, label: "x" }, store: {} }'
    assert sources(f"[tell({page}, 'news', 0), tell({page}, 'card', 'none'), tell({page}, 'reset')]") == [0, "none", None]


def test_a_radio_has_no_key_at_the_bottom_and_home_starts_it_again():
    code = PANEL[PANEL.index("  function screens() {"):]
    assert "!found.page.source" in code[:code.index("return list;")]  # no key at the bottom
    assert PANEL.count("startAgain();") == 3  # home, another source, and two minutes without a touch


FAULTS = ["const SHORT", "function faults(", "const health"]


def faults(source):
    """What is wrong with a source, and its light."""
    setup = """const helpers = () => ({}), isStale = () => false; console.error = () => {};
      const openWarnings = (n) => n.open || [], trouble = (n) => n.wrong || "";
      const radio = (page, seen = true) => ({ one: { seen, page, store: {} } }), mesh = (wrong, ...kinds) => ({ network: { wrong, open: kinds.map((kind) => ({ kind })) } });"""
    code = "\n".join([setup, part("function tell("), *map(part, FAULTS), f"const source = {source}; console.log(JSON.stringify([faults(source), health(source)]))"])
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def test_each_of_many_sources_has_its_own_light():
    """Red gives no data, orange needs somebody soon. The worst comes first, and what follows from no data is not counted."""
    assert faults('mesh("")') == [[], ["ok", "Link OK"]]
    assert faults('mesh("No link", "noise")') == [[["bad", "No link"]], ["bad", "No link"]]
    assert faults('mesh("", "noise", "battery", "new kind")') == [[["some", "High noise"], ["some", "Low battery"], ["some", "Warning"]], ["some", "High noise"]]
    assert faults("radio({})") == [[], ["ok", "Link OK"]]
    assert faults("radio({}, false)") == [[], ["", ""]]
    assert faults('radio({ fault: () => "not connected", warning: () => "battery 27 %" })') == [[["bad", "Not connected"]], ["bad", "Not connected"]]
    assert faults('radio({ fault: () => "", warning: () => "battery 27 %" })') == [[["some", "Battery 27 %"]], ["some", "Battery 27 %"]]


NAMES = ["const MESHES", "const kindOf", "function meshName("]


def test_the_name_of_a_node():
    """From the settings while they are open, because they are newer, then from the station, else the name of the mesh."""
    setup = 'let settings = {}, store = {};\n'
    ask = '["meshtastic", "meshtastic-2", "meshcore-3", undefined, "gone"].map(meshName)'
    steps = f"""(() => {{ const seen = [{ask}]; store = {{ configured: {{ names: {{ "meshtastic-2": "Lake" }} }} }}; seen.push({ask});
      settings = {{ info: {{ sources: {{ "meshtastic-2": {{ label: "Hill" }} }} }} }}; seen.push(meshName("meshtastic-2")); return seen; }})()"""
    code = "\n".join([setup, *map(part, NAMES), f"console.log(JSON.stringify({steps}))"])
    seen = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert seen == [["Meshtastic", "Meshtastic 2", "MeshCore 3", "", "gone"], ["Meshtastic", "Lake", "MeshCore 3", "", "gone"], "Hill"]


def test_the_page_messages_shows_one_channel_of_all_nodes_that_have_it():
    setup = """const channels = [{ id: "0", mesh: "meshtastic", name: "Family" }, { id: "0", mesh: "meshcore", name: "Hikers" }, { id: "3", mesh: "meshtastic-2", name: "Family" },
        { id: "1", mesh: "meshtastic-2", name: "Club" }];
      const store = { show: { channel: "0" }, messages: channels.map((c, at) => ({ at, channel: c.id, channelName: c.name, mesh: c.mesh })) }, channelsOn = () => channels;"""
    parts = ["const kindOf", "const boardChannel ", "const sameChannel", "const boardChannels", "function board("]
    steps = '(() => { const seen = [boardChannels().length, board().map((m) => m.mesh)]; store.show.channel = ""; return [...seen, boardChannels().length, board().length]; })()'
    code = "\n".join([setup, *map(part, parts), f"console.log(JSON.stringify({steps}))"])
    seen = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert seen == [2, ["meshtastic-2", "meshtastic"], 4, 4]


def test_a_message_of_two_nodes_is_new_once_and_answered_by_one():
    """The second node hears it a moment later. It must not light up again, and the answer goes out through the node that may send."""
    setup = """const MESSAGE = { id: "5 Ann", mesh: "meshtastic", channel: "0", channelName: "Family", name: "Ann", at: 5 };
      const TWICE = { ...MESSAGE, id: "4 Ann", mesh: "meshtastic", copies: [{ id: "4 Ann", mesh: "meshtastic", channel: "0" }, { id: "5 Ann", mesh: "meshtastic-2", channel: "3" }] };
      let store = { reply: { send: { "meshtastic-2": { channels: ["3"] } } } }, before = { ids: new Set(), channels: new Set(["0", "3"]) }, broken = null;
      const unread = new Set(), channelsOn = () => [{ id: "0" }, { id: "3" }], board = () => store.messages, inView = (id) => id === "meshtastic-2", post = () => {};
      const networks = () => ["meshtastic", "meshtastic-2"].map((id) => ({ id, direct: true })), trouble = (n) => n.id === broken;
      const arrive = (m) => { store.messages = [{ ...m }]; lookForNew(); return [...unread]; };"""
    steps = """(() => { const seen = [arrive({ ...MESSAGE, mesh: "meshtastic-2", channel: "3" }), arrive(TWICE)]; unread.clear(); seen.push(arrive(TWICE));
      const to = answerTo(TWICE); seen.push([to.mesh, to.channel, to.id], heardHere(TWICE), heardHere(MESSAGE)); broken = "meshtastic-2"; seen.push(mayReply(TWICE)); return seen; })()"""
    parts = [*COPIES[2:], "const sendsOn", "function answerTo(", "const mayReply", "function lookForNew("]
    code = "\n".join([setup, *map(part, parts), f"console.log(JSON.stringify({steps}))"])
    seen = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert seen == [["5 Ann"], ["5 Ann"], [], ["meshtastic-2", "3", "5 Ann"], True, False, False]


def test_the_keys_beside_a_list_tell_which_lines_are_in_sight():
    lines = '[["k", -30], ["", -8], ["", 15], ["", 45], ["", 75], ["", 105], ["text", 140]].map(([className, top]) => ({ className, getBoundingClientRect: () => ({ top, bottom: top + 30 }) }))'
    code = f"const node = (dataset) => ({{ dataset, children: {lines}, getBoundingClientRect: () => ({{ top: 0, bottom: 100 }}) }});"
    out = subprocess.run(["node", "-e", f"{code}\n{part('function inSight(')}\nconsole.log(JSON.stringify([inSight(node({{ count: '' }})), inSight(node({{}}))]))"], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == [[2, 4, 5], None]  # a line counts when three quarters of it are in sight, titles and hints never do


def test_which_nodes_have_heard_a_message():
    setup = """const said = (text) => text, meshName = (id) => id, copies = ["a", "b", "c"].map((mesh) => ({ mesh }));"""
    steps = "[{ copies }, { copies: copies.slice(1) }, { copies, mesh: 'b', state: 'sent' }].map((m) => heardByAll(m).join(''))"
    code = "\n".join([setup, *map(part, ["const copiesOf", "const heardByAll"]), f"console.log(JSON.stringify({steps}))"])
    seen = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert seen == ["Heard by a, b and c", "Heard by b and c", "Heard by a and c"]


FIRST = re.search(r"^  const firstPage = .*?^  };$", PANEL, re.M | re.S)[0]


def test_messages_of_a_radio_can_be_the_first_page_of_a_station_without_a_mesh():
    code = "\n".join(["let one = null, board = false; const store = { show: { first: 'messages' } }, heard = () => one, hasBoard = () => board, drawn = () => [];",
                      part("const hasPost"), FIRST,
                      "const found = [firstPage()]; one = { one: { page: { source: 'radio' } } }; found.push(firstPage());",
                      "one.one.page.messages = () => null; found.push(firstPage()); one = null; board = true; found.push(firstPage()); console.log(JSON.stringify(found))"])
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == ["overview", "overview", "messages", "messages"]
    idle = PANEL[PANEL.index("  async function refresh()"):]
    assert idle.index('mesh = thread = "";') < idle.index("current = firstPage();")  # else a radio that was chosen would still count


def test_the_settings_for_meshes_wait_for_a_mesh():
    radio = '{ "addon-radio": { page: { source: "radio", label: ({ data }) => data.name, messages: () => null }, store: { data: { name: "Shack" } } } }'  # as the add-on has it: its owner can name it
    with_radio, on_messages, with_mesh = *what_to_show('page("numbers", true), page("messages", true)', "[]", radio), *what_to_show('page("numbers", true)', addons=radio)
    for line in ("Numbers on the overview", "GPS of the nodes", "Channels", "Hide the menu on Messages"):
        assert line in with_mesh["lines"] and line not in with_radio["lines"]
    assert [name for name, _ in with_radio["keys"]] == ["Shack", "Messages", "Map"] and with_mesh["keys"][0][0] == "Numbers"
    assert on_messages["says"] == "The display returns here after two minutes"
    assert what_to_show('page("messages", true)', "[]")[0]["says"] == "No messages here, so you see the overview"
