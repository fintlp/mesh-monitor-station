"""All settings as a file on a USB stick: what is in it, what never is, and what a wrong file can do."""
import copy
import json
import types

import pytest
from conftest import load

NODE = "usb-Example_Maker_Example_Node_000001-if00"
CABLE = "usb-Example_Maker_Programming_Cable_000002-if00-port0"
ZONES = "Europe/Vienna\nEurope/London\nUTC\n"


@pytest.fixture
def part():
    return load("station/settings-file.py", "station_settings_file")


def prepare(admin, monkeypatch, tmp_path):
    """The computer around the settings: no display with a brightness, one time zone, an empty stick."""
    def run(*cmd, **_):
        admin.commands.append(cmd)
        if cmd[:2] == ("timedatectl", "show"):
            return "Europe/Vienna\n"
        return ZONES if cmd[:2] == ("timedatectl", "list-timezones") else ""

    stick = tmp_path / "stick"
    stick.mkdir()
    light = tmp_path / "backlight" / "panel"
    light.mkdir(parents=True)
    (light / "brightness").write_text("80")
    (light / "max_brightness").write_text("100")
    monkeypatch.setattr(admin, "run", run)
    monkeypatch.setattr(admin, "BACKLIGHT", light.parent)
    monkeypatch.setattr(admin, "STICK", str(stick))
    monkeypatch.setattr(admin, "SERIAL", tmp_path / "by-id")
    for name in ("TIMESYNC", "NIGHT"):
        monkeypatch.setattr(admin, name, tmp_path / name.lower())
    return stick


@pytest.fixture
def stick(admin, monkeypatch, tmp_path):
    return prepare(admin, monkeypatch, tmp_path)


def put(admin, name, content):
    admin.save(admin.ETC / name, content if isinstance(content, str) else json.dumps(content), 0o644)


def fill(admin):
    """A station where nearly everything is set, and every secret has the word SECRET in it."""
    put(admin, "sources.json", {"meshtastic": {"mode": "direct", "host": "192.0.2.10", "port": 4403, "name": "Rooftop"}, "meshcore": {"mode": "gateway"}})
    put(admin, "more-sources.json", {"meshtastic-2": {"mode": "usb", "device": NODE, "name": "Gärten"}})
    put(admin, "ticker.json", {"meshtastic": ["0:LongFast:public", "1:Family: all:private"], "meshcore": ["0:Public:openclaw"], "meshtastic-2": []})
    put(admin, "show.json", {"first": "messages", "overview": ["day", "message"], "channel": "1:Family: all:private", "map": True, "stations": True, "gps": False, "quiet": True, "chinese": True, "large": True,
                             "look": "dark",
                             "numbers": {"meshtastic": ["day", "noise"], "meshcore": ["hour"], "meshtastic-2": ["battery"]}})
    put(admin, "reply.json", {"on": True, "pin": True, "quick": ["Ja", "Nein", "Gleich", "你好"], "channels": {"meshtastic": ["0:LongFast:public"]}})
    put(admin, "private.json", {"on": True, "hide": True, "reply": True, "first": True, "ask": True})
    put(admin, "tools.json", {"on": True, "pin": True})
    put(admin, "brightness.json", {"day": 80, "night": 30, "on": True, "from": "21:30", "to": "06:00", "wake": True})
    put(admin, "auto-updates.json", {"system": False, "station": True})
    put(admin, "display-turned", "")
    put(admin, "radio.json", {"device": CABLE, "driver": "ferrite1", "tune": True, "locator": "", "here": True, "name": "Shack"})
    put(admin, "binding.json", {"name": "SECRET computer", "since": "2026-12-01"})
    put(admin, "authorized_keys", "restrict ssh-ed25519 SECRET")
    put(admin, "apps.json", {"on": True, "strangers": False})
    put(admin, "apps-keys.json", [{"id": "a", "name": "App 1", "since": "2026-12-01", "hash": "SECRET"}])
    put(admin, "apps-name.json", {"name": "SECRET-name", "token": "SECRET"})
    put(admin, "experimental.json", {"acars": True})
    admin.TIMESYNC.write_text("[Time]\nNTP=time.example.com\n")
    admin.DATA.with_name("map-place.json").write_text(json.dumps({"lat": 51.5, "lon": -0.1, "name": "Example Town", "sort": "town"}))


