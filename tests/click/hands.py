"""Somebody at the display, with a mouse, a finger or a keyboard. No test looks for a key in the code: only what is on the page counts."""
import re

from playwright.sync_api import expect

HOLD_MS = 400  # longer than IMPATIENT_MS, so new numbers come in while every key is held
IMPATIENT_MS = 250
# A real display looks for new numbers every 10 seconds, on the page Radio twice a second. A test cannot wait for the one tap in ten that this meets, so here every look is quick.
IMPATIENT = f"{{ const slow = window.setInterval; window.setInterval = (action, ms, ...more) => slow(action, Math.min(ms, {IMPATIENT_MS}), ...more); }}"
MOST_TABS = 90

# Whatever is drawn at any time, also in the pictures and in the words that only a screen reader reads: code and missing values are no words for the display.
WATCH = r"""{
  const wrong = /=>|\bundefined\b|\bnull\b(?! and void)|\bNaN\b|\bInfinity\b|\[object |\bfunction\b ?\(|\$\{|Invalid Date/;
  const found = window.brokenWords = new Set();
  const look = (words, where) => { const at = String(words).search(wrong); if (at >= 0) found.add(`${where}: "${String(words).slice(Math.max(0, at - 40), at + 40)}"`); };
  const page = () => (document.querySelector("#main h2") || document.body).textContent.slice(0, 40);
  const check = () => {
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) if (!walk.currentNode.parentElement.closest("script, style")) look(walk.currentNode.data, page());
    for (const name of ["aria-label", "placeholder", "title"]) for (const node of document.querySelectorAll(`[${name}]`)) look(node.getAttribute(name), page());
  };
  const all = { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["aria-label"] };
  addEventListener("DOMContentLoaded", () => { new MutationObserver(check).observe(document.body, all); check(); });
  const { fillText } = CanvasRenderingContext2D.prototype;
  CanvasRenderingContext2D.prototype.fillText = function (words, ...more) { look(words, "a picture"); return fillText.call(this, words, ...more); };
}"""
BROKEN = "() => [...(window.brokenWords || [])].map((one) => `broken words on ${one}`)"

# What sticks out of the display, or lies under its bar. Lists may be longer than the page, and what is cut off with dots is meant to be.
STICKS_OUT = """() => {
  const room = document.querySelector("#main").getBoundingClientRect();
  const out = (node) => { const box = node.getBoundingClientRect(); return box.width && box.height && (box.right > innerWidth + 1 || box.left < -1 || box.bottom > room.bottom + 1); };
  return [...document.querySelectorAll("#main button, #main h2, #main p, #main .row, #main .note, #main .key")].filter((node) => !node.closest(".list, .threads, .channels") && out(node))
    .map((node) => `${node.tagName.toLowerCase()} "${node.textContent.slice(0, 40)}"`);
}"""

# Keys whose thin border is cut off. It lies one pixel outside the key, so a line or a list that hides what goes past its edge has to leave room for it.
# Where one scrolls, only its two ends count, and what lies around it cuts nothing more in that direction.
CROPPED = """() => [...document.querySelectorAll("#stage button")].flatMap((key) => {
  const box = key.getBoundingClientRect(), found = new Set();
  if (!box.width || !getComputedStyle(key).boxShadow.split(/,(?![^(]*\\))/).some((one) => /0px 0px 0px [1-9]/.test(one) && !one.includes("inset"))) return [];
  let [across, down] = [true, true];
  for (let node = key.parentElement; node && node.id !== "stage"; node = node.parentElement) {
    if (getComputedStyle(node).overflowX === "visible") continue;
    const edge = node.getBoundingClientRect(), near = (gap) => gap > -0.5 && gap < 0.9;
    if (across && near(box.left - edge.left) && node.scrollLeft < 1) found.add("left");
    if (across && near(edge.right - box.right) && node.scrollLeft > node.scrollWidth - node.clientWidth - 1) found.add("right");
    if (down && near(box.top - edge.top) && node.scrollTop < 1) found.add("top");
    if (down && near(edge.bottom - box.bottom) && node.scrollTop > node.scrollHeight - node.clientHeight - 1) found.add("bottom");
    if (node.scrollWidth > node.clientWidth) across = false;
    if (node.scrollHeight > node.clientHeight) down = false;
  }
  return found.size ? [`the border of "${key.textContent.slice(0, 40)}" is cut off: ${[...found].join(", ")}`] : [];
})"""


