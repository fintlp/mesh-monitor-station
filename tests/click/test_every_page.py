"""Presses every key of every page once, on each kind of station, and looks for broken words. No list of pages is needed, so a new page is found by itself."""
import collections
import re

import pytest
from hands import BROKEN, CROPPED
from station import PIN

# What would end the walk or change the station under it. The question before it is a page like any other and is looked at.
LEAVE_OUT = re.compile(r"Yes|Lock|End|Unbind|Shut down|.?|…")
# First all that a station shows, then its settings, which can hide some of it, and at last the example data, which hide the rest.
TO_SETTINGS, TO_EXAMPLE = "Settings|Set up|Change|Update", "Show example data|Look around without a node"
TO_OTHER_USE = "Channel|Pager"  # takes the receiver away from APRS, and only the PIN brings it back
MOST_ALIKE = 3  # of a long list, for example of stations or time zones
LONG_LIST = 16  # What to show has 16 on a station with everything
BACK = ("Back", "Cancel")
MOST_KEYS = 1500
MOST_TRIES = 3  # to come back to a page. The radio may be away for a moment
MOST_WAYS = 4  # to one page. A changed setting can close one of them
LAST = "Let go"  # the page of the radio is away after it, until the radio has answered again
SETTINGS = [["tabs", "Settings"]]

LOOK = """window.look = () => {
  const wide = (node) => node.classList.contains("wide") && node.firstChild; // what follows is its value, and that changes
  const words = (node) => (node.getAttribute("aria-label") || (wide(node) ? node.firstChild.textContent : node.innerText) || "").replace(/\\s+/g, " ").replace(/[\\d.,:]+/g, "#").trim()
    .replace(/^(Mode#|.+›) .*/, "$1") // what is chosen now, and what a card of the overview tells just now
    .replace(/^([ABC])# #.*/, "$1#"); // a receiver, without what it hears just now, or there would soon be no way to it any more
  const on = (where) => [...document.querySelectorAll(`${where} button.on`)].map(words).join();
  const receiver = (on("#main").match(/(?:^|,)([ABC])#(?:,|$)/) || ["", ""])[1]; // each receiver of a radio has other keys
  const title = document.querySelector("#main h2");
  const nodes = [...document.querySelectorAll("#stage button, #main .card")].filter((node) => !node.disabled && node.getClientRects().length);
  const alike = new Map();
  window.keys = nodes.filter((node) => {
    const same = node.parentElement.children.length > LONG_LIST ? node.parentElement : null;
    if (!same) return true;
    alike.set(same, (alike.get(same) || 0) + 1);
    return alike.get(same) <= MOST_ALIKE;
  });
  return { page: [title ? words(title).replace(/#.*/, "#") : "", on("#bar"), on("#main .pages"), receiver, on("#tabs")].join(" | "), title: title ? title.innerText : "",
    asks: Boolean(document.querySelector("#main .pad")), keys: window.keys.map((node) => [node.closest("#bar") ? "bar" : node.closest("#tabs") ? "tabs" : "main", words(node)]) };
};""".replace("LONG_LIST", str(LONG_LIST)).replace("MOST_ALIKE", str(MOST_ALIKE))

# The settings take no key while they wait for an answer, so the next one is pressed after it.
# What is connected stays as it is: the station refuses every change of a node, or this would soon be another kind of station.
WAIT = """{
  const { fetch } = window;
  window.asking = 0;
  window.fetch = async (path, how) => {
    if (!how || how.method !== "POST") return fetch(path, how);
    if (/"action":"source-/.test(how.body)) return Response.json({ ok: false, message: "Not now" });
    window.asking += 1;
    try { return await fetch(path, how); } finally { window.asking -= 1; }
  };
}"""
PRESS = """async ([where, words]) => {
  const pause = (ms) => new Promise((done) => setTimeout(done, ms));
  const at = look().keys.findIndex((key) => key[0] === where && key[1] === words); // the page may have been drawn again meanwhile
  if (at < 0) return false;
  window.keys[at].click();
  await pause(30);
  for (let i = 0, before = ""; i < (window.asking ? 300 : 15); i++) { // until the page stands still, but some never do
    const now = [...document.querySelectorAll("#stage button, #main h2")].map((node) => node.textContent.replace(/[0-9]+/g, "")).join();
    if (!window.asking && now === before) break;
    before = now;
    await pause(35);
  }
  return true;
}"""
# Without a touch, the station would go back to its first page after two minutes.
TOUCH = """async () => {
  for (const kind of ["pointerdown", "pointerup"]) document.body.dispatchEvent(new PointerEvent(kind, { bubbles: true }));
  await new Promise((done) => setTimeout(done, 90)); // nothing is drawn while a finger is down
}"""


