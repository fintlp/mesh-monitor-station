# How the display should look and feel

The rules behind the screens. A new screen follows them, and a pull request that changes a screen comes with a picture.

## The idea

The station stands on a shelf. You look at it from two metres away and want to know one thing: is everything fine? Only then do you come closer, and only then do you touch it.

1. **One glance.** The light at the top answers "is everything fine?" without reading. It names the cause and not what follows from it: No WiFi, not two dead links.
2. **One look.** The overview shows the few numbers that matter, large.
3. **From across the room.** The page Messages has one large text, and what is new keeps its mark until somebody taps.
4. **One tap.** A card on the overview, or the choice at the top, opens a mesh. Details, history and settings are one tap away, never in the way.

## Finding your way

Three questions, and each has one place on the display:

| Question | Place |
| --- | --- |
| From whom? | The line at the top: Overview for all together, or one source, a mesh or a radio. |
| What do I see? | The bar at the bottom. The key of the page you are on is dark, or light on the dark display. |
| How do I get out? | The home symbol at the lower left. It always leads to the overview of all sources, or to the only one. |

- **A page in the bar answers one question.** Is everything fine? Home. What was said? Messages. Who is around me? Map. What went wrong? What happened. At most these four and the cog. Flash, or the page of an add-on that is no source, like Satellites, may join them while there is something to do. Then look at the bar upright, too. With two add-ons or more, the bar has two lines there.
- **The bar at the bottom never names a source.** Meshtastic, MeshCore and a radio are sources of the same answers, not places. They are at the top, and the choice there stays when the page changes. What receives something itself is a source. It has a name of its own, so there can be two of a kind.
- **A page answers for the chosen source.** With a radio, Messages shows its APRS messages and pages, and Map shows what it has heard. What happened is about the whole station.
- **Only what is set up is at the top.** A source that is switched off is not there. One with a fault stays, with an orange dot, or with a red light when there are four and more.
- **Both meshes together at first,** on every page.
- **New messages have an envelope** at the top right, with their number. It counts all meshes, says never who wrote or what, and is there only while something is new. A tap opens Messages, which says it itself.
- **The signs for cable and WiFi** open the page Connection. Most of the time somebody only wants to know if the station is online, so it asks for no PIN and changes nothing. Its key Change leads to the settings, and those ask for the PIN. Like every page it takes the whole display. Nothing ever floats above a page with a way of its own to close it.
- **The choice never hides that something is new or wrong.** The light at the top and the counts in the bar speak for all meshes. The source that is not shown has a number for its new messages and an orange dot for its warnings. On Messages, a channel that is not shown has such a number, too.
- **Each mesh has its colour and shape on the map:** a circle in the colour of the text and a brown diamond. A mark with both holds stations of both. What an add-on puts on the map has shapes of its own: a blue triangle for others on the air, a hollow grey square for what stands there. Squares lie below and never join a group of stations.
- **What goes on shows it.** A list that is longer than its place has keys for up and down beside it, and between them how far down it is, or which lines of how many. A line of keys that is too wide has arrows at its ends. At the end of the way, the key is pale. That holds for every page and every add-on, and a finger or a mouse can still pull.

![A long list, with the keys beside it. All names are invented](images/long-list.png)

- **Nothing to choose, nothing to see.** With one source there is no line at the top. If that is a mesh, Back leads from its pages to the overview. If it is a radio, its page is the first page. A page without content is not in the bar.
- **Four sources and more:** three cards side by side are not enough then, so the overview has small cards for all, or three large ones at a time, as somebody has chosen. Each name at the top has a light of its own: green is fine, orange needs somebody soon, red gives no data. They take the place of the light for everything and of the envelope. That light comes back for what none of them says, such as No WiFi. Up to three sources, nothing of this is there.
- **A swipe is a second way, never the only one.** It goes to the next source, in the order of the line at the top, or to the next large cards, and a key does the same. Where a finger already moves something, such as the map, the band scope or the dial, it keeps doing that.
- **Words stand still.** Several warnings do not take turns, and long names do not run. A card says the worst one and how many more there are, and a tap leads to all of them.

![The overview of six sources. All names and values are invented](images/overview-small-cards.png)

- **After two minutes without a touch** the display is as it was at first: the first page, all sources, the settings locked. Only the signal finder stays for 15 minutes, because somebody is at the antenna meanwhile.

![The envelope at the top right: two new messages](images/new-mail.png)

![The page Connection, with cable and WiFi at the same time](images/connection.png)

What the display can show, and the way to it:

