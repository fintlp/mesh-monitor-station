#!/usr/bin/env python3
"""Downloads every file of station/firmware.json from the official releases and checks it.

Compares with the checksum that GitHub publishes for the file, too. Run it after a change to
the list; CI does the same. To add a version, look at the checksum on the release page, never
only at a file you downloaded.
"""
import importlib.util
import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

STATION = Path(__file__).resolve().parent.parent / "station"


def published(repo, tag, asset):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "mesh-monitor-station"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", headers=headers)
    with urllib.request.urlopen(request, timeout=60) as answer:
        release = json.load(answer)
    if release["draft"] or release["prerelease"]:
        sys.exit(f"{tag} is not a stable release")
    return next((a["digest"] for a in release["assets"] if a["name"] == asset), None)


def main():
    spec = importlib.util.spec_from_file_location("flash", STATION / "flash.py")
    flash = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(flash)
    with tempfile.TemporaryDirectory() as folder:
        for entry in json.loads((STATION / "firmware.json").read_text()):
            image = flash.fetch(entry, Path(folder))
            if published(flash.REPOS[entry["mesh"]], entry["tag"], entry["asset"]) != f"sha256:{entry['assetSha256']}":
                sys.exit(f"{entry['id']}: GitHub publishes another checksum")
            if entry["version"].encode() not in image:
                sys.exit(f"{entry['id']}: the program does not hold this version")
            print(f"ok {entry['id']} ({len(image)} bytes)")


if __name__ == "__main__":
    main()
