"""install.sh as a whole, in a folder that looks like a Raspberry Pi: what is in place when it stops somewhere."""
import base64
import hashlib
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from types import SimpleNamespace

import pytest
from conftest import ROOT, load

# What belongs to the real system. Everything else, such as cp, mv and sha256sum, is the real program.
STUBS = {
    "id": "echo 0", "dpkg": '[ "$1" != --print-architecture ] || echo arm64', "systemctl": '[ "$1" != is-active ]', "sshd": '[ "$1" != -T ] || echo "port 22"',
    "install": 'words=(); while [ $# -gt 0 ]; do case "$1" in -o | -g) shift ;; *) words+=("$1") ;; esac; shift; done; /usr/bin/install "${words[@]}" || { echo "failed: install ${words[*]}" >&2; exit 1; }',
    "python3": """case "$*" in
        "-m venv --clear "*) rm -rf "$4"; mkdir -p "$4/bin" "$4/lib/python3.13/site-packages/pip-1.dist-info"; echo home > "$4/pyvenv.cfg"; echo "x,," > "$4/lib/python3.13/site-packages/pip-1.dist-info/RECORD"
            cp "$(dirname "$0")/pip" "$4/bin/pip" ;;
        *quiet-start*) ;;
        *) exec /usr/bin/env -S PATH="$REAL" python3 "$@" ;;
    esac""",
    # Like the real ones: what is there needs no internet, and what is missing does.
    "pip": 'for list; do :; done; cmp -s "$list" "$0.${list##*/}" || { [ -z "$OFFLINE" ] && cp "$list" "$0.${list##*/}"; }',
    "dpkg-query": 'shift 3; for name; do [ "$name" = "$MISSING" ] || echo installed; done',
    "apt-get": 'if [ -n "$OFFLINE" ]; then case "$*" in *--no-upgrade*) [ -z "$MISSING" ] ;; *) false ;; esac; fi',
    **dict.fromkeys(("sync", "sleep", "ssh-keygen", "useradd", "usermod", "getent", "visudo", "nft", "modprobe", "udevadm", "pkill"), "true"),
}
# Writes each command down, and stops the script before the one with this number, as a power cut would.
WATCH = """set -o functrace
number=0
trap 'number=$((number + 1)); printf "%s\\n" "$BASH_COMMAND" >> "$TRACE"; [ "$number" != "${STOP:-}" ] || kill -KILL $BASHPID $$' DEBUG
"""
OLD, NEW = "2026.1.1", "2026.1.2"


