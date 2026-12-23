import json
import time

import pytest
from conftest import load

PUBLIC, FAMILY = "0:LongFast:public", "1:Family:private"


@pytest.fixture
def direct():
    return load("station/direct.py", "station_direct")


def ticker(direct, folder, *chosen, channels=((0, "LongFast", True), (1, "Family", False))):
    (folder / "ticker.json").write_text(json.dumps({"meshtastic": chosen}))
    made = direct.Ticker("meshtastic", folder, folder / "ticker.json")
    made.offer(channels)
    return made


def test_only_chosen_channels_and_a_limit_per_sender(direct, tmp_path):
    now = time.time()
    seen = ticker(direct, tmp_path, PUBLIC)
    for i in range(30):
        seen.add(0, "!1", "Loud", f"spam {i}", now - 100 + i)
    seen.add(0, "!2", "Hill", "x" * 1000, now - 200)
    seen.add(1, "!2", "Hill", "family", now)
    seen.add(7, "!2", "Hill", "unknown channel", now)
    seen.add(0, "!3", None, "\x1b\n ", now)
    assert [m["text"][:8] for m in seen.messages] == ["spam 29", "spam 28", "spam 27", "spam 26", "spam 25", "xxxxxxxx"]
    assert len(seen.messages[-1]["text"]) == 240
    for i in range(40):
        seen.add(0, f"!{i + 10}", "Many", "hello", now + 9999)  # a wrong clock counts as now
    assert len(seen.messages) == 20 and all(m["at"] <= time.time() for m in seen.messages)
    assert "sender" not in json.loads((tmp_path / "ticker-meshtastic.json").read_text())["messages"][0]


def test_a_channel_that_changes_is_off_again(direct, tmp_path):
    seen = ticker(direct, tmp_path, PUBLIC, channels=[(0, "LongFast", False)])  # it has its own key now
    seen.add(0, "!1", "Hill", "private", time.time())
    assert seen.messages == []


def test_without_the_folder_in_memory_nothing_is_written(direct, tmp_path):
    (tmp_path / "ticker.json").write_text(json.dumps({"meshtastic": [PUBLIC]}))
    seen = direct.Ticker("meshtastic", None, tmp_path / "ticker.json")
    seen.offer([(0, "LongFast", True)])
    seen.add(0, "!1", "Hill", "hello", time.time())
    assert seen.messages == [] and [f.name for f in tmp_path.iterdir()] == ["ticker.json"]


def test_the_server_hides_a_channel_at_once(direct, tmp_path, monkeypatch):
    server = load("station/server.py", "station_server")
    monkeypatch.setattr(server, "ETC", tmp_path)
    monkeypatch.setattr(server, "TICKER", tmp_path)
    assert server.heard()[1] == []
    seen = ticker(direct, tmp_path, PUBLIC, FAMILY)
    seen.add(0, "!1", "Hill", "hello", time.time() - 5)
    seen.add(1, "!1", "Hill", "family", time.time() - 1)
    assert [m["text"] for m in server.heard()[1]] == ["family", "hello"]
    assert set(server.heard()[1][0]) == {"id", "mesh", "channel", "channelName", "name", "text", "at"}
    (tmp_path / "ticker.json").write_text(json.dumps({"meshtastic": [PUBLIC], "meshcore": [PUBLIC]}))
    assert [m["text"] for m in server.heard()[1]] == ["hello"]
    for broken in ("[]", "{", '{"meshtastic": 3}'):
        (tmp_path / "ticker.json").write_text(broken)
        assert server.heard()[1] == []


def test_switches_in_the_settings(admin):
    def info():
        return admin.ticker_info()

    assert info() == {"meshtastic": None, "meshcore": None}  # both through OpenClaw, which has sent no channel
    admin.source_set("meshcore", "off")
    admin.source_set("meshtastic", "direct", "192.0.2.31", 4403)
    assert info() == {"meshtastic": None}
    with pytest.raises(admin.Problem, match="does not have"):
        admin.ticker_set("meshtastic", PUBLIC, True)
    channels = [{"id": PUBLIC, "name": "LongFast", "public": True}, {"id": FAMILY, "name": "Family", "public": False}]
    (admin.TICKER / "ticker-meshtastic.json").write_text(json.dumps({"channels": channels, "messages": []}))
    assert [c["on"] for c in info()["meshtastic"]] == [False, False]
    admin.ticker_set("meshtastic", PUBLIC, True)
    admin.ticker_set("meshtastic", FAMILY, True)
    admin.ticker_set("meshtastic", FAMILY, False)
    assert [c["on"] for c in info()["meshtastic"]] == [True, False]
    for bad in (("other", PUBLIC, True), ("meshtastic", 3, True), ("meshtastic", PUBLIC, "yes")):
        with pytest.raises(admin.Problem, match="Bad request"):
            admin.ticker_set(*bad)
    admin.source_set("meshtastic", "direct", "192.0.2.32", 4403)  # another node
    assert [c["on"] for c in info()["meshtastic"]] == [False, False]