class Walk:
    def __init__(self, page):
        self.page, self.pressed, self.ways, self.seen = page, set(), {}, []
        self.missed = collections.Counter()
        self.cropped = {}
        self.way, self.last = [], {}  # how each page looked the last time

    def look(self):
        now = self.page.evaluate("look()")
        if now["title"] == "Settings" and now["asks"]:
            self.unlock()
            now = self.page.evaluate("look()")
        if now["page"] not in self.ways:
            self.ways[now["page"]] = [SETTINGS] if now["title"] == "Settings" else []
            self.seen.append(re.sub(r" [AB]$|:.*", "", now["title"]))
        self.last[now["page"]] = now
        for one in self.page.evaluate(CROPPED):
            self.cropped.setdefault(one, now["page"])
        ways = self.ways[now["page"]]
        if self.way not in ways and len(ways) < MOST_WAYS:
            ways.append(self.way)
        self.way = list(min(ways, key=len))
        return now

    def unlock(self):
        for digit in PIN:
            self.page.locator(".pad").get_by_role("button", name=digit, exact=True).evaluate("(node) => node.click()")
        self.page.locator(".pad").get_by_role("button", name="OK", exact=True).evaluate("(node) => node.click()")
        self.page.locator("#main .pad").wait_for(state="detached")

    def press(self, now, key):
        if not self.page.evaluate(PRESS, key) and self.missed[key[1]] < 3:  # it had another word meanwhile, for example a new count, so it is still to be pressed
            self.missed[key[1]] += 1
            self.pressed.discard(self.name(now, key))
            return self.look()
        self.way = [key] if key[0] == "tabs" else [*self.way, key]
        return self.look()

    def open(self, now):
        """The keys of this page that nobody has pressed yet. Those at the bottom are the same on every page, and those at the top on every page with the same one below."""
        return [key for key in now["keys"] if not LEAVE_OUT.fullmatch(key[1]) and not re.fullmatch(self.later, key[1]) and self.name(now, key) not in self.pressed]

    def name(self, now, key):
        return ({"main": now["page"], "bar": now["page"].split(" | ")[-1], "tabs": ""}[key[0]], *key)

    def go(self, later="-"):
        self.later = later
        now, steps, lost = self.look(), 0, collections.Counter()
        while len(self.pressed) < MOST_KEYS:
            if keys := self.open(now):
                key = min(keys, key=lambda one: (one[1] in BACK, one[0] != "main"))
                self.pressed.add(self.name(now, key))
                now, steps = self.press(now, key), 0
                continue
            left = [page for page, last in self.last.items() if lost[page] < MOST_TRIES and self.open(last)]
            if not left:
                return
            back = next((key for key in now["keys"] if key[1] in BACK), None)
            if back and steps < 3:  # shorter than from the start again
                steps += 1
                now = self.press(now, back)
                continue
            steps = 0
            for way in sorted(self.ways[left[-1]], key=len):
                now = self.walk(way)
                if self.open(now):
                    break
            else:
                lost[left[-1]] += 1  # a setting has changed meanwhile, and there is no way to this page any more
                self.page.wait_for_timeout(500)
        raise AssertionError(f"more than {MOST_KEYS} keys, the walk does not end")

    def walk(self, way):
        self.page.evaluate(TOUCH)
        self.way = []
        now = self.look()
        home = ["tabs", "Home"]
        if home in now["keys"]:
            now = self.press(now, home)
        for key in way:
            if key not in now["keys"]:
                break
            now = self.press(now, key)
        return now


# The longest walk comes first, so that nobody waits for it at the end.
KINDS = {"many": {"meshes": ("meshcore",), "direct": ("meshtastic", "meshtastic-2"), "radio": 2}, "one mesh": {"meshes": ("meshcore",), "off": True, "radio": 0},
         "new": {"meshes": (), "radio": 0}, "a radio at a new station": {"meshes": ()}, "only a radio": {"meshes": (), "off": True}, "two radios": {"meshes": (), "off": True, "radio": 2},
         "one node": {"meshes": (), "direct": ("meshtastic",), "radio": 0}, "a mesh and a radio": {"meshes": ("meshtastic",), "off": True},
         "RadioFoundry": {"meshes": (), "off": True, "foundry": True}}
# A walk that ends too early finds nothing and would look fine.
EVERYWHERE = {"Settings", "Connection", "Mesh setup", "What to show", "Network", "Time", "Time zone", "Display and restart", "System update", "Security check", "Help and about", "USB devices"}
RADIO, NODE = {"GPS", "Pictures", "APRS messages", "Channel for", "Frequency for"}, {"Replies", "Direct messages", "New message to", "Signal finder"}


@pytest.mark.parametrize("kind", KINDS, ids=[kind.replace(" ", "-") for kind in KINDS])
def test_no_page_shows_broken_words(show, stations, kind):
    page = show(stations(f"every-{kind.replace(' ', '-')}", **KINDS[kind]), prepare=lambda page: page.add_init_script(WAIT + LOOK)).page
    walk = Walk(page)
    walk.go(later=f"{TO_SETTINGS}|{TO_EXAMPLE}|{TO_OTHER_USE}|{LAST}")
    walk.go(later=f"{TO_EXAMPLE}|{LAST}")
    walk.go(later=TO_EXAMPLE)
    if kind == "new":  # the example is the same everywhere
        walk.go()
    print(f"{len(walk.pressed)} keys on {len(walk.ways)} pages: {', '.join(sorted(set(walk.seen)))}")
    what = {"radio": 1, "direct": (), **KINDS[kind]}
    of_radio = {"Display of the radio", "APRS"} if what.get("foundry") else RADIO if what["radio"] else set()
    assert EVERYWHERE | of_radio | (NODE if what["direct"] else set()) <= set(walk.seen)
    assert page.evaluate(BROKEN) == []
    assert walk.cropped == {}
