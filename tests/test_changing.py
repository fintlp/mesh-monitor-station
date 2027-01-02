"""Settings that are changed at the same time: each request to admin.py is a process of its own, and no change may get lost."""
import contextlib
import json
import pathlib
import threading
import time
import types

import pytest
from conftest import load
from test_settings_file import fill, prepare

A, B = "0:LongFast:public", "1:Family: all:private"
MESSAGE = "Somebody else is changing the settings"


@pytest.fixture
def first(admin, monkeypatch, tmp_path):
    """A station with nearly everything set. Its two nodes are read here."""
    admin.stick = prepare(admin, monkeypatch, tmp_path)
    fill(admin)
    put(admin, "sources.json", {"meshtastic": {"mode": "direct", "host": "192.0.2.10", "port": 4403}, "meshcore": {"mode": "direct", "host": "192.0.2.11", "port": 5000}})
    put(admin, "ticker.json", {"meshtastic": [], "meshcore": []})
    put(admin, "show.json", {**stored(admin, "show.json"), "channel": ""})
    put(admin, "apps.json", {"on": True, "strangers": False})
    put(admin, "apps-keys.json", [{"id": "one", "name": "App 1", "since": "2026-12-28T10:00:00Z", "hash": "0" * 64}])
    (admin.TICKER / "ticker-meshtastic.json").write_text(json.dumps({"channels": [{"id": A, "name": "LongFast"}, {"id": B, "name": "Family: all"}]}))
    return admin


@pytest.fixture
def second(first):
    """The same station, asked by another process."""
    module = load("station/admin.py", "station_admin_second")
    for name in ("ETC", "OPT", "STATE", "NM_DIR", "TICKER", "DATA", "HOST_KEY", "PROGRESS", "BACKLIGHT", "STICK", "SERIAL", "TIMESYNC", "NIGHT", "run"):
        setattr(module, name, getattr(first, name))
    return module


def put(admin, name, content):
    admin.save(admin.ETC / name, json.dumps(content), 0o644)


def ask(admin, action, **more):
    return admin.request(json.dumps({"action": action, "pin": "123456", **more}))


def stored(admin, name):
    return json.loads((admin.ETC / name).read_text())


PAIRS = {
    "two names": (("source-name", {"mesh": "meshtastic", "name": "Roof"}), ("source-name", {"mesh": "meshcore", "name": "Cellar"}),
                  lambda a: [stored(a, "sources.json")[mesh].get("name") for mesh in a.MESHES] == ["Roof", "Cellar"]),
    "another node and a name": (("source-set", {"mesh": "meshtastic", "mode": "direct", "host": "192.0.2.99", "port": 4403}), ("source-name", {"mesh": "meshcore", "name": "Cellar"}),
                                lambda a: (stored(a, "sources.json")["meshtastic"]["host"], stored(a, "sources.json")["meshcore"].get("name")) == ("192.0.2.99", "Cellar")),
    "one more node and a name": (("source-add", {"mesh": "meshcore", "mode": "direct", "host": "192.0.2.98", "port": 5000}), ("source-name", {"mesh": "meshtastic-2", "name": "Shed"}),
                                 lambda a: (stored(a, "more-sources.json")["meshcore-2"]["host"], stored(a, "more-sources.json")["meshtastic-2"]["name"]) == ("192.0.2.98", "Shed")),
    "a node goes and the page": (("source-remove", {"mesh": "meshtastic-2"}), ("show-set", {"first": "map"}),
                                 lambda a: stored(a, "more-sources.json") == {} and stored(a, "show.json")["first"] == "map" and "meshtastic-2" not in stored(a, "show.json")["numbers"]),
    "two channels": (("ticker-set", {"mesh": "meshtastic", "channel": A, "on": True}), ("ticker-set", {"mesh": "meshtastic", "channel": B, "on": True}),
                     lambda a: stored(a, "ticker.json")["meshtastic"] == [A, B]),
    "two parts of the page": (("show-set", {"first": "map"}), ("show-set", {"look": "bright"}), lambda a: [stored(a, "show.json")[name] for name in ("first", "look")] == ["map", "bright"]),
    "answers": (("reply-set", {"on": False}), ("reply-set", {"pinEach": False}), lambda a: [a.replies()[name] for name in ("on", "pin")] == [False, False]),
    "direct messages": (("private-set", {"hide": False}), ("private-set", {"pinEach": False}), lambda a: [a.private()[name] for name in ("hide", "ask")] == [False, False]),
    "requests on the air": (("tools-set", {"on": False}), ("tools-set", {"pinEach": False}), lambda a: a.tools() == {"on": False, "pin": False}),
    "brightness": (("brightness-set", {"day": 55}), ("night-set", {"from": "20:15"}),
                   lambda a: [stored(a, "brightness.json")[name] for name in ("day", "from")] == [55, "20:15"] and "20:15" in a.NIGHT.read_text()),
    "updates": (("auto-update-set", {"what": "system", "on": True}), ("auto-update-set", {"what": "station", "on": False}), lambda a: stored(a, "auto-updates.json") == {"system": True, "station": False}),
    "two keys for apps": (("apps-add", {}), ("apps-add", {}),
                          lambda a: [one["name"] for one in stored(a, "apps-keys.json")] == ["App 1", "App 2", "App 3"] and len({one["hash"] for one in stored(a, "apps-keys.json")}) == 3),
    "a key comes and one goes": (("apps-add", {}), ("apps-remove", {"app": "one"}), lambda a: [one["id"] == "one" for one in stored(a, "apps-keys.json")] == [False]),
    "AI apps": (("apps-set", {"on": True}), ("apps-set", {"strangers": True}), lambda a: stored(a, "apps.json") == {"on": True, "strangers": True}),
}