```
home                    all sources side by side, from four on as small or large cards, one mesh with more numbers, or the page of the only radio
  a mesh                its pages, from its card or the line at the top
    Live                numbers, and the messages of this mesh or the latest stations, the newest on top
    Radio               noise and stations heard, 24 hours or 30 days
    Traffic             packets and their Kinds. Through OpenClaw only the kinds
    Stations            all stations: All, 1 h, Direct, Repeaters or Weather, latest first
    Node                the node itself, if it is read by the station
    Tools               trace route, who is around me, signal finder, for the same nodes
  a radio               its receivers, tuning, who was heard, APRS. Messages and Map then show what this radio has heard
  the line below        the page Messages, or a warning in words
Messages                the newest one large, of all meshes or one mesh: All, Direct or one channel, Read
  Reply to              quick answers, or Write your own with the keyboard, then the PIN if it is asked
  a direct message      the PIN, then the text and Reply to
  New message           who gets it: channels, favourites, then all others, Find, then the keyboard and the PIN
Map                     both meshes or one: 1 h, 24 h, 7 d, zoom, All or Near, Rings, Map or Sat
  a station             distance, direction, when and how it was heard
the signs at the top    Connection: cable or WiFi, network, signal, address, and if the internet works. Change, then the PIN
What happened           what is wrong now, then everything before, the newest on top, of both meshes or one
the cog                 settings with the PIN, Help without it
```

### Example data

For somebody without a node, invented meshes take the place of the real ones.

- The mark **Example data** with **End** stands in the place of the status light, on every page. Where that line is missing, the word Example is in the title. Nobody may take the example for the truth.
- What is wrong with this computer, such as No WiFi, stays visible next to it. The settings and the pages of add-ons are real, and the latter say so at the top. A radio stays in the line at the top, but not on the overview, which shows only invented meshes.
- A new page or a new request about a mesh gets its example in `station/demo.js`. A new request also goes into the list `OF_THE_MESH` in `panel.js`, so that nothing leaves the page.

### The notice board

The first page is the overview, Messages or Map. When Messages or Map has nothing to show, it is the overview.

With Messages as the first page, the switch **Hide the menu on Messages** leaves only the messages, Read and Menu, for people who want to read and nothing else.

- Menu brings the bar back until nobody has touched the display for two minutes. It is less to look at and not a lock. Only the PIN protects something.
- The light at the top comes only when something is wrong, and notes about updates stay away.
- When the way to the messages is broken, a sentence says so and since when, if that is known. An empty board must never look like no news.

![The display without WiFi](images/no-wifi.png)

### What happened

One list for everything, so that nobody has to look in two places: what the station has seen itself, and the radio warnings of OpenClaw.

- What is still wrong is on top under Now, with an orange line, and counts in the bar. All the rest is news and has no colour.
- Only what lasts is in it. A node that is back within two minutes only restarted. The same trouble again within ten minutes is one entry that counts, and so are the new stations of a day.
- It says what is known and not more. After a restart nobody knows when a trouble ended, so the entry says "then this computer started again". Without a set clock it says that the time is not known.
- With one mesh chosen, only what belongs to that mesh is there.

![The page What happened: two things are wrong now, and what was before](images/what-happened.png)

![The same page on the dark display](images/what-happened-dark.png)

## Colour

| Colour | Meaning |
| --- | --- |
| Green | fine, or switched on |
| Orange | needs your attention, or do not interrupt |
| Red | no data at all |
| Yellow | the one main action of the page |
| Dark key, light on the dark display | chosen |
| Quiet blue | marks of an add-on on the map |
| Brown | MeshCore on the map, and the key that deletes a digit of the PIN |
| Grey | explanation, or not set up |

Everything else has no colour: warm grey, black and white. A page has at most one yellow key. On the dial of a radio, yellow is the needle that you move, with the dot on the knob that moves it, and that page has no yellow key. Colour never stands alone. A word is always next to it, because not everybody sees the difference.

**Charts are black and white.** Orange is only what is over a limit, and only while a warning about it is open. The limit is a dotted line with its name. The present value gets no colour of its own: an orange that is always there says nothing.

**Bright, dark or auto.** The display is bright by day and dark at night, so that it is easy to read in daylight and does not light up a room at night. The owner chooses on the page Appearance, in the settings or in the setup assistant. Auto uses the same two times as the page Brightness, and stays dark while the clock is not set. Every colour is a variable at the top of `panel.css`, once for bright and once for dark. Look at a new screen in both. Only what lies on a satellite picture has the same light colours by day and at night, because the picture stays dark.

![The page Appearance](images/appearance.png)

