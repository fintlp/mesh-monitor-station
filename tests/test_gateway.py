import json
import plistlib
import re
import stat
import sys

import pytest
from conftest import ROOT

SNAPSHOT = {"accounts": [{
    "accountId": "default",
    "own": {"name": "SECRET own", "id": "!secret", "batteryLevel": 101, "localStats": {"noiseFloor": -100}, "lat": 51.5},
    "link": {"connected": True, "since": "2026-01-10T08:00:00.000Z", "restarts": 0},
    "stations": {"heard1h": 14, "heard24h": 28, "recent": [{"id": "!secret", "name": "SECRET station"}]},
    "airtime": {"windowMs": 3600000, "botUsedMs": 36000, "botBudgetMs": 324000, "budgetEnabled": True, "channelPercent": 11.2},
    "groupLog": {"topSenders": ["SECRET sender"]},
    "history": {"days": 90, "rows": [{"ts": "2026-01-10T12:00:00.000Z", "gauges": {"noiseFloorDbm": -90, "heard1h": 7, "SECRET": 1}}]},
    "stationHistory": {"days": [{"date": "2026-01-09", "gauges": {"noiseFloorDbm": {"median": -101}, "heard24h": {"median": 30}}}]},
    "warnings": {"enabled": True, "checkedAt": "2026-01-10T12:20:00.000Z", "checks": {"noise": "warning"},
                 "nodes": [{"id": "!secret", "name": "Hilltop", "silentHours": 2, "quietHours": 24}],
                 "open": [{"id": "SECRET", "kind": "quiet", "since": "2026-01-10T12:00:00.000Z", "node": {"id": "!secret", "name": "Hilltop"},
                           "text": "Hilltop not heard for 24 h", "value": 31, "limit": 24, "unit": "h"}], "past": "odd"},
}]}


@pytest.fixture
def openclaw(tmp_path):
    file = tmp_path / "openclaw"
    file.write_text(f"""#!{sys.executable}
import sys
if "meshcore" in sys.argv[3]:
    sys.exit("Error: unknown method: meshcore.dashboard.snapshot")
print("a line {{before}} the answer")
print({json.dumps(json.dumps(SNAPSHOT))})
""")
    file.chmod(file.stat().st_mode | stat.S_IXUSR)
    return str(file)


def test_only_allowed_fields_leave_the_gateway(gateway, openclaw):
    data = gateway.collect(openclaw, {})
    (network,) = data["networks"]
    assert "SECRET" not in json.dumps(data).upper().replace("!SECRET", "SECRET")
    assert network["link"] == {"connected": True, "since": "2026-01-10T08:00:00.000Z"}
    assert (network["heard1h"], network["noiseDbm"], network["botPercent"], network["botLimitPercent"]) == (14, -100, 1.0, 9.0)
    assert network["battery"] == {"usb": True}
    assert network["history"] == {"hours": [["2026-01-10T12:00:00.000Z", -90, 7]], "days": [["2026-01-09", -101, 30]]}
    assert network["warnings"]["open"] == [
        {"kind": "quiet", "since": "2026-01-10T12:00:00.000Z", "text": "Hilltop not heard for 24 h", "node": True, "limit": 24}]
    assert network["warnings"]["past"] == []


def test_older_plugins_without_the_new_fields(gateway):
    assert gateway.reduce_account("meshcore", "MeshCore", {"own": {"batteryMv": 4120, "noiseFloor": -98}})["battery"] == {"volts": 4.12}
    off = gateway.reduce_account("meshcore", "MeshCore", {"history": {"days": 0, "rows": []}})
    assert off["history"] is None
    assert off["warnings"] is None
    assert off["spreadingFactor"] is None
    assert off["kinds"] is None
    sent = gateway.reduce_account("meshcore", "MeshCore", {"packetKinds": {"sinceS": 7200, "counts": {"text": 4, "name": "odd", "SECRET": 5}}})
    assert sent["kinds"] == {"sinceS": 7200, "counts": {"text": 4}}
    assert gateway.reduce_account("meshcore", "MeshCore", {"own": {"spreadingFactor": 8}})["spreadingFactor"] == 8


