import json
import re
import shutil
import subprocess

import pytest
from conftest import ROOT, load


def test_manifest_is_up_to_date(admin):
    text = (ROOT / "station" / "MANIFEST").read_text()
    assert text == load("scripts/make-manifest.py", "make_manifest").manifest(), "run: python3 scripts/make-manifest.py"
    assert all(admin.FILE_NAME.fullmatch(line.split()[1]) for line in text.splitlines())


def test_the_list_of_system_files_is_up_to_date_and_complete(admin):
    text = (ROOT / "station" / "setup-files.txt").read_text()
    assert text == load("scripts/make-manifest.py", "make_manifest").setup_files(), "run: python3 scripts/make-manifest.py"
    names = {line.split()[1] for line in text.splitlines()}
    assert all(admin.SETUP_NAME.fullmatch(name) for name in names)
    installer = (ROOT / "install.sh").read_text()
    used = set(re.findall(r'"\$HERE/((?:system/|requirements-)[a-z.-]+)"', installer))
    assert len(used) > 8 and used <= names


def test_version(admin):
    assert admin.TAG.fullmatch("v" + (ROOT / "VERSION").read_text().strip())


def test_both_sides_compute_the_same_proof(admin, gateway):
    assert admin.bind_proof("ABCD-EFGH-JKMN", "a", "b") == gateway.bind_proof("abcdefghjkmn", "a", "b")


def test_page_uses_no_html_from_data():
    text = (ROOT / "station" / "panel.js").read_text()
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", text)


@pytest.mark.skipif(not shutil.which("sshd") and not shutil.which("/usr/sbin/sshd"), reason="needs sshd")
def test_sshd_accepts_the_settings(tmp_path):
    key = tmp_path / "key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    config = tmp_path / "sshd_config"
    config.write_text(f"HostKey {key}\nInclude {ROOT}/system/sshd.conf\nPasswordAuthentication yes\n")
    sshd = shutil.which("sshd") or "/usr/sbin/sshd"

    def settings(user):
        cmd = [sshd, "-T", "-f", str(config), "-C", f"user={user},host=x,addr=192.0.2.9"]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.lower()

    bound = settings("mesh-station")
    assert "server.py receive" in bound
    assert "disableforwarding yes" in bound
    assert "authenticationmethods publickey" in bound
    assert "server.py" not in settings("someone")


def test_the_station_shows_its_own_licence():
    assert (ROOT / "LICENSE").read_text() == (ROOT / "station" / "licence.txt").read_text()


def test_every_installed_library_is_listed_with_its_licence(server):
    listed = json.loads((ROOT / "station" / "licences.json").read_text())
    pinned = {name for part in ("direct", "flash", "build") for name in re.findall(r"^([\w.-]+)==", (ROOT / f"requirements-{part}.txt").read_text(), re.M)}
    assert sorted(item["name"] for item in listed if "file" not in item and "part" not in item) == sorted(pinned)
    for item in listed:
        assert item["licence"]
        assert "file" not in item or f"/{item['file']}" in server.STATIC
    guide = (ROOT / "docs" / "LICENCES.md").read_text()
    for item in listed:
        if "file" not in item:
            assert f"| {item['name']} | {item['licence']} |" in guide
