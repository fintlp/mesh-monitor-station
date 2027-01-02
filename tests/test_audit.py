import hashlib
import json
import os
import re
import shutil
import subprocess
import time

import pytest
from conftest import ROOT, load

SSHD = "port 22\npasswordauthentication no\nkbdinteractiveauthentication no\npermitrootlogin no\n"
FIREWALL = """table inet mesh_station {
	chain input {
		type filter hook input priority filter; policy drop;
		tcp dport { 22, 8138 } accept
		ip saddr { 192.168.1.10 } tcp dport 8139 accept
		tcp dport 8139 reject with tcp reset
	}
}
"""
LISTEN = """udp   UNCONN 0 0 0.0.0.0:5353 0.0.0.0:* users:(("avahi-daemon",pid=1,fd=1))
udp   UNCONN 0 0 0.0.0.0:41234 0.0.0.0:* users:(("avahi-daemon",pid=1,fd=2))
tcp   LISTEN 0 5 127.0.0.1:8137 0.0.0.0:* users:(("python3",pid=2,fd=3))
tcp   LISTEN 0 5 [::1]:9000 [::]:* users:(("x",pid=2,fd=4))
tcp   LISTEN 0 128 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=3,fd=3))
tcp   LISTEN 0 128 [::]:22 [::]:* users:(("sshd",pid=3,fd=4))
"""


@pytest.fixture
def computer(tmp_path, monkeypatch):
    """A made-up station where everything is fine. The tests break one thing at a time."""
    audit = load("station/audit.py", "station_audit")
    here = tmp_path / "opt"
    here.mkdir()
    (here / "server.py").write_text("x")
    (here / "MANIFEST").write_text(f"{hashlib.sha256(b'x').hexdigest()} server.py\n")
    files = {
        "etc/shadow": "root:*:1::::::\nme:$y$abc:1::::::\n", "etc/sudoers": "root ALL=(ALL:ALL) ALL\n# x NOPASSWD: ALL\n", "etc/sudoers.d/mesh-station": "a ALL=(root) NOPASSWD: b\n",
        "proc/stat": f"cpu 1\nbtime {int(time.time()) + 60}\n", "proc/12/comm": "bash\n", "var/lib/dpkg/status": "", "var/lib/apt/periodic/update-stamp": "",
        "etc/mesh-station/pin.json": "{}", "etc/mesh-station/installed": "",
        "etc/NetworkManager/system-connections/home.nmconnection": "psk=x",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o600)
    answers = {
        "sshd": SSHD, "nft": FIREWALL, "ss": LISTEN, "apt-get": "Reading\nInst tool [1] (2 Debian:13/stable [arm64])\n",
        "systemctl is-enabled mesh-station-firewall.service": "enabled\n", "systemctl is-enabled mesh-station-update.timer": "enabled\n",
    }

    def run(*cmd):
        text = answers.get(" ".join(cmd), answers.get(cmd[0], ""))
        return (0 if text is not None else 1), text or ""

    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "HERE", here)
    monkeypatch.setattr(audit, "run", run)
    monkeypatch.setattr(audit, "only_root_writes", lambda path: not path.stat().st_mode & 0o022)
    audit.answers = answers
    audit.root = tmp_path
    return audit


def state(audit, title):
    return next(c for c in audit.audit() if c["title"] == title)


def test_a_good_station_has_nothing_to_fix(computer):
    assert {c["title"]: c["text"] for c in computer.audit() if c["state"] != "ok"} == {}


@pytest.mark.parametrize(("title", "command", "answer", "want", "text"), [
    ("Password login", "sshd", SSHD.replace("passwordauthentication no", "passwordauthentication yes"), "bad", "accepts a password"),
    ("Password login", "sshd", SSHD.replace("kbdinteractiveauthentication no", "kbdinteractiveauthentication yes"), "bad", "accepts a password"),
    ("Root login", "sshd", SSHD.replace("permitrootlogin no", "permitrootlogin without-password"), "bad", "root"),
    ("Firewall", "nft", None, "bad", "off"),
    ("Firewall", "nft", FIREWALL.replace("policy drop", "policy accept"), "bad", "off"),
    ("Firewall", "nft", FIREWALL.replace("22, 8138", "22, 80, 8138"), "bad", "does not match"),
    ("Firewall", "sshd", SSHD.replace("port 22", "port 2222"), "bad", "does not match"),
    ("Firewall", "systemctl is-enabled mesh-station-firewall.service", "disabled\n", "bad", "next restart"),
    ("Open ports", "ss", LISTEN + 'tcp LISTEN 0 5 *:80 *:* users:(("nginx",pid=9,fd=1))\n', "ok", "blocks: nginx (tcp 80)"),
    ("Unused services", "systemctl is-active bluetooth.service", "active\n", "bad", "Bluetooth"),
    ("Security updates", "apt-get", "Inst openssl [1] (2 Debian-Security:13/stable-security [arm64])\n", "bad", "1 security"),
    ("Weekly update", "systemctl is-enabled mesh-station-update.timer", "disabled\n", "tip", "off"),
    ("Security updates", "apt-get", None, "tip", "Could not be checked"),
])
def test_a_weak_setting_is_found(computer, title, command, answer, want, text):
    computer.answers[command] = answer
    found = state(computer, title)
    assert found["state"] == want
    assert text in found["text"]


