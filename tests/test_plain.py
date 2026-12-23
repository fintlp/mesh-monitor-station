import json
import random
import subprocess
import sys

import pytest
from conftest import ROOT, load

P = load("station/plain.py", "station_plain")
SAID = [
    "Grüße aus den Bergen, 73!", "Привет всем", "Καλημέρα", "مرحبا بالجميع", "שלום לכולם", "नमस्ते दुनिया", "สวัสดีตอนเช้า", "你好，世界", "こんにちは", "안녕하세요", "Chào buổi sáng",
    "می\u200cخواهم",  # Persian needs the joiner that is not a joiner
    "👋🏽 👨\u200d👩\u200d👧 ❤️ 1️⃣ 🇦🇹 🏴\U000e0067\U000e0062\U000e0073\U000e0063\U000e0074\U000e007f",
    "\U0001fae9 \U0001faea",  # newer than some versions of Python
]


@pytest.mark.parametrize("text", SAID)
def test_languages_and_emojis_stay_as_they_are(text):
    assert P.plain(text, 240) == text


@pytest.mark.parametrize(("text", "shown"), [
    ("\x1b[31mred\x00\x07\r\nline", "[31mred line"),
    ("pay \u202egnp.exe\u202c now", "pay gnp.exe now"),
    ("\u2066a\u2069\u200f\u200e\ufeff\u00adb", "ab"),
    ("Z\u0335\u0321\u0322\u0300\u0301\u0302\u0303\u0304\u0305", None),
    ("\u0301\u0302 x", "x"),
    ("\u3164\u2800\u200d\u200c \ufe0f", ""),
    ("hidden\U000e0068\U000e0069", "hidden"),
    ("a" + "\u200d" * 50 + "b", "a\u200db"),
    ("\ud800x\ue000\uffff", "x"),
    (None, ""), (5, ""), (["x"], ""),
])
def test_what_disturbs_a_line_goes_away(text, shown):
    if shown is None:
        assert len(P.plain(text)) == 1 + P.MARKS
    else:
        assert P.plain(text) == shown


def test_anything_at_all_is_cut_and_stays_one_line():
    dice = random.Random(1)
    for _ in range(3000):
        text = P.plain("".join(chr(dice.choice((dice.randrange(0x300), dice.randrange(0x3000), dice.randrange(0x110000)))) for _ in range(60)), 40)
        assert len(text) <= 40 and text == text.strip() and len(text.splitlines()) <= 1
        assert not any(c in text for c in "\u202a\u202b\u202d\u202e\u2066\u2067\u2068\u2069\x1b\x00")
        text.encode()  # no half characters


def test_the_panel_always_gets_valid_json():
    wild = json.loads('{"a": NaN, "b": [Infinity, -Infinity, 1.5, true, null], "c\\u202e": {"d": "x\\u202ey"}}')
    assert P.tidy(wild) == {"a": None, "b": [None, None, 1.5, True, None], "c": {"d": "xy"}}


@pytest.mark.parametrize("program", ["direct.py", "server.py"])
def test_the_programs_find_it_when_they_run_isolated(program, tmp_path):
    done = subprocess.run([sys.executable, "-I", ROOT / "station" / program, "--help"], cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
