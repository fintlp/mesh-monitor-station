#!/usr/bin/env python3
"""Writes station/MANIFEST: the files of an update with their checksums. Run it after every change in station/."""
import hashlib
from pathlib import Path

STATION = Path(__file__).resolve().parent.parent / "station"


def manifest():
    files = sorted(p for p in STATION.iterdir() if p.is_file() and p.name != "MANIFEST")
    return "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()} {p.name}\n" for p in files)


if __name__ == "__main__":
    (STATION / "MANIFEST").write_text(manifest())
