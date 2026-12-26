# A driver for another radio

`radio.py` and the page know no radio. Everything that belongs to one kind of radio, or to one version of its language, is in one file of the folder `drivers`. Another radio, or a new version of the language, gets another file. The page then shows what this driver can do, and nothing else has to change.

So far there is one: `ferrite1.py`, for the Radtel RT-950 Pro with the Ferrite firmware, link protocol 1.

## What the file has

| Name | What it is |
| --- | --- |
| `NAME`, `BAUD` | a name, and the speed of the serial port |
| `CAN` | what the page may offer: `step`, `zone`, `channel`, `scan`, `mute`, `off` (leave out what the radio cannot do), `frequency` as a list of ranges, lowest and highest in Hz, `help` as the sentence for a radio that does not answer, and `rest` as the sentence for letting go of the radio, or empty |
| `ALLOWED` | every request that may go to the radio, each with a check of its whole content |
| `frame(kind, payload, number)` | makes the bytes of one request, returns them with the number that its answer will carry |
| `Driver(send, changed, home)` | one connection, from the first word to the last. `home` is the place that the owner has given, or None |

A `Driver` has:

- `can`: at first the same as `CAN`. It may change with the connection, because the same radio can speak differently with another app on it. `help` may then say which app to start.
- `turn(now)`: called several times each second. It asks what is to be asked.
- `feed(data, now)`: bytes from the radio. Broken bytes must not stop it.
- `do(wish, receiver, value, now)`: one tap, already checked against `CAN`.
- `state`: `silent`, `ready`, `other` (a version that it does not know) or `lost` (begin again).
- `receivers`: a number for each, with `label`, `frequency` in Hz, `mode`, `name`, `channel`, `zone`, `signal` in dBm or None, `open`, `scans`, `muted`, `off`, `sends`, `use` (what else it is used for, for example APRS) and `locked` (why it cannot be tuned) and `tone` (text, or empty). `radio.py` adds the last minute of the signal.
- `zones`, `channels`, `complete`, `about` (the firmware), `message` (why something did not work), `radio` (`active`, `sends`, `percent`, `low`).

- `stations`: the APRS stations of the last day, or None if the radio has no such list. Each has `name`, `symbol` (the two signs of APRS, or empty), `at` (when it was heard, on the clock of `now`), `times`, `place` (latitude and longitude in degrees, or None), `speed` in km/h or None, `path` (the ones that passed it on carry a star) and `text`. `aprs.py` cleans them for the page.
- `pages`: the pages of the radio amateurs' network, newest first, or None while the radio is no pager. Each has `number`, `at` and `text`. A driver drops every page of another network at once.
- `place`: where the radio is, or None. Only for the distances, the page does not get it. `rough` is true when it comes from `home`.
- `places`: where channels stand, as number and (latitude, longitude). Empty if the radio does not store that.

There can be one receiver or several. What the radio does not tell is None or empty, never an old value. If a radio does not confirm a tuning, the driver takes it as done only when the state says so.

It calls `changed(number, receiver, now)` for each change. The list of who was heard comes from that.

## Rules

- **Nothing in `ALLOWED` may transmit**, and what is unclear stays out. Pressing keys of the radio from here is not tuning: a key can start a transmission. The driver cannot write to the port itself: `send` looks at the list first, for each request.
- Before it tunes, it looks whether the radio is transmitting or repeating.
- Whoever installs the add-on chooses the driver. Never try several languages on one port: what is harmless in one can mean something else in another.
- What the radio says is not trusted. `radio.py` cleans the texts.
- Written from a published description of the language, with its source named. No code under another licence.
- The tests in `tests/test_radio.py` run for every file in the folder. A pretend radio, like `tests/ferrite_example.py`, belongs to each driver.
