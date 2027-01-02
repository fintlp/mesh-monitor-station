import contextlib
import fcntl
import json
import random
import shutil
import socket
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(not shutil.which("ssh-keygen"), reason="needs ssh-keygen")


@pytest.fixture
def listening(admin, monkeypatch):
    # Below the ports that systems hand out themselves: bind_listen needs one that is free on every address.
    for port in random.sample(range(20000, 30000), 20):
        with contextlib.suppress(OSError), socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
            break
    monkeypatch.setattr(admin, "BIND_PORT", port)
    code = admin.bind_start()["code"]
    thread = threading.Thread(target=admin.bind_listen, daemon=True)
    thread.start()
    for _ in range(100):
        with contextlib.suppress(ConnectionRefusedError), socket.create_connection(("127.0.0.1", port), timeout=5):
            break
        time.sleep(0.05)
    yield code, port, thread


def test_both_sides_get_the_right_keys(admin, gateway, listening):
    code, port, thread = listening
    gateway.bind("127.0.0.1", code.lower().replace("-", " "), "My gateway!", port)
    thread.join(5)
    assert not thread.is_alive()
    key = " ".join((gateway.HOME / "key.pub").read_text().split()[:2])
    assert (admin.ETC / "authorized_keys").read_text() == f"restrict {key}\n"
    assert (gateway.HOME / "known_hosts").read_text() == "mesh-station ssh-ed25519 " + "H" * 68 + "\n"
    assert (gateway.HOME / "key").stat().st_mode & 0o077 == 0
    state = admin.bind_state()
    assert state["bound"]["name"] == "My gateway"
    assert state["waitingS"] == 0


def test_a_busy_station_keeps_the_code(admin, gateway, listening, monkeypatch):
    """Somebody is changing the settings at this moment. That is no wrong code, so it does not count, and the same code works afterwards."""
    code, port, thread = listening
    monkeypatch.setattr(admin, "CHANGE_S", 0)
    with open(admin.STATE / "settings.lock", "a") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        for _ in range(4):
            with pytest.raises(SystemExit, match="refused the code"):
                gateway.bind("127.0.0.1", code, "x", port)
        assert not (admin.ETC / "authorized_keys").exists() and thread.is_alive()
    gateway.bind("127.0.0.1", code, "x", port)
    thread.join(5)
    assert (admin.ETC / "authorized_keys").exists() and admin.bind_state()["bound"]["name"] == "x"


def test_three_wrong_codes_end_it(admin, gateway, listening):
    code, port, thread = listening
    socket.create_connection(("127.0.0.1", port)).close()  # a port scan does not count
    for _ in range(3):
        with pytest.raises(SystemExit, match="refused the code"):
            gateway.bind("127.0.0.1", "AAAA-AAAA-AAAA", "x", port)
    thread.join(5)
    with pytest.raises(SystemExit, match="does not answer"):
        gateway.bind("127.0.0.1", code, "x", port)
    assert not (admin.ETC / "authorized_keys").exists()
    assert not (gateway.HOME / "config.json").exists()


@pytest.mark.parametrize("before, kept", [("H", True), ("X", False)])
def test_another_station_starts_with_everything_off(gateway, listening, before, kept, capsys):
    code, port, _ = listening
    gateway.write_private(gateway.HOME / "known_hosts", "mesh-station ssh-ed25519 " + before * 68 + "\n")
    for name in (*gateway.PERMISSIONS, "meshcore-off"):
        gateway.write_private(gateway.HOME / name, "{}")
    gateway.bind("127.0.0.1", code, "x", port)
    assert [(gateway.HOME / name).exists() for name in gateway.PERMISSIONS] == [kept] * len(gateway.PERMISSIONS)
    assert (gateway.HOME / "meshcore-off").exists()  # leaving out is no permission, so it stays
    assert ("another station" in capsys.readouterr().out) is not kept


def test_a_false_station_is_noticed(gateway):
    with socket.create_server(("127.0.0.1", 0)) as server:
        def pretend():
            peer, _ = server.accept()
            peer.makefile("rb").readline()
            peer.sendall(json.dumps({"hostKey": "ssh-ed25519 " + "E" * 68, "proof": "0" * 64}).encode() + b"\n")
            peer.close()

        threading.Thread(target=pretend, daemon=True).start()
        with pytest.raises(SystemExit, match="Nothing was saved"):
            gateway.bind("127.0.0.1", "K7QM-2XPA-9RTD", "x", server.getsockname()[1])
    assert not (gateway.HOME / "known_hosts").exists()


@pytest.mark.parametrize("change", [{"key": 'ssh-ed25519 AAAA\ncommand="sh"'}, {"key": None}, {"nonce": 5}, {"proof": "é"}, {"name": "other"}])
def test_changed_requests_are_refused(admin, change):
    key = "ssh-ed25519 " + "A" * 68
    good = {"key": key, "nonce": "n", "name": "g", "proof": admin.bind_proof("CODE", "gateway", key, "n", "g")}
    assert admin.bind_answer(json.dumps({**good, **change}), "CODE") is None
    assert not (admin.ETC / "authorized_keys").exists()
    assert admin.bind_answer(json.dumps(good), "CODE")
    assert admin.bind_answer(b"\xff[", "CODE") is None


def test_codes_are_long_and_easy_to_read(admin):
    codes = {admin.new_code() for _ in range(200)}
    assert len(codes) == 200
    assert not set("".join(codes)) & set("01ILO")
