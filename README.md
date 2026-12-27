# Mesh Monitor Station

A small touch display on the wall that shows how your LoRa mesh is doing: your [Meshtastic](https://meshtastic.org) and [MeshCore](https://meshcore.io) nodes, side by side on a Raspberry Pi. If you like, an amateur radio stands beside them.

![The station in its black case, a rendered picture with example values](docs/images/case-black.jpg)

**[Install it](#install)** · [What you need](#what-you-need) · [What it can do](#what-it-can-do) · [Cases](#cases) · [Latest version](https://github.com/fintlp/mesh-monitor-station/releases/latest)

## On this page

| You want to | Go to |
| --- | --- |
| see it first | [What it looks like](#what-it-looks-like), [What it can do](#what-it-can-do) |
| try it without a node | [Look around without a node](#look-around-without-a-node) |
| build one | [What you need](#what-you-need), [Install](#install), [Cases](#cases) |
| connect your nodes | [Three ways to get the numbers](#three-ways-to-get-the-numbers), [Connect to OpenClaw](docs/OPENCLAW.md), [What to switch on, and where](docs/WHAT-TO-SWITCH-ON.md) |
| read and write messages | [Reply](#reply-from-the-display), [Direct messages](#direct-messages), [New message](#new-message), [Write Chinese](#write-chinese), [A notice board at home](#a-notice-board-at-home) |
| watch several nodes or radios | [Several nodes and radios](#several-nodes-and-radios) |
| check your mesh | [Tools](#tools): trace route, who is around me, signal finder |
| see an amateur radio, too | [A radio beside the meshes](#a-radio-beside-the-meshes), [Pages of your own](docs/ADDONS.md) |
| look after it | [Updates](#updates), [Before you unplug it](#before-you-unplug-it), [Nodes on USB: backup and firmware](#nodes-on-usb-backup-and-firmware) |
| know how it is made | [How it works](#how-it-works), [Security](#security), [Development](#development), [All features with their defaults](docs/FEATURES.md) |
| read the terms, or say thanks | [Licence](#licence), [No warranty](#no-warranty), [Support](#support) |

## What it looks like

By day the display is bright, at night dark, or always one of them if you like that better. This is the overview:

![Overview with both networks](docs/images/overview.png)

| One mesh with its messages | The packets of a node |
| --- | --- |
| ![The page Live: numbers on the left, messages on the right](docs/images/live.png) | ![The page Traffic with trends](docs/images/traffic.png) |

| A notice board for the family | You choose what it shows |
| --- | --- |
| ![The page Messages with one large message](docs/images/messages.png) | ![The settings page What to show](docs/images/show.png) |

| The stations around you | With a street map, if you ask for it | Or with a satellite picture |
| --- | --- | --- |
| ![The page Map with distance rings](docs/images/map.png) | ![The page Map with roads, rivers and towns from OpenStreetMap](docs/images/map-streets.png) | ![The page Map with a satellite picture](docs/images/map-satellite.png) |

## What it can do

- **Easy to find your way:** at the top you choose the network, or both, and at the bottom what you see: a home symbol for the overview, Messages, Map, What happened and the settings.
- **Overview:** stations heard, noise floor, channel load and airtime of both networks.
- **Live page:** a tap on a mesh shows its numbers and, if you want, the messages of the channels you choose.
- **Messages page:** the newest message of a channel, large enough to read from across the room.
- **Replies:** if you want, answer on a channel from the display, with a quick answer or your own text. Only for nodes that the station reads directly, and off at first.
- **Direct messages:** if you want, also the messages to your node, with the text hidden until somebody enters the PIN, and answers to them. For the same nodes, and off at first.
- **Write first:** New message starts a message, on a channel or to a person that your node knows. To a person it is off at first and asks for the PIN.
- **Map:** if you want, the stations around your radio with distance and direction. The display gets no coordinates. A street map from OpenStreetMap can lie behind them. It is loaded once, by your gateway or by the station, and then needs no internet. The one that the station loads itself has every street within 5 km, with its name. Through OpenClaw there is also a satellite picture for it. If your node does not know where it is, search for your town and street, or type your locator. The search needs no address service.
- **List of stations:** every station that your radio knows, with its kind, signal, battery and hops, and when it was heard. A word next to the signal says if it is strong, good or weak. Filters for the last hour, direct contacts and repeaters, and the weather from stations with a sensor.
- **Node pages:** what the small display of a node shows, larger and with trends: radio, traffic by kind of packet, and the node itself. For nodes that the station reads directly.
- **Tools:** trace the route to a station, see who hears you directly, and find the best place for an antenna. For the same nodes. What sends is off at first.
- **History:** the last 24 hours and 30 days, per network.
- **What happened:** one list with the newest on top, also after a restart: a node or the WiFi that was gone and is back, low power, heat, a restart, an update, and stations that are new. When the numbers come through OpenClaw, the open and past radio warnings are in it, too.
- **Several nodes of one network:** for example one in the house and one on the hill, each with a name, its own history, channels and warnings.
- **An amateur radio beside the meshes,** as an add-on in trial: its receivers, who was heard, APRS and the channels, on a page of its own and on the map. Up to three radios fit, and another add-on shows the pages of the radio amateurs' paging network with an RTL-SDR stick. A third one shows when amateur radio satellites pass over. More in [A radio beside the meshes](#a-radio-beside-the-meshes).
- **Example data:** try every page with two invented meshes, before you have a node.
- **All languages and emojis**, also from right to left. Text from strangers is cleaned first.
- **Settings behind a PIN:** WiFi, automatic (DHCP) or manual address, node addresses, pairing with OpenClaw, system updates, station updates, a security check, time zone and time server, a bright or dark display, brightness, restart, shut down.
- **Status light and clock** on every screen: green all fine, orange some trouble, red no data, grey not set up. A tap on the sign for WiFi or cable shows the connection: network, signal, address, router, and if the internet works.
- **Setup assistant, help and licences** on the display itself.

**Status: early version.** Installation, display and touch are tested on a Raspberry Pi 3B with the official 7 inch display. The connection to a node also works with a real T-Deck. In addition, the connections to nodes and to OpenClaw are tested with automated tests, pretend nodes and a real SSH login.

The complete list, with defaults and tests, is in [docs/FEATURES.md](docs/FEATURES.md).

## What you need

- Raspberry Pi 3B or newer with a display. The layout is made for the official 7 inch touch display (800 x 480) and scales to others, also upright. A normal monitor with a USB mouse works, too.
- Raspberry Pi OS Lite, 64-bit, based on Debian 13 (Trixie) or newer.
- A power supply that is strong enough. A Raspberry Pi 3B with display needs 5.1 V and 2.5 A. Nodes on USB need more, or a USB hub with its own supply. The display warns with Low power. If the station hangs or restarts again and again with a node on USB, unplug the node, wait until the display is up, and plug it in again. The supply can be too weak for both. On a Raspberry Pi 3 it can also be [its USB driver](docs/ARCHITECTURE.md#when-something-fails).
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

### The black case, made for this station

| In the evening, with the dark display | With a MeshCore node on USB |
| --- | --- |
| ![Black case from the front, with the dark display](docs/images/case-black-front.jpg) | ![Black case next to a small MeshCore node, the USB cable runs behind the station](docs/images/case-black-node.jpg) |

Our own design, and it is real: the first one has come out of the 3D printer. **The design files will be published soon**, so that you can print it yourself.

- **Nothing sticks out.** The Raspberry Pi sits in the middle behind the display, with all its sockets inside.
- **A clean front.** An inner frame holds the display from behind and closes the gap around the glass. No screw is visible from the front.
- **Easy to open.** The back cover slides off upwards. The cables leave through two notches at its lower edge, so they can stay plugged in.
- **The name is part of the print,** in white, flush with the front.
- **Size:** 207 x 135 x 56 mm, without the feet. It is made for the first official 7 inch display (800 x 480) with a Raspberry Pi 3. The newer Touch Display 2 does not fit.

![Back of the black case: the cables leave through two notches at the lower edge of the cover](docs/images/case-black-back.jpg)

### A white case that you can buy

| At an angle | From the front | From the side |
| --- | --- | --- |
| ![White case at an angle](docs/images/case-white.jpg) | ![White case from the front](docs/images/case-white-front.jpg) | ![White case from the side, with the network and USB sockets](docs/images/case-white-side.jpg) |

Modelled after the OneNineDesign case for the first official 7 inch display and a Raspberry Pi 3. This project has no connection to its maker.

All pictures of the cases are rendered, with example values on the display. The printed black case differs a little: it is 1 cm deeper, has more slots for air, and stands on feet that reach out at the back.

## Three ways to get the numbers

You choose per network, on the display under **Mesh setup**. What must be switched on for each page, in the plugin, at the gateway and at the display, is in [What to switch on, and where](docs/WHAT-TO-SWITCH-ON.md).

| | Through OpenClaw | Network (WiFi or cable) | USB cable |
| --- | --- | --- | --- |
| Use it when | [openclaw-meshtastic](https://github.com/fintlp/openclaw-meshtastic) or [openclaw-meshcore](https://github.com/fintlp/openclaw-meshcore) uses the node | nothing else uses the node | nothing else uses the node |
| You need | [pairing with a code](docs/OPENCLAW.md) | IP address and port of the node (Meshtastic 4403, MeshCore 5000) | the node plugged into the Raspberry Pi. MeshCore only with the USB build of its firmware |
| [Map with distance rings](docs/OPENCLAW.md#the-map) | yes, off at first | yes, off at first | yes, off at first |
| [Street map](docs/OPENCLAW.md#a-street-map-behind-it) | yes, off at first, your gateway loads it once | yes, off at first, the station loads it once | yes, off at first, the station loads it once |
| [Satellite picture](docs/OPENCLAW.md#a-satellite-picture) | yes, off at first, your gateway loads it once | not yet: making it needs too much memory for a small Raspberry Pi | not yet: making it needs too much memory for a small Raspberry Pi |
| [What happened](docs/DESIGN.md#what-happened) | yes, new stations once the [list of stations](docs/OPENCLAW.md#the-list-of-stations) is on | yes | yes |
| Radio warnings, on the page What happened | yes, if [radio warnings](docs/OPENCLAW.md#history-and-warnings) are on | not yet: the plugin works them out | not yet: the plugin works them out |
| Node pages | no: the plugin sends only the main numbers | yes | yes |
| Messages on the display | yes, off at first, [allow a channel](docs/OPENCLAW.md#messages-of-a-channel) | yes, off at first | yes, off at first |
| [Reply on a channel](#reply-from-the-display) | no: the station has no way to send through OpenClaw, on purpose | yes, off at first | yes, off at first |
| [Direct messages](#direct-messages), also [written first](#new-message) | no: they never leave the gateway | yes, off at first | yes, off at first |
| [Tools](#tools) | no: the station has no way to send through OpenClaw, on purpose | yes, sending off at first | yes, sending off at first |
| [An amateur radio](addons/radio/README.md), an add-on in trial | no: OpenClaw does not read this radio | not yet: only the programming cable of the radio is tried | yes, with a radio of its own |
| [Pages of the radio amateurs with an RTL-SDR stick](addons/sdr/README.md), an add-on in trial | yes | yes | yes |
| [Passes of amateur radio satellites](addons/satellites/README.md), an add-on in trial | yes | yes | yes |
| History | yes, if the station history of the plugin is on | yes, starts with the first full hour | yes, starts with the first full hour |

**A node serves one connection at a time.** Over the network the station never changes a node. If it reads a node over the network or USB while an app or program uses it, they push each other off. The station refuses this for a network that OpenClaw reports ([how to give it a node of its own](docs/OPENCLAW.md#a-node-of-its-own-for-one-mesh)), and it tries again only slowly when it loses a node.

Several nodes of one network are possible: **Mesh setup**, **Add**. One of each network can come through OpenClaw, and the station reads the others itself. What two of them hear appears once: a message says **Heard by** and the names of the nodes, and a station has one mark on the map.

Meshtastic devices with the colour screen, for example a T-Deck, refuse the network connection. USB works, but the screen and the station share the messages, so some are missing on the screen.

## Several nodes and radios

Up to six sources stand side by side in the line at the top: nodes, radios and sticks together. A tap on one shows only this one.

- **One more node:** **Mesh setup**, **Add**. Choose the network, then network or USB, then a name.
- **Each by itself:** every node has its own numbers, history, channels, stations and warnings.
- **What two of them hear appears once:** a message says **Heard by** and the names of the nodes, and a station has one mark on the map.
- **Together with OpenClaw:** it delivers one node of each network, and the station reads the others itself.
- **Two USB cables with the same name** are told apart by their socket.
- **More names than fit:** pull the line at the top with a finger.

With little free memory, the station adds no more sources. A Raspberry Pi 3 gives 1.2 A for all its USB sockets together, so several devices need a hub with its own supply. This is tested with pretend nodes and radios, not yet with real ones side by side.

## A radio beside the meshes

![The station between a handheld amateur radio and a MeshCore node. A rendered picture with example values](docs/images/station-node-radio.jpg)

With the add-on [Radio](addons/radio/README.md), a Radtel RT-950 Pro with the [Ferrite](https://github.com/FerriteFW/ferrite) firmware stands in the line at the top, beside the meshes. It is connected with its programming cable.

![The overview with both meshes and the radio. All values are invented](docs/images/radio-overview.png)

- **At a glance:** the overview shows what each receiver is tuned to, with a green light on the one that hears something.
- **Who was heard** while nobody was in the room, with name, signal and length. No sound is recorded.
- **Tune it with a tap:** a channel, a zone, or a frequency that you type.
- **APRS:** the stations with distance and direction, also on the map, and the messages to read.
- **ACARS, experimental:** the short messages between aircraft and their airlines. Off at first, at your own risk, because in many countries messages that are not meant for you are protected.
- **It never transmits.** Only a short list of requests may go to the radio, and none of them presses the transmit key.
- **Up to three radios,** each with a name, for example one on APRS and one on the pager. If two of them have changed cables, the station notices it and tunes neither.
- **Without a mesh, too:** a station with only a radio works, with the street map.

It is in trial and not part of a release: you install it with SSH, from a copy of this repository. What is tried with a real radio, and what is not, is in [its guide](addons/radio/README.md).

The add-on [Pager](addons/sdr/README.md) lists what DAPNET sends, the paging network of the radio amateurs. It needs an RTL-SDR stick, only receives, and finds out by itself how far the stick is off its frequency. It is in trial and not tried with a real stick yet.

The add-on [Satellites](addons/satellites/README.md) shows when the ISS and nine other amateur radio satellites pass over, and what to set on your radio. It needs no radio, and it is in trial, too. How to make a page of your own is in [docs/ADDONS.md](docs/ADDONS.md).

**Thank you, Ferrite!** This page exists because [Alex Harvey](https://ferritefw.dev) created [Ferrite](https://github.com/FerriteFW/ferrite), a free firmware for the RT-950 Pro, and published how other programs can talk to it. If you own this radio, have a look at Ferrite, and if you like it, [buy its creator a coffee](https://buymeacoffee.com/infamy).

The picture at the top of this section is drawn on a computer. The radio follows photos of the RT-950 Pro, without the name of its maker. The screen of the radio is drawn by the simulator of the Ferrite project, with invented channels. It belongs to that project and is not under the MIT licence.

## Messages and tools on the display

**Messages on the display** shows the newest message of the channels you choose at the bottom of the overview, and all of them on the page Live of the mesh, next to the numbers. The page Messages shows the newest one large. There is a switch per channel under **What to show**, **Channels**, and all are off at first, because everybody in the room can read the display. Direct messages have [their own switches](#direct-messages). When the station reads the node itself: a MeshCore node hands out each message only once: if you switch a channel on, the station takes all messages from the node, and an app that you connect later does not get them.

### Reply from the display

![Reply on a channel: four quick answers and Write your own](docs/images/reply.png)

![The keyboard with its 40 emojis](docs/images/emojis.png)

For a node that the station reads directly, you can answer on a channel. It is off at first, and three things are needed:

1. **What to show**, **Channels**: the channel is switched on, so that you can read it.
2. **What to show**, **Replies**: switch on **Reply on channels**, then the channel under **Channels to write on**.
3. If not everybody at the display may send, also switch on **Ask for the PIN each time**.

Then the page Messages has the button Reply to. A tap on an earlier message answers that one. Choose one of four quick answers, which you can change in the settings, or write your own, also with emojis behind the key 😀. The line under your text shows how long it may be, how long one transmission takes, and the name that others see: the name of your node.

- **Everybody with the key of the channel can read it.** On a public channel these are strangers, too.
- **At most one message in 30 seconds and 20 in an hour** for each node, and none while the radio channel is 40 % busy or more.
- **Meshtastic** tells whether another node has repeated your message. If none did, your node sends it again, up to three times in all. "Sent and heard" does not mean that somebody has read it.
- **MeshCore** does not confirm messages on a channel. The station can only say that the node has taken it.
- When the connection breaks in this moment, the display says Not sure. The station never sends a message a second time by itself.

#### Write Chinese

![The Chinese keys: the letters jintiantianqi, and the characters for them in the row above the keys](docs/images/chinese.png)

Switch on **What to show**, **Chinese on the keyboard**. The keyboard for messages then has a globe key.

- Type how it sounds in Latin letters (pinyin), without tones: `nihao` for 你好. For ü type `v`.
- **Space** takes the first suggestion. A tap takes another one, and **›** shows more. The first letters of a word are often enough: `nh`.
- The globe leads back to the Latin letters and the numbers.
- A Chinese character counts 3 bytes, so a message has room for a third of the characters.
- Simplified characters only. The 40,000 words are on the station, and nothing you type goes to the internet.

### Direct messages

![A direct message after the PIN, with Reply to](docs/images/direct-message.png)

Messages that somebody sends to your node alone. The station can show them for a node that it reads directly. Through OpenClaw they never leave the gateway. **What to show**, **Direct messages** has these switches:

| Switch | At first | What it does |
| --- | --- | --- |
| Show direct messages | off | They appear on the page Messages with the mark Direct, also when you chose one channel for this page |
| Hide the text until the PIN | on | Everybody sees who wrote and when. A tap and the PIN show the text of this one message |
| Reply to direct messages | off | You can answer, with the same limits as on a channel. The PIN is not asked a second time while the message is open |
| Write to somebody first | off | You can start a direct message, see [New message](#new-message) |
| PIN before each of these | on | Without it, everybody at the display can write to every person that your node knows |

- **Meshtastic:** a direct message is private only when it is encrypted with the keys of the two nodes. Older nodes and nodes in the mode for licensed radio amateurs send it so that others can read it. The station then says Not private and does not answer it. When your node cannot encrypt an answer for just this receiver, it refuses to send it.
- **MeshCore:** your node takes direct messages only from its contacts. It hands out each message once: with this switch the station takes them all, and an app that you connect later does not get them.
- **Delivered** means that the other node has confirmed it, not that somebody has read it. With MeshCore the station waits a minute for this and does not send again.
- The messages are in memory only, at most 20 for each node and for one day. Switching it off deletes them, and so does a restart. When you set up another node, the switch goes off.

### New message

![Choose who gets the message: a channel, a favourite with a star, or another person](docs/images/new-message.png)

**New message** on the page Messages starts a message without one to answer, for a node that the station reads directly. Choose who gets it, write the text, and tap **Send**.

- **A channel** is on the list when you may [reply](#reply-from-the-display) on it. It needs no other switch.
- **A person** is on the list when **Write to somebody first** is on under **What to show**, **Direct messages**. This needs the switches to show direct messages and to reply to them, because otherwise you would not see the answer. The station asks for the PIN before each message, unless you switch that off.
- **Favourites** of your node come first and have a star. You mark them in the app of the node. Everybody can give a node any name, so this star is the best sign that you write to the right one. When a name is used twice, the station says so before you write.
- **No key yet** means that your node does not know the key of this station. The message would not be private, so the station does not send it. Meshtastic nodes send their key along with their name, so it often comes by itself after some time.
- **MeshCore:** the list shows the contacts of your node. The other node must have yours as a contact, too. Otherwise it cannot read the message, and you see Not confirmed.
- Repeaters, routers, rooms and sensors are not on the list, and neither are Meshtastic nodes that were heard over the internet.
- The [limits of the replies](#reply-from-the-display) count here, too: together at most 1 message in 30 seconds and 20 in an hour. To a person who has not answered you can send 3 messages in a day.

**When your agent has a node of its own** in the mesh, you can write to it like to a person. The agent sees only which node writes, not who stands at the display. So leave the PIN on, and do not make the node of the station an owner of the agent.

### Tools

![Trace route: each radio on the way there and back, with its signal](docs/images/trace.png)

The page Tools of a mesh, for a node that the station reads directly:

| Tool | What it does | Meshtastic | MeshCore |
| --- | --- | --- | --- |
| Trace route | shows each radio on the way to a station and back, with the signal of each hop | the station answers itself | only repeaters and room servers answer. For all others you see the way up to the last repeater |
| Who is around me | asks once who hears your node directly, and shows the signal both ways | nodes with your main channel answer | repeaters and sensors answer, the nodes of people do not |
| Signal finder | shows the signal of one station large, with the last half hour, while you move an antenna | listens. A button asks for a signal now | the same. The button only for repeaters and room servers |

Trace route, Who is around me and the button of the signal finder send on the air. They are off at first: **What to show**, **Tools**, **Send requests on the air**. There you can also ask for the PIN each time.

- **At most one request in 35 seconds and 10 in an hour** for each node, and none while the radio channel is 40 % busy or more. The other nodes answer on the air, too, so do not trace for fun on a busy mesh.
- **"Unknown"** is a radio that does not tell its name or that your node does not know. With MeshCore two repeaters can look the same in a route. Then you see both names.
- **No answer** does not prove that a station is off. One packet lost on the way is enough.
- The signal finder stays open for 15 minutes without a touch.

### A notice board at home

1. Make a channel with its own key on your nodes, for example "Family", also on the node that the station or OpenClaw uses.
2. Let the station see it: through OpenClaw, [allow the channel](docs/OPENCLAW.md#messages-of-a-channel) first, or [let the station choose](docs/OPENCLAW.md#choose-the-channels-at-the-station).
3. On the display: **What to show**, **Channels**, switch it on. Then choose it as the channel of the page Messages, and Messages as the first page. With **Hide the menu on Messages**, only the messages, Read and Menu are left. That is not a lock: Menu opens the other pages.

   ![The notice board without a menu: a large message, Read and Menu](docs/images/messages-only.png)

What somebody sends on that channel then appears large, and stays marked as new until somebody taps Read. Only people with the key can write there. The station does not tell the sender that the message was read. If it reads the node directly, you can [reply from the display](#reply-from-the-display).

With the menu, the page has a choice at the top as soon as there is more than one kind of message: All, Direct for the direct messages, and each channel. A number shows new messages in the others.

![The choice at the top of Messages: All, Direct and two channels, one with a new message](docs/images/messages-choice.png)

The station keeps the messages for 24 hours, in memory only. After a restart, the page starts empty for a node that the station reads itself. Messages of channels through OpenClaw come back in about a minute.

![Messages without messages, right after a restart](docs/images/messages-empty.png)

If the display gets darker at night, a new message can make it bright for half a minute: **Display**, **Brightness**, **Brighter for a new message**. This is off at first.

## Updates

- **Station update** shows the installed and the latest version and what is new. It gets the published release of this repository, checks its signature and files, and goes back by itself if the new version does not start. If a version also needs new system files, the update runs its installer, which takes a few minutes longer. **Earlier version** undoes it.
- **System update** installs all waiting updates of the operating system. Debian's security updates install themselves every day.
- **Every week**, in the night to Sunday, the station looks for both kinds of updates. Each kind has a switch **Install automatically**. When it is on, the station installs what it finds, with a restart if the system needs one. When it is off, a note at the top of the display tells you. At first it is on for system updates and off for station updates.
- On a node, nothing is ever installed by itself.

## Before you unplug it

![The question before the station shuts down](docs/images/shut-down.png)

Shut the station down first, or the memory card can be damaged: cog wheel, PIN, **Display, restart**, **Shut down**. Wait until the green light on the Raspberry Pi stays off, or one minute if you cannot see it. The red light may stay on. Then unplug the power. To start the station again, plug it in.

## Nodes on USB: backup and firmware

Optional, for spare and test nodes: with `sudo bash install.sh --flash` the station can also save a node, install an approved firmware and go back to a backup. See [docs/FLASHING.md](docs/FLASHING.md).

## How it works

![The parts of the station and the ways between them](docs/images/architecture.svg)

The station shows: numbers come in, and nothing goes on air, except what somebody starts at the display after you have switched it on: a reply, or a request of the page Tools. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains the parts, the ways and the borders of trust.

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

[MIT](LICENSE). The fonts, libraries and programs it uses keep their own licences, all listed in [docs/LICENCES.md](docs/LICENCES.md). The installer downloads the [Meshtastic library](https://pypi.org/project/meshtastic/), which is under GPL-3.0. That matters only if you pass on a finished station or a memory card. The add-ons use data and programs of others, too, and they are in the same list. This is an independent project, not made or endorsed by Meshtastic, MeshCore, OpenClaw, Raspberry Pi, Radtel or Ferrite. The names belong to their owners.

## No warranty

You get this software for free and as it is, without any warranty or guarantee: not that it works without faults, not that its numbers are right, and not that it fits your purpose. To the maximum extent permitted by applicable law, the authors are not liable for any damage or loss from using it.

Two pieces of advice, not conditions of the licence: do not rely on it where people or property could come to harm, for example for emergency calls. And check the rules for radio where you live, because you are responsible for what you send.

This is a summary in plain words. What counts is the text of the [MIT licence](LICENSE).

## Support

If you like the station, you can [buy me a beer](DONATE.md).
