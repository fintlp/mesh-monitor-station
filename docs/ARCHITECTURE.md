# System architecture

The station shows. It receives a few numbers or listens to a node, and by itself it sends nothing on air. Two things can go on air, both started by somebody at the display and off until they are switched on with the PIN: a message, and a request of the page Tools. Everything that changes a setting needs the PIN and runs in a part of its own.

![The parts of the station and the ways between them, explained below](images/architecture.svg)

## The ways

| | From, to | How | What |
| --- | --- | --- | --- |
| 1 | node A to OpenClaw | the plugin's own connection | everything the plugin needs. The station never connects to this node |
| 2 | OpenClaw to `mesh-station.py` | the read-only method `<plugin>.dashboard.snapshot`, every minute | the state of the mesh. `mesh-station.py` picks a fixed list of fields and drops the rest. Messages of allowed channels come from the group log of the plugin, and the map and the list of stations from its node list, all files on the same computer |
| 3 | `mesh-station.py` to `server.py receive` | SSH with a key made for this. sshd allows it one command | one JSON file with the numbers, one with messages if the owner allowed a channel, and one each with the list of stations and the map if the owner switched them on, each at most 256 KB. A street map and a satellite picture come once each, at most 2 MB. The station has no way back, with one exception: if the owner lets it choose the channels, it answers with their numbers |
| 4 | node B to `direct.py` | network (Meshtastic 4403, MeshCore 5000) or USB | numbers every minute, the list of stations, and messages of the channels that are switched on. It changes no setting. It asks the node to send only two things: a text from the display, on the channels that are switched on for it, as an answer to a direct message, or to somebody from the list of people when that is switched on, and a trace or a question who is near, from the page Tools. Direct messages are dropped until they are switched on |
| 5 | `server.py serve` to Chromium | HTTP on this computer only (127.0.0.1:8137), every 10 seconds | text that `plain.py` has cleaned |
| 6 | the settings page to `admin.py` | one sudo rule with one fixed command | a request with the PIN. `admin.py` checks the PIN itself, so the page and the server cannot do anything without it. Some requests work without the PIN: to try the known WiFi networks again, to make the display brighter for a new message when the owner has switched that on, and, once the owner has switched them on with the PIN and does not ask for it each time, a reply, a new message, a request of the page Tools, and the text of a direct message |
| 7 | a job to `flash.py`, only with `--flash` | started by systemd as another user, for one task | backup, firmware or restore, for nodes on the list of root |
| 8 | the internet to the station | HTTPS and signed packages | downloads only: station releases, firmware, system packages, the street map of a region when somebody with the PIN asks for it, and once a day the orbits of satellites with the [add-on Satellites](../addons/satellites/README.md). While somebody has the page Connection open, the station also greets GitHub every 15 seconds, to see if the internet works. It sends nothing else there. No mesh data leaves your network |
| 9 | `admin.py` to `direct.py` | one file in memory (`/run/mesh-station-direct`), and one back | a message: the text, and the channel, the direct message that it answers, or a random id that stands for the receiver. Or a request: the tool, and a random id that stands for the station. `direct.py` deletes the file before it sends, so nothing goes out twice. It checks the switches in `/etc/mesh-station`, which only root can write, once more, and keeps the limits |

Each mesh takes one way: through OpenClaw (1, 2, 3) or directly (4). A node serves one connection at a time, so `direct.py` stops when the gateway reports the same mesh. For a second node of its own, the owner leaves that mesh out on the gateway (`mesh-station.py mesh`).

## The parts

