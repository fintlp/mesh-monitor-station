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
    sshd = shutil.which("sshd") or "/usr/sbin/sshd"
    ours = (ROOT / "system/sshd.conf").read_text()
    said = subprocess.run([sshd, "-V"], capture_output=True, text=True)
    version = re.search(r"OpenSSH_(\d+)\.(\d+)", said.stderr + said.stdout)
    own_rules = bool(version) and tuple(map(int, version.groups())) >= (9, 9)  # Debian 13 has 10.0. tests/pi logs in there
    if not own_rules:
        ours = re.sub(r"^ +PAMServiceName .*\n", "", ours, flags=re.M)
    (tmp_path / "ours.conf").write_text(ours)
    config.write_text(f"HostKey {key}\nInclude {tmp_path}/ours.conf\nPasswordAuthentication yes\n")

    def settings(user):
        cmd = [sshd, "-T", "-f", str(config), "-C", f"user={user},host=x,addr=192.0.2.9"]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.lower()

    bound = settings("mesh-station")
    assert "server.py receive" in bound
    assert "disableforwarding yes" in bound
    assert "authenticationmethods publickey" in bound
    assert "server.py" not in settings("someone")
    assert ("pamservicename mesh-station-gateway" in bound) == own_rules
    assert "mesh-station-gateway" not in settings("someone")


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


def test_the_feature_list_is_complete_and_its_pointers_work():
    docs = ROOT / "docs"
    text = (docs / "FEATURES.md").read_text()

    def anchors(path):
        titles = re.findall(r"^#+ (.+)$", re.sub(r"^```.*?^```", "", path.read_text(), flags=re.M | re.S), re.M)
        return {re.sub(r"[^\w\s-]", "", title.lower()).replace(" ", "-") for title in titles}

    for target in re.findall(r"\]\(([^)]+)\)", text):
        file, _, anchor = target.partition("#")
        path = docs / (file or "FEATURES.md")
        assert path.exists(), target
        assert not anchor or anchor in anchors(path), target

    rows = [line for line in text.splitlines() if line.startswith("| ") and not line.startswith("| ---")]
    cells = [row.strip("| ").split(" | ")[-1] for row in rows]
    assert len(cells) > 40
    for cell in cells:
        names = re.findall(r"`([^`]+)`", cell)
        assert names or cell in ("-", "Tests"), cell
        assert all((ROOT / "tests" / f"{name}.py").exists() for name in names), cell

    sender = (ROOT / "skills" / "mesh-station-connect" / "mesh-station.py").read_text()
    admin = (ROOT / "station" / "admin.py").read_text()
    commands = re.findall(r'sub\.add_parser\("([^"]+)"', sender) + re.findall(r'args == \["([^"]+)"\]', admin)
    # Called by other programs of the station, not by people.
    inside = {"apps-certificate", "brightness", "auto-update", "bind-listen", "request"}
    assert len(commands) > 12
    assert [name for name in commands if name not in inside and f"`{name}`" not in text] == []


def test_the_three_ways_stay_even():
    """CONTRIBUTING.md: when one way cannot do something, the table says why."""
    table = (ROOT / "docs" / "USING.md").read_text().partition("## Three ways to get the numbers")[2].partition("\n\n**")[0]
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in table.splitlines() if line.startswith("| ")][2:]
    assert len(rows) > 8 and all(len(row) == 4 and all(row) for row in rows)
    for feature, *ways in rows:
        for way in ways:
            assert not re.match(r"no\b|not\b", way) or re.match(r"(no|not yet): \w.{10,}", way), f"{feature}: say why not"
