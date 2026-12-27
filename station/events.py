"""Mesh monitor station: what happened, for the page of that name. server.py gives it one look at the station every ten seconds.

It keeps events, not numbers: a node that was gone and came back, a WiFi that was gone, low power, heat, a restart, another
version, stations that nobody has heard here before. The list is on the card, so it survives a restart. The names of new
stations are not: they stay in memory, like the list of all stations, and the card has only fingerprints to know them again.
"""
import hashlib
import json
import secrets
import threading

KEEP_S = 30 * 24 * 3600
MOST = 200  # entries. The list is small, so it can be written as a whole
LOST_S = 2 * 60  # a node that restarts is back sooner
AGAIN_S = 10 * 60  # the same thing again within this time is one entry that counts
NEW_S = 24 * 3600  # new stations of a mesh within this time are one entry
LEARN_S = 24 * 3600  # at first every station is new, so for a day the list only learns
FRESH_S = 3600  # a node also knows stations that it has not heard for weeks. They are not new
KNOWN = 3000  # fingerprints per way
SAVE_S = 10 * 60  # what it has only learned does not have to go to the card at once
NAMES = 8


class Events:
    """All times are seconds since 1970. A Raspberry Pi has no battery clock, so until the clock is set they are only
    guesses, marked as such and put right later."""

    def __init__(self, path, write):
        self.path, self.write, self.lock = path, write, threading.Lock()
        self.names, self.waits, self.saved, self.unsaved, self.started = {}, {}, None, False, None
        try:
            self.kept = self.checked(json.loads(path.read_text()))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            self.kept = {"salt": secrets.token_hex(8), "boot": "", "base": None, "version": "", "next": 1, "events": [], "known": {}}

    @staticmethod
    def checked(kept):
        """A damaged file must not stop the display. Then the list starts again."""
        for event in kept["events"]:
            if not all(isinstance(event[key], kind) for key, kind in (("id", int), ("key", str), ("kind", str), ("since", (int, float)), ("until", (int, float, type(None))), ("times", int))):
                raise ValueError("event")
        for one in kept["known"].values():
            if not isinstance(one["since"], (int, float)) or not isinstance(one["seen"], list):
                raise ValueError("known")
        if not all(isinstance(kept[key], str) for key in ("salt", "boot", "version")) or not isinstance(kept["next"], int) or not isinstance(kept["base"], (int, float, type(None))):
            raise ValueError("list")
        return {**kept, "known": {way: {**one, "seen": dict.fromkeys(one["seen"])} for way, one in kept["known"].items()}}

    # ---- one look ----------------------------------------------------------------

    def look(self, seen, wall, up):
        """seen: synced, boot, version, states, meshes and stations, see look_around() in server.py. wall: the clock, up: seconds since the computer has started."""
        with self.lock:
            before = self.stamp()
            now = self.time(seen, wall, up)
            if self.started is None:
                self.started = now
            for key, (bad, text) in seen["states"].items():
                self.state(key, key, bad, text, now)
            for mesh, (since, text) in seen["meshes"].items():
                self.mesh(mesh, since, text, now, up)
            for event in self.kept["events"]:
                if event["kind"] == "lost" and event["until"] is None and event["mesh"] not in seen["meshes"]:
                    event.update(until=now, end="removed")
            for way in [way for way in self.kept["known"] if "-" in way and way.split()[0] not in seen["meshes"]]:
                del self.kept["known"][way]  # one more node was taken away, and the next one with its id is another one
            learned = self.stations(seen["stations"], now)
            if seen["synced"]:
                self.kept["events"] = [e for e in self.kept["events"] if e["until"] is None or e.get("guess") or e["until"] > now - KEEP_S]
            self.kept["events"] = self.kept["events"][-MOST:]
            self.names = {number: names for number, names in self.names.items() if any(e["id"] == number for e in self.kept["events"])}
            if self.stamp() != before or self.saved is None or (learned or self.unsaved) and up - self.saved > SAVE_S:
                self.save(up)
            else:
                self.unsaved = self.unsaved or learned

    def stamp(self):
        return json.dumps([{**self.kept, "known": None}, {way: one["since"] for way, one in self.kept["known"].items()}])

    def save(self, up):
        self.saved, self.unsaved = up, True  # when the card is full, it tries again later
        self.write(self.path, json.dumps({**self.kept, "known": {way: {**one, "seen": list(one["seen"])} for way, one in self.kept["known"].items()}}, ensure_ascii=False).encode())
        self.unsaved = False

    def time(self, seen, wall, up):
        """Now, and what is to do after a start or once the clock is set."""
        kept, started = self.kept, seen["boot"] != self.kept["boot"]
        if started:
            for event in kept["events"]:
                if event.pop("guess", None):
                    event["untimed"] = True  # the clock was never set, and nobody can tell the time any more
                if event["until"] is None:
                    event.update(until=event["since"], end="restart")
            kept["base"] = None if seen["synced"] else wall - up
        if seen["synced"]:
            if kept["base"] is not None:
                late = wall - up - kept["base"]
                for one in [*kept["events"], *kept["known"].values()]:
                    if one.pop("guess", None):
                        one["since"] += late
                        if one.get("until") is not None:
                            one["until"] += late
                if self.started is not None:
                    self.started += late
                kept["base"] = None
            now = wall
        elif kept["base"] is None:  # the clock was right once since the start, so it still runs
            now = wall
        else:
            now = kept["base"] + up
        if started:
            if kept["boot"]:
                self.moment("start", now - up, now)
            kept["boot"] = seen["boot"]
        if seen["version"] and seen["version"] != kept["version"]:
            if kept["version"]:
                self.moment("version", now, now, seen["version"], again=False)
            kept["version"] = seen["version"]
        return now

    # ---- the entries -------------------------------------------------------------

    def last(self, key):
        return next((e for e in reversed(self.kept["events"]) if e["key"] == key), None)

    def add(self, key, kind, since, until, **more):
        event = {"id": self.kept["next"], "key": key, "kind": kind, "since": since, "until": until, "times": 1, **more}
        if self.kept["base"] is not None:
            event["guess"] = True
        self.kept["next"] += 1
        self.kept["events"].append(event)
        return event

    def recent(self, key, now, within=AGAIN_S):
        event = self.last(key)
        same = event and event["until"] is not None and not event.get("untimed") and "end" not in event
        return event if same and now - event["until"] < within else None

    def moment(self, kind, at, now, text="", again=True):
        event = self.recent(kind, now) if again else None
        if event:
            event.update(until=max(at, event["until"]), times=event["times"] + 1)
        else:
            self.add(kind, kind, at, at, text=text)

    def state(self, key, kind, bad, text, now, since=None, **more):
        """Something that begins and ends. bad is None while nobody can tell."""
        event = self.last(key)
        if event and event["until"] is not None:
            event = None
        if bad and not event:
            event = self.recent(key, now)
            if event:
                event.update(until=None, times=event["times"] + 1, text=text)
            else:
                self.add(key, kind, now if since is None else since, None, text=text, **more)
        elif bad is False and event:
            event["until"] = now

    def mesh(self, mesh, since, text, now, up):
        """Only a node that is gone for a while is lost. since: when its last numbers came, if that is known."""
        key = f"lost {mesh}"
        if not text:
            self.waits.pop(key, None)
            return self.state(key, "lost", False, "", now)
        first = self.waits.setdefault(key, up)
        if up - first >= LOST_S:
            began = now - (up - first)
            # While the station itself was off, nobody can say that the node was gone.
            self.state(key, "lost", True, text, now, min(began, max(self.started, since)) if since else began, mesh=mesh)

    def stations(self, lists, now):
        """lists: per way the names and the seconds since each was heard. Returns whether a fingerprint is new.
        A station that another node of the same mesh knows is not new, only for this node."""
        learned = False
        mesh = lambda way: way.split()[0].split("-")[0]  # noqa: E731
        for way, rows in lists.items():
            known = self.kept["known"].get(way)
            if known is None:
                known = self.kept["known"][way] = {"since": now, "seen": {}, **({"guess": True} if self.kept["base"] is not None else {})}
            fresh = []
            for name, age in reversed(rows):  # the last ones heard come first, and shall be the last ones to be forgotten
                mark = hashlib.sha256(f"{self.kept['salt']} {name}".encode()).hexdigest()[:12]
                if mark not in known["seen"]:
                    learned = True
                    others = (one["seen"] for other, one in self.kept["known"].items() if other != way and mesh(other) == mesh(way))
                    if now - known["since"] >= LEARN_S and age is not None and age < FRESH_S and not any(mark in seen for seen in others):
                        fresh.append(name)
                known["seen"].pop(mark, None)
                known["seen"][mark] = None
            for mark in list(known["seen"])[:-KNOWN]:
                del known["seen"][mark]
            if fresh:
                self.fresh(way, fresh, now)
        return learned

    def fresh(self, way, names, now):
        key = f"new {way}"
        event = self.last(key)
        if event and not event.get("untimed") and now - event["since"] < NEW_S:
            event.update(until=now, times=event["times"] + len(names))
        else:
            event = self.add(key, "new", now, now, mesh=way.split()[0], way=way)
            event["times"] = len(names)
        self.names[event["id"]] = [*reversed(names), *self.names.get(event["id"], [])][:NAMES]

    # ---- for the display ---------------------------------------------------------

    def view(self, ways):
        """Newest first. ways: the lists of stations that the display may show. The others leave nothing behind here."""
        with self.lock:
            found = []
            for event in self.kept["events"]:
                if event["kind"] == "new" and event["way"] not in ways:
                    continue
                timed = not event.get("guess") and not event.get("untimed")
                found.append({"id": event["id"], "kind": event["kind"], "mesh": event.get("mesh"), "text": event.get("text", ""), "times": event["times"], "end": event.get("end"),
                              "open": event["until"] is None, "since": event["since"] if timed else None, "until": event["until"] if timed else None,
                              "names": self.names.get(event["id"], [])})
            order = {event["id"]: event["since"] if event["until"] is None else event["until"] for event in self.kept["events"]}
            return sorted(found, key=lambda e: (order[e["id"]], e["id"]), reverse=True)
