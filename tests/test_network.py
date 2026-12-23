import pytest


@pytest.fixture
def network(server, monkeypatch):
    net = server.Network()
    net.now, net.devices, net.list = 1000.0, "wifi:connected\n", "*:71\n:40\n"
    monkeypatch.setattr(server.time, "monotonic", lambda: net.now)

    def ask(*what):
        if net.devices is None:
            raise FileNotFoundError("nmcli")
        return [line.split(":") for line in (net.devices if "device" in what[1:2] and len(what) == 2 else net.list).splitlines()]

    net.ask = ask
    return net


def at(network, now):
    network.now = now
    return network.look(), network.state


def test_strength(network):
    assert network.look() is False
    assert network.view() == {"state": "wifi", "signal": 71, "wired": False}


@pytest.mark.parametrize(("devices", "state"), [
    ("ethernet:connected\nwifi:disconnected\n", "cable"), ("wifi:connected (local only)\n", "wifi"), (None, None), ("odd\n", None)])
def test_kinds(network, devices, state):
    network.devices = devices
    assert at(network, 1000) == (False, state)


def test_connects_again_after_a_minute_and_then_every_five(network):
    network.devices = "wifi:disconnected\nethernet:unavailable\n"
    assert at(network, 1000) == (False, "joining")
    assert at(network, 1030) == (False, "no-wifi")
    assert at(network, 1060) == (True, "no-wifi")
    assert at(network, 1070) == (False, "no-wifi")
    assert at(network, 1360) == (True, "no-wifi")
    network.devices = "wifi:connected\n"
    assert at(network, 1370) == (False, "wifi")
    network.devices = "wifi:disconnected\n"
    assert at(network, 1380) == (False, "joining")


def test_hands_off_while_somebody_is_in_the_settings(network):
    network.devices = "wifi:disconnected\n"
    network.look()
    network.touched = 1050
    assert at(network, 1100) == (False, "no-wifi")
    assert at(network, 1171) == (True, "no-wifi")


def test_a_cable_that_is_gone(network):
    network.devices = "ethernet:unavailable\n"
    network.look()
    assert at(network, 1500) == (False, "no-cable")


def test_both_at_the_same_time(network):
    network.devices = "ethernet:connected\nwifi:connected\n"
    assert network.look() is False
    assert network.view() == {"state": "wifi", "signal": 71, "wired": True}
