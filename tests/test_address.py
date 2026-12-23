import pytest

GOOD = {"manual": True, "ip": "192.0.2.50", "mask": "255.255.255.0", "router": "192.0.2.1", "dns": "192.0.2.1"}
OLD = {"ipv4.method": "auto", "ipv4.addresses": "", "ipv4.gateway": "", "ipv4.dns": ""}


@pytest.fixture
def nm(admin, monkeypatch):
    """A profile that remembers what is set, and a router that may answer."""
    nm = {"profile": dict(OLD), "router": True, "ups": 0, "devices": "eth0:ethernet:connected:u-lan\nwlan0:wifi:connected:u-home\n",
          "routes": "default via 192.0.2.1 dev wlan0 proto dhcp metric 600\ndefault via 192.0.2.1 dev eth0 proto dhcp metric 100\n"}

    def run(*cmd, **_):
        if "DEVICE,TYPE,STATE,CON-UUID" in cmd:
            return nm["devices"]
        if "IP4.ADDRESS,IP4.GATEWAY,IP4.DNS" in cmd:
            return f"192.0.2.{20 if cmd[-1] == 'wlan0' else 30}/24\n192.0.2.1\n192.0.2.1 | 192.0.2.2\n"
        if "modify" in cmd:
            assert cmd[4] == "u-home"
            nm["profile"].update(zip(cmd[5::2], cmd[6::2], strict=True))
        if "up" in cmd:
            nm["ups"] += 1
        if "-g" in cmd and "connection" in cmd:
            return nm["profile"][cmd[cmd.index("-g") + 1]] + "\n"
        if cmd[:4] == ("ip", "-4", "route", "show"):
            return nm["routes"]
        if cmd[0] == "ip" and "show" in cmd:
            return "192.0.2.1 lladdr 02:00:00:00:00:01 REACHABLE\n" if nm["router"] else "192.0.2.1 FAILED\n"
        return ""

    monkeypatch.setattr(admin, "run", run)
    return nm


def test_what_is_used_now(admin, nm):
    same = {"manual": False, "mask": "255.255.255.0", "router": "192.0.2.1", "dns": "192.0.2.1"}
    assert admin.connections() == {"wired": {"on": True, "used": True, "ip": "192.0.2.30", **same}, "wifi": {"on": True, "used": False, "ip": "192.0.2.20", **same}}


def test_a_connection_that_is_not_there(admin, nm):
    nm["devices"], nm["routes"] = "eth0:ethernet:unavailable:\nwlan0:wifi:connected:u-home\nlo:loopback:unmanaged:\n", "default via 192.0.2.1 dev wlan0\n"
    found = admin.connections()
    assert found["wired"] == {"on": False, "used": False}
    assert found["wifi"]["used"] is True
    nm["devices"] = "eth0:ethernet:unavailable:\n"
    with pytest.raises(admin.Problem, match="Connect to a network first"):
        admin.address_set("wired", **GOOD)
    assert list(admin.connections()) == ["wired"]


def test_manual_and_back(admin, nm):
    assert admin.address_set("wifi", **GOOD)["message"] == "The address is 192.0.2.50 now"
    assert {k: nm["profile"][k] for k in OLD} == {"ipv4.method": "manual", "ipv4.addresses": "192.0.2.50/24", "ipv4.gateway": "192.0.2.1", "ipv4.dns": "192.0.2.1"}
    assert admin.connections()["wifi"]["manual"] is True
    admin.address_set("wifi", False)
    assert {k: nm["profile"][k] for k in OLD} == OLD


def test_a_router_that_does_not_answer_brings_the_old_settings_back(admin, nm):
    nm["router"] = False
    with pytest.raises(admin.Problem, match="old settings are back"):
        admin.address_set("wifi", **GOOD)
    assert {k: nm["profile"][k] for k in OLD} == OLD
    assert nm["ups"] == 2


@pytest.mark.parametrize("wrong", [
    {"manual": "yes"}, {"ip": "192.0.2.300"}, {"ip": None}, {"ip": "192.0.2.255"}, {"ip": "192.0.2.0"}, {"ip": "127.0.0.1"},
    {"mask": "192.0.2.1"}, {"mask": "24"}, {"mask": "0.0.0.0"}, {"mask": "255.255.255.255"},
    {"router": "127.0.0.1"}, {"router": "192.0.2.50"}, {"dns": "a; reboot"}, {"dns": ""}])
def test_wrong_entries_change_nothing(admin, nm, wrong):
    with pytest.raises(admin.Problem):
        admin.address_set("wifi", **{**GOOD, **wrong})
    assert nm["profile"] == OLD
    assert nm["ups"] == 0


def test_only_the_cable_or_the_wifi(admin, nm):
    for kind in (None, "eth0", "vpn"):
        with pytest.raises(admin.Problem, match="Bad request"):
            admin.address_set(kind, **GOOD)
    assert nm["profile"] == OLD
