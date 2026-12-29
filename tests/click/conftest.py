import sys
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from hands import BROKEN, IMPATIENT, WATCH, Hands  # noqa: E402
from station import Station  # noqa: E402

SIZES = {"lying": {"width": 800, "height": 480}, "upright": {"width": 480, "height": 800}}


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        opened = playwright.chromium.launch()
        yield opened
        opened.close()


def starter(tmp_path_factory):
    """Starts each kind of station once, and stops all of them at the end."""
    running = {}

    def get(name, **what):
        if name not in running:
            running[name] = Station(tmp_path_factory.mktemp(name), **what)
        return running[name]

    yield get
    for one in running.values():
        one.close()


# A test that changes something gets a station of its own, and it stops with the test, or its programs would slow down all the later ones.
stations = pytest.fixture(starter)
shared = pytest.fixture(starter, scope="session")


@pytest.fixture
def full(shared):
    """Two meshes through OpenClaw, and a radio."""
    return shared("full")


@pytest.fixture
def only_radio(shared):
    return shared("only-radio", meshes=())


@pytest.fixture
def show(browser, request, stations):  # with the stations, so that the pages close before them
    """Opens the display of a station. At the end, no page may have made a mistake or shown broken words, and a failed test leaves a picture."""
    opened = []

    def start(station, way="mouse", size="lying", prepare=None):
        context = browser.new_context(viewport=SIZES[size], has_touch=way == "finger")
        page = context.new_page()
        mistakes = []
        page.on("pageerror", lambda error: mistakes.append(str(error)))
        page.on("console", lambda message: mistakes.append(message.text) if message.type == "error" else None)
        opened.append((context, page, mistakes))
        if prepare:
            prepare(page)
        page.add_init_script(IMPATIENT)
        page.add_init_script(WATCH)
        page.goto(station.address)
        page.locator("#start").wait_for(state="detached")
        return Hands(page, way)

    yield start
    failed = getattr(request.node, "failed", False)
    pictures = Path(request.config.rootpath) / "click-pictures"
    for number, (context, page, mistakes) in enumerate(opened):
        mistakes += page.evaluate(BROKEN)
        if failed:
            pictures.mkdir(exist_ok=True)
            page.screenshot(path=pictures / f"{request.node.name.replace('/', '-')}-{number}.png")
        context.close()
    assert [mistake for _, _, mistakes in opened for mistake in mistakes] == []


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    result = yield
    if call.when == "call":
        report = result.get_result()
        item.failed = report.failed
        if report.failed and Station.stood_still:
            report.sections.append(("the computer stood still", "\n".join(Station.stood_still)))