def test_an_open_port_counts_without_the_firewall(computer):
    computer.answers.update(nft=None, ss=LISTEN + 'tcp LISTEN 0 5 *:80 *:* users:(("nginx",pid=9,fd=1))\n')
    assert state(computer, "Open ports")["state"] == "bad"


@pytest.mark.parametrize(("title", "file", "text", "want"), [
    ("Accounts", "etc/shadow", "guest::1::::::\n", "bad"),
    ("Root rights", "etc/sudoers.d/010_me", "me ALL=(ALL) NOPASSWD: ALL\n", "tip"),
    ("Unused services", "proc/77/comm", "rpi-connectd\n", "bad"),
    ("Restart", "proc/stat", "btime 1000\n", "tip"),
    ("Station files", "opt/server.py", "changed", "bad"),
    ("Station files", "opt/extra.py", "new", "bad"),
    ("Station files", "etc/mesh-station/installed", "0" * 64 + " /etc/sudoers\n", "bad"),
])
def test_a_weak_file_is_found(computer, title, file, text, want):
    path = computer.root / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    assert state(computer, title)["state"] == want


def test_private_files_and_old_updates(computer):
    (computer.root / "etc/NetworkManager/system-connections/home.nmconnection").chmod(0o644)
    assert "home.nmconnection" in state(computer, "Private files")["text"]
    stamp = computer.root / "var/lib/apt/periodic/update-stamp"
    os.utime(stamp, (time.time() - 9 * 86400,) * 2)
    assert "9 days ago" in state(computer, "Security updates")["text"]


def test_the_worst_comes_first(computer):
    computer.answers.update(nft=None, **{"systemctl is-enabled mesh-station-update.timer": ""})
    states = [c["state"] for c in computer.audit()]
    assert states == sorted(states, key=["bad", "tip", "ok"].index)
    assert computer.main() == 1


def test_system_updates_that_wait_for_a_tap_are_a_tip(computer):
    file = computer.root / "etc/mesh-station/auto-updates.json"
    for system, state in (("true", "ok"), ("false", "tip")):
        file.write_text(f'{{"system": {system}}}')
        assert next(c for c in computer.audit() if c["title"] == "Weekly update")["state"] == state


# ---- in the settings

def test_the_check_and_the_switch_need_the_pin(admin):
    for action in ("security-check", "auto-update-set"):
        with pytest.raises(admin.Problem, match="Wrong PIN"):
            admin.request(json.dumps({"action": action, "pin": "000000", "on": True}))
    (admin.STATE / "tries.json").unlink()
    for what in ("system", "station"):
        admin.request(json.dumps({"action": "auto-update-set", "pin": "123456", "what": what, "on": True}))
        assert admin.auto_updates()[what] is True
    admin.request(json.dumps({"action": "auto-update-set", "pin": "123456", "what": "system", "on": False}))
    assert admin.auto_updates() == {"system": False, "station": True}
    assert admin.commands.count(("systemctl", "enable", "--now", "mesh-station-update.timer")) == 3  # the weekly look goes on
    with pytest.raises(admin.Problem, match="Bad request"):
        admin.request(json.dumps({"action": "auto-update-set", "pin": "123456", "what": "system", "on": "yes"}))
    with pytest.raises(admin.Problem, match="Unknown action"):  # only the timer starts it, because it restarts the computer
        admin.request(json.dumps({"action": "auto-update", "pin": "123456"}))


@pytest.mark.parametrize("needed", [True, False])
def test_the_weekly_update_restarts_only_when_needed(admin, monkeypatch, needed):
    audit = load("station/audit.py", "station_audit")
    monkeypatch.setattr(audit, "restart_needed", lambda: needed)
    monkeypatch.setattr(admin, "audit", lambda: audit)
    monkeypatch.setattr(admin, "station_check", lambda: None)
    admin.save(admin.ETC / "auto-updates.json", '{"system": true}')
    assert admin.run_job("auto-update") == 0
    assert (("systemctl", "--no-block", "reboot") in admin.commands) is needed
    admin.commands.clear()
    admin.run_job("system-update")
    assert ("systemctl", "--no-block", "reboot") not in admin.commands