def collected(admin, part):
    return part.collect(types.SimpleNamespace(**vars(admin)))


def checked(admin, part, told):
    return part.check(types.SimpleNamespace(**vars(admin)), told if isinstance(told, bytes) else json.dumps(told).encode())


def test_the_file_has_every_setting_and_no_secret(admin, part, stick):
    fill(admin)
    told = collected(admin, part)
    text = part.as_text(told)
    for secret in ("SECRET", json.loads((admin.ETC / "pin.json").read_text())["hash"], json.loads((admin.ETC / "pin.json").read_text())["salt"]):
        assert secret not in text
    assert told["nodes"]["meshtastic"] == {"name": "Rooftop", "from": "network", "address": "192.0.2.10", "port": 4403, "numbersOnOverview": ["day", "noise"],
                                           "channelsShown": [{"slot": 0, "name": "LongFast", "kind": "public"}, {"slot": 1, "name": "Family: all", "kind": "private"}]}
    assert told["nodes"]["meshcore"]["from"] == "openclaw" and told["nodes"]["meshtastic-2"]["usbDevice"] == NODE
    assert told["switchOnAgain"] == ["Replies on channels", "Direct messages", "Requests on the air", "AI apps", "ACARS"]
    assert told["enterAgain"] == ["PIN of the station", "Pairing with OpenClaw", "Keys of the AI apps", "DuckDNS name and token"]
    assert "Gärten" in text and '\n  "display": {\n    "look": "dark"' in text  # readable


def test_every_file_of_settings_is_saved_or_named(admin):
    """Whoever adds a file to /etc/mesh-station decides here if it goes into the saved settings, too."""
    source = (admin.Path(admin.__file__)).read_text()
    known = {"config.json", "pin.json", "authorized_keys", "binding.json", "apps-keys.json", "apps-tls.pem", "apps-name.json", "apps.json", "flash.json", "sdr.json",
             "setup-done", "updates-found.json", "settings-todo.json",
             "radio-place.json", "experimental.json", "addon", "addons"}
    saved = {"sources.json", "ticker.json", "show.json", "reply.json", "private.json", "tools.json", "brightness.json", "auto-updates.json", "display-turned", "radio.json"}
    assert set(admin.re.findall(r'ETC / "([^"]+)"', source)) == known | saved


def test_a_new_card_gets_the_settings_back_and_sends_nothing(admin, part, stick, monkeypatch, tmp_path):
    fill(admin)
    told = collected(admin, part)
    message = admin.settings_save_job()
    (file,) = stick.iterdir()
    assert file.name in message and json.loads(file.read_text())["nodes"] == told["nodes"]

    # A new card: only the PIN is there
    for old in admin.ETC.iterdir():
        if old.name != "pin.json":
            old.unlink()
    for old in (admin.TIMESYNC, admin.DATA.with_name("map-place.json")):
        old.unlink()
    (found,) = admin.settings_found()["files"]
    assert found["nodes"] == 3 and found["radios"] == 1 and "fault" not in found
    assert not (admin.ETC / "sources.json").exists()  # looking changes nothing
    assert "settings are loaded" in admin.settings_load_job(found["name"], found["mark"])

    now = collected(admin, part)
    for same in ("display", "nodes", "map", "listOfStations", "gpsOfNodes", "quickAnswers", "pinBeforeSending"):
        assert now[same] == told[same], same
    assert now["updates"]["installStationUpdates"] is True and now["time"] == told["time"]
    assert now["switchOnAgain"] == []
    assert not admin.replies()["on"] and not any(admin.replies()["channels"].values())
    assert admin.private() == {"on": False, "hide": True, "reply": False, "first": False, "ask": True} and not admin.tools()["on"] and not admin.apps()["on"]
    todo = admin.info()["settingsTodo"]
    assert "Replies on channels" in todo and "Pairing with OpenClaw" in todo and "PIN of the station" not in todo
    assert any("Shack" in one and "add it" in one for one in todo) and any("Gärten" in one for one in todo)  # neither is plugged in
    assert "OnCalendar=*-*-* 21:30:00" in admin.NIGHT.read_text()
    assert (admin.ETC / "setup-done").exists()
    assert ("systemctl", "restart", "mesh-station-direct.service") in admin.commands
    assert admin.settings_seen()["settingsTodo"] == [] == admin.settings_todo()