def test_silent_gateway_is_reported(gateway, tmp_path):
    file = tmp_path / "broken"
    file.write_text("#!/bin/sh\nexit 1\n")
    file.chmod(0o755)
    assert [n["error"] for n in gateway.collect(str(file), {})["networks"]] == ["no answer from the gateway"] * 2


def test_push_without_binding(gateway, openclaw, capsys):
    assert gateway.push(openclaw, {}, None) == 1
    assert "not bound" in capsys.readouterr().err


def test_service_files(gateway, monkeypatch):
    monkeypatch.setattr(gateway.sys, "platform", "darwin")
    path, text, *_ = gateway.service_files("/opt/bin/openclaw", {"meshcore": "a b"})
    plist = plistlib.loads(text.encode())
    assert path.name == "local.mesh-station-push.plist"
    assert plist["ProgramArguments"][-2:] == ["--account", "meshcore=a b"]
    monkeypatch.setattr(gateway.sys, "platform", "linux")
    assert '"meshcore=a b"' in gateway.service_files("/opt/bin/openclaw", {"meshcore": "a b"})[1]


FAKE = """#!PYTHON
import json, sys
from pathlib import Path
store = Path(__file__).with_name("jobs.json")
jobs = json.loads(store.read_text()) if store.exists() else []
args = sys.argv[1:]
if args[:2] == ["gateway", "call"]:
    if "meshcore" in args[2]:
        sys.exit("Error: unknown method: meshcore.dashboard.snapshot")
    print(json.dumps({"accounts": [{"stations": {"heard24h": 28}}]}))
elif args[:2] == ["cron", "list"]:
    print(json.dumps({"jobs": jobs}))
elif args[:2] == ["cron", "rm"]:
    store.write_text(json.dumps([j for j in jobs if j["id"] != args[2]]))
    print("{}")
elif args[:2] == ["cron", "add"]:
    value = lambda name: args[args.index(name) + 1]
    new = {"id": f"job-{len(jobs) + 7}", "enabled": True, "declarationKey": value("--declaration-key"), "argv": json.loads(value("--command-argv")), "all": args}
    store.write_text(json.dumps([*jobs, new]))
    print(json.dumps(new))
elif args[:2] == ["cron", "run"]:
    print("{}")
elif args[:2] == ["cron", "runs"]:
    print(json.dumps({"entries": [{"status": "ok", "summary": Path(__file__).with_name("words").read_text()}]}))
else:
    sys.exit("what?")
"""


@pytest.fixture
def host(gateway, tmp_path, monkeypatch):
    """A computer with OpenClaw, and a station that answers and takes everything."""
    file = tmp_path / "openclaw"
    file.write_text(FAKE.replace("PYTHON", sys.executable))
    file.chmod(0o755)
    (tmp_path / "words").write_text("2026-01-10T12:00:00 sending works")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    calls = []

    def bind(host, code, name):
        calls.append(("bind", host, code))
        gateway.write_private(gateway.HOME / "config.json", json.dumps({"host": host}))

    monkeypatch.setattr(gateway, "bind", bind)
    monkeypatch.setattr(gateway, "send", lambda text: calls.append(("send", json.loads(text)["networks"][0]["heard24h"])))
    monkeypatch.setattr(gateway, "reach", lambda host: None)
    return str(file), calls, tmp_path / "jobs.json"


def test_connect_status_disconnect(gateway, host, capsys):
    openclaw, calls, jobs = host
    for _ in range(2):  # connecting again leaves one job, not two
        gateway.connect(openclaw, {"meshtastic": "home"}, "192.0.2.20", "k7qm 2xpa 9rtd", "x")
    assert calls[:2] == [("bind", "192.0.2.20", "K7QM2XPA9RTD"), ("send", 28)]
    (job,) = json.loads(jobs.read_text())
    assert job["argv"][1:] == ["-I", str(gateway.HOME / "mesh-station.py"), "push", "--job", "--openclaw", openclaw, "--account", "meshtastic=home"]
    assert "--no-deliver" in job["all"]
    assert (gateway.HOME / "mesh-station.py").exists()
    assert gateway.status(openclaw) == 0
    assert "every minute" in capsys.readouterr().out
    gateway.disconnect(openclaw)
    assert json.loads(jobs.read_text()) == []
    assert list(gateway.HOME.iterdir()) == []
    assert gateway.status(openclaw) == 1