@pytest.mark.parametrize("pair", PAIRS)
@pytest.mark.parametrize("turned", [False, True])
def test_two_changes_at_the_same_time_both_survive(first, second, monkeypatch, pair, turned):
    """The first one has read the settings and is about to save. Now the second one comes."""
    *asked, right = PAIRS[pair]
    one, other = reversed(asked) if turned else asked
    reading, done, save, faults = threading.Event(), threading.Event(), first.save, []

    def slow(path, *more):
        if path.parent == first.ETC and not reading.is_set():
            reading.set()
            done.wait(0.3)  # without a lock, the second one is through by now
        save(path, *more)

    def change():
        reading.wait(5)
        try:
            ask(second, other[0], **other[1])
        except Exception as error:
            faults.append(error)
        done.set()
    monkeypatch.setattr(first, "save", slow)
    thread = threading.Thread(target=change)
    thread.start()
    ask(first, one[0], **one[1])
    reading.set()
    thread.join()
    assert faults == [] and right(first)


def refused(admin):
    with pytest.raises(admin.Problem, match=MESSAGE):
        ask(admin, "source-name", mesh="meshcore", name="Cellar")
    with pytest.raises(admin.Problem, match=MESSAGE):
        ask(admin, "show-set", first="map")
    return True


def test_a_change_waits_only_for_a_moment(first, second, monkeypatch):
    monkeypatch.setattr(second, "CHANGE_S", 0.2)
    begun = time.monotonic()
    with first.changing():
        refused(second)
    assert 0.4 <= time.monotonic() - begun < 3
    ask(second, "show-set", first="map")
    with pytest.raises(first.Problem, match="Bad request"):  # a fault in the middle leaves nothing locked
        ask(first, "show-set", first="nowhere")
    ask(second, "show-set", first="numbers")


def test_every_change_takes_the_lock(first, second, monkeypatch):
    """Also those that only have one value, because loading the settings writes the same files. Who has to wait changes nothing at all."""
    monkeypatch.setattr(second, "CHANGE_S", 0)
    place = second.DATA.with_name("map-place.json")
    files = lambda: {file: file.read_bytes() for file in (*first.ETC.iterdir(), place, first.TIMESYNC)}  # noqa: E731
    before, commands = files(), len(first.commands)
    with first.changing():
        for (action, more), *_ in [*(pair[:1] for pair in PAIRS.values()), *(pair[1:2] for pair in PAIRS.values()), [("display-set", {"turned": False})], [("zone-set", {"zone": "UTC"})],
                                   [("time-server-set", {"host": ""})], [("own-map", {"do": "forget-place"})], [("unbind", {})]]:
            with pytest.raises(second.Problem, match=MESSAGE):
                ask(second, action, **more)
    assert files() == before and not any("restart" in cmd or "set-timezone" in cmd or "enable" in cmd for cmd in first.commands[commands:])


