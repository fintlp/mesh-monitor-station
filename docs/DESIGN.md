# How the display should look and feel

The rules behind the screens. A new screen follows them, and a pull request that changes a screen comes with a picture.

## The idea

The station stands on a shelf. You look at it from two metres away and want to know one thing: is everything fine? Only then do you come closer, and only then do you touch it.

1. **One glance.** The light at the top answers "is everything fine?" without reading.
2. **One look.** The overview shows the few numbers that matter, large.
3. **From across the room.** The page MESSAGES has one large text, and what is new keeps its mark until somebody taps.
4. **One tap.** A card on the overview opens its mesh. Details, history and settings are one tap away, never in the way.

## Colour

| Colour | Meaning |
| --- | --- |
| Turquoise | fine, chosen, or the main action |
| Amber | needs your attention, or do not interrupt |
| Red | no data at all |
| Grey | explanation, or not set up |

Colour never stands alone. A word is always next to it, because not everybody sees the difference. The background stays dark, so that the display does not light up a room at night.

## Type

- **Inter** for titles and sentences.
- **JetBrains Mono** for numbers and short labels, so that digits do not jump when they change.
- Sentences are at least 15 pixels high on the 800 x 480 display, labels 14.

## Touch

- Everything you can tap on a settings page is at least 40 pixels high, the usual line 56 pixels. The whole line reacts, not only its symbol.
- **On or off is a switch.** The line says what is switched, for example "Install automatically". No text explains what a tap would do.
- **A choice of a few** is a row of buttons, with the chosen one in turquoise.
- **An action** is a line that says what happens: "Update to 2026.12.3", not "OK".
- Anything that restarts, installs or overwrites asks once, in a full sentence, with CANCEL and YES.
- BACK is always at the top right.

## Waiting

- Longer than a few seconds: say which step runs. If the length is known, show a bar.
- Say what must not happen meanwhile: "LEAVE THE POWER ON".
- The result of something you started stays until you tap OK. The result of a job in the night stays only if it failed.

## Words

- The name is **Mesh Monitor Station**, or "the station" in a sentence. No abbreviation: MMS already means other things.
- Short, whole sentences in plain English. No abbreviations that only experts know, except the names of the radio values.
- An error says what happened and what to do next.
- "–" stands for "the node does not tell". Never show a guess or a zero instead.
- Old data is marked as old.

## Privacy and safety

- Everybody in the room can read the display. Passwords and keys are never shown without the PIN. Distance and direction of stations are shown only after somebody has switched on the map with the PIN, and coordinates never. A street map or a satellite picture shows where the station is, so it comes only after the owner has asked for it at the gateway. Messages are shown only from channels that somebody has switched on with the PIN, and direct messages never.
- Text from the mesh comes from strangers. It is shown as plain text and cut to a safe length. Every language and emoji stays readable, but control signs, signs that turn the direction and piles of accents are removed (`station/plain.py`). In the panel, put such text through `said()`, so that Arabic or Hebrew does not mix up the words around it.
- After two minutes without a touch, the display goes back to the overview and the settings are locked.

## Sizes

Screens are designed for 800 x 480 and must also work upright. Nothing runs over the edge, and a page scrolls only inside its list. Animation is short, has a purpose and can be switched off.
