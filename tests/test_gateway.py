import json
import plistlib
import stat
import sys

import pytest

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
                           "text": "Hilltop not heard for 24 h"}], "past": "odd"},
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
        {"kind": "quiet", "since": "2026-01-10T12:00:00.000Z", "text": "Hilltop not heard for 24 h", "node": True}]
    assert network["warnings"]["past"] == []


def test_older_plugins_without_the_new_fields(gateway):
    assert gateway.reduce_account("meshcore", "MeshCore", {"own": {"batteryMv": 4120, "noiseFloor": -98}})["battery"] == {"volts": 4.12}
    off = gateway.reduce_account("meshcore", "MeshCore", {"history": {"days": 0, "rows": []}})
    assert off["history"] is None
    assert off["warnings"] is None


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