MIDDLE = """(node) => {
  node.scrollIntoView({ block: "nearest", inline: "nearest" });
  const box = node.getBoundingClientRect();
  return [box.x + box.width / 2, box.y + box.height / 2, box.width];
}"""


class Hands:
    def __init__(self, page, way):
        self.page, self.way = page, way
        self.wire = page.context.new_cdp_session(page) if way == "finger" else None

    def key(self, name):
        """A key by its words. A number or a sign after them does not matter."""
        words = name if isinstance(name, re.Pattern) else re.compile(rf"^\s*{re.escape(name)}([\s\d›,]|$)")
        return self.page.get_by_role("button", name=words).first

    def resize(self, width, height):
        """Another window. On a busy computer the page can take a moment to fit, and until then its keys are still in their old places."""
        self.page.set_viewport_size({"width": width, "height": height})
        self.page.wait_for_function("""([width, height]) => {
  const stage = document.getElementById("stage").getBoundingClientRect();
  return Math.abs(stage.width - width) < 2 && Math.abs(stage.height - height) < 2;
}""", arg=[width, height])

    def press(self, target):
        target = self.key(target) if isinstance(target, (str, re.Pattern)) else target
        expect(target).to_be_visible()
        if self.way == "keyboard":
            return self.walk_to(target)
        self.press_at(*self.middle(target))

    def middle(self, target):
        """Where a finger would go. The page may be drawn again while we look, so this looks again until the key is there. The press itself has only one try."""
        for _ in range(20):
            x, y, wide = target.evaluate(MIDDLE)
            if wide:
                return x, y
        raise AssertionError(f"{target} has no place on the page")

    def press_at(self, x, y):
        if self.way == "finger":
            self.touch("touchStart", [{"x": x, "y": y}])
            self.page.wait_for_timeout(HOLD_MS)
            self.touch("touchEnd", [])
            self.page.wait_for_timeout(100)  # the click of a finger comes later
            return
        self.page.mouse.move(x, y)
        self.page.mouse.down()
        self.page.wait_for_timeout(HOLD_MS)
        self.page.mouse.up()

    def touch(self, kind, points):
        self.wire.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

    def walk_to(self, target):
        for _ in range(MOST_TABS):
            self.page.keyboard.press("Tab")
            if self.holds_focus(target):
                self.page.wait_for_timeout(HOLD_MS)  # new numbers come in, and the key must keep the focus
                return self.page.keyboard.press("Enter")
        raise AssertionError(f"{MOST_TABS} times Tab did not lead to {target}")

    def holds_focus(self, target):
        """The page may be drawn again between finding the key and asking it. The old key is no longer on the page then and knows nothing, so this looks again, or Tab would go past the new one."""
        for _ in range(20):
            found = target.evaluate("(node) => node.isConnected ? node === document.activeElement : null")
            if found is not None:
                return found
        raise AssertionError(f"{target} does not stay on the page")

    def pull(self, target, across):
        """Holds something and moves it sideways, like a list that is wider than the display."""
        x, y = self.middle(target)
        if self.way == "finger":
            self.touch("touchStart", [{"x": x, "y": y}])
            for step in range(1, 11):
                self.touch("touchMove", [{"x": x + across * step / 10, "y": y}])
                self.page.wait_for_timeout(20)
            return self.touch("touchEnd", [])
        self.page.mouse.move(x, y)
        self.page.mouse.down()
        self.page.mouse.move(x + across, y, steps=10)
        self.page.mouse.up()

    def sees(self, text):
        """The words are on the page, and everything fits on the display."""
        expect(self.page.locator("#main")).to_contain_text(text)
        expect(self.page.locator("#main")).not_to_contain_text("This page does not work")
        self.fits()

    def gone(self, text):
        expect(self.page.locator("#main")).not_to_contain_text(text)

    def fits(self):
        out = self.page.evaluate(STICKS_OUT)
        assert out == [], f"does not fit on the display: {out}"

    def light(self):
        return self.page.locator("#bar .light")

    def enter(self, digits):
        for digit in digits:
            self.press(self.page.locator(".pad").get_by_role("button", name=digit, exact=True))
