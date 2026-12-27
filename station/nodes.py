"""Mesh monitor station: the nodes that it shows, each with an id that stays the same and a name to change.

The first node of a mesh has the name of the mesh as its id, as in the time when there was only one of each. So its history
and its settings stay. More are called meshtastic-2, meshcore-3 and so on, and stand in a file of their own: an earlier
version of the station does not know this file and still starts with the first ones.
"""
import json
import re

LABELS = {"meshtastic": "Meshtastic", "meshcore": "MeshCore"}
PORTS = {"meshtastic": 4403, "meshcore": 5000}
MORE = "more-sources.json"  # beside sources.json
EACH = 9  # the id ends with one digit
NAME = 16  # signs
READ_HERE = ("direct", "usb")
ID = re.compile(r"(meshtastic|meshcore)(-[2-9])?")


def right(mesh):
    """It becomes a part of the names of files."""
    return isinstance(mesh, str) and bool(ID.fullmatch(mesh))


def kind(mesh):
    return mesh.partition("-")[0]


def first(mesh):
    """Only the first node of a mesh can come through OpenClaw."""
    return mesh in LABELS


def order(mesh):
    """Meshtastic before MeshCore, and each in the order of its numbers. The first one in this order is the first one on the map, too."""
    return list(LABELS).index(kind(mesh)), mesh


def label(mesh, source=None):
    name = (source or {}).get("name")
    return name if isinstance(name, str) and name else " ".join([LABELS[kind(mesh)], *mesh.split("-")[1:]])


def read(file):
    try:
        stored = json.loads(file.read_text())
        return {mesh: source for mesh, source in stored.items() if right(mesh) and isinstance(source, dict)}
    except (OSError, ValueError, AttributeError, RecursionError):
        return {}


def stored(file):
    """What somebody has set, by id. file: sources.json. A first node that is not in it comes through OpenClaw."""
    found = {mesh: source for mesh, source in read(file).items() if first(mesh)}
    found.update({mesh: source for mesh, source in read(file.with_name(MORE)).items() if not first(mesh) and source.get("mode") in READ_HERE})
    return {mesh: found[mesh] for mesh in sorted(found, key=order)}