| Part | Where | Job |
| --- | --- | --- |
| `skills/mesh-station-connect/mesh-station.py` | computer with OpenClaw | pairs with the station and sends the numbers. An automation in OpenClaw starts it every minute. Needs only Python and `ssh`. `SKILL.md` next to it tells an agent how to use it |
| `station/server.py` | Raspberry Pi | `receive` stores the numbers, `serve` gives them to the display. Also watches voltage and heat |
| `station/direct.py` | Raspberry Pi | reads a node without OpenClaw |
| `station/around.py` | Raspberry Pi | turns the positions that a node tells into distance and direction, for the map |
| `station/street-map.py` | Raspberry Pi | cuts the street map of a region, when somebody asks for it. The same file as in the skill |
| `station/streets-near.py` | Raspberry Pi | adds every street within 5 km, with its name, for the close view. Uses the functions of `street-map.py` |
| `station/events.py` | Raspberry Pi | keeps the list for the page What happened. A part of `server.py` |
| `station/plain.py` | Raspberry Pi | makes text from strangers safe to show, in every language |
| `station/panel.html`, `panel.js`, `panel.css` | Chromium | the whole display. Plain JavaScript, no framework, no build step |
| `station/map.js` | Chromium | the page Map: distance and direction, and the street map or satellite picture if there is one, drawn on this computer. It loads nothing from the internet |
| `station/demo.js` | Chromium | the example data: invented meshes in the place of the real ones. Only the page knows about it, so nothing is stored, and no request of it reaches the station |
| `station/chinese.js`, `station/chinese.txt` | Chromium | the Chinese keys: letters to characters, on this computer. The words load when somebody opens these keys |
| `station/admin.py` | Raspberry Pi, root | settings, pairing, updates, restart, shut down |
| `station/apps-view.py` | Raspberry Pi | picks and cleans what AI apps may read. A part of `server.py` |
| `station/apps.py` | Raspberry Pi, only while it is switched on | answers [AI apps](AI-APPS.md) in the home network (MCP over HTTP), from the file that `server.py` writes |
| `station/certificate.py` | Raspberry Pi, only with a DuckDNS name | keeps the address and the [certificate](AI-APPS.md#encryption) for AI apps up to date |
| `station/audit.py` | Raspberry Pi, root | the security check |
| `station/settings-file.py` | Raspberry Pi, root | [all settings as a file](USING.md#save-and-load-the-settings) on a USB stick, and back. Whoever adds a setting adds it here, too. A test looks for new files in `/etc/mesh-station` |
| `station/nodes.py` | Raspberry Pi | the ids and the names of the nodes, and where their settings are, for `admin.py`, `direct.py` and `server.py` |
| `station/writer.py` | Raspberry Pi | writes a file whole or not at all, for `admin.py`, `certificate.py`, `direct.py` and `server.py` |
| `station/usb.py` | Raspberry Pi | a name for each USB device that stays the same, for `admin.py`, `direct.py` and add-ons |
| `station/flash.py` | Raspberry Pi, optional | works on a node on USB, with `esptool` as a separate program |
| `card/vendor-data` | memory card, first start only | downloads the latest release, checks its signature and runs `install.sh`. cloud-init of Raspberry Pi OS starts it. It removes itself |
| `install.sh`, `system/` | Raspberry Pi, at first and when an update changes them | packages, users, services, firewall, SSH rules, quiet start |

## Borders of trust

1. **Radio.** Every text and every number from the mesh can be hostile. It is cut and cleaned, and the display shows it only as text, never as HTML.
2. **Computer with OpenClaw.** It can hand over numbers and messages, and nothing else. If somebody takes it over, the station can show wrong numbers and messages, but the key opens no shell and no tunnel. In the other direction, the station has no login on that computer.
3. **Display.** Anybody in the room can touch it. Without the PIN they can only look.
4. **Internet.** A station update must be signed by the maintainer, a firmware must match the approved list, and system packages are checked by apt.
5. **AI apps at home.** They need a key and can only read. If somebody has the key, they learn what the app may read, and nothing more.
6. **Memory card.** It is not encrypted. Whoever takes it can read it.

The details and the limits are in [SECURITY-DESIGN.md](SECURITY-DESIGN.md).

## What came over the radio

**The rule: what came over the radio may be shown, counted or start a fixed alert, but it never decides what an agent does.**

Anybody with a radio can send a name, a text or a picture, and can write in it an order to an AI. Cleaning takes out hidden characters, but it cannot tell an order from a normal sentence. So the station does not try to find bad texts. It limits where a text can go:

- **Shown:** as plain text or as a picture, to people at the display.
- **Counted:** as a number or a time. The number tells nothing of the words.
- **A fixed alert:** the owner has set before what starts it, and the program has the words of the alert. A name or a text from the air is not in it. Today this is one thing: the display gets brighter for a new message, when the owner has switched that on.
- **An AI app:** gets numbers and events. Names of stations and messages of channels leave only after a second switch, in fields of their own, and each answer with them says that strangers wrote them. This is the one place where such words can reach a model, and the station cannot know what else that app may do. So an app that reads them should have no other tools: [Names and texts from the air](AI-APPS.md#names-and-texts-from-the-air).

Nothing of this starts an agent, a command, a message or a change of a setting.

| What | Read by | At the display | Counted or fixed alert | AI apps |
| --- | --- | --- | --- | --- |
| Names of stations on a mesh | `station/direct.py`, `skills/mesh-station-connect/mesh-station.py` | yes | number of stations, new stations | only with the second switch |
| Messages on channels of a mesh | `station/direct.py`, `skills/mesh-station-connect/mesh-station.py` | channels that are switched on | number of packets, a brighter display | only with the second switch |
| Direct messages | `station/direct.py` | when switched on | a brighter display | never |
| Positions, and answers to the page Tools | `station/direct.py`, `skills/mesh-station-connect/mesh-station.py` | distance and direction | number of packets | never |
| APRS stations and messages | `station/radio.py`, `station/radio-aprs.py`, `station/radio-afsk.py`, `station/radio-ferrite1.py` | yes | - | never |
| Pager messages | `station/radio.py`, `station/radio-ferrite1.py`, `addons/sdr/sdr.py` | yes | - | never |
| ACARS | `station/radio.py`, `station/radio-aprs.py`, `station/radio-ferrite1.py` | when switched on | - | never |
| SSTV pictures | `station/radio.py`, `station/radio-pictures.py`, `station/radio-ferrite1.py` | yes | - | never |
| Callers on DMR, with their names | `station/radio.py`, `station/radio-rfoundry1.py`, `station/radio-net.py` | yes | - | never |
| RDS, the text of a radio station | `station/radio.py`, `station/radio-ferrite1.py` | yes | - | never |
| Orbits of satellites, from the internet | `addons/satellites/satellites.py` | passes | - | never |

`tests/test_radio_content.py` sends an order to an AI on each of these ways and looks where it comes out. Whoever adds a new source adds its line here and its marker there. Without them, a test fails for each new program that hears something. A source that wants an alert, for example for a call sign, takes the word from the list of the owner, and tells only that word, the time and the frequency, never what else was heard.

## Where things are

| Place | What | Stays after a restart |
| --- | --- | --- |
| `/opt/mesh-station/releases/`, `current` | the program, one folder per version, owned by root | yes |
| `/opt/mesh-station/setup/` | the installer and the system files of the same versions, for the way back | yes |
| `/opt/mesh-station/previous`, `came-from` | the version that **Earlier version** goes back to. The second file counts while a version is put in place | yes |
| `/opt/mesh-station/venv` | the Python libraries | yes |
| `/etc/mesh-station` | the settings, the hash of the PIN, the key of the gateway | yes |
| `/etc/mesh-station/addon`, `/etc/mesh-station/addons/NAME` | the pages of [add-ons](ADDONS.md), only root can write there | yes |
| `/var/lib/mesh-station` | the latest numbers, and an hourly history of 90 days for nodes read directly. The street map and the satellite picture, if you asked for them. No messages. The latest station names are in the file with the current numbers. `events.json` is the list of what happened, 30 days, with fingerprints of the known stations instead of names | yes |
| `/run/mesh-station-direct` | messages for the display, at most 20 per mesh, or 20 per channel through OpenClaw, the list of stations, and the map | no |
| `/run/mesh-station-view` | what AI apps may read, only while they are switched on | no |
| `/var/lib/private/mesh-station-certificate` | the certificate for AI apps, its key and the account at Let's Encrypt, only with a name | yes |
| `/var/lib/mesh-flash` | backups of nodes, with their private keys | yes |
| `~/.config/mesh-station` on the computer with OpenClaw | the key and the address of the station, the channels that you allowed or that the station chose, with their names, whether the list of stations and the map are on, and the middle of the street map and the satellite picture | yes |

## Services

| Service | Runs |
| --- | --- |
| `mesh-station-server`, `-direct`, `-kiosk` | always |
| `mesh-station-radio`, and `mesh-station-radio-2` and `-3` for more radios, only after a [radio](../addons/radio/README.md) was added | always |
| `mesh-station-radio-room`, only after a radio with RadioFoundry was added. As root, it makes the closed networks for radios that are network adapters | once at the start of the computer, before it looks for devices |
| `mesh-station-radio-link`, only after a radio with RadioFoundry was added. As root, it connects such an adapter with the program of the radio | when it is plugged in, after udev has put it into its closed network |
| `mesh-station-sdr`, only with the [add-on Pager](../addons/sdr/README.md) | always |
| `mesh-station-satellites`, only with the [add-on Satellites](../addons/satellites/README.md) | always |
| `mesh-station-apps`, only while [AI apps](AI-APPS.md) are switched on | always |
| `mesh-station-certificate.timer`, only with a name for the [certificate](AI-APPS.md#encryption) | every ten minutes, most times without a packet |
| `mesh-station-firewall`, `-starting` | at the start |
| `mesh-station-update.timer` | in the night to Sunday |
| `mesh-station-brightness.timer` | after the start and at the two times of the night |
| `mesh-station-bind`, `-job`, `-flash` | only while a code is shown, or while a job runs |

## When something fails

- **No new numbers for five minutes:** the display says Old data. It never shows old numbers as new.
- **A node is gone:** `direct.py` tries again after 30 seconds, then more and more slowly, up to 10 minutes. The other mesh goes on. A node on USB that is not plugged in is read a few seconds after somebody plugs it in, `direct.py` looks for its device every 2 seconds. A node that only restarts does not count as plugged in again, so that opening it cannot restart it over and over.
- **Several nodes of one network:** the first one has the name of the network as its id, `meshtastic`, as in the time when there was only one. More are `meshtastic-2` and so on, and stand in `more-sources.json` beside `sources.json`. An earlier version does not know this file, so it still starts with the first nodes. The id is also a part of the names of the files: each node has its own history, messages and list of stations. Numbers from OpenClaw count only for a first node. Without 150 MB of free memory, the station takes no more nodes.
- **What two nodes of one network hear:** `direct.py` writes a fingerprint of the packet number with each message. Two messages with the same fingerprint and the same text, on a channel with the same name, are one. Through OpenClaw and with MeshCore there is no such number: then the text, the channel, the sender and a time within two minutes decide, so a wrong guess can join two equal messages from two nodes, but never two of one node. An answer goes out through one node that may send there and is connected. On the map, two stations are one when both nodes give the same name and the places are at most 5 km apart. Two stations with the same name closer than that, each heard by only one of the nodes, become one mark.
- **Two USB devices with the same name:** Linux names a device after its serial number, and many cables have none, or the same one. `usb.py` then takes the name of the socket, together with the maker and the product. Such a device has to stay in its socket. If another kind of device is in there, the station does not open it and says so. It cannot notice when two devices of the same kind have changed places. A setting from before 2026.12.10 has only the old name: it works while one device has it, and with two of them the station asks you to choose again.
- **USB on a Raspberry Pi 3 or Zero 2 W:** their USB driver can lose track of a transfer, and others report that the computer then hangs or starts again and again. The installer adds `dwc_otg.fiq_fsm_enable=0` to `/boot/firmware/cmdline.txt`, only on these computers. It works from the next restart on. In a test with a node on USB, the warnings of the driver went from 58 in 15 hours to none in 23 hours. That it prevents every hang is not proven. To keep the driver as it was, write `=1` there, the installer leaves that alone.
- **A program stops:** systemd starts it again.
- **An update does not start:** the station goes back to the version before.
- **The memory card breaks:** a new card gets the [saved settings](USING.md#save-and-load-the-settings) from a USB stick. The history is gone.
- **The station is off:** nothing else notices. OpenClaw and the nodes do not depend on it.
