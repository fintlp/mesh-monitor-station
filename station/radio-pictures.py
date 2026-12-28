"""The pictures that the radio has received by SSTV. The radio keeps only the newest one, so the station keeps the last ones.

Each picture is one file with nothing but its points: rows from the top, two bytes a point (RGB565, the low byte first).
What is known about it stands in list.json. Everything here was sent by somebody over the air, so nothing of it is trusted.
"""
import json

WIDTH, HEIGHT = 320, 256
KEPT = 20
GONE = 20  # deleted at the display. The radio may still have it, and it must not come back
LIST = "list.json"
UNIT = "unit.json"  # radio.py keeps in the same folder which radio this is


def sound(one):
    """Is this entry one that this program could have written?"""
    if not isinstance(one, dict) or set(one) != {"id", "key", "mode", "lines", "whole", "frequency", "at"}:
        return False
    numbers = all(type(one[name]) is int and low <= one[name] <= high for name, low, high in (
        ("id", 1, 999_999), ("lines", 1, HEIGHT), ("frequency", 0, 10 ** 11), ("at", 0, 10 ** 11)))
    return numbers and type(one["whole"]) is bool and all(isinstance(one[name], str) and len(one[name]) <= 60 for name in ("key", "mode"))


class Album:
    """The last pictures, newest first, in a folder on the card. Without a folder it keeps nothing."""

    def __init__(self, folder):
        self.folder, self.all, self.gone, self.last, self.unsaved = folder, [], [], 0, False
        try:
            stored = json.loads((folder / LIST).read_text())
            self.all = [one for one in stored["pictures"] if sound(one) and (folder / str(one["id"])).is_file()][:KEPT]
            self.gone = [key for key in stored["gone"] if isinstance(key, str)][-GONE:]
            self.last = max([one["id"] for one in self.all] + [stored["last"] if type(stored["last"]) is int else 0])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass  # the first start, or a file that was cut off
        self.tidy()

    def has(self, key):
        return key in self.gone or any(one["key"] == key for one in self.all)

    def add(self, picture, points, wall):
        """One picture that has been read completely. The radio's clock may be wrong or not set."""
        at = picture["at"] if 0 < picture["at"] <= wall + 60 else int(wall)
        number = self.last % 999_999 + 1
        entry = {**picture, "id": number, "at": at}
        if not self.folder or not sound(entry) or len(points) != entry["lines"] * WIDTH * 2 or self.has(entry["key"]):
            return False
        try:
            new = self.folder / "new"
            new.write_bytes(points)
            new.replace(self.folder / str(number))
        except OSError:
            return False  # a full card. The next look tries again
        self.last, self.all = number, [entry, *self.all][:KEPT]
        self.write()
        return True

    def drop(self, number):
        for one in self.all:
            if one["id"] == number:
                self.gone = [*self.gone, one["key"]][-GONE:]
        self.all = [one for one in self.all if one["id"] != number]
        self.write()

    def write(self):
        try:
            new = self.folder / "new"
            new.write_text(json.dumps({"last": self.last, "pictures": self.all, "gone": self.gone}))
            new.replace(self.folder / LIST)
        except OSError:  # a full card. Without the list, the next start would throw the picture away
            self.unsaved = True
            return
        self.unsaved = False
        self.tidy()

    def again(self):
        """Every few seconds: the list, if the card was full."""
        if self.unsaved:
            self.write()

    def tidy(self):
        """Files without an entry: the oldest pictures, or one that was cut off."""
        known = {LIST, UNIT, *(str(one["id"]) for one in self.all)}
        try:
            for file in self.folder.iterdir() if self.folder else ():
                if file.name not in known:
                    file.unlink()
        except OSError:
            pass

    def view(self):
        return [{name: one[name] for name in ("id", "mode", "lines", "whole", "frequency", "at")} for one in self.all]
