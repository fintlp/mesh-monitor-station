"""Mesh monitor station: makes text from strangers safe to show.

Every script and every emoji stays readable. What only disturbs a line goes away: control signs, signs that turn the
direction of a line around, invisible signs, and piles of accents. The panel shows the result as text, never as HTML.
"""
import math
import unicodedata

MARKS = 4  # on one letter. No living language needs more, and piles of them cover the lines above and below
JOINERS = "\u200c\u200d"  # Persian, Indian languages and emojis like families need them
BLANK = "\u115f\u1160\u2800\u3164\uffa0"  # letters without a picture, good for an empty name
FLAG = "\U0001f3f4"  # flags of regions are this one plus invisible letters
MOST = 4000  # longer than any message on a mesh


def plain(text, limit=32):
    if not isinstance(text, str):
        return ""
    if text.isascii() and text.isprintable():
        return " ".join(text[:MOST].split())[:limit].rstrip()
    kept, marks = [], 0
    for c in unicodedata.normalize("NFC", text[:MOST]):
        kind, last = unicodedata.category(c), kept[-1] if kept else " "
        if c in JOINERS:
            if last != " " and last not in JOINERS:
                kept.append(c)
        elif "\U000e0020" <= c <= "\U000e007f":
            if last == FLAG or "\U000e0020" <= last < "\U000e007f":
                kept.append(c)
        elif kind in ("Mn", "Me"):
            marks += 1
            if marks <= MARKS and last != " ":
                kept.append(c)
        elif kind == "Cf":
            continue
        # An emoji that is newer than this Python has no kind yet.
        elif c not in BLANK and (c.isprintable() or "\U0001f000" <= c <= "\U0001faff"):
            kept.append(c)
            marks = 0 if kind != "Mc" else marks
        elif last != " ":
            kept.append(" ")
    return " ".join("".join(kept).split())[:limit].rstrip(" " + JOINERS)


def tidy(value, limit=400):
    """The same for everything in a JSON document. Numbers that JSON does not know would stop the whole panel, so they count as unknown."""
    if isinstance(value, str):
        return plain(value, limit)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, list):
        return [tidy(v, limit) for v in value]
    if isinstance(value, dict):
        return {plain(k, limit): tidy(v, limit) for k, v in value.items()}
    return value