def test_a_code_is_not_wasted(gateway, host, monkeypatch):
    openclaw, calls, _ = host
    monkeypatch.setattr(gateway, "reach", lambda host: "The station does not answer")
    with pytest.raises(SystemExit, match="the code was not used"):
        gateway.connect(openclaw, {}, "192.0.2.20", "K7QM-2XPA-9RTD", "x")
    for code in ("K7QM", "K7QM-2XPA-9RT0", "$(touch x)"):
        with pytest.raises(SystemExit, match="not a code"):
            gateway.connect(openclaw, {}, "192.0.2.20", code, "x")
    with pytest.raises(SystemExit, match="station address"):
        gateway.connect(openclaw, {}, "-oProxyCommand=x", "K7QM-2XPA-9RTD", "x")
    assert calls == []


def test_the_first_automatic_run_must_work(gateway, host, tmp_path):
    openclaw, _, jobs = host
    (tmp_path / "words").write_text("2026-01-10T12:00:00 No route to host")
    with pytest.raises(SystemExit, match="No route to host"):
        gateway.connect(openclaw, {}, "192.0.2.20", "K7QM-2XPA-9RTD", "x")
    assert len(json.loads(jobs.read_text())) == 1  # it tries again every minute


def test_a_station_that_is_off_is_no_error_for_the_automation(gateway, openclaw, capsys):
    assert gateway.push(openclaw, {}, None, job=True) == 0
    assert "not bound" in capsys.readouterr().err


def test_the_hint_for_a_mac(gateway, monkeypatch):
    blocked = OSError(gateway.errno.EHOSTUNREACH, "No route to host")
    monkeypatch.setattr(gateway.sys, "platform", "linux")
    assert gateway.local_network_hint(blocked) == ""
    monkeypatch.setattr(gateway.sys, "platform", "darwin")
    assert "Local Network" in gateway.local_network_hint(blocked)
    assert gateway.local_network_hint(OSError("refused")) == ""


def test_the_skill_fits_the_program_and_the_display(gateway):
    text = (ROOT / "skills/mesh-station-connect/SKILL.md").read_text()
    description = next(line for line in text.splitlines() if line.startswith("description: "))
    assert len(description) < 175
    assert "name: mesh-station-connect\n" in text
    program = (ROOT / "skills/mesh-station-connect/mesh-station.py").read_text()
    for command in set(re.findall(r"mesh-station\.py ([a-z]+)", text)):
        assert f'add_parser("{command}"' in program
    assert "@fintlp/mesh-station-connect" in (ROOT / "station/panel.js").read_text()


def test_the_header_of_the_skill_is_valid_yaml():
    """A value without quotes must not hold ": " or " #". OpenClaw forgives that, but strict YAML parsers and scanners refuse the whole header."""
    header = (ROOT / "skills/mesh-station-connect/SKILL.md").read_text().split("---\n")[1]
    fields = dict(line.split(": ", 1) for line in header.splitlines())
    assert {"name", "description", "metadata"} <= set(fields)
    for name, value in fields.items():
        if value[0] in '"{':
            json.loads(value)
        else:
            assert re.fullmatch(r"[A-Za-z][^\n]*", value) and ": " not in value and " #" not in value and not value.endswith(":"), name


def test_the_service_on_linux_keeps_every_character(gateway, monkeypatch, tmp_path):
    monkeypatch.setattr(gateway.sys, "platform", "linux")
    monkeypatch.setattr(gateway, "HOME", tmp_path)
    monkeypatch.setenv("PATH", "/opt/a $b:/usr/bin")
    _, text, start, stop = gateway.service_files('/opt/über "x"\\50% $HOME/openclaw', {"meshtastic": "main"})
    lines = text.splitlines()
    assert 'Environment="PATH=/opt/a $b:/usr/bin"' in lines  # systemd does not expand $ here
    command = next(line for line in lines if line.startswith("ExecStart="))
    assert '"--openclaw" "/opt/über \\"x\\"\\\\50%% $$HOME/openclaw" "--account" "meshtastic=main"' in command
    assert start[0][:2] == stop[0][:2] == ["systemctl", "--user"]
