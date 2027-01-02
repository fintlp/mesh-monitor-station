"""The look for faults in the JavaScript, as CI runs it: it reads every file, and it really finds something. Needs scripts/lint/node_modules, see CONTRIBUTING.md."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LINT = ROOT / "scripts/lint"
FILES = [file.relative_to(ROOT).as_posix() for folder in ("station", "addons", "scripts") for file in sorted((ROOT / folder).rglob("*.*js")) if "lint" not in file.parts]
RULES = "scripts/lint/eslint.config.mjs"  # read as well, but a fault in it would stop the program itself
FAULTS = {
    "no-undef": "globalThis.called = () => forgottenName();",
    "no-unused-vars": "{ const nobodyUsesIt = 1; }",
    "no-dupe-keys": "globalThis.twice = { one: 1, one: 2 };",
    "no-unreachable": "globalThis.late = () => { return 1; globalThis.never = 2; };",
}

pytestmark = pytest.mark.skipif(not (LINT / "node_modules").exists() and not os.environ.get("CI"), reason="needs scripts/lint/node_modules")


@pytest.fixture
def copy(tmp_path):
    """The JavaScript and the rules, in a place where a fault can be added."""
    for name in (*FILES, RULES, "scripts/lint/package.json"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    (tmp_path / "scripts/lint/node_modules").symlink_to(LINT / "node_modules")
    return tmp_path


def lint(folder):
    """The same command as in CI. Gives its exit code and what it has found: (file, rule)."""
    done = subprocess.run(["npm", "run", "--silent", "--prefix", "scripts/lint", "lint", "--", "--format", "json"], cwd=folder, capture_output=True, text=True, check=False)
    return done.returncode, {(Path(file["filePath"]).relative_to(folder.resolve()).as_posix(), found["ruleId"]) for file in json.loads(done.stdout) for found in file["messages"]}


def test_the_code_has_no_fault(copy):
    assert lint(copy) == (0, set())


@pytest.mark.parametrize("rule", FAULTS)
def test_a_fault_is_found_in_every_file(copy, rule):
    assert {"station/panel.js", "station/map.js", "station/demo.js", "station/chinese.js", "station/radio.js", "addons/satellites/addon.js", "addons/sdr/addon.js"} <= {*FILES}
    for name in FILES:
        with (copy / name).open("a") as file:
            file.write(f"\n{FAULTS[rule]}\n")
    code, found = lint(copy)
    assert code == 1 and found == {(name, rule) for name in FILES}


def test_a_name_of_the_browser_that_looks_like_our_own_is_found(copy):
    """Every page has the global variables "name" and "status". A forgotten one of our own would be read from there."""
    with (copy / "station/panel.js").open("a") as file:
        file.write("\nwindow.stationTitle = () => name + status;\n")
    assert lint(copy) == (1, {("station/panel.js", "no-undef")})


def test_nothing_of_it_goes_onto_a_station():
    lists = (ROOT / "station/MANIFEST").read_text() + (ROOT / "station/setup-files.txt").read_text()
    assert "lint" not in lists and "package" not in lists