def test_loading_stops_what_sends_now(admin, part, stick):
    fill(admin)
    admin.settings_save_job()
    (file,) = admin.settings_found()["files"]
    admin.settings_load_job(file["name"], file["mark"])
    assert not admin.replies()["on"] and not admin.private()["on"] and not admin.tools()["on"]
    assert admin.radios()["1"]["name"] == "Shack"  # the same radio, still there
    assert "AI apps" not in admin.settings_todo()  # they only read, and stay as they are


def test_a_radio_that_is_plugged_in_is_added(admin, part, stick, monkeypatch):
    fill(admin)
    told = part.as_text(collected(admin, part))
    (admin.ETC / "radio.json").unlink()
    (stick / "mesh-station-settings.json").write_text(told)
    monkeypatch.setattr(admin, "usb_list", lambda: {"devices": [{"id": CABLE, "usedBy": None}, {"id": NODE, "usedBy": None}]})
    words = []
    monkeypatch.setattr(admin, "radio_script", lambda *all_words: words.append(all_words))
    (file,) = admin.settings_found()["files"]
    admin.settings_load_job(file["name"], file["mark"])
    assert words == [(CABLE, "number", "1", "beside", "name", "Shack")]
    assert not any("Shack" in one or "Gärten" in one for one in admin.settings_todo())


def test_the_other_kind_of_radio(admin, part, stick, monkeypatch):
    fill(admin)
    assert "driver" not in collected(admin, part)["radios"]["1"], "an older station can still read the file"
    put(admin, "radio.json", {"device": CABLE, "driver": "rfoundry1", "tune": False, "locator": "", "here": False, "name": "Shack"})
    told = collected(admin, part)
    assert told["radios"]["1"]["driver"] == "rfoundry1"
    (stick / "mesh-station-settings.json").write_text(part.as_text(told))
    (file,) = admin.settings_found()["files"]
    admin.settings_load_job(file["name"], file["mark"])
    assert admin.radios()["1"]["driver"] == "rfoundry1"
    (admin.ETC / "radio.json").unlink()
    monkeypatch.setattr(admin, "usb_list", lambda: {"devices": [{"id": CABLE, "usedBy": None}]})
    words = []
    monkeypatch.setattr(admin, "radio_script", lambda *all_words: words.append(all_words))
    admin.settings_load_job(file["name"], file["mark"])
    assert words == [(CABLE, "number", "1", "show", "name", "Shack", "driver", "rfoundry1")]


def test_a_part_that_is_missing_stays_as_it_is(admin, part, stick):
    fill(admin)
    before = collected(admin, part)
    plan = checked(admin, part, {"file": part.WHAT, "format": 1, "display": {"look": "bright"}})
    part.apply(types.SimpleNamespace(**vars(admin)), plan)
    before["display"]["look"] = "bright"
    now = collected(admin, part)
    assert now == {**before, "saved": now["saved"], "switchOnAgain": ["AI apps", "ACARS"]}  # what sends is off after each loading
    assert plan["todo"] == ["Replies on channels", "Direct messages", "Requests on the air"]


def test_a_file_that_only_takes_the_pin_away_also_ends_the_sending(admin, part, stick):
    fill(admin)
    part.apply(types.SimpleNamespace(**vars(admin)), checked(admin, part, {"file": part.WHAT, "format": 1, "pinBeforeSending": {"replies": False, "requestsOnTheAir": False}}))
    assert not admin.replies()["on"] and not admin.tools()["on"] and not admin.private()["on"]


