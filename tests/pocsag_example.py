"""Makes the sound of a page, as a receiver gives it out: POCSAG with 1200 baud (ITU-R M.584)."""
import struct

RATE = 22050
SYNC, IDLE = 0x7CD215D8, 0x7A89C197


def word(data):
    """21 bits, their check bits, and one bit for an even number of ones."""
    rest = data << 10
    for i in range(30, 9, -1):
        if rest >> i & 1:
            rest ^= 0x769 << (i - 10)
    whole = (data << 10 | rest) << 1
    return whole | bin(whole).count("1") & 1


def bits(number, text):
    stream = "".join(f"{ord(sign):07b}"[::-1] for sign in text + "\x04")
    stream += "0" * (-len(stream) % 20)
    words = [IDLE] * (number % 8 * 2) + [word(number >> 3 << 2 | 3)] + [word(1 << 20 | int(stream[i:i + 20], 2)) for i in range(0, len(stream), 20)] + [IDLE]
    words += [IDLE] * (-len(words) % 16)
    return "10" * 288 + "".join(f"{SYNC:032b}" + "".join(f"{one:032b}" for one in words[i:i + 16]) for i in range(0, len(words), 16))


def sound(number, text, width=RATE, beside=0):
    """`beside` is how many Hz the station is beside the middle. A receiver that hears a wider part gives a quieter sound."""
    sent = bits(number, text)
    level, middle = (round(16384 * hertz / (width / 2)) for hertz in (4500, beside))
    samples = [middle + (-level if sent[i * 1200 // RATE] == "1" else level) for i in range(len(sent) * RATE // 1200)]
    return struct.pack(f"<{len(samples)}h", *samples)


def noise(dice, blocks, loud=9000):
    return struct.pack(f"<{blocks * 2205}h", *(round(dice.uniform(-loud, loud) * 1.5) for _ in range(blocks * 2205)))
