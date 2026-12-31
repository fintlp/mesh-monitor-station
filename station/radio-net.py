"""One radio that is a network adapter on the USB port: the connections to its one address, and nothing else.

radio-link.py has put this adapter into the closed room of the radio program: no other program and no other network is there. In that
room, one address can be reached, and it is the radio itself. What may be said to it is the list ALLOWED of the driver, as on a cable.
"""
import contextlib
import ipaddress
import select
import socket
from pathlib import Path

NAME = "radio0"  # the adapter, as radio-link.py calls it
PORT = 80
MOST = 65536  # bytes of one answer
WAYS = Path("/proc/net/route")


def there():
    """The address of the radio, once it is in this room: the one and only way out of it, as radio-link.py has made it. Else None."""
    with contextlib.suppress(OSError, ValueError, IndexError):
        ways = [line.split() for line in WAYS.read_text().splitlines()[1:]]
        if len(ways) == 1 and ways[0][0] == NAME and ways[0][7] == "FFFFFFFF":
            return str(ipaddress.ip_address(bytes.fromhex(ways[0][1])[::-1]))
    return None


class Wire:
    """At most two connections: a question, which ends with its answer, and one that stays, for the sound."""

    def __init__(self, address, port=PORT):
        self.place, self.lines = (address, port), {}

    def fresh(self):
        for name in list(self.lines):
            self.drop(name)

    def drop(self, name):
        if line := self.lines.pop(name, None):
            line["end"].close()

    def write(self, data):
        """A GET opens a connection of its own. Everything else goes to the one that stays."""
        if not data.startswith(b"GET "):
            if "stream" in self.lines:
                self.lines["stream"]["out"] += data
            return
        name = "stream" if data.startswith(b"GET /ws ") else "answer"
        self.drop(name)
        data = data.replace(b"Host: radio\r\n", b"Host: %s\r\n" % self.place[0].encode(), 1)
        end = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        end.setblocking(False)
        self.lines[name] = {"end": end, "out": bytearray(data), "in": bytearray()}
        with contextlib.suppress(BlockingIOError):
            try:
                end.connect(self.place)
            except BlockingIOError:
                raise
            except OSError:
                pass  # reading it tells

    def read(self, wait):
        """What has come: ("answer", all of it at its end) or ("stream", a piece, and nothing at its end)."""
        ends = {line["end"]: name for name, line in self.lines.items()}
        can_read, can_write, _ = select.select(list(ends), [end for end, name in ends.items() if self.lines[name]["out"]], [], wait)
        found = []
        for end in can_write:
            line = self.lines[ends[end]]
            with contextlib.suppress(OSError):
                del line["out"][:end.send(line["out"])]
        for end in can_read:
            name = ends[end]
            line = self.lines[name]
            try:
                data = end.recv(4096)
            except BlockingIOError:
                continue
            except OSError:
                data = b""
            if name == "stream":
                found.append((name, data))
            line["in"] += data if name == "answer" else b""
            if not data or len(line["in"]) > MOST:
                self.drop(name)
                if name == "answer":
                    found.append((name, bytes(line["in"][:MOST])))
        return found