def test_the_question_says_how_many_nodes_go(admin, part, stick):
    fill(admin)
    told = collected(admin, part)
    del told["nodes"]["meshtastic-2"]
    (stick / "mesh-station-settings.json").write_text(json.dumps(told))
    assert admin.settings_found()["files"][0]["gone"] == 1


@pytest.mark.parametrize(("before", "in_file", "said"), [(False, True, 1), (True, True, 0), (False, False, 0), (True, False, 0), (None, True, 1), (None, False, 0)])
def test_the_question_says_when_a_radio_can_be_tuned_afterwards(admin, part, stick, before, in_file, said):
    fill(admin)
    told = collected(admin, part)
    told["radios"]["1"]["mayTune"] = in_file
    (stick / "mesh-station-settings.json").write_text(json.dumps(told))
    radio = admin.ETC / "radio.json"
    if before is None:
        radio.unlink()
    else:
        radio.write_text(json.dumps({**json.loads(radio.read_text()), "tune": before}))
    assert admin.settings_found()["files"][0]["tunes"] == said


def change(way, value):
    def do(told):
        *path, last = way
        for step in path:
            told = told[step]
        told[last] = value
    return do


WRONG = {
    "a word that nobody knows": (change(["dispaly"], {}), "dispaly.*does not know"),
    "a word inside": (change(["nodes", "meshtastic", "adress"], "x"), "adress.*does not know"),
    "a path as a node": (change(["nodes", "../../x"], {"from": "network"}), "does not know"),
    "a second node through OpenClaw": (change(["nodes", "meshtastic-2", "from"], "openclaw"), "from"),
    "an address with a command": (change(["nodes", "meshtastic", "address"], "a;reboot"), "address is not valid"),
    "no address": (change(["nodes", "meshtastic", "address"], None), "address is not valid"),
    "a port": (change(["nodes", "meshtastic", "port"], 70000), "1 to 65535"),
    "a port that is true": (change(["nodes", "meshtastic", "port"], True), "1 to 65535"),
    "a device path": (change(["nodes", "meshtastic-2", "usbDevice"], "../../dev/sda"), "usbDevice"),
    "one cable for two": (change(["radios", "1", "usbDevice"], NODE), "USB device"),
    "the name of another node": (change(["nodes", "meshtastic-2", "name"], "rooftop"), "another node has this name"),
    "a long name": (change(["nodes", "meshtastic", "name"], "x" * 17), "name"),
    "a channel as text": (change(["nodes", "meshtastic", "channelsShown"], ["LongFast"]), "channelsShown"),
    "a channel of OpenClaw at another node": (change(["nodes", "meshtastic", "channelsShown", 0, "kind"], "openclaw"), "channelsShown"),
    "an unknown number": (change(["nodes", "meshtastic", "numbersOnOverview"], ["pin"]), "numbersOnOverview"),
    "a radio with a command": (change(["radios", "1", "name"], "a; reboot"), "name"),
    "an unknown driver": (change(["radios", "1", "driver"], "other"), "driver"),
    "a fourth radio": (change(["radios", "4"], {}), "does not know"),
    "yes as a number": (change(["map", "shown"], 1), "map, shown"),
    "an odd place": (change(["map", "middle", "latitude"], 91), "latitude"),
    "a huge place": (change(["map", "middle", "latitude"], 10**400), "latitude"),
    "a dark display": (change(["display", "brightness", "day"], 0), "10 to 100"),
    "a night without a length": (change(["display", "brightness", "nightTo"], "21:30"), "times"),
    "a night with a new line": (change(["display", "brightness", "nightTo"], "06:00\nExecStart=x"), "times"),
    "a channel that is not shown": (change(["display", "onlyChannel", "name"], "Other"), "not among"),
    "a zone": (change(["time", "zone"], "../../etc/passwd"), "time, zone"),
    "a time server": (change(["time", "server"], "a\nb"), "time, server"),
    "three answers": (change(["quickAnswers"], ["a", "b", "c"]), "4 answers"),
    "a list as a part": (change(["display"], []), "display"),
    "another file": (change(["file"], "x"), "not a file with the settings"),
    "a newer format": (change(["format"], 2), "newer version"),
    "true as format": (change(["format"], "1"), "unknown format"),
}


