"""The example data: only in the page, always neutral, and nothing of it on the air. Needs Node.js."""
import json
import re
import shutil
import subprocess

import pytest
from conftest import ROOT
from test_panel import PANEL, part

DEMO = (ROOT / "station/demo.js").read_text()

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


def node(*code):
    return json.loads(subprocess.run(["node", "-e", "\n".join(code)], capture_output=True, text=True, check=True).stdout)


def example(expression):
    """`at(seconds)` moves the clock on from the start of the example."""
    return node("const window = {}; let now = Date.parse('2026-01-10T12:00:00Z'); Date.now = () => now; const at = (s) => { now = Date.parse('2026-01-10T12:00:00Z') + s * 1000; };",
                DEMO.replace('"use strict";', ""), "const demo = window.stationDemo(), real = { clock: { synced: false }, network: { state: 'no-wifi' }, health: { power: 'low' }, version: 'v1', night: 5, "
                "turned: true, settings: true, addons: ['x'], show: { look: 'dark', chinese: true, first: 'messages', quiet: true } };", f"console.log(JSON.stringify({expression}))")


def test_the_state_of_this_computer_stays_real():
    shown = example("demo.over(real)")
    assert shown["clock"] == {"synced": False} and shown["network"] == {"state": "no-wifi"} and shown["health"] == {"power": "low"}
    assert shown["version"] == "v1" and shown["night"] == 5 and shown["turned"] and shown["addons"] == ["x"]
    assert shown["show"]["look"] == "dark" and shown["show"]["chinese"] and not shown["show"]["quiet"]
    assert not shown["wakes"] and not shown["streets"] and not shown["satellite"]


def test_real_meshes_never_mix_with_the_example():
    shown = example("demo.over({ ...real, networks: [{ id: 'meshtastic', label: 'REAL' }], messages: [{ text: 'REAL' }], events: [{ text: 'REAL' }], channels: [{ name: 'REAL' }], private: 'REAL', "
                    "reply: 'REAL', streets: 'REAL', streetsOwn: 'REAL', satellite: 'REAL', streetsJob: 'REAL', configured: 'REAL', updates: 'REAL' })")
    assert "REAL" not in json.dumps(shown)


def test_every_page_has_something_to_show():
    mt, mc = example("demo.over(real)")["networks"]
    assert [n["id"] for n in (mt, mc)] == ["meshtastic", "meshcore"]
    for network in (mt, mc):
        assert network["heard24h"] >= network["heard1h"] > 0
        assert len(network["history"]["hours"]) == 24 and len(network["history"]["days"]) == 30
        assert len(network["map"]["stations"]) > 5 and all(len(s) == 6 for s in network["map"]["stations"])
        assert sum(network["kinds"]["counts"].values()) > 0
    assert mt["direct"] and mt["node"] and mt["stations"]["weather"]
    assert mc["warnings"]["open"] and not mc.get("direct")  # radio warnings exist only through OpenClaw


def test_new_messages_come_in_and_old_ones_go():
    ids = "demo.over(real).messages.map((m) => m.id)"
    start, later, days = example(f"[{ids}, (at(41), {ids}), (at(5 * 86400), {ids})]")
    assert len(later) == len(start) + 1 and later[1:] == start
    assert days and not set(days) & set(start) and len(days) == len(set(days))


def test_a_reply_stays_in_the_page_and_says_so():
    answer, message, direct = example("""[demo.act({ action: "reply", mesh: "meshtastic", channel: "example-family", text: "Hi" }), demo.over(real).messages[0],
      (demo.act({ action: "reply", mesh: "meshtastic", first: "harbour", text: "Private" }), demo.over(real).private.messages[0])]""")
    assert answer["ok"] and answer["message"] == "Example, nothing was sent."
    assert message["text"] == "Hi" and message["state"] == direct["state"] == "example"
    assert direct["name"] == "Harbour" and direct["direct"]


def test_the_tools_have_invented_answers():
    found = example("""(() => { const seen = [], look = (station) => demo.look(`/tools.json?mesh=meshtastic&station=${station}`);
      for (const { id } of look("").stations) { demo.act({ action: "tool", tool: "trace", station: id }); seen.push(look(id).asked.state); at(4); seen.push(look(id).asked); at(0); }
      demo.act({ action: "tool", tool: "around" }); at(4); return [seen, look("").asked, look("hilltop-router").samples.length,
        demo.look("/people.json?mesh=meshtastic").people.length, demo.look("/people.json?mesh=meshcore").people]; })()""")
    traces, around, samples, people, none = found
    assert len(traces) > 20
    for waiting, asked in zip(traces[::2], traces[1::2], strict=True):
        assert waiting == "waiting" and asked["state"] == "done"
        assert asked["there"][-1][0] == asked["name"] and asked["back"][-1][0] == "Example node"
        assert all(isinstance(snr, (int, float)) for _, snr in asked["there"] + asked["back"])
    assert around["found"] and samples > 20 and people > 3 and none == []


def test_nothing_of_a_mesh_leaves_the_page_while_the_example_is_shown():
    """post() and peek() are the only ways out, and the settings are always the real ones."""
    asked, posted = node("let demo = null; const seen = [], posted = [], "
                         "fetch = async (path, more) => { posted.push([path, more.body ? JSON.parse(more.body).action : '']); return { ok: true, json: async () => ({}) }; };",
                         part("const OF_THE_MESH"), part("async function post("), part("async function peek("),
                         """const go = async () => { for (const action of ["reply", "tool", "private-read", "wake", "info", "source-set"]) await post({ action });
        await peek("/tools.json"); await peek("/people.json"); };
      (async () => { demo = { act: (r) => seen.push(r.action), look: (p) => seen.push(p) }; await go(); const first = posted.splice(0);
        demo = null; await go(); console.log(JSON.stringify([[seen, first], posted])); })()""")
    seen, first = asked
    assert seen == ["reply", "tool", "private-read", "wake", "/tools.json", "/people.json"]
    assert first == [["/admin", "info"], ["/admin", "source-set"]] and len(posted) == 8
    assert "fetch(" not in DEMO and "localStorage" not in DEMO
    # Every action that the page sends is either one of the settings, with ask(), or goes through this list.
    listed = set(re.findall(r'"([a-z-]+)"', part("const OF_THE_MESH")))
    assert set(re.findall(r'[^.\w]post\(\{ action: "([a-z-]+)"', PANEL)) <= listed | {"pin-first", "info"}
    assert {path for path in re.findall(r"fetch\([`\"](/[a-z]+\.json)", PANEL)} == {"/data.json", "/licences.json", "/connection.json", "/gps.json"}  # about this computer and its radio, not about a mesh


def test_the_example_ends_when_something_is_set_up():
    states = ["{ networks: [], configured: { direct: [], gateway: false } }", "{ networks: [], configured: { direct: ['meshcore'], gateway: false } }",
              "{ networks: [], configured: { direct: [], gateway: true } }", "{ networks: [{}], configured: { direct: [], gateway: false } }", "{ networks: [] }"]
    assert node(part("const isEmpty"), f"console.log(JSON.stringify([{', '.join(states)}].map(isEmpty)))") == [True, False, False, False, False]
    assert "if (demo && demo.empty && !isEmpty(real)) endDemo();" in part("async function refresh(")
    assert "if (demo && !demo.empty) endDemo();" in part("async function refresh(")