**The dial of a radio** is print and not a chart. What is tuned is inverted, like a pressed key. Bold is heard, grey is not, and a green light is heard right now. In italics, only the frequency fits. Names never lie over each other: what has no room is a dot, and its name comes with the needle. Each part has a second way, because a finger is wider than a name: the keys for the next station, the knob, or the list.

![The dial of the page Channels. All stations are invented](images/radio-dial.png)

## Type

- **Inter** for everything: titles, sentences, buttons and numbers. Its digits are switched to one width (`tnum`), so that they do not jump when they change.
- **JetBrains Mono** only for what somebody types or compares letter by letter: codes, commands, addresses, passwords and licences. There 0 and O look different.
- Buttons and labels are written like a sentence, "New message", not in capitals.
- A large number has its unit beside it, small. The frequency of a radio is always in MHz, on every band, so the unit never changes while somebody tunes. Only on keys, in lists and on small cards it stands alone, because there the name needs the room.
- Sentences are at least 15 pixels high on the 800 x 480 display, labels 14.

## Touch

- Everything you can tap on a settings page is at least 40 pixels high, the usual line 56 pixels. The whole line reacts, not only its symbol.
- **On or off is a switch.** The line says what is switched, for example "Install automatically". No text explains what a tap would do.
- **A choice of a few** is a row of buttons, with the chosen one as a dark key, or a light one on the dark display.
- **An action** is a line that says what happens: "Update to 2026.12.3", not "OK".
- Anything that restarts, shuts down, installs or overwrites asks once, in a full sentence, with Cancel and Yes.
- Back is always at the top right.
- A mouse without a wheel can do all that a finger can. Lists and lines of keys move with hold and pull, and a long line of keys has an arrow at each end.

## Sending

- What goes on air is started by a person, with a button that says so: Reply to, New message, Send, a quick answer, or a word like "on the air".
- Before a message is sent, the page says who can read it and which name others see. Before a request, it says what goes out and who answers.
- After it, the page says only what is known: sent by the node, heard by another node, or not sure. "Delivered" only when the receiver has confirmed it, and never "read".
- A refusal keeps the text, so that nobody has to type it twice.

## Waiting

- Longer than a few seconds: say which step runs. If the length is known, show a bar.
- Say what must not happen meanwhile: "Leave the power on".
- A failure stays until you tap OK. A good result closes after a minute, and the one of a job in the night at once.

## Words

- The name is **Mesh Monitor Station**, or "the station" in a sentence. No abbreviation: MMS already means other things.
- Short, whole sentences in plain English. No abbreviations that only experts know, except the names of the radio values.
- An error says what happened and what to do next.
- "–" stands for "the node does not tell". Never show a guess or a zero instead.
- Old data is marked as old.

## Privacy and safety

- Everybody in the room can read the display. Passwords and keys are never shown without the PIN. A password you type is hidden until you switch on "Show password". Distance and direction of stations are shown only after somebody has switched on the map with the PIN, and coordinates never. The name of the WiFi and the address of the station are on the page Connection for everybody. They open nothing without the password. The list of stations from OpenClaw needs its own switch with the PIN. A street map or a satellite picture shows where the station is, so it comes only after the owner has asked for it at the gateway. Messages are shown only from channels that somebody has switched on with the PIN, and direct messages never.
- Text from the mesh comes from strangers. It is shown as plain text and cut to a safe length. Every language and emoji stays readable, but control signs, signs that turn the direction and piles of accents are removed (`station/plain.py`). In the panel, put such text through `said()`, so that Arabic or Hebrew does not mix up the words around it.
- After two minutes without a touch, the display goes back to the first page and the settings are locked.
- A choice never moves the other lines of a page. A line that needs another setting stays in its place, grey, and says what it needs.

## Sizes

Screens are designed for 800 x 480 and must also work upright. Nothing runs over the edge, and a page scrolls only inside its list. Animation is short and has a purpose.

## The start

From the first moment to the first page there is one picture: the name and a thin bar, white on black, by day and at night. The display is black before the computer can draw, so no other colour comes without a jump.

- The bar never goes back, and it gets full only when the numbers are there. Nobody waits for the end of an animation.
- Up to 60 % it is what the system counts itself: the share of its tasks that are done (`starting.py`). It paints straight into the memory of the display, so the name never comes in the letters of the text screen. When it fails, the display stays black in that time, and nothing else changes.
- Up to 90 % the browser loads, and a browser does not tell how far it is. So the bar takes the time of the last start of this station, and waits at 90 % when it takes longer (`waiting.py`).
- The page does the rest (`#start` in `panel.css`). The three draw the same name and bar in the same place. Change them together.
