"""Packets of APRS as sound, as a radio on FM plays them. For the tests only, nothing here sends anything."""
import math
import random


def total(data):
    value = 0xFFFF
    for byte in data:
        for place in range(8):
            value = value >> 1 ^ (0x8408 if (value ^ byte >> place) & 1 else 0)
    return value ^ 0xFFFF


def address(call, used=False, last=False):
    name, _, number = call.partition("-")
    assert 0 < len(name) <= 6
    return bytes(ord(sign) << 1 for sign in name.ljust(6)) + bytes([0x60 | int(number or 0) << 1 | used << 7 | last])


def packet(line):
    """From the usual way to write one: SENDER>RECEIVER,PATH*:text. A text of bytes stays as it is."""
    head, _, text = line.partition(b":") if isinstance(line, bytes) else line.encode().partition(b":")
    sender, _, rest = head.decode().partition(">")
    to, *path = rest.split(",")
    calls = [to, sender, *path]
    return b"".join(address(call.rstrip("*"), call.endswith("*"), number == len(calls) - 1) for number, call in enumerate(calls)) + b"\x03\xf0" + text


def bits(data, flags=40):
    """With the sum, the zeros put in after five ones, and flags around it."""
    flag, found, ones = [0, 1, 1, 1, 1, 1, 1, 0], [], 0
    for byte in data + total(data).to_bytes(2, "little"):
        for place in range(8):
            bit = byte >> place & 1
            found.append(bit)
            ones = ones + 1 if bit else 0
            if ones == 5:
                found.append(0)
                ones = 0
    return flag * flags + found + flag * 3


def sound(data, rate=8000, loud=8000, high=1.0, speed=1200, noise=0.0, hum=0.0, seed=1, flags=40):
    """`high`: how loud the high tone is beside the low one. `noise`: its effective value, and `hum` a note of 350 Hz, both as a part of the low tone."""
    chance, out, angle, low_tone, at, every = random.Random(seed), [], 0.0, True, chance_start(seed), rate / speed
    for bit in bits(data, flags):
        low_tone = low_tone if bit else not low_tone
        at += every
        while at >= 1:
            at -= 1
            angle += 2 * math.pi * (1200 if low_tone else 2200) / rate
            value = math.sin(angle) * (1 if low_tone else high) + chance.gauss(0, noise) + hum * math.sin(2 * math.pi * 350 * len(out) / rate)
            out.append(max(-32768, min(32767, round(loud * value))))
    return out


def chance_start(seed):
    return random.Random(seed * 7919).random()


def blocks(samples, size=160):
    return [samples[at:at + size] for at in range(0, len(samples) - size + 1, size)]
