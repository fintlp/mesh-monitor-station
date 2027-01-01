# Mesh Monitor Station

**A command and management center for mesh networks and amateur radio, on one touch display, with a link to your own AI agent.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/station-night.jpg">
  <img src="docs/images/station-day.jpg" alt="The station on its stand, between a handheld amateur radio and a small Meshtastic node. A rendered picture with example values">
</picture>

**[Watch the video](https://youtu.be/lZ-qO26oCBU)** (50 seconds) · **[Build your own](#install)** · [What you need](#what-you-need) · [What it can do](#what-it-can-do) · [Latest version](https://github.com/fintlp/mesh-monitor-station/releases/latest)

## From information station to command center

It began as an information station for [Meshtastic](https://meshtastic.org) and [MeshCore](https://meshcore.io) nodes. Such a mesh carries text messages from radio to radio, without internet, phone network or subscription. But it fails quietly: a link drops or the band gets noisy, and you find out when a message doesn't arrive. And when you come home, your radios don't tell you what you missed.

Then one radio after the other joined in. Today the station brings together on one display for the desk or the wall:

- **Mesh networks:** Meshtastic and MeshCore side by side. See if all is well, read and answer messages, look after your nodes.
- **APRS:** the radio amateurs around you, on the same map as your mesh.
- **POCSAG and DAPNET:** the pager messages of the radio amateurs' own network.
- **SSTV:** pictures sent by radio, at times from the International Space Station.
- **ACARS:** the short messages between aircraft and their airlines. You switch it on in the settings.
- **Your AI agent:** [OpenClaw](docs/OPENCLAW.md) can be on the same mesh and pass on to the display what it hears.

Start with one node or one radio and add what you like.

## What you get

| Nobody misses a message | You know what happened while you were out |
| --- | --- |
| ![The page Messages with one large message](docs/images/messages.png) | ![The page What happened with two open problems and the time they began](docs/images/what-happened.png) |
| A family channel becomes a notice board that you can read from across the room, and answer right there. | Lost links, weak power and new stations wait in one list, with the time they began. |
| **You see who is out there** | **Your amateur radio joins in** |
| ![The page Map with roads, rivers and towns from OpenStreetMap](docs/images/map-streets.png) | ![The overview with both meshes and the radio](docs/images/radio-overview.png) |
| The stations around you, with distance and direction, on a street map that works without internet once it is loaded. | Who called while nobody was in the room, the APRS stations nearby, and a tap to tune. For the Radtel RT-950 Pro. |

All values in the pictures are invented.

## How you start

1. Take a Raspberry Pi with a touch display and write its memory card. A normal monitor and a mouse work, too.
2. Copy one file to the card and switch it on. The station installs itself in 10 to 30 minutes, with no command line.
3. Connect your node over WiFi or USB. If your [OpenClaw](docs/OPENCLAW.md) agent is already on the mesh, the station can show what it hears instead.

No node yet? [Example data](#look-around-without-a-node) lets you look around first. The steps in detail are under [Install](#install).

**Where it stands:** it runs on a Raspberry Pi 3B with the official 7 inch touch display, together with Meshtastic and MeshCore nodes and an RT-950 Pro. It still grows quickly. A new version is one tap in the settings, and one more tap goes back.

## On this page

| You want to | Go to |
| --- | --- |
| see more of it | [What it looks like](#what-it-looks-like), [What it can do](#what-it-can-do), [Cases](#cases) |
| build one | [What you need](#what-you-need), [Install](#install), [Look around without a node](#look-around-without-a-node) |
| use it | [Connect your nodes](#connect-your-nodes), [Messages and tools](#messages-and-tools), [A radio beside the meshes](#a-radio-beside-the-meshes) |
| read the guides | [Using the station](docs/USING.md), [Connect to OpenClaw](docs/OPENCLAW.md), [What to switch on, and where](docs/WHAT-TO-SWITCH-ON.md), [AI apps](docs/AI-APPS.md), [Radio](addons/radio/README.md), [Pages of your own](docs/ADDONS.md) |
| look after it | [Updates](#updates), [Before you unplug it](#before-you-unplug-it), [Nodes on USB: backup and firmware](#nodes-on-usb-backup-and-firmware) |
| know how it is made | [How it works](#how-it-works), [Security](#security), [Development](#development), [All features with their defaults](docs/FEATURES.md) |

## What it looks like

By day the display is bright, at night dark, or always one of them if you like that better. This is the overview:

![Overview with both networks](docs/images/overview.png)

| One mesh with its messages | The packets of a node |
| --- | --- |
| ![The page Live: numbers on the left, messages on the right](docs/images/live.png) | ![The page Traffic with trends](docs/images/traffic.png) |

| The dark display at night | You choose what it shows |
| --- | --- |
| ![The page What happened in dark colours](docs/images/what-happened-dark.png) | ![The settings page What to show](docs/images/show.png) |

| The map without a street map | With a satellite picture |
| --- | --- |
| ![The page Map with distance rings](docs/images/map.png) | ![The page Map with a satellite picture](docs/images/map-satellite.png) |

## What it can do

- **Overview:** stations heard, noise, channel load and airtime of each network, now, over 24 hours and over 30 days. A light says if all is fine: green, orange or red.
- **Messages:** the channels you choose, large enough to read from across the room. For a node that the station reads directly, you can also [reply](docs/USING.md#reply-from-the-display), read and answer [direct messages](docs/USING.md#direct-messages) and [write first](docs/USING.md#new-message). All of this is off until you switch it on.
- **Map and list of stations:** who is around, how far away, how strong and when last heard. Behind it lies a street map if you want one, or a satellite picture through OpenClaw.
- **What happened:** what was gone and is back, what is still open, and which stations are new, also after a restart.
- **[Tools](docs/USING.md#tools):** trace the route to a station, see who hears you, and find the best place for an antenna.
- **[Several nodes and radios](docs/USING.md#several-nodes-and-radios):** for example one node in the house and one on the hill, each with its own name and history. Up to six of them fit on [one overview](docs/USING.md#many-nodes-and-radios).
- **[An amateur radio](#a-radio-beside-the-meshes):** see and tune its receivers, with APRS, pager, SSTV and ACARS. You add it on the display.
- **[Add-ons](docs/ADDONS.md):** the passes of amateur radio satellites, and, in beta, the pager messages of DAPNET with an RTL-SDR stick. You can also make a page of your own.
- **[Ask it with an AI app](docs/AI-APPS.md), experimental:** an app on a computer at home, for example with a local model, can read how your nodes are. It can only read, and it is off at first.
- **Easy to look after:** a setup assistant, settings behind a PIN, signed updates with a way back, and help on the display itself.
- **For everybody at home:** bright by day and dark at night, with all languages and emojis in the messages.

The complete list, with defaults and tests, is in [docs/FEATURES.md](docs/FEATURES.md).

## What you need

- Raspberry Pi 3B or newer with a display. The layout is made for the official 7 inch touch display (800 x 480) and scales to others, also upright. A normal monitor with a USB mouse works, too.
- Raspberry Pi OS Lite, 64-bit, based on Debian 13 (Trixie) or newer.
- A strong power supply: 5.1 V and 2.5 A for a Raspberry Pi 3B with display. Nodes on USB need more, or a USB hub with its own supply. The display warns with Low power. If the station hangs with a node on USB, unplug the node, wait until the display is up, and plug it in again. More in [When something fails](docs/ARCHITECTURE.md#when-something-fails).
- Optional: SSH access for yourself. Use a key, not a password, see [docs/SECURITY-DESIGN.md](docs/SECURITY-DESIGN.md#your-own-login).
- Optional: a case, bought or printed, see [Cases](#cases).
- Optional: a handheld radio beside the meshes, the [Radtel RT-950 Pro](https://www.radtels.com/products/radtel-rt-950-pro-27mhz-tx-rx-10w-walkie-talkie-am-fm-usb-lsb-cw-receive-gps-aprs-wireless-bluetooth-phone-programming-noaa-two-way-radio) with the free firmware [Ferrite](https://github.com/FerriteFW/ferrite), see [A radio beside the meshes](#a-radio-beside-the-meshes). Choose the package with the programming cable. Please respect your local laws and regulations, which may require you to hold a suitable radio licence.

## Install

You need no SSH and no command line, only a memory card of 16 GB or more and the internet.

1. Open [Raspberry Pi Imager](https://www.raspberrypi.com/software/), version 2 or newer. Choose your Raspberry Pi and **Raspberry Pi OS Lite (64-bit)**. Set a user name, a password and your WiFi, then write the card.
2. Download the file [`vendor-data`](https://github.com/fintlp/mesh-monitor-station/releases/latest/download/vendor-data) and copy it to the drive **bootfs** of the card. If the drive is gone, take the card out and put it in again. The name must stay `vendor-data`, without an ending such as `.txt`.
3. Put the card into the Raspberry Pi and switch it on. The display shows what happens. It downloads the station, checks its signature, and installs it together with the browser, fonts and libraries. That takes 10 to 30 minutes. Leave the power on. If it is cut off anyway, the installation goes on after the next start.

If the display says that there is no internet, the WiFi name or the password is wrong. Write the card again, or plug in a network cable.

Then tap **Set up** on the display and choose a PIN for the settings (6 to 12 digits). Do that soon, because until then anybody in front of the display could choose it. If the picture is upside down, the first page of the assistant turns it, and touch follows.

![A new station asks for a PIN of your choice](docs/images/pin.png)

The assistant checks the network, asks how to read each node, pairs with OpenClaw by a message to your agent, for example on WhatsApp, and shows whether the numbers arrive. You can start it again under the cog wheel. For OpenClaw, follow [docs/OPENCLAW.md](docs/OPENCLAW.md).

![The setup assistant](docs/images/setup.png)

### Look around without a node

No node at hand yet? Tap **Show example data** on the first page. The display then shows two invented meshes, and you can try every page: numbers, history, map, messages and tools.

![The overview with example data, marked at the top](docs/images/example-data.png)

- **Example data** and the key **End** stay at the top. On pages without that line, the word Example is in the title. The settings and the pages of add-ons are the real ones.
- You can write messages and use the tools, but nothing is sent or stored. The page says so each time.
- It ends with **End**, after a restart, and by itself as soon as you set up a node or OpenClaw.
- On a station that already has nodes, the switch is in the settings under **What to show**. There it also ends after two minutes without a touch.

### On a system that is already running

With SSH, in a copy of this repository:

```sh
sudo bash install.sh
```

The PIN is chosen on the display here, too. You can run it again at any time, your settings stay.

## Cases

### The case made for this station

| In the evening, with the dark display | With a MeshCore node on USB |
| --- | --- |
| ![The case on its stand from the front, with the dark display](docs/images/case-black-front.jpg) | ![The case on its stand next to a small MeshCore node, the USB cable runs behind the station](docs/images/case-black-node.jpg) |

Our own design for the 3D printer. **[Print it yourself](housing/README.md):** the folder `housing` has the files, the list of screws, the print settings and the steps to put it together.

- **Nothing sticks out.** The Raspberry Pi sits in the middle behind the display, with all its sockets inside.
- **A clean front.** An inner frame holds the display from behind and closes the gap around the glass. No screw is visible from the front.
- **A stand that keeps out of sight.** The display leans back by 12 degrees and seems to float above a flat foot, 207 x 105 x 7 mm. The foot is as wide as the case.
- **Easy to open.** The back cover slides off upwards. The cables leave through two notches at its lower edge, so they can stay plugged in.
- **The name is part of the print,** in white, flush with the front.
- **Size:** 207 x 135 x 56 mm, without the stand. It is made for the first official 7 inch display (800 x 480) with a Raspberry Pi 3. The newer Touch Display 2 does not fit.

![Back of the case: the cables leave through two notches at the lower edge of the cover](docs/images/case-black-back.jpg)

It can be printed in white, too. Here it stands beside a node in white and a radio with a clear shell:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/case-light-night.jpg">
  <img src="docs/images/case-light-day.jpg" alt="The same case in white on its stand, between a handheld radio with a clear shell and a white node">
</picture>

**The small cases of the nodes** in these pictures are for the Heltec V4. Their files are in [heltec-v4-mesh-cases](https://github.com/fintlp/heltec-v4-mesh-cases).

### A white case that you can buy

| At an angle | From the front | From the side |
| --- | --- | --- |
| ![White case at an angle](docs/images/case-white.jpg) | ![White case from the front](docs/images/case-white-front.jpg) | ![White case from the side, with the network and USB sockets](docs/images/case-white-side.jpg) |

Modelled after the OneNineDesign case for the first official 7 inch display and a Raspberry Pi 3.

All pictures of the cases are rendered.

## Connect your nodes

You choose per network, on the display under **Mesh setup**:

| | Use it when |
| --- | --- |
| **Through OpenClaw** | your agent uses the node with [openclaw-meshtastic](https://github.com/fintlp/openclaw-meshtastic) or [openclaw-meshcore](https://github.com/fintlp/openclaw-meshcore). You [pair with a code](docs/OPENCLAW.md) |
| **Network** (WiFi or cable) | nothing else uses the node. You need its IP address |
| **USB cable** | nothing else uses the node. You plug it into the Raspberry Pi |

A node serves one connection at a time, so do not choose Network or USB for a node that an app or OpenClaw uses.

Up to six nodes, radios and sticks stand side by side, each with its own name and history. What two nodes hear appears once.

What each way can do is in the guide: [Three ways to get the numbers](docs/USING.md#three-ways-to-get-the-numbers), [Several nodes and radios](docs/USING.md#several-nodes-and-radios).

## A radio beside the meshes

On the page [Radio](addons/radio/README.md), a Radtel RT-950 Pro with the [Ferrite](https://github.com/FerriteFW/ferrite) firmware stands in the line at the top, beside the meshes. It is connected with its programming cable.

![The overview with both meshes and the radio. All values are invented](docs/images/radio-overview.png)

- **At a glance:** what each receiver is tuned to, who was heard while nobody was in the room, and a tap to tune. No sound is recorded.
- **APRS:** the stations around you with distance and direction, also on the map, and the messages to read.
- **SSTV and GPS:** the last 20 pictures that the radio has received, your position and the satellites in the sky.
- **POCSAG:** receiver C can show the pager messages of DAPNET instead of a channel.
- **ACARS:** the short messages between aircraft and their airlines. You switch it on in the settings. Please check the law of your country first, because messages that are not meant for you can be protected.
- **The station presses no transmit key.** One tap can make the radio send by itself: receiver C for APRS, if you have set beacons or receipts on the radio. The page says what it would send and asks first.
- **Up to three radios,** and it works without a mesh, too.

You add it on the display: **Mesh setup**, **Add**, **Amateur radio**. Everything about it is in [its guide](addons/radio/README.md).

The add-on [Pager](addons/sdr/README.md), in beta, lists what DAPNET sends, the paging network of the radio amateurs. It needs an RTL-SDR stick, only receives, and finds out by itself how far the stick is off its frequency.

The add-on [Satellites](addons/satellites/README.md) shows when the ISS and nine other amateur radio satellites pass over, and what to set on your radio. It needs no radio. How to make a page of your own is in [docs/ADDONS.md](docs/ADDONS.md).

**Thank you, Ferrite!** The page Radio exists because [Alex Harvey](https://ferritefw.dev) created [Ferrite](https://github.com/FerriteFW/ferrite), a free firmware for the RT-950 Pro, and published how other programs can talk to it. If you own this radio, have a look at Ferrite, and if you like it, [buy its creator a coffee](https://buymeacoffee.com/infamy).

The picture at the top of this page is rendered. The screen of the radio in it comes from the simulator of the Ferrite project. It belongs to that project and is not under the MIT licence.

## Messages and tools

![Reply on a channel: four quick answers and Write your own](docs/images/reply.png)

- **Read:** choose the channels, and the newest message stands large on the display. A family channel makes a [notice board](docs/USING.md#a-notice-board-at-home).
- **Answer and write:** [reply](docs/USING.md#reply-from-the-display) with one tap or with the keyboard, also with emojis or [in Chinese](docs/USING.md#write-chinese). [Direct messages](docs/USING.md#direct-messages) stay hidden until the PIN, and you can [write first](docs/USING.md#new-message).
- **Find out more:** [trace the route](docs/USING.md#tools) to a station, see who hears you, and find the best place for an antenna.

Writing and the tools need a node that the station reads itself, over the network or USB. All of it is off until you switch it on, and limits keep the radio channel free for others. Everything about it is in [Using the station](docs/USING.md).

## Updates

A new version is one tap in the settings, under **Station update**. The station checks its signature and goes back by itself if the new version does not start. Security updates of the operating system install themselves every day. More in [Updates](docs/USING.md#updates).

## Before you unplug it

![The question before the station shuts down](docs/images/shut-down.png)

Shut the station down first, or the memory card can be damaged: cog wheel, PIN, **Display, restart**, **Shut down**. Wait until the green light on the Raspberry Pi stays off, or one minute if you cannot see it. The red light may stay on. Then unplug the power. To start the station again, plug it in.

## Nodes on USB: backup and firmware

Optional, for spare and test nodes: with `sudo bash install.sh --flash` the station can also save a node, install an approved firmware and go back to a backup. See [docs/FLASHING.md](docs/FLASHING.md).

## How it works

![The parts of the station and the ways between them](docs/images/architecture.svg)

The station shows: numbers come in, and nothing goes on air, except what somebody starts at the display after you have switched it on: a message, a request of the page Tools, or APRS on an amateur radio. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains the parts, the ways and the borders of trust.

## Security

The installer expects a Raspberry Pi that does nothing else. It sets up a firewall and switches off services that the station does not need, such as Bluetooth. **Security check** in the settings looks for weak spots, for example password login over SSH. See [docs/SECURITY-DESIGN.md](docs/SECURITY-DESIGN.md).

## Development

```sh
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-direct.txt -r requirements-dev.txt -r requirements-build.txt
.venv/bin/pytest
.venv/bin/ruff check .
```

Run `python3 scripts/make-manifest.py` after a change in `station/`. The Raspberry Pi starts quietly, without the usual lines of text. The messages of the display program are in the system log: `journalctl -b -u mesh-station-kiosk`. `sudo python3 system/quiet-start.py --undo` brings the usual lines back. With a keyboard, Alt and F3 shows them, too, and Alt and F1 goes back. The rules for the look and the words of the display are in [docs/DESIGN.md](docs/DESIGN.md). How to add a page of your own is in [docs/ADDONS.md](docs/ADDONS.md).

## Licence

[MIT](LICENSE) for the software. The case in the folder [housing](housing/README.md) is under [CC BY-SA 4.0](housing/LICENSE). The fonts, libraries and programs it uses keep their own licences, all listed in [docs/LICENCES.md](docs/LICENCES.md). The installer downloads the [Meshtastic library](https://pypi.org/project/meshtastic/), which is under GPL-3.0. That matters only if you pass on a finished station or a memory card. The add-ons use data and programs of others, too, and they are in the same list. This is an independent project, not made or endorsed by Meshtastic, MeshCore, OpenClaw, Raspberry Pi, Radtel or Ferrite. The names belong to their owners.

Meshtastic® is a registered trademark of Meshtastic LLC. Meshtastic software components are released under various licenses, see GitHub for details. No warranty is provided - use at your own risk. More at [meshtastic.org](https://meshtastic.org).

## No warranty

You get this software for free and as it is, without any warranty or guarantee: not that it works without faults, not that its numbers are right, and not that it fits your purpose. To the maximum extent permitted by applicable law, the authors are not liable for any damage or loss from using it.

Two pieces of advice, not conditions of the licence: do not rely on it where people or property could come to harm, for example for emergency calls. And check the rules for radio where you live, because you are responsible for what you send.

This is a summary in plain words. What counts is the text of the [MIT licence](LICENSE).

## Support

If you like the station, you can [buy me a beer](DONATE.md).