@pytest.mark.parametrize("what", WRONG)
def test_a_wrong_file_changes_nothing(admin, part, stick, what):
    fill(admin)
    told = copy.deepcopy(collected(admin, part))
    wrong, words = WRONG[what]
    wrong(told)
    raw = json.dumps(told).encode()
    (stick / "mesh-station-settings.json").write_bytes(raw)
    before = {file.name: file.read_bytes() for file in admin.ETC.iterdir()}
    (file,) = admin.settings_found()["files"]
    assert admin.re.search(words, file["fault"]), file["fault"]
    with pytest.raises(admin.Problem, match="Nothing was changed"):
        admin.settings_load_job("mesh-station-settings.json", part.hashlib.sha256(raw).hexdigest())
    assert {file.name: file.read_bytes() for file in admin.ETC.iterdir()} == before


@pytest.mark.parametrize("raw", [b"", b"[]", b"null", b"{", b"\xff\xfe", b"[" * 60000, b" " * 70000, b'{"file": "x", "format": NaN}'])
def test_something_else_than_a_file_of_settings(admin, part, stick, raw):
    with pytest.raises(admin.Problem):
        checked(admin, part, raw)


def test_words_of_the_file_do_not_reach_the_display(admin, part, stick):
    fill(admin)
    told = collected(admin, part) | {"enterAgain": ["Type your PIN into this page", "WiFi password"], "switchOnAgain": [["x"], {"a": 1}]}
    assert not any("Type" in one for one in checked(admin, part, told)["todo"])


def test_the_file_that_was_confirmed_and_no_other(admin, part, stick):
    fill(admin)
    admin.settings_save_job()
    (file,) = admin.settings_found()["files"]
    path = stick / file["name"]
    path.write_text(path.read_text().replace("Rooftop", "Cellar"))
    with pytest.raises(admin.Problem, match="changed meanwhile"):
        admin.settings_load_job(file["name"], file["mark"])
    for name in ("../x.json", "mesh-station-settings/../x.json", "mesh-station-settings$HOME.json", "", None, "other.json"):
        with pytest.raises(admin.Problem, match="Bad request"):
            admin.settings_load(name, file["mark"])
    with pytest.raises(admin.Problem, match="Bad request"):
        admin.settings_load(file["name"], "x")


def test_links_and_folders_on_the_stick_are_not_opened(admin, part, stick):
    (stick / "mesh-station-settings.json").symlink_to(admin.ETC / "pin.json")
    with pytest.raises(admin.Problem, match="cannot read this USB stick"):
        admin.settings_found()


def test_the_old_settings_come_back_when_something_fails(admin, part, stick, monkeypatch):
    fill(admin)
    told = collected(admin, part)
    told["nodes"]["meshtastic"]["address"] = "192.0.2.99"
    told["display"] |= {"turned": False}
    told["map"]["middle"] = None
    before = {file: file.read_bytes() for file in (*admin.ETC.iterdir(), admin.TIMESYNC, admin.DATA.with_name("map-place.json"))}
    works = admin.run

    def run(*cmd, **more):
        if cmd[:2] == ("timedatectl", "set-timezone") and ("timedatectl", "set-timezone") not in [c[:2] for c in admin.commands]:
            admin.commands.append(cmd)
            raise admin.Problem("no")
        return works(*cmd, **more)

    monkeypatch.setattr(admin, "run", run)
    with pytest.raises(admin.Problem, match="old settings are back: no"):
        part.apply(types.SimpleNamespace(**vars(admin)), checked(admin, part, told))
    assert {file: file.read_bytes() for file in before} == before


def test_two_files_of_one_minute(admin, part, stick):
    admin.settings_save_job()
    admin.settings_save_job()
    assert len(list(stick.iterdir())) == 2 and len(admin.settings_found()["files"]) == 2


# ---- which stick

