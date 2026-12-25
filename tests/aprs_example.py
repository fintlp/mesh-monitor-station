"""Invented APRS packets, as a radio hands them over in KISS frames. N0CALL is nobody's call, and the places are around a landmark."""

DIRECT = ()


def address(call, last=False, used=False):
    name, _, number = call.partition("-")
    return bytes(ord(c) << 1 for c in name.ljust(6)) + bytes([(0x80 if used else 0) | 0x60 | int(number or 0) << 1 | last])


def packet(source, text, path=DIRECT, to="APZ000"):
    """A star behind a call: this digipeater has passed the packet on."""
    calls = [address(to), address(source, last=not path)]
    calls += [address(call.rstrip("*"), last=i == len(path) - 1, used=call.endswith("*")) for i, call in enumerate(path)]
    return b"".join(calls) + b"\x03\xf0" + (text if isinstance(text, bytes) else text.encode())


def kiss(raw, kind=0):
    return b"\xc0" + bytes([kind]) + raw.replace(b"\xdb", b"\xdb\xdd").replace(b"\xc0", b"\xdb\xdc") + b"\xc0"


HANDHELD = b"`v(!l\x20\x1c[/`\"4T}On the way to the hilltop_\x25"  # Mic-E: the latitude is in the address SQ3PUP

PACKETS = [  # seconds before now, packet
    (52_000, packet("N0CALL-11", "!5205.00N/00010.00EO123/018/A=031200Weather balloon, first flight", ("N0CALL-1*", "WIDE2-1"))),
    (9_400, packet("N0CALL-8", "=5128.50N/00002.10EY180/004Harbour tour")),
    (4_100, packet("N0CALL-1", "}N0CALL-15>APZ000,TCPIP,N0CALL-1*:!5119.00N/00015.00W-Over the internet")),
    (2_900, packet("N0CALL-2", ";CLUB DAY *251200z5134.80N/00012.40Wh Tables and tea from ten", ("N0CALL-1*",))),
    (1_500, packet("N0CALL-12", ">Listening on the repeater", ("N0CALL-1*", "WIDE2-1"))),
    (840, packet("N0CALL-13", "@251330z5136.10N/00001.20W_225/004g009t041r000p000h78b10134Garden", ("N0CALL-1*",))),
    (420, packet("N0CALL-7", HANDHELD, ("N0CALL-1*", "WIDE2-1"), to="UQ3PUP")),
    (130, packet("N0CALL-9", "!5124.20N/00018.60W>088/036Blue van 📡")),
    (20, packet("N0CALL-1", "!5137.40N/00021.00W#PHG5360/Hilltop digipeater")),
]
LOCATOR = "IO91WM"
