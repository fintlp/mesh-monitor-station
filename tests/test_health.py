import pytest
from conftest import load


@pytest.fixture
def server(tmp_path, monkeypatch):
    module = load("station/server.py", "station_server")
    monkeypatch.setattr(module, "SENSORS", tmp_path)
    monkeypatch.setattr(module, "HEAT", tmp_path / "temp")
    return module


def test_without_sensors_nothing_is_said(server):
    health = server.Health()
    health.look()
    assert health.view() == {"power": None, "lastLow": None, "degrees": None, "hot": False}


def test_low_voltage_stays_for_a_minute_and_is_remembered(server, tmp_path, monkeypatch):
    for folder, name in (("hwmon0", "cpu_thermal"), ("hwmon1", "rpi_volt")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "name").write_text(f"{name}\n")
    alarm = tmp_path / "hwmon1/in0_lcrit_alarm"
    clock = [1000.0]
    monkeypatch.setattr(server.time, "time", lambda: clock[0])
    health = server.Health()
    seen = []
    for now, value in ((1000, 0), (1002, 1), (1004, 0), (1100, 0)):
        clock[0] = now
        alarm.write_text(f"{value}\n")
        health.look()
        seen.append(health.view()["power"])
    assert seen == ["ok", "low", "low", "ok"]
    assert health.view()["lastLow"] == 1002


@pytest.mark.parametrize(("raw", "degrees", "hot"), [("52100\n", 52, False), ("80200\n", 80, True), ("odd", None, False)])
def test_heat(server, tmp_path, raw, degrees, hot):
    (tmp_path / "temp").write_text(raw)
    health = server.Health()
    health.look()
    assert (health.view()["degrees"], health.view()["hot"]) == (degrees, hot)
