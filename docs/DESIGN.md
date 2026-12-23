# How the display should look and feel

The rules behind the screens. A new screen follows them, and a pull request that changes a screen comes with a picture.

## The idea

The station stands on a shelf. You look at it from two metres away and want to know one thing: is everything fine? Only then do you come closer, and only then do you touch it.

1. **One glance.** The light at the top answers "is everything fine?" without reading. It names the cause and not what follows from it: NO WIFI, not two dead links.
2. **One look.** The overview shows the few numbers that matter, large.
3. **From across the room.** The page MESSAGES has one large text, and what is new keeps its mark until somebody taps.
4. **One tap.** A card on the overview opens its mesh. Details, history and settings are one tap away, never in the way.

## Finding your way

Three questions, and each has one place on the display:

| Question | Place |
| --- | --- |
| Where am I? | The bar at the bottom. The page you are on, or the one above it, is turquoise. |
| What do I see? | The top of the page: its title, or the mesh that is chosen. |
| How do I get on? | Tap a card or a line to go deeper, BACK to go up, the bar to go anywhere. |

- **A page in the bar answers one question.** Is everything fine? OVERVIEW. What was said? MESSAGES. Who is around me? MAP. What went wrong? WARNINGS. At most these four and the cog. FLASH, or the page of an add-on, may join them while there is something to do. Then look at the bar upright, too.
- **The bar never names a network.** Meshtastic and MeshCore are two sources of the same answers, not two places.
- **Both meshes together where it is possible,** as on the overview, in the messages and in the warnings. A switch MESHTASTIC and MESHCORE is only on pages that can show one at a time: the map and the pages of a mesh. It is at the top left, and both share the choice.
- **A switch never hides a message or a warning.** The light at the top, MESSAGES and WARNINGS always speak for both meshes.
- **Nothing to choose, nothing to see.** With one mesh there is no switch. A page without content is not in the bar.
- **After two minutes without a touch** the display is as it was at first: the first page, both meshes, the settings locked.

What the display can show, and the way to it:

```
OVERVIEW                both meshes side by side, or one with more numbers
  a card                the pages of this mesh, with the switch to the other one and BACK
    LIVE                numbers, and the messages of this mesh or the latest stations
    RADIO               noise and stations heard, 24 hours or 30 days
    TRAFFIC             packets, for a node that the station reads itself
    STATIONS            the stations heard last
    NODE                the node itself, if it is read by the station
  the line below        the page MESSAGES, or a warning in words
MESSAGES                the newest one large, both meshes or one channel, READ
MAP                     one mesh at a time: 1 H, 24 H, 7 D, zoom, ALL or NEAR, RINGS, MAP or SAT
  a station             distance, direction, when and how it was heard
WARNINGS                open and past ones of both meshes
the cog                 settings with the PIN, HELP without it
```

### The notice board

The first page is OVERVIEW, MESSAGES or MAP. When MESSAGES or MAP has nothing to show, it is OVERVIEW.

With MESSAGES as the first page, the switch **Hide the menu** leaves only the messages, READ and MENU, for people who want to read and nothing else.

- MENU brings the bar back until nobody has touched the display for two minutes. It is less to look at and not a lock. Only the PIN protects something.
- The light at the top comes only when something is wrong, and notes about updates stay away.
- When the way to the messages is broken, a sentence says so and since when, if that is known. An empty board must never look like no news.

![The display without WiFi](images/no-wifi.png)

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
- A failure stays until you tap OK. A good result closes after a minute, and the one of a job in the night at once.

## Words

- The name is **Mesh Monitor Station**, or "the station" in a sentence. No abbreviation: MMS already means other things.
- Short, whole sentences in plain English. No abbreviations that only experts know, except the names of the radio values.
- An error says what happened and what to do next.
- "–" stands for "the node does not tell". Never show a guess or a zero instead.
- Old data is marked as old.

## Privacy and safety

- Everybody in the room can read the display. Passwords and keys are never shown without the PIN. A password you type is hidden until you switch on "Show password". Distance and direction of stations are shown only after somebody has switched on the map with the PIN, and coordinates never. A street map or a satellite picture shows where the station is, so it comes only after the owner has asked for it at the gateway. Messages are shown only from channels that somebody has switched on with the PIN, and direct messages never.
- Text from the mesh comes from strangers. It is shown as plain text and cut to a safe length. Every language and emoji stays readable, but control signs, signs that turn the direction and piles of accents are removed (`station/plain.py`). In the panel, put such text through `said()`, so that Arabic or Hebrew does not mix up the words around it.
- After two minutes without a touch, the display goes back to the first page and the settings are locked.

## Sizes

Screens are designed for 800 x 480 and must also work upright. Nothing runs over the edge, and a page scrolls only inside its list. Animation is short, has a purpose and can be switched off.