@pytest.fixture(scope="module")
def pi(tmp_path_factory):
    base = tmp_path_factory.mktemp("installer")
    lists, one_at_a_time = load("scripts/make-manifest.py", "make_manifest"), Lock()

    def start(name):
        """A computer with nothing on it, and both versions as a download."""
        top = base / name
        for folder in ("etc/apt/apt.conf.d", "etc/modules-load.d", "etc/pam.d", "etc/sudoers.d", "etc/udev/rules.d", "etc/sysctl.d", "etc/systemd/system", "usr/local/sbin", "var/lib", "opt", "bin"):
            (top / folder).mkdir(parents=True)
        for stub, does in STUBS.items():
            (top / "bin" / stub).write_text(f"#!/bin/bash\n{does}\n")
            (top / "bin" / stub).chmod(0o755)
        for version in (OLD, NEW):
            here = top / version
            (here / "station").mkdir(parents=True)
            shutil.copytree(ROOT / "system", here / "system", ignore=shutil.ignore_patterns("__pycache__"))
            for file in ROOT.glob("requirements-*.txt"):
                (here / file.name).write_text(f"{file.read_text()}# {version}\n")
            (here / "VERSION").write_text(version + "\n")
            (here / "station/server.py").write_text(f"# {version}\n" * 1000)
            (here / "station/radio-install.sh").write_text("")
            for file in (here / "system").iterdir():
                file.write_text(file.read_text() + f"# {version}\n")
            script = (ROOT / "install.sh").read_text().replace("/usr/local/sbin/mesh-station-admin security-check", "true").replace("/usr/lib/systemd/systemd-sysctl", "true")
            script = re.sub(r"(?<![\w.$}])/(etc|opt|var/lib|usr/local|run/sshd)\b", rf"{top}/\1", script)
            (here / "install.sh").write_text(script.replace("set -euo pipefail\n", "set -euo pipefail\n" + WATCH, 1))
            with one_at_a_time:
                lists.ROOT, lists.STATION = here, here / "station"
                (here / "station/setup-files.txt").write_text(lists.setup_files())
                (here / "station/MANIFEST").write_text(lists.manifest())
        return top

    def install(top, version, *words, stop=None, works=True, **more):
        trace = top / "trace"
        trace.unlink(missing_ok=True)
        env = {"PATH": f"{top}/bin:{os.environ['PATH']}", "REAL": os.environ["PATH"], "TRACE": str(trace), "STOP": str(stop or ""), **more}
        done = subprocess.run(["bash", str(top / version / "install.sh"), *words], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        assert stop or (done.returncode == 0) == works, done.stdout + done.stderr
        return trace.read_text().splitlines()

    return SimpleNamespace(start=start, install=install, base=base)


def system_files(top):
    """Everything that the installer puts into the system, with its content and its rights."""
    return {str(p.relative_to(top)): (p.read_bytes(), p.stat().st_mode & 0o777) for folder in ("etc", "usr") for p in (top / folder).rglob("*") if p.is_file() and p.suffix != ".new"}


def copy(pi, top, name):
    """The same computer once more. The places in the scripts have the same length, so the lists are made anew."""
    other = pi.start(name)
    for folder in ("etc", "usr", "opt", "var"):
        shutil.rmtree(other / folder)
        shutil.copytree(top / folder, other / folder, symlinks=True)
    current = other / "opt/mesh-station/current"
    version = os.path.basename(os.readlink(current))
    current.unlink()
    current.symlink_to(other / "opt/mesh-station/releases" / version)
    venv = other / "opt/mesh-station/venv"
    libraries = os.path.basename(os.readlink(venv))
    venv.unlink()
    venv.symlink_to(other / "opt/mesh-station/libraries" / libraries)
    return other


def running(top):
    return os.path.basename(os.readlink(top / "opt/mesh-station/current"))[1:]


def libraries(top):
    """The version whose libraries are in use."""
    return (top / "opt/mesh-station/venv/bin/pip.requirements-direct.txt").read_text().splitlines()[-1][2:]


def test_each_file_is_on_the_card_before_it_takes_its_place(pi):
    top = pi.start("order")
    pi.install(top, OLD)
    trace = [line for line in pi.install(top, NEW) if not line.startswith(("put ", "put_folder "))]
    placed = 0
    for before, line in zip(trace, trace[1:], strict=False):
        if line.startswith("mv -fT"):
            assert before == 'sync "$3.new"'
            placed += 1
        if line.startswith(("ln -sfn", "mv --exchange", 'mv -T "$1" "$2"')):
            assert before in ("sync", '[ ! -e "$2" ]', 'mv -T "$2" "$2.old"'), line
    assert placed > 20
    assert not list(top.rglob("*.new")) and not list(top.rglob("*.old"))
    files = system_files(top)
    assert files["etc/sudoers.d/mesh-station"][1] == 0o440 and files["usr/local/sbin/mesh-station-admin"][1] == 0o755
    assert {mode for name, (_, mode) in files.items() if "sudoers" not in name and "sbin" not in name} == {0o644}
    assert b"22" in files["etc/mesh-station/firewall.nft"][0] and b"SSH_PORTS" not in files["etc/mesh-station/firewall.nft"][0]


def test_no_other_way_into_the_system():
    for script in ("install.sh", "station/radio-install.sh"):
        for line in (ROOT / script).read_text().splitlines():
            if re.match(r" *install -m", line):
                assert ".new" in line, line
            assert not re.search(r'> ("?\$UNITS|"?/(etc|usr|opt))', line), line


def test_a_stop_anywhere_leaves_a_station_that_starts(pi):
    """Each file is the old one or the new one, the program is complete, and the next run brings everything to the new version."""
    first = pi.start("first")
    pi.install(first, OLD)
    old = system_files(first)
    whole = copy(pi, first, "whole")
    trace = pi.install(whole, NEW)
    new = system_files(whole)
    changes = re.compile(r"(mv|rm|ln) ")
    stops = [n for n, line in enumerate(trace, 1) if changes.match(line)]
    assert len(stops) > 30

    def same(files, name):  # without the name of the folder of this test
        return re.sub(re.escape(str(pi.base)).encode() + rb"/[\w-]+", b"", files[name][0])

    def stop(n):
        top = copy(pi, first, f"stop-{n}")
        pi.install(top, NEW, stop=n)
        at = f"before {n}: {trace[n - 1]}"
        current = top / "opt/mesh-station/current"
        now = running(top)
        assert (current / "server.py").read_text() == (top / now / "station/server.py").read_text(), at
        if 'mv -T "$1" "$2"' not in at:  # only where the file system cannot exchange two folders
            assert libraries(top) in (now, NEW), at
        files = system_files(top)
        for name in old:
            if name == "etc/mesh-station/setup-files.txt" and name not in files:
                continue  # no mark: the station offers the version once more
            if name == "etc/mesh-station/installed" or name == "etc/mesh-station/setup-files.txt":
                assert files[name][0], at  # the checksums in them belong to the folder of this test
                continue
            assert same(files, name) in (same(old, name), same(new, name)), f"{name} {at}"
        if now == NEW:
            assert (top / "opt/mesh-station/came-from").read_text() == f"v{OLD}\n", at
        pi.install(top, NEW)
        after = system_files(top)
        assert all(same(after, name) == same(new, name) for name in new if name.rpartition("/")[2] not in ("installed", "setup-files.txt")), at
        assert (top / "etc/mesh-station/setup-files.txt").read_bytes() == (top / NEW / "station/setup-files.txt").read_bytes(), at
        assert (top / "opt/mesh-station/came-from").read_text() == f"v{OLD}\n", at
        shutil.rmtree(top)

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        list(pool.map(stop, stops))


def test_the_version_that_runs_is_never_gone(pi):
    """The same version once more, as in a repair."""
    first = pi.start("again")
    pi.install(first, NEW)
    trace = pi.install(copy(pi, first, "again-whole"), NEW)
    start = next(n for n, line in enumerate(trace, 1) if line.startswith("put_folder"))
    for n in range(start, next(n for n, line in enumerate(trace, 1) if line.startswith("say \"Setting up the serv"))):
        if not re.match("(mv|rm|ln) ", trace[n - 1]) or 'mv -T "$1" "$2"' in trace[n - 1]:
            continue  # only where the file system cannot exchange two folders. tests/pi looks at the usual way
        top = copy(pi, first, f"again-{n}")
        pi.install(top, NEW, stop=n)
        assert (top / "opt/mesh-station/current/server.py").is_file(), f"before {n}: {trace[n - 1]}"


def test_libraries_that_are_not_whole_are_noticed(tmp_path):
    script = re.search(r"^whole\(\) \{\n.*?^\}$", (ROOT / "install.sh").read_text(), re.M | re.S)[0].replace("$LIBRARIES", str(tmp_path))
    place = tmp_path / "lib/python3.13/site-packages"
    (place / "pip-1.dist-info").mkdir(parents=True)
    (tmp_path / "pyvenv.cfg").write_text("home = /usr/bin\n")
    (place / "a.py").write_text("a = 1\n")
    value = base64.urlsafe_b64encode(hashlib.sha256(b"a = 1\n").digest()).decode().rstrip("=")
    record = place / "pip-1.dist-info/RECORD"
    record.write_text(f"a.py,sha256={value},6\n__pycache__/a.pyc,,\npip-1.dist-info/RECORD,,\n")

    def whole():
        return subprocess.run(["bash", "-c", f"{script}\nwhole"], capture_output=True).returncode == 0

    assert whole()
    for file in (place / "a.py", record, tmp_path / "pyvenv.cfg"):
        text = file.read_text()
        file.write_text("")
        assert not whole(), file
        file.unlink()
        assert not whole(), file
        file.write_text(text)
        assert whole()


def test_the_way_back_without_the_internet(pi):
    top = pi.start("offline")
    pi.install(top, OLD)
    old = system_files(top)
    pi.install(top, NEW)
    assert libraries(top) == NEW
    pi.install(top, OLD, "--update", OFFLINE="yes")
    assert running(top) == libraries(top) == OLD
    assert system_files(top) == old


@pytest.mark.parametrize("missing", ["", "chromium"])
def test_an_update_without_the_internet_changes_nothing(pi, missing):
    top = pi.start(f"no-update{missing}")
    pi.install(top, OLD)
    old = system_files(top)
    pi.install(top, NEW, "--update", works=False, OFFLINE="yes", MISSING=missing)
    assert running(top) == libraries(top) == OLD
    assert system_files(top) == old  # the mark, too
    pi.install(top, NEW, "--update", MISSING=missing)
    assert running(top) == libraries(top) == NEW


def test_only_the_libraries_that_a_version_here_needs(pi):
    top = pi.start("libraries")
    pi.install(top, OLD)
    folder = top / "opt/mesh-station"
    (folder / "venv").unlink()
    for name in ("venv", "venv.new"):  # a folder, as until 2026.12.11, and one that a run left behind
        (folder / name).mkdir()
        (folder / name / "a").write_text("a")
    pi.install(top, NEW)
    assert (folder / "venv").is_symlink() and libraries(top) == NEW
    assert not list(folder.glob("venv.*")) and len(list((folder / "libraries").iterdir())) == 2
    shutil.rmtree(folder / f"setup/v{OLD}")  # as admin.py does with versions that are no way back
    pi.install(top, NEW)
    assert len(list((folder / "libraries").iterdir())) == 1 and libraries(top) == NEW


def test_a_stop_while_a_failed_update_is_undone(pi, monkeypatch):
    """The version that failed is no way back."""
    top = pi.start("undo")
    pi.install(top, OLD)
    pi.install(top, NEW, "--update")  # and then it did not start
    folder = top / "opt/mesh-station"
    (folder / "releases/v2026.1.0").mkdir()
    (folder / "previous").write_text("v2026.1.0")
    assert (folder / "came-from").read_text().strip() == f"v{OLD}"
    trace = pi.install(copy(pi, top, "undo-whole"), OLD, "--update")
    switch = next(n for n, line in enumerate(trace, 1) if line.startswith("ln -sfn"))
    pi.install(top, OLD, "--update", stop=switch + 2)
    admin = load("station/admin.py", "admin_after_a_stop")
    monkeypatch.setattr(admin, "OPT", folder)
    assert running(top) == OLD and admin.earlier() == "v2026.1.0"
