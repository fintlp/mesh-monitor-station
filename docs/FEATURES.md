# Features

Everything the station can do, on one page: what it is, whether it is on, where to switch it, where to read more, and which tests cover it. This is an index. How a feature works is explained only behind the links.

- **Default:** what you get after the installation.
- **Tests:** `test_map` stands for `tests/test_map.py`. A dash means that no automated test covers it. How things look and feel is checked by eye.
- **(next)** is on `main` but not in a release yet. The [changelog](../CHANGELOG.md) says since when a feature exists.

This page lists what the station can do. The way to each page on the display is in the [design rules](DESIGN.md#finding-your-way), and what must be on in the plugin, at the gateway and at the display is in [What to switch on, and where](WHAT-TO-SWITCH-ON.md).

## The feature tree

- [Setting up a new station](#setting-up-a-new-station): one file on the memory card, or by hand
- [What the display shows](#what-the-display-shows): overview, live page, messages, map, list of stations, node pages, history, what happened, status light, power and heat
- [Where the numbers come from](#where-the-numbers-come-from): through OpenClaw, network, USB
- [Amateur radio](#amateur-radio): receivers, tuning, APRS, pager, SSTV, ACARS, GPS, satellites
- [Connection to OpenClaw](#connection-to-openclaw): pairing by photo, check, allowed channels, list of stations, map, street map and satellite picture
- [AI apps](#ai-apps): read the station from a computer at home, experimental
- [Settings on the display](#settings-on-the-display): PIN, WiFi, what to show, brightness, time, setup assistant
- [Updates](#updates): station, system, every week, way back
- [Security](#security): cleaned text, security check, firewall
- [Nodes on USB: backup and firmware](#nodes-on-usb-backup-and-firmware)
- [Commands](#commands)
- [Not possible, on purpose](#not-possible-on-purpose)

## Setting up a new station

| Feature | Default | More | Tests |
| --- | --- | --- | --- |
| First setup with the file `vendor-data` on the memory card, without SSH: it checks the signature, shows the steps on the display, and goes on after a power cut | - | [Install](../README.md#install) | `test_first_start` |
| Choose the first PIN on the display | on, only while there is no PIN | [Install](../README.md#install) | `test_admin` |
| Example data: two invented meshes to try every page without a node. Nothing of it is sent or stored | off. A key on the first page of a new station, and a switch under What to show | [Look around without a node](../README.md#look-around-without-a-node) | `test_demo` |
| By hand with `install.sh`, on a system that is already running | - | [On a running system](../README.md#on-a-system-that-is-already-running) | `test_files` |

## What the display shows

| Feature | Default | More | Tests |
| --- | --- | --- | --- |
| Overview of both networks: stations, noise, channel load, airtime | on | [README](../README.md) | `test_server`, `test_direct` |
| Four to six nodes and radios on one overview: small cards all at once, or large ones three at a time. Each has its own light at the top, and a swipe goes to the next **(next)** | on with four or more, large cards off | [Many nodes and radios](USING.md#many-nodes-and-radios) | `test_panel`, `click/test_many` |
| Live page of a mesh: numbers and messages, or the latest stations | on | [README](../README.md) | `test_server` |
| Messages of the channels you choose, from a node that the station reads directly | off, a switch per channel | [Three ways](USING.md#three-ways-to-get-the-numbers) | `test_ticker` |
| Messages through OpenClaw | off, two locks | [Messages of a channel](OPENCLAW.md#messages-of-a-channel) | `test_messages` |
| Reply on a channel from the display, for a node that the station reads directly. A switch for it and one per channel, the PIN each time if you want, 1 message in 30 seconds and 20 in an hour | off | [Reply from the display](USING.md#reply-from-the-display) | `test_replies` |
| Direct messages to a node that the station reads directly. The text is hidden until the PIN | off | [Direct messages](USING.md#direct-messages) | `test_private` |
| Reply to a direct message, only when it stays encrypted for the receiver | off | [Direct messages](USING.md#direct-messages) | `test_private` |
| New message on a channel: write without a message to answer, where replies are switched on | on, together with the replies | [New message](USING.md#new-message) | `test_replies` |
| New message to a person: only with a known key, favourites first, a warning when a name is used twice, the PIN each time, at most 3 without an answer | off | [New message](USING.md#new-message) | `test_first` |
| Chinese on the keyboard for messages, by pinyin and without internet | off | [Write Chinese](USING.md#write-chinese) | `test_chinese` |
| Page Messages, a notice board for the family | off until a channel is on | [Notice board](USING.md#a-notice-board-at-home) | `test_messages` |
| Choice on the page Messages: all, the direct messages or one channel, with the number of new messages in the others | on, with more than one of them | [Notice board](USING.md#a-notice-board-at-home) | `test_panel` |
| The notice board without a menu, with "Hide the menu on Messages" | off | [Notice board](USING.md#a-notice-board-at-home) | `test_messages` |
| Choice of the mesh at the top of every page, home symbol | on, with two meshes | [Design rules](DESIGN.md#finding-your-way) | - |
| Both meshes on one map, All goes through them | on, with two maps | [The map](OPENCLAW.md#the-map) | `test_map` |
| Signal in words: strong, good or weak next to the dB value, for stations heard directly | on, when the node tells its radio settings | [README](../README.md) | `test_panel` |
| Page Traffic, Kinds: what fills the channel, packets of 24 hours by kind | on. Through OpenClaw it needs version 2026.12.16 of the plugins or later | [README](../README.md) | `test_direct`, `test_gateway` |
| Weather from the mesh: temperature, humidity and air pressure from sensors, 24 hours. Only Meshtastic | on when a sensor sends it. Through OpenClaw with the list of stations, and version 2026.12.16 of the plugin or later | [The list of stations](OPENCLAW.md#the-list-of-stations) | `test_stations`, `test_direct` |
| The map says when a mesh is missing because nothing was heard | on, with the map | [The map](OPENCLAW.md#the-map) | - |
| Page Map: stations with distance and direction | off. Through OpenClaw two locks | [The map](OPENCLAW.md#the-map) | `test_map` |
| The map for a node that the station reads itself | off | [The map](OPENCLAW.md#a-node-that-the-station-reads-itself) | `test_map`, `test_direct` |
| Every street within 5 km, with its name along it if OpenStreetMap has one, on the close view of the map. Not through OpenClaw | with that street map | [The map](OPENCLAW.md#a-node-that-the-station-reads-itself) | `test_streets` |
| Street map for a node that the station reads itself, and This is my place for a node without a position | off | [The map](OPENCLAW.md#a-node-that-the-station-reads-itself) | `test_streets` |
| Middle of the map by name: a town from a list on the station, then a street, or the locator. No address service. Not through OpenClaw | with the map, a tap each time | [The map](OPENCLAW.md#a-node-that-the-station-reads-itself) | `test_towns` |
| Page GPS of a node: position, locator, height, and with Meshtastic satellites, speed and direction from the last position that it sent | with a node that the station reads itself | [Security design](SECURITY-DESIGN.md) | `test_direct`, `test_server` |
| Page GPS of a node through OpenClaw: the same, exact to about 10 m. It needs version 1.6.0 of the skill, and for satellites, speed and direction a later version of the plugins than 2026.12.16 | off, two locks | [The GPS of your nodes](OPENCLAW.md#the-gps-of-your-nodes) | `test_gps` |
| Street map for a station with only an amateur radio, and a note when it has moved | off | [The map](OPENCLAW.md#a-node-that-the-station-reads-itself) | `test_towns`, `test_radio` |
| Street map behind the stations | off | [Street map](OPENCLAW.md#a-street-map-behind-it) | `test_streets` |
| Satellite picture behind the stations. Only through OpenClaw | off | [Satellite picture](OPENCLAW.md#a-satellite-picture) | `test_satellite` |
| List of all stations: name, kind, signal, battery, way, last heard | on for a node that the station reads. Through OpenClaw off, two locks | [The list of stations](OPENCLAW.md#the-list-of-stations) | `test_stations`, `test_server` |
| Node pages: radio, traffic, node. Not through OpenClaw | on | [Three ways](USING.md#three-ways-to-get-the-numbers) | `test_direct` |
| Page Tools: trace route, who is around me, signal finder. Not through OpenClaw. 1 request in 35 seconds and 10 in an hour, the PIN each time if you want | the signal finder listens. Sending is off | [Tools](USING.md#tools) | `test_tools` |
| History of 24 hours and 30 days | on. Through OpenClaw only with the station history of the plugin | [History and warnings](OPENCLAW.md#history-and-warnings) | `test_direct`, `test_gateway` |
| Page What happened: a node or the WiFi gone and back, low power, heat, restart, another version of the station, new stations. 30 days, at most 200 entries, also after a restart | on. New stations through OpenClaw with the list of stations | [What happened](DESIGN.md#what-happened) | `test_events`, `test_panel` |
| Radio warnings, on the page What happened. Only through OpenClaw, needs version 2026.12.16 of the plugins or later | off in the plugins | [History and warnings](OPENCLAW.md#history-and-warnings) | `test_gateway` |
| Low power and Too hot for the Raspberry Pi | on | [What you need](../README.md#what-you-need) | `test_health` |
| Envelope with the number of new messages, at the top of every page with a status light | on, with messages | [Design rules](DESIGN.md#finding-your-way) | - |
| Status light and clock on every screen | on | [Design rules](DESIGN.md#the-idea) | - |
| Signs for cable and WiFi. A tap opens the page Connection, without the PIN: network, signal, address, router, and if the internet works. Its key Change leads to the settings | on | [Design rules](DESIGN.md#finding-your-way) | `test_network`, `test_connection` |
| WiFi sign next to the clock, and No WiFi as the cause | on | [Design rules](DESIGN.md#the-idea) | `test_network` |
| All languages and emojis, also from right to left | on | [Security design](SECURITY-DESIGN.md) | `test_plain` |
| Quiet start with a progress bar | on | [Development](../README.md#development) | `test_start`, `test_admin` |
| A system log of up to 48 MB in memory, for finding faults. Nothing of it goes to the card | on | [The system log](USING.md#the-system-log) | `test_audit` |
| Help and licences on the display | on | [Licences](LICENCES.md) | `test_files` |

## Where the numbers come from

Up to six sources together: nodes, radios and sticks. OpenClaw delivers at most one node of each network. All others are read here, over the network or USB.

| Feature | Default | More | Tests |
| --- | --- | --- | --- |
| Through OpenClaw, with the plugin for Meshtastic or MeshCore | off | [OpenClaw](OPENCLAW.md) | `test_gateway` |
| Directly over the network. It changes nothing on the node | off | [Three ways](USING.md#three-ways-to-get-the-numbers) | `test_direct` |
| Directly over a USB cable | off | [Three ways](USING.md#three-ways-to-get-the-numbers) | `test_direct`, `test_admin` |
| Several nodes of one network, each with a name, its own entry at the top, history, channels and warnings | one of each network, through OpenClaw | [When something fails](ARCHITECTURE.md#when-something-fails) | `test_nodes` |
| What several nodes of one network hear appears once: a message with **Heard by**, one mark for a station on the map, and a new station only when none of them knew it. An answer goes out through one node | on, with several nodes | [When something fails](ARCHITECTURE.md#when-something-fails) | `test_joined` |
| Tells USB devices with the same name apart, by their socket, and never opens another device in its place | on | [When something fails](ARCHITECTURE.md#when-something-fails) | `test_usb` |
| Never disturbs a node that OpenClaw uses | on | [System architecture](ARCHITECTURE.md#the-ways) | `test_direct`, `test_admin` |
| Pages of your own, up to three add-ons with a name side by side. One that hears something itself, like a radio, stands beside the meshes at the top and on the overview | off, not installed | [Pages of your own](ADDONS.md) | `test_server`, `test_panel` |
| Keys for up and down beside every list that goes on, with the lines in sight | on | [Finding your way](DESIGN.md#finding-your-way) | `test_panel` |
| Marks of an add-on on the map, each layer with its own key, also without a mesh | off, needs an add-on that has some | [Pages of your own](ADDONS.md) | `test_layers` |
| Marks old numbers, and tries a lost node again more and more slowly. A USB node connects when you plug it in | on | [When something fails](ARCHITECTURE.md#when-something-fails) | `test_direct` |

## Amateur radio

For the Radtel RT-950 Pro with the Ferrite firmware on its programming cable. All of it is off until somebody adds a radio. More in [its guide](../addons/radio/README.md). The last two rows are add-ons that you install from the source, and they need no such radio.

| Feature | Default | More | Tests |
| --- | --- | --- | --- |
| Add a radio on the display, change it or remove it, with the PIN. Up to three. A name of your own needs the script | - | [Add it on the display](../addons/radio/README.md#add-it-on-the-display) | `test_radios`, `test_admin` |
| Only show: the station changes nothing on the radio | your choice when you add it | [The page Radio](../addons/radio/README.md) | `test_radio` |
| The three receivers on their own page, on the overview and in the line at the top. Who was heard, with name, signal and length | on | [The page Radio](../addons/radio/README.md) | `test_radio`, `test_server` |
| Tune: a channel, a zone or a frequency. Mode FM, NFM, AM or NAM | on, without the PIN | [The page Radio](../addons/radio/README.md) | `test_radio`, `click/test_pages` |
| The saved name of a typed frequency, in italics, with a key that shows what the channel would change and loads it | on, without the PIN | [The page Radio](../addons/radio/README.md) | `test_radio`, `click/test_pages` |
| Listen: what the receivers hear, on a headphone or a speaker of the station. Nothing is recorded. In trial | off, a tap each time, without the PIN | [Listen](../addons/radio/README.md#listen) | `test_radio_sound`, `click/test_pages` |
| A radio of the MD-UV380 family with RadioFoundry, to look and listen: channel, mode, signal, callers, its display, and its sound when it is a network adapter on USB. In trial | off, added with the script | [RadioFoundry](../addons/radio/README.md#radiofoundry) | `test_radio_rfoundry`, `test_radio_rfoundry_net` |
| Squelch of each receiver, with the noise floor while that page is open. Firmware 0.9.18 or 0.9.21 | on, without the PIN | [The page Radio](../addons/radio/README.md) | `test_radio`, `click/test_pages` |
| Band scope: how strong everything around a frequency is, as bars and as a waterfall. The radio hears nothing else meanwhile. Firmware 0.9.21. In trial | on, a tap each time, without the PIN | [Scope](../addons/radio/README.md#scope) | `test_radio`, `click/test_pages` |
| Warning at the top of every page when the battery of the radio is low, before its Low Power Mode begins, and a note on the page Radio while it is on. The warning goes while the radio is charged | on | [The page Radio](../addons/radio/README.md) | `test_radio`, `test_panel`, `click/test_pages` |
| Dry TX: the radio keeps the power stage of its transmitter off, for tests. A very weak signal can still go out. On from here, off only on the radio | off, a tap each time, without the PIN | [The page Radio](../addons/radio/README.md) | `test_radio`, `click/test_pages` |
| Broadcast stations: stereo, signal-to-noise ratio, and the text that the station sends along (RDS) | on | [The page Radio](../addons/radio/README.md) | `test_radio`, `click/test_pages` |
| APRS from the sound of a radio with RadioFoundry that is a network adapter, while it stands on a frequency of APRS. The station only listens. In trial | on, with such a radio | [APRS with this radio](../addons/radio/README.md#aprs-with-this-radio) | `test_radio_afsk` |
| Set a radio with RadioFoundry to 144.800 MHz for APRS. The station first keeps it from sending, until it is switched off and on. In trial | your choice, with **Show and tune** | [Set it to APRS](../addons/radio/README.md#set-it-to-aprs-from-the-station) | `test_radio_rfoundry` |
| Use of receiver C: a channel, APRS or a pager, and the frequency of the pager, one of the two of DAPNET or another one in the 70 cm band of the radio amateurs. With APRS, the radio sends the beacons and receipts that are set on it, so the page asks first and wants the PIN. Firmware 0.9.18 or 0.9.21 | your choice | [The page Radio](../addons/radio/README.md) | `test_radio`, `test_radio_settings` |
| APRS: the stations with distance and direction, also on the map, and the messages to read | on, on the map once the radio stands beside the station | [The page Radio](../addons/radio/README.md) | `test_radio`, `test_layers` |
| Pager: the messages of DAPNET and others in the 70 cm band of the radio amateurs, that the radio decodes. Pages on any other frequency are not shown | on | [The page Radio](../addons/radio/README.md) | `test_radio` |
| Pictures by SSTV: the last 20, until somebody deletes them | on | [The page Radio](../addons/radio/README.md) | `test_radio` |
| ACARS, the messages between aircraft and their airlines. In memory only | off, with a note about risk and the law before it goes on | [ACARS](../addons/radio/README.md#acars) | `test_radio`, `test_tools`, `click/test_pages` |
| Open the pages GPS, ACARS and SSTV on the radio, and leave them. Firmware 0.9.18 or 0.9.21 | on, a tap each time | [The page Radio](../addons/radio/README.md) | `test_radio`, `click/test_pages` |
| Page GPS: position, locator, fix and satellites, and while the radio shows its own GPS pages accuracy, height, speed, direction and the sky with the signal of each satellite | on | [The page Radio](../addons/radio/README.md) | `test_radio`, `test_server` |
| Middle of the map shows live whether the radio answers, whether its GPS has a fix, and the position | with the map | [The map](OPENCLAW.md#a-node-that-the-station-reads-itself) | `test_radio`, `test_server` |
| Tune one receiver along with a satellite while it passes. Needs an add-on that knows the passes | a tap each time | [The page Radio](../addons/radio/README.md) | `test_satellites_radio` |
| The pages of the radio amateurs' network DAPNET, received with an RTL-SDR stick. It receives only and stores no page. An add-on in beta | off, not installed | [The page Pager](../addons/sdr/README.md) | `test_sdr` |
| When amateur radio satellites pass over, their way across the sky, and both frequencies with the Doppler shift. An add-on | off, not installed | [The page Satellites](../addons/satellites/README.md) | `test_satellites` |

## Connection to OpenClaw

`mesh-station.py` runs on the computer with OpenClaw. The skill `mesh-station-connect` lets your agent use it.

| Feature | Command | More | Tests |
| --- | --- | --- | --- |
| Pair by chat, with a photo of the code | `connect` | [By chat](OPENCLAW.md#by-chat) | `test_bind`, `test_gateway` |
| Look whether everything is ready, or still works | `check`, `status` | [With a terminal](OPENCLAW.md#with-a-terminal) | `test_gateway` |
| Stop and forget the station | `disconnect` | [OpenClaw](OPENCLAW.md) | `test_gateway` |
| See what is sent, without sending it | `show` | [With a terminal](OPENCLAW.md#with-a-terminal) | `test_gateway` |
| Allow a channel for the display | `channels` | [Messages of a channel](OPENCLAW.md#messages-of-a-channel) | `test_messages` |
| Let the station choose the channels | `channels station-on` | [Choose the channels at the station](OPENCLAW.md#choose-the-channels-at-the-station) | `test_messages` |
| Allow the list of stations | `stations` | [The list of stations](OPENCLAW.md#the-list-of-stations) | `test_stations` |
| Send the GPS of the own nodes | `gps` | [The GPS of your nodes](OPENCLAW.md#the-gps-of-your-nodes) | `test_gps` |
| Allow the map | `map` | [The map](OPENCLAW.md#the-map) | `test_map` |
| Load the street map or the satellite picture once for the station | `map streets`, `map satellite` | [Street map](OPENCLAW.md#a-street-map-behind-it) | `test_streets`, `test_satellite` |
| Leave one mesh out, because the station reads a node of its own | `mesh` | [A node of its own for one mesh](OPENCLAW.md#a-node-of-its-own-for-one-mesh) | `test_one_mesh` |
| Send without an automation in OpenClaw | `bind`, `push`, `service` | [How the numbers get out](OPENCLAW.md#how-the-numbers-get-out) | `test_gateway` |

## AI apps

Experimental. For apps on a computer in the home network that can add an MCP server.

| Feature | Default | More | Tests |
| --- | --- | --- | --- |
| Read the state of the station and its nodes, and what has happened **(next)** | off | [AI apps](AI-APPS.md) | `test_apps`, `click/test_pages` |
| A key for each app, shown once, removed with a tap **(next)** | - | [Two steps](AI-APPS.md#two-steps) | `test_apps`, `click/test_pages` |
| Encryption with a free DuckDNS name and a certificate of Let's Encrypt, renewed by the station, after a look if the router allows it **(next)** | off | [Encryption](AI-APPS.md#encryption) | `test_apps`, `click/test_pages` |
| Names of stations and messages of the channels for the apps **(next)** | off, with a note about strangers before it goes on | [Names and texts from the air](AI-APPS.md#names-and-texts-from-the-air) | `test_apps`, `test_radio_content`, `click/test_pages` |

## Settings on the display

| Feature | Default | More | Tests |
| --- | --- | --- | --- |
| PIN for all settings, locked for five minutes after five wrong tries | on | [Security design](SECURITY-DESIGN.md) | `test_admin` |
| Setup assistant | offered until it is done | [Install](../README.md#install) | `test_admin` |
| WiFi, back to the old network if the new one fails | - | [Install](../README.md#install) | `test_admin` |
| Connects to a saved network again when the WiFi is gone | on | [Security design](SECURITY-DESIGN.md) | `test_network`, `test_admin` |
| Joins a saved network without its password, and hides a password you type | on | [Design rules](DESIGN.md#privacy-and-safety) | `test_admin` |
| Cable and WiFi at the same time, each with its own address | - | [Settings](../README.md) | `test_address` |
| Address from the router (DHCP), or entered by hand | DHCP | [Settings](../README.md) | `test_address` |
| Choose the source of each mesh, pair with OpenClaw or undo it | - | [OpenClaw](OPENCLAW.md) | `test_admin`, `test_bind` |
| What to show: first page (numbers, or the radio on a station without a mesh, messages or map), numbers of each mesh, channels, map, list of stations, menu | all numbers, no channel, no map, no list through OpenClaw, with the menu | [Notice board](USING.md#a-notice-board-at-home) | `test_messages`, `test_map` |
| Appearance: bright, dark, or auto, which is bright by day and dark at night. Also a step of the setup assistant | auto | [Design rules](DESIGN.md#colour) | `test_admin`, `test_messages`, `test_panel` |
| Brightness for day and night | - | [Design rules](DESIGN.md) | `test_admin` |
| Brighter for a new message at night, half a minute | off | [Notice board](USING.md#a-notice-board-at-home) | `test_admin`, `test_server` |
| Time zone and time server | from the system | [README](../README.md) | `test_admin` |
| All settings as a readable file on a USB stick, and back, for a new memory card or another station. Without PIN, passwords and keys. Loading leaves everything off that sends **(next)** | - | [Save and load](USING.md#save-and-load-the-settings) | `test_settings_file`, `click/test_saved_settings` |
| Turn the picture | - | [Install](../README.md#install) | `test_admin` |
| Restart | - | [README](../README.md) | `test_admin` |
| Shut down | - | [Before you unplug it](../README.md#before-you-unplug-it) | `test_admin` |

## Updates

| Feature | Default | More | Tests |
| --- | --- | --- | --- |
| Station update, only with the signature of the maintainer | on your tap | [Updates](USING.md#updates) | `test_admin` |
| Brings new system files and libraries, too. At night such a version waits for your tap | on | [Updates](USING.md#updates) | `test_admin`, `test_audit` |
| Goes back by itself if the new version does not start, or by hand | on | [Updates](USING.md#updates) | `test_admin` |
| System update | on your tap, security updates every day | [Updates](USING.md#updates) | `test_admin`, `test_audit` |
| Looks for updates every week, and installs them if you allow it | installs system updates only | [Updates](USING.md#updates) | `test_audit` |

## Security

| Feature | Default | More | Tests |
| --- | --- | --- | --- |
| Text from strangers is cleaned and never shown as HTML | on | [Security design](SECURITY-DESIGN.md) | `test_plain`, `test_files` |
| Security check, looks and changes nothing | on your tap | [Security check](SECURITY-DESIGN.md#security-check) | `test_audit` |
| Firewall, and services that are not needed are off | on | [Security design](SECURITY-DESIGN.md) | `test_audit` |
| The gateway can only hand over data, it gets no shell | on | [Borders of trust](ARCHITECTURE.md#borders-of-trust) | `test_server`, `test_files` |

## Nodes on USB: backup and firmware

Optional, with `install.sh --flash`, for spare and test nodes. Tested with simulated nodes only.

| Feature | Default | More | Tests |
| --- | --- | --- | --- |
| Back up the full memory of a node and restore it | off | [Backups](FLASHING.md#backups) | `test_flash` |
| Install an approved firmware, and go back if it fails | off | [What happens](FLASHING.md#what-happens-when-you-install-a-firmware) | `test_flash` |
| Works only on nodes that root has put on the list | on | [Set it up](FLASHING.md#set-it-up) | `test_flash` |

## Commands

On the Raspberry Pi, as `sudo mesh-station-admin` and the command.

| Command | What it does | More | Tests |
| --- | --- | --- | --- |
| `set-pin` | sets a new PIN | [Install](../README.md#install) | `test_admin` |
| `turn-display` | turns the picture | [Install](../README.md#install) | `test_admin` |
| `security-check` | runs the security check | [Security check](SECURITY-DESIGN.md#security-check) | `test_audit` |
| `ssh-keys-only` | switches off SSH login with a password | [Your own login](SECURITY-DESIGN.md#your-own-login) | `test_audit` |
| `rollback` | goes back to the earlier station version | [Updates](USING.md#updates) | `test_admin` |
| `flash-node`, `flash-forget` | puts a node on the list, or takes it off | [Set it up](FLASHING.md#set-it-up) | `test_flash` |

## Not possible, on purpose

- Send anything on the air by itself, repeat a message, or send through OpenClaw. Only a person at the display can send: on a channel that is switched on for it, a direct message, or a request of the page Tools. One choice lets an amateur radio send by itself: receiver C for APRS, after a question and the PIN.
- Change a setting of a node over the network.
- Let an AI app send, change something or read direct messages.
- Let a name, a text or a picture from the air start an agent, a command or a message: [the rule](ARCHITECTURE.md#what-came-over-the-radio).
- Show direct messages from OpenClaw, send one that others can read, or show node ids, keys or the coordinates of other stations.
- Give OpenClaw a way back: the station has no login on that computer.
- Load anything from the internet except updates, firmware, and, when somebody with the PIN asks for it, the street map and a certificate for AI apps.
- Take more than one node of a network from OpenClaw.

## Keeping this page right

A change that adds, removes or switches a feature changes its row here in the same pull request. `tests/test_files.py` fails when a command is missing here, or when a named test or a linked file does not exist. It does not check that the words are true.
