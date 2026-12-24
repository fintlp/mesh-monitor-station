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
