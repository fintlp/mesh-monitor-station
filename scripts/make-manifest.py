#!/usr/bin/env python3
"""Writes the two file lists of an update, with checksums. Run it after every change in station/, system/ or the installer.

station/setup-files.txt  the installer and everything it puts into the system
station/MANIFEST         the program, and the list above. The release key signs this one, so it covers both
"""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATION = ROOT / "station"


def line(path, name):
    return f"{hashlib.sha256(path.read_bytes()).hexdigest()} {name}\n"


def setup_files():
    files = [ROOT / "install.sh", *ROOT.glob("requirements-*.txt"), *(p for p in (ROOT / "system").iterdir() if p.is_file())]
    return "".join(line(p, p.relative_to(ROOT).as_posix()) for p in sorted(files) if p.name != "requirements-dev.txt")


def manifest():
    files = sorted(p for p in STATION.iterdir() if p.is_file() and p.name != "MANIFEST")
    return "".join(line(p, p.name) for p in files)


if __name__ == "__main__":
    (STATION / "setup-files.txt").write_text(setup_files())
    (STATION / "MANIFEST").write_text(manifest())
