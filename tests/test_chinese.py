"""The Chinese keys: letters to characters, with the words of station/chinese.txt."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATION = Path(__file__).parents[1] / "station"


def suggest(*letters):
    """What the page would offer: a list of [characters, letters used] for each input."""
    code = f"""{(STATION / 'chinese.js').read_text()}
      const suggest = chinese(require("fs").readFileSync({json.dumps(str(STATION / 'chinese.txt'))}, "utf8"));
      console.log(JSON.stringify({json.dumps(letters)}.map((one) => suggest(one))));"""
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


@needs_node
def test_common_messages_come_first():
    wanted = {"nihao": "你好", "xinhaohenhao": "信号很好", "womenzaijia": "我们在家", "jintiantianqihenhao": "今天天气很好", "zhongjiqi": "中继器", "nvhai": "女孩", "nh": "你好"}
    for (letters, words), offers in zip(wanted.items(), suggest(*wanted), strict=True):
        found = [word for word, _ in offers]
        assert words == found[0] if letters != "nh" else words in found[:8], letters


@needs_node
def test_a_tap_uses_only_its_own_letters_and_an_unfinished_word_has_offers():
    long, unfinished, nothing, empty = suggest("zaijiachifan", "xiex", "vvv", "")
    assert ["在家", 6] in long and all(0 < used <= 12 for _, used in long)
    assert "谢谢" in [word for word, _ in unfinished]
    assert nothing == empty == []


@needs_node
def test_every_common_character_can_be_reached_by_one_of_its_readings():
    first = {}
    for line in (STATION / "chinese.txt").read_text().splitlines():
        reading, words = line.split("\t")
        for word in re.findall(r"\D+", words.replace(" ", "")):
            if len(word) == 1:
                first.setdefault(word, reading)
    level_one = [bytes([high, low]).decode("gb2312") for high in range(0xB0, 0xD7) for low in range(0xA1, 0xFF) if (high, low) < (0xD7, 0xFA)]
    assert not [sign for sign in level_one if sign not in first]
    readings = sorted({first[sign] for sign in level_one})
    offered = dict(zip(readings, ({word for word, _ in offers} for offers in suggest(*readings)), strict=True))
    assert not [sign for sign in level_one if sign not in offered[first[sign]]]


def test_the_words_have_one_form_and_arrive_as_they_are(server):
    lines = (STATION / "chinese.txt").read_text().splitlines()
    assert len(lines) > 30000 and len({line.split("\t")[0] for line in lines}) == len(lines)
    assert all(re.fullmatch(r"[a-z]+( [a-z]+)*\t[\u4e00-\u9fff]+\d+( [\u4e00-\u9fff]+\d+)*", line) for line in lines)
    assert server.plain("我们在家，今天天气很好。") == "我们在家，今天天气很好。"


def test_no_file_is_too_big_for_the_update():
    """admin.py takes at most 1 MB for each file of an update, also in the versions that are installed today."""
    assert not [path.name for path in STATION.iterdir() if path.is_file() and path.stat().st_size > 1024 * 1024]
