# A driver for another radio

`radio.py` and the page know no radio. Everything that belongs to one kind of radio, or to one version of its language, is in one file, `station/radio-NAME.py`. Another radio, or a new version of the language, gets another file. The page then shows what this driver can do, and nothing else has to change.

There are two:

- `radio-ferrite1.py`, for the Radtel RT-950 Pro with the Ferrite firmware, link protocol 1.
- `radio-rfoundry1.py`, for radios of the MD-UV380 family with the [RadioFoundry](https://github.com/RadioFoundry/RadioFoundry) firmware, debug link protocol 1. In trial, and it only reads. Written from `docs/spec/debuglink.md` of that project, commit `c6f00ac`.

## What the file has

| Name | What it is |
| --- | --- |
| `NAME`, `BAUD` | a name, and the speed of the serial port |
| `LINES` | leave it out. `True` keeps the control lines DTR and RTS raised, for a radio that speaks USB itself and does not answer without them. On other cables they can press the transmit key or restart a board, so `radio.py` does it only for a `ttyACM` |
| `Net` | leave it out. For a radio that can also be a network adapter on USB: the same names once more (`NAME`, `BAUD`, `CAN`, `ALLOWED`, `frame`, `Driver`), for that way. `radio-net.py` makes the connections, to the one address of the radio. `feed` gets pairs there: `answer` with all that came for a question, or `stream` with a piece of the connection that stays |
| `CAN` | what the page may offer: `step`, `zone`, `channel`, `scan`, `mute`, `off` (leave out what the radio cannot do), `frequency` as a list of ranges, lowest and highest in Hz, `mode` as a list of the modes that the page may choose, each with a few words about it (this must not change a stored channel), `use` if the page may choose what one receiver is used for: `receiver` (its number), `as` (the names, `Channel` among them) and `asks` (those after which the radio may transmit by itself) `pager` (frequencies for the pager, each with a few words, or missing) and `pagerFrom` (from where to where somebody can type another one, in Hz. It has to hold those of `pager`), `squelch` as the number of levels if the page may show and change the squelch, `listen` as the samples in a second if the radio sends its sound over the cable, `dry` as the way to switch Dry TX off on the radio, if the page may switch it on, `scope` if the radio can show how strong everything around a frequency is: `steps` (the distances between two bars that the page may choose, in Hz), `bars` (how many) and `frequency` (where the middle may be, as ranges in Hz), `opens` as the list of the pages that can be opened on the radio itself (`GPS`, `Sky`, `ACARS`, `SSTV`, and `Home` for its first page), `pictures` as the sentence that says how to receive pictures by SSTV, `acars` as the sentence that says how to receive ACARS, `gps` as the sentence that says how to switch the GPS on, `screen` as two short lines that say how to open the pages for `detail` and `sky` on the radio, `display` if the page may show the display of the radio, `help` as the sentence for a radio that does not answer, and `rest` as the sentence for letting go of the radio, or empty |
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
- `saves`, if the radio has a mode to save its battery in which only the active receiver works: true while it is in it. `saver`: below which percent it goes into it by itself, or 0.
- `weak()`, if the radio tells the level of its battery: true when it should be charged soon and is not being charged yet. The display then warns on every page.
- `zones`, `channels`, `complete`, `about` (the firmware), `message` (why something did not work), `radio` (`active`, `sends`, `dry`, `percent`, `low`). `dry` says that the radio holds its transmitter at zero, for tests.

- `stations`: the APRS stations of the last day, or None if the radio has no such list. Each has `name`, `symbol` (the two signs of APRS, or empty), `at` (when it was heard, on the clock of `now`), `times`, `place` (latitude and longitude in degrees, or None), `speed` in km/h or None, `course` in degrees or None, `height` in m or None, `path` (the ones that passed it on carry a star) and `text`. `radio-aprs.py` cleans them for the page.
- `messages`: the APRS messages to and from the radio, newest first, or None if it has no such list. Each has `incoming`, `name` (the other side), `text`, `at` (or None if the radio does not know when), `state` (`new`, `read`, `waiting`, `received`, `trying`, `failed`, `rejected`, `stopped` or empty) and `tries`. Reading them must not mark them as read.
- `pages`: the pages of the radio amateurs, newest first, or None while the radio is no pager. Each has `number`, `at` and `text`. A driver drops every page of another network at once. `pages_go_on`: whether the radio holds more than these, or missing.
- Only with `acars` in `CAN`: `hear_air(on)` is called when the owner has switched ACARS on or off. Until it is on, the driver asks the radio nothing about it, and when it goes off, `air` is None at once. `air` is None before the first answer, or has `old` (true if this firmware cannot do it, then nothing else is in it), `listens`, `frequency` in Hz or None, and `messages`, newest first. Each has `at`, `craft`, `flight`, `label` (its kind, two signs), `text`, `ground` (from the ground), `broken` (its check failed), `short` (a part is missing), `data` (for a computer), `times` and `frequency`. `radio-aprs.py` cleans them.
- Only with `use` in `CAN`: `look_uses()` asks the radio what the receiver is used for, and `uses` is None until it has answered, or has `now` (one of the names, or another word for what only the radio can switch on), `pager` (Hz or None), and what the radio transmits by itself in APRS: `sends` (sentences), `off` (words) and `power` (a word). `use(name, now)` changes it, and `use("Pager", now, pager=frequency)` its frequency, too. `radio.py` calls it for a name in `asks` only after a yes on the page. The driver must look again before that, and change nothing if `sends`, `off` or `power` are not what the page has shown.
- Only with `dry` in `CAN`: `dry_on(now)` switches Dry TX on, after a tap. There must be no way to switch it off from here, and `dry` of `radio` changes only when the radio says so.
- Only with `scope` in `CAN`: `hold_scope(aim, now)` is called about every 2 seconds while the page about it is open, with the middle and the step in Hz when somebody has tapped, else None. `leave_scope(now)` says that it is closed. Without a word for some seconds, the driver stops by itself. `scope` is None, or has `centre` and `step` in Hz, `bars`, `levels` (a list in dBm, or None where the radio cannot receive, empty until the first sweep is there; bar i is at centre + (i − bars / 2) × step), `noise` in dBm, `count` (another one for each sweep), `listens` (the frequency that the radio stays on, or None) and `why` (why there is none, or empty). `band` is true as long as the radio is not as it was before.
- Only with `squelch` in `CAN`: `hold_squelch(receiver, level, now)` is called about every 2 seconds while the page about it is open, with a level when somebody has tapped one, else None. `leave_squelch(now)` says that it is closed. Without a word for some seconds, the driver stops by itself. `squelch` is None, or has `receiver`, `level` (or None), `why` (why there is none, or empty), `sure` (false if the level before is not certain), `stored` (true if the channel keeps this level for itself, so that a new one changes the stored channel), `open`, `signal` (a word) and `noise` in dBm or None. `hold` is true as long as the radio is not as it was before.
- Only with `listen` in `CAN`: `listen(on)` says whether somebody wants the sound, and `listens` is that wish. The driver sets it back to false when the radio does not send any. `sounds` is true while it really comes, `hears` is the number of the receiver in it or None. It gives the sound to `play(data)`, one byte for each sample, G.711 µ-law, one channel. If the cable must be faster for it, the driver calls `pace(baud)` for the port, `fast` is true meanwhile, and it goes back to `BAUD` afterwards. `radio.py` sets both functions. Without a tap, a driver asks for no sound. If this radio cannot do it, the driver takes `listen` out of `can`.
- Only with `opens` in `CAN`: `open(page, receiver, now)` opens one of these pages on the radio. `receiver` is the one on the display, for a page that listens to the active receiver. `page` is the page that the radio shows, one of the list or None, and `way` is true while one is being opened. If the radio does something else than expected, the driver stops and says so in `message`.
- Only with `pictures` in `CAN`: `receiving(now)` says whether a picture is coming in, and `pictures` is a deque with those that have been read completely, each as a pair. First what is known: `key` (a text that tells this picture from all others), `mode`, `lines` (1 to 256), `whole` (false if the signal was lost), `frequency` in Hz or 0, `at` (Unix seconds by the clock of the radio, or 0). Then its points: rows from the top, 320 points each, RGB565 with the low byte first. `radio.py` takes them away. It also sets `wants(key)`, which says whether a picture is still missing. Reading one is slow, so everything else goes first.
- Only with `display` in `CAN`: `watch(now)` is called about every 2 seconds while somebody looks at the display of the radio. Without it for some seconds, the driver asks for no more pictures and forgets the last one. `display` is None, or has `width`, `height`, `palette` (16 colours, RGB565), `points` (half a byte for each point, the left one first) and `at`. It must never be put together from two pictures.
- `caller`: who is calling or was the last one, for digital voice, or None: `id`, `name`, `to`, `toName`, `group` (a talk group or one radio), `on` (right now), `signal` in dBm or None, and `at`. `radio.py` cleans the names. Where a caller is stays out. It may be missing.
- `warning`: a sentence that stays on the page as long as it is true, or empty. It may be missing.
- `unit`: a number that belongs to this one radio, as bytes, or None if it does not tell. With it, `radio.py` notices when two radios have changed cables. It keeps only a mark made of it, and neither the page nor a log gets it.
- `place`: where the radio is, or None. For the distances. Only the page **GPS** gets it, to 10 m, and **Middle of the map** in the settings. `rough` is true when it comes from `home`. `stand(home)` gives the driver another `home`, when somebody has chosen the place on the display.
- `gps`: None, or `state` (`off`, `searching`, `fix`), `used` (satellites), `fix` (`2D`, `3D` or empty), `at` (when the place was measured, on the clock of `now`, or None) and `from` (`gps`, `stored` for a place that is stored in the radio, `given` for one that it was told, or empty). `answered` is when the radio last said something. Both may be missing.
- `detail` and `sky`: what the radio shows of its GPS only at times, or None. `detail` has `seen` (satellites), `accuracy` and `height` in m, `speed` in km/h, `course` in degrees, each a number or None, `still` (it does not move) and `at`. `sky` has `seen`, `used`, `accuracy`, `at` and `satellites`: lists of number, system (`GPS`, `BeiDou` or empty when the radio does not use it), signal in dB-Hz, azimuth and height in degrees, or None for both. They may be missing, too.
- `on_air(number, now)`: what comes along with a broadcast station on this receiver, or None: `text` (up to 64 characters, or empty), `stereo`, `signal` in dBµV and `ratio`, the signal above the noise in dB. Only while it is fresh and of the station that is tuned now. `radio.py` cleans the text. It may be missing.
- `places`: where channels stand, as number and (latitude, longitude). Empty if the radio does not store that.

There can be one receiver or several. What the radio does not tell is None or empty, never an old value. If a radio does not confirm a tuning, the driver takes it as done only when the state says so.

It calls `changed(number, receiver, now)` for each change. The list of who was heard comes from that.

## Along with a satellite

`radio.py` does this for every driver with `frequency`, the driver needs nothing for it. A page sends one wish to `/addon`, which is the first radio:

```json
{"do": "follow", "receiver": 1, "name": "Example 1", "steps": [[1800000000, 437810000], [1800000300, 437800000], [1800000600, 0]]}
```

- `steps` are 2 to 40 pairs of a time (whole seconds, Unix) and a frequency in Hz. The times go up, the last one is at most 40 minutes away, and its frequency is 0: that is the end. All others are in a range of `can.frequency` and within 50 kHz of each other. A plan with anything else is dropped as a whole. An empty list stops the plan.
- One receiver at a time. It must not be locked, off or scanning. With a new plan for another receiver, the first one goes back.
- Each step is an ordinary tuning by frequency, with the same look at the radio before it. A step that did not work is sent again after 5 seconds. If the radio is away for a moment, it goes on with the step that is due.
- At the end, the receiver goes back to its channel or frequency. It tries that for 5 minutes. The radio itself keeps the last frequency in the memory for tuning by hand.
- A tap that tunes the receiver, scans or switches it off ends the plan, and then the tap counts, without a way back. Muting does not end it. If somebody tunes at the radio itself, the plan ends too, and the receiver stays there.
- Not on FM or NFM after a step: the plan ends, the receiver goes back, and `message` says why. A radio can change the mode with the band, so nobody knows it before.
- In the data, `can.follow` is true if it is possible, and `follows` is None or has `receiver`, `name` and `until` (Unix seconds).

## Rules

- **Nothing in `ALLOWED` may press the transmit key**, and what is unclear stays out. The one exception that can make a radio send by itself is `use`: the page first shows what the radio would send, and asks. Pressing keys of the radio from here is not tuning: a key can start a transmission. The only ones allowed are SIDE1 and, while it is held, the knob, for the squelch, and the few keys that open a page, each only right after the radio has said that it shows the page where this key belongs. Of the commands in words, only the one that switches Dry TX on is allowed, because it takes power away. The driver cannot write to the port itself: `send` looks at the list first, for each request.
- What must be written as a whole, like settings, goes out only as the radio has just told it. `ALLOWED` compares it byte for byte, except for the one thing that changes.
- Before it tunes, it looks whether the radio is transmitting or repeating.
- Whoever adds the radio chooses the driver. Never try several languages on one port: what is harmless in one can mean something else in another.
- What the radio says is not trusted. `radio.py` cleans the texts.
- Written from a published description of the language, with its source named. No code under another licence.
- The tests in `tests/test_radio.py` run for every driver. A pretend radio, like `tests/ferrite_example.py` or `tests/rfoundry_example.py`, belongs to each one.