def test_settings_can_be_changed_while_an_update_runs(first, second):
    with first.exclusive():
        ask(second, "source-name", mesh="meshcore", name="Cellar")
        ask(second, "ticker-set", mesh="meshtastic", channel=A, on=True)
        ask(second, "ticker-set", mesh="meshtastic", channel=A, on=False)  # it takes the answers away, too: one change calls another
        ask(second, "show-set", first="map")
        with pytest.raises(second.Problem, match="Another job"):  # restarts the reader
            ask(second, "source-set", mesh="meshcore", mode="off")
    assert stored(first, "sources.json")["meshcore"]["name"] == "Cellar" and stored(first, "show.json")["first"] == "map"


def test_nobody_waits_for_a_restart(first, second, monkeypatch):
    monkeypatch.setattr(second, "CHANGE_S", 0)
    run, free = first.run, []

    def watch(*cmd, **more):
        if cmd[0] == "systemctl" and {"restart", "try-restart", "enable", "disable"} & {*cmd}:
            with second.changing():
                free.append(cmd[-1])
        return run(*cmd, **more)
    monkeypatch.setattr(first, "run", watch)
    ask(first, "source-set", mesh="meshcore", mode="off")
    ask(first, "source-add", mesh="meshcore", mode="direct", host="192.0.2.98", port=5000)
    ask(first, "source-remove", mesh="meshtastic-2")
    ask(first, "brightness-set", **{"from": "20:15"})
    ask(first, "time-server-set", host="time.example.org")
    ask(first, "apps-add")
    ask(first, "apps-remove", app="one")
    ask(first, "apps-set", on=False)
    assert free == ["mesh-station-direct.service"] * 3 + ["mesh-station-brightness.timer", "systemd-timesyncd.service"] + ["mesh-station-apps.service"] * 3 + ["mesh-station-certificate.timer"]


# ---- pairing with a gateway

def pair(admin):
    """A gateway that knows the code."""
    key = "ssh-ed25519 " + "A" * 68
    return admin.bind_answer(json.dumps({"key": key, "nonce": "n", "name": "g", "proof": admin.bind_proof("CODE", "gateway", key, "n", "g")}), "CODE")


def paired(admin):
    return [(admin.ETC / name).exists() for name in ("authorized_keys", "binding.json")]


@pytest.mark.parametrize("turned", [False, True])
def test_a_key_never_stays_without_the_name_on_the_display(first, second, monkeypatch, turned):
    """Somebody unbinds while a gateway pairs. Whoever is last counts, and a key that the display does not show must not be able to send."""
    middle, done, save, unlink = threading.Event(), threading.Event(), first.save, pathlib.Path.unlink
    for name in ("authorized_keys", "binding.json"):
        (first.ETC / name).unlink(missing_ok=True)

    def stop_at(path):
        if path.name == "binding.json" and threading.current_thread() is threading.main_thread():  # the key is done, the name is not
            middle.set()
            done.wait(0.3)

    def other():
        middle.wait(5)
        second.unbind() if not turned else pair(second)
        done.set()
    monkeypatch.setattr(first, "save", lambda path, *more: (stop_at(path), save(path, *more)))
    monkeypatch.setattr(pathlib.Path, "unlink", lambda path, **more: (stop_at(path), unlink(path, **more))[1])
    thread = threading.Thread(target=other)
    thread.start()
    first.unbind() if turned else pair(first)
    thread.join()
    assert middle.is_set() and paired(first) == [turned, turned]


@pytest.mark.parametrize("turned", [False, True])
def test_pairing_while_a_node_gets_a_direct_connection(first, second, monkeypatch, turned):
    """Both count, as they do one after the other. direct.py then leaves the node alone as soon as the gateway reports the same mesh."""
    (first.ETC / "binding.json").unlink(missing_ok=True)
    middle, done, save, order = threading.Event(), threading.Event(), first.save, []
    choose = lambda admin: ask(admin, "source-set", mesh="meshcore", mode="direct", host="192.0.2.99", port=5000)  # noqa: E731

    def slow(path, *more):
        if path.parent != first.ETC:  # the PIN is checked before
            return save(path, *more)
        if not middle.is_set():
            middle.set()
            done.wait(0.3)
        save(path, *more)
        order.append("first")

    def other():
        middle.wait(5)
        (choose if turned else pair)(second)
        order.append("second")
        done.set()
    monkeypatch.setattr(first, "save", slow)
    thread = threading.Thread(target=other)
    thread.start()
    (pair if turned else choose)(first)
    thread.join()
    assert order[-1] == "second"  # it has waited for all that the first one had to save
    assert paired(first) == [True, True] and stored(first, "sources.json")["meshcore"]["host"] == "192.0.2.99"


