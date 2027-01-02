"""One writer for all programs of the station: a file is written whole, or the one from before stays and nothing else is left."""
import contextlib
import functools
import os
import resource
import shutil
import stat

import pytest
from conftest import ROOT, load

FITS = 4096


@pytest.fixture(params=["admin", "certificate", "direct", "server"])
def program(request):
    """The way each program of the station writes its files."""
    module = load(f"station/{request.param}.py", f"station_{request.param}_writes")
    if request.param == "server":  # most of what it writes are bytes from the network
        return lambda path, text: module.write(path, text.encode())
    return module.save if request.param == "admin" else module.write


@contextlib.contextmanager
def room_for(size):
    """The system takes only so much of a file and refuses the rest, like a card that gets full in the middle of it."""
    before = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, before[1]))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, before)


@contextlib.contextmanager
def umask(value):
    before = os.umask(value)
    try:
        yield
    finally:
        os.umask(before)


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.parametrize("before", [None, "old"])
def test_a_write_that_fails_halfway(program, tmp_path, monkeypatch, before):
    file, sizes, unlink = tmp_path / "file.json", [], os.unlink
    if before:
        file.write_text(before)
        file.chmod(0o640)

    def watch(path, *more, **named):
        sizes.append(os.stat(path).st_size)
        unlink(path, *more, **named)
    monkeypatch.setattr(os, "unlink", watch)
    with room_for(FITS), pytest.raises(OSError, match="File too large"):
        program(file, "x" * 3 * FITS)
    assert sizes == [FITS]  # it was really halfway
    assert [(p.name, p.read_text(), mode(p)) for p in tmp_path.iterdir()] == ([("file.json", "old", 0o640)] if before else [])
    program(file, "new")  # with room again
    assert [(p.name, p.read_text()) for p in tmp_path.iterdir()] == [("file.json", "new")]


def test_a_write_that_cannot_take_the_place_of_the_old_file(program, tmp_path):
    (tmp_path / "file.json").mkdir()
    with pytest.raises(OSError):
        program(tmp_path / "file.json", "new")
    assert [p.name for p in tmp_path.iterdir()] == ["file.json"] and not list((tmp_path / "file.json").iterdir())


@pytest.mark.parametrize("mask", [0o022, 0o077])
def test_who_may_read_the_files(program, admin, tmp_path, mask):
    """Only the owner, if nothing else is said. What apps.py reads is looked at in test_apps.py."""
    file = tmp_path / "file.json"
    file.write_text("old")
    file.chmod(0o666)
    with umask(mask):
        program(file, "new")
        assert mode(file) == 0o600
        for wanted in (0o644, 0o640):
            admin.save(file, "new", wanted)
            assert mode(file) == wanted


def test_text_and_bytes(tmp_path):
    write = functools.partial(load("station/writer.py", "station_writer").write, mark=".new-")
    write(tmp_path / "a", "Grüße 你好")
    write(tmp_path / "b", "Grüße 你好".encode())
    assert (tmp_path / "a").read_bytes() == (tmp_path / "b").read_bytes() == "Grüße 你好".encode()


def test_saving_goes_on_after_a_change_of_the_version(tmp_path):
    """An update and a way back change the folder behind `current` while admin.py runs, and the other version may have no writer.py."""
    new, old = tmp_path / "new", tmp_path / "old"
    for folder in (new, old):
        folder.mkdir()
        shutil.copy(ROOT / "station/admin.py", folder)
    for name in ("writer", "showing"):
        shutil.copy(ROOT / f"station/{name}.py", new)
    (tmp_path / "current").symlink_to(new)
    admin = load(tmp_path / "current/admin.py", "station_admin_that_stays")
    (tmp_path / "current").unlink()
    (tmp_path / "current").symlink_to(old)
    admin.save(tmp_path / "previous", "v2026.1.1")
    assert (tmp_path / "previous").read_text() == "v2026.1.1"
