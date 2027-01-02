"""A pretend radio at the other end of a USB cable: a network adapter with the name rfusb0 comes up in this computer, and somebody behind it
hands out an address, as the RadioFoundry firmware does. It goes when this program ends. A line for each packet, without the questions for an address."""
import os
import signal
import socket
import struct
import subprocess
import sys

RADIO, GIVES = (socket.inet_aton(one) for one in ("12.0.39.21", "13.0.39.21"))  # privacy-guard: allow

signal.signal(signal.SIGTERM, lambda *_: sys.exit())
os.unshare(os.CLONE_NEWNET)
for words in ("link add end0 type veth peer name rfusb0", "link set end0 up", "link set rfusb0 netns 1"):
    subprocess.run(["ip", *words.split()], check=True)
cable = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3))
cable.bind(("end0", 0))
while True:
    frame, about = cable.recvfrom(2000)
    if about[2] == socket.PACKET_OUTGOING:
        continue
    if frame[12:14] == b"\x08\0" and frame[23] == 17 and frame[34:38] == struct.pack(">HH", 68, 67):
        kind = {1: 2, 3: 5}.get(frame[284] if frame[282] == 53 else 0)
        if kind:
            told = b"\x02\x01\x06\0" + frame[46:50] + bytes(8) + GIVES + RADIO + bytes(4) + frame[70:76] + bytes(202) + b"\x63\x82\x53\x63"
            told += bytes([53, 1, kind, 54, 4]) + RADIO + bytes([51, 4, 0, 0, 2, 88, 1, 4, 255, 0, 0, 0, 3, 4]) + RADIO + b"\xff"
            datagram = struct.pack(">HHHH", 67, 68, 8 + len(told), 0) + told
            head = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(datagram), 0, 0, 64, 17, 0, RADIO, b"\xff" * 4)
            total = sum(struct.unpack(">10H", head))
            total = ~((total & 0xffff) + (total >> 16)) & 0xffff
            cable.send(b"\xff" * 6 + b"\x02\0\0\0\0\x01" + b"\x08\0" + head[:10] + struct.pack(">H", total) + head[12:] + datagram)
    elif frame[12:14] == b"\x08\0":
        print("from", socket.inet_ntoa(frame[26:30]), "to", socket.inet_ntoa(frame[30:34]), flush=True)
    else:
        print("kind", frame[12:14].hex(), flush=True)