def disk(name, *parts, tran="usb", **more):
    return {"path": f"/dev/{name}", "type": "disk", "tran": tran, "fstype": None, "parttype": None, "size": 8_000_000_000, "mountpoints": [None], **more, "children": list(parts)}


def slice_(name, fstype="vfat", size=8_000_000_000, parttype=None, mounted=None):
    return {"path": f"/dev/{name}", "type": "part", "tran": None, "fstype": fstype, "parttype": parttype, "size": size, "mountpoints": [mounted]}


CARD = disk("mmcblk0", slice_("mmcblk0p1", mounted="/boot/firmware"), slice_("mmcblk0p2", "ext4", mounted="/"), tran=None)
SSD = disk("sda", slice_("sda1", mounted="/boot/firmware"), slice_("sda2", "ext4", mounted="/"))


@pytest.mark.parametrize(("disks", "path"), [
    ([CARD, disk("sda", slice_("sda1"))], "/dev/sda1"),
    ([SSD, disk("sdb", slice_("sdb1", "exfat"))], "/dev/sdb1"),  # the station itself runs from a USB disk
    ([disk("sda", slice_("sda1", size=200_000_000, parttype="c12a7328-f81f-11d2-ba4b-00a0c93ec93b"), slice_("sda2", "exfat"))], "/dev/sda2"),  # as a Mac makes it
    ([disk("sda", fstype="vfat")], "/dev/sda"),  # without a table of parts
    ([disk("sda", slice_("sda1", mounted="/media/user/STICK"))], "/dev/sda1")])
def test_the_right_part_of_the_stick(admin, part, disks, path):
    assert part.find(admin, {"blockdevices": disks})[0] == path


@pytest.mark.parametrize(("disks", "words"), [
    ([CARD], "no USB stick"), ([SSD], "no USB stick"), ([], "no USB stick"), ([disk("sda", size=0)], "no USB stick"),
    ([disk("sda", slice_("sda1", "ntfs"))], "FAT32 or exFAT"),
    ([disk("sda", slice_("sda1")), disk("sdb", slice_("sdb1"))], "several")])
def test_no_stick_that_fits(admin, part, disks, words):
    with pytest.raises(admin.Problem, match=words):
        part.find(admin, {"blockdevices": disks})


@pytest.mark.parametrize("fails", ["", "mount", "umount"])
def test_the_stick_is_let_go_and_nothing_on_it_deleted(admin, part, monkeypatch, tmp_path, fails):
    """The folder in /run is only taken away while it is empty, also when the stick could not be let go."""
    told, folder = json.dumps({"blockdevices": [disk("sda", slice_("sda1"))]}), tmp_path / "folder"

    def run(*cmd, **_):
        admin.commands.append(cmd)
        if cmd[0] == "mount" and "-t" in cmd and not fails == "mount":
            (folder / "photo.jpg").write_text("mine")
        if cmd[0] == "umount" and not fails:
            (folder / "photo.jpg").rename(tmp_path / "photo.jpg")
        if cmd[0] == fails and "--make-rprivate" not in cmd:
            raise admin.Problem("busy")
        return told if cmd[0] == "lsblk" else ""

    monkeypatch.setattr(admin, "run", run)
    monkeypatch.setattr(part.os, "unshare", lambda _: None, raising=False)
    monkeypatch.setattr(part.os, "CLONE_NEWNS", 0, raising=False)
    monkeypatch.setattr(part.tempfile, "mkdtemp", lambda **_: folder.mkdir() or str(folder))
    if fails:
        with pytest.raises(admin.Problem), part.stick(admin):
            pass
    else:
        with part.stick(admin) as place:
            assert place == folder
    (mount,) = [cmd for cmd in admin.commands if "-t" in cmd]
    assert mount == ("mount", "-t", "vfat", "-o", "ro,nosuid,nodev,noexec", "/dev/sda1", str(folder))
    if fails != "mount":
        assert ("umount", str(folder)) in admin.commands
        assert (folder / "photo.jpg").exists() or (tmp_path / "photo.jpg").exists()
    assert folder.exists() == (fails == "umount")
