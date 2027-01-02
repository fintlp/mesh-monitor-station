import hashlib
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

if not hasattr(hashlib, "scrypt"):
    # The Python of macOS has no scrypt. Only the station uses it, for its PIN, and the station runs on Linux.
    hashlib.scrypt = lambda password, *, salt, n, r, p: hashlib.pbkdf2_hmac("sha256", password, salt, 1, 64)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def admin(tmp_path, monkeypatch):
    """admin.py with its folders in a temporary place, a PIN of 123456 and no system commands."""
    module = load("station/admin.py", "station_admin")
    for name in ("ETC", "OPT", "STATE", "NM_DIR", "TICKER"):
        folder = tmp_path / name.lower()
        folder.mkdir()
        monkeypatch.setattr(module, name, folder)
    (tmp_path / "view").mkdir()
    monkeypatch.setattr(module, "APPS_VIEW", tmp_path / "view")
    monkeypatch.setattr(module, "DATA", tmp_path / "data.json")
    monkeypatch.setattr(module, "HOST_KEY", tmp_path / "host.pub")
    monkeypatch.setattr(module, "PROGRESS", tmp_path / "progress.json")
    monkeypatch.setattr(module, "SIGNERS", tmp_path / "signers")
    (tmp_path / "host.pub").write_text("ssh-ed25519 " + "H" * 68 + " root@station\n")
    module.commands = []

    def run(*cmd, **_):
        module.commands.append(cmd)
        return ""

    monkeypatch.setattr(module, "run", run)
    module.real_apt = module.apt
    monkeypatch.setattr(module, "apt", lambda *args, **_: module.commands.append(("apt-get", *args)))
    salt = b"0" * 16
    module.save(module.ETC / "pin.json", module.json.dumps({"salt": salt.hex(), "hash": module.pin_hash("123456", salt)}))
    return module


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    module = load("skills/mesh-station-connect/mesh-station.py", "gateway_part")
    monkeypatch.setattr(module, "HOME", tmp_path / "gateway")
    return module


@pytest.fixture
def server():
    return load("station/server.py", "station_server")


@pytest.fixture
def direct():
    return load("station/direct.py", "station_direct")