@pytest.mark.parametrize("system", [True, False])
@pytest.mark.parametrize("station", [True, False])
def test_the_weekly_job_installs_only_what_you_allowed(admin, monkeypatch, system, station):
    called = []
    for name in ("system_update", "system_check", "nightly_update", "station_check"):
        monkeypatch.setattr(admin, name, lambda name=name: called.append(name))
    audit = load("station/audit.py", "station_audit")
    monkeypatch.setattr(audit, "restart_needed", lambda: True)
    monkeypatch.setattr(admin, "audit", lambda: audit)
    admin.save(admin.ETC / "auto-updates.json", json.dumps({"system": system, "station": station}))
    assert admin.run_job("auto-update") == 0
    assert called == ["system_update" if system else "system_check", "nightly_update" if station else "station_check"]
    assert (("systemctl", "--no-block", "reboot") in admin.commands) is system  # a restart only with your permission


def test_the_weekly_job_goes_on_after_a_failure_and_reports_it(admin, monkeypatch):
    def broken():
        raise admin.Problem("no network")

    called = []
    monkeypatch.setattr(admin, "system_check", broken)
    monkeypatch.setattr(admin, "station_check", lambda: called.append(1))
    assert admin.auto_updates() == {"system": False, "station": False}  # the timer is off in this test
    assert admin.run_job("auto-update") == 1
    assert called == [1]
    assert "System: no network" in admin.PROGRESS.read_text()


def test_waiting_system_updates_are_counted(admin, monkeypatch):
    monkeypatch.setattr(admin, "run", lambda *cmd, **_: "Inst a [1] (2 Debian)\nInst b [1] (2 Debian)\nConf a (2 Debian)\n")
    admin.system_check()
    assert json.loads((admin.ETC / "updates-found.json").read_text()) == {"system": 2}


def test_keys_only_refuses_to_lock_you_out(admin, monkeypatch, tmp_path):
    monkeypatch.setattr(admin, "SSHD_DIR", tmp_path / "sshd")
    monkeypatch.setattr(admin.pwd, "getpwnam", lambda _: type("User", (), {"pw_dir": str(tmp_path)}))
    keys = tmp_path / ".ssh/authorized_keys"
    keys.parent.mkdir()
    for text in ("", "# ssh-ed25519 AAAAx\n"):
        keys.write_text(text)
        with pytest.raises(SystemExit, match="lock you out"):
            admin.ssh_keys_only()
    keys.write_text("ssh-ed25519 AAAAx me\n")
    audit = load("station/audit.py", "station_audit")
    monkeypatch.setattr(admin, "audit", lambda: audit)
    monkeypatch.setattr(audit, "check_ssh_password", lambda: ("bad", ""))
    with pytest.raises(SystemExit, match="Nothing was changed"):
        admin.ssh_keys_only()
    assert not (tmp_path / "sshd/00-keys-only.conf").exists()
    monkeypatch.setattr(audit, "check_ssh_password", lambda: ("ok", ""))
    admin.ssh_keys_only()
    assert "PasswordAuthentication no" in (tmp_path / "sshd/00-keys-only.conf").read_text()
    assert admin.commands[-1] == ("systemctl", "reload", "ssh")


# ---- system files

def test_the_firewall_file_is_valid_and_what_the_check_expects(monkeypatch):
    text = (ROOT / "system/firewall.nft").read_text().replace("SSH_PORTS", "22,2222")
    script = "nft -f - && nft list table inet mesh_station"
    if not shutil.which("nft") or subprocess.run(["unshare", "-rn", "nft", "list", "ruleset"], capture_output=True).returncode:
        pytest.skip("needs nft and user namespaces")
    done = subprocess.run(["unshare", "-rn", "sh", "-c", script], input=text, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    audit = load("station/audit.py", "station_audit")
    monkeypatch.setattr(audit, "run", lambda *_: (0, done.stdout))
    assert audit.firewall_ports() == {22, 2222, 8138, 8139}


def test_the_installer_lists_every_system_file_for_the_check():
    script = (ROOT / "install.sh").read_text()
    listed = re.search(r"^sha256sum (.*?)put 644 /dev/stdin /etc/mesh-station/installed", script, re.M | re.S)[1]
    for unit in (ROOT / "system").glob("mesh-station-*"):
        kind = unit.name.removeprefix("mesh-station-").removesuffix(".service")
        assert kind in listed
    for name in ("sudoers.d", "sshd_config.d", "pam.d/mesh-station-kiosk", "pam.d/mesh-station-gateway", "policies/managed", "sysctl.d", "journald.conf.d", "rules.d", "firewall.nft"):
        assert name in listed