def test_pairing_waits_while_settings_are_loaded(first, second, monkeypatch):
    monkeypatch.setattr(second, "CHANGE_S", 0)
    before = paired(first)
    with first.changing(), pytest.raises(second.Problem, match=MESSAGE):
        pair(second)
    assert paired(first) == before


# ---- loading the settings

@pytest.fixture
def found(first):
    """A file on the stick that is different from what is set now."""
    first.settings_save_job()
    put(first, "sources.json", {"meshtastic": {"mode": "direct", "host": "192.0.2.77", "port": 4403}})
    put(first, "show.json", {"first": "messages", "overview": [], "channel": ""})
    (file,) = first.settings_found()["files"]
    return file["name"], file["mark"]


def test_while_settings_are_loaded_nobody_else_changes_one(first, second, monkeypatch, found):
    """From the first look at the old settings to the last moment in which they can come back. Then a radio is added, and nobody waits for that."""
    monkeypatch.setattr(second, "CHANGE_S", 0)
    (first.ETC / "radio.json").unlink()
    run, usb, seen = first.run, first.usb_list, []
    device = {"id": "usb-Example_Maker_Programming_Cable_000002-if00-port0", "usedBy": None}

    def looks():  # in check() and again for the radio
        seen.append("radio" if "restart" in seen else "check")
        if seen[-1] == "check":
            refused(second)
        return {"devices": [*usb()["devices"], device]}

    def watch(*cmd, **more):
        if cmd == ("systemctl", "restart", "mesh-station-direct.service"):
            seen.append("restart")
            refused(second)
        return run(*cmd, **more)
    monkeypatch.setattr(first, "usb_list", looks)
    monkeypatch.setattr(first, "run", watch)
    monkeypatch.setattr(first, "radio_script", lambda *_: (seen.append("adds"), ask(second, "show-set", look="bright")))
    first.settings_load_job(*found)
    assert list(dict.fromkeys(seen)) == ["check", "restart", "radio", "adds"]
    assert stored(first, "sources.json")["meshtastic"]["host"] == "192.0.2.10" and stored(first, "show.json")["look"] == "bright"


def test_a_change_before_the_load_is_not_lost(first, second, found):
    """It is through before the old settings are read, so the way back knows it."""
    ask(second, "source-name", mesh="meshtastic", name="Roof")
    before = {file: file.read_bytes() for file in first.ETC.iterdir()}
    part, here = first.settings_file()
    run, failed = here.run, []

    def fails(*cmd, **more):
        if "restart" in cmd and not failed:
            failed.append(cmd)
            refused(second)
            raise first.Problem("no")
        if "restart" in cmd:  # on the way back
            refused(second)
        return run(*cmd, **more)
    here.run, second.CHANGE_S = fails, 0
    with pytest.raises(first.Problem, match="old settings are back: no"):
        part.load(here, *found)
    assert failed and {file: file.read_bytes() for file in before} == before
    ask(second, "source-name", mesh="meshtastic", name="Shed")  # free again
    assert stored(first, "sources.json")["meshtastic"]["name"] == "Shed"


def test_what_systemd_starts_meanwhile_does_not_wait(first, second, monkeypatch):
    """Loading the settings restarts the timer of the brightness, and that can start this at once."""
    monkeypatch.setenv("MESH_STATION_ETC", str(first.ETC))
    monkeypatch.setattr(second, "changing", lambda: pytest.fail("it asks for the lock"))
    for args in (["brightness"], ["request"]):
        monkeypatch.setattr(second.sys, "argv", ["admin.py", *args])
        monkeypatch.setattr(second.sys, "stdin", types.SimpleNamespace(read=lambda *_: '{"action": "wake"}', buffer=types.SimpleNamespace(read=lambda *_: b'{"action": "wake"}')))
        with first.changing(), contextlib.suppress(SystemExit):
            second.main()
