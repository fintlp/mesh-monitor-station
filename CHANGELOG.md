# Changelog

## 2026.12.10

- **Several add-ons side by side,** each with its own tab. Until now there was room for one. An add-on that is already installed goes on as before. How to make a page of your own: [docs/ADDONS.md](docs/ADDONS.md).
- **An add-on can put marks on the map,** for example repeaters or APRS stations. Each kind has a key that switches it on and off, and a tap on a mark tells more. The map then also appears without a mesh, with the station in the middle. Without such an add-on, the map is as before.
- **Add-on Satellites, in trial:** when the ISS and nine other amateur radio satellites pass over, their way across the sky, and what to set on your radio for both directions, with the Doppler shift. It is not part of the release: [addons/satellites](addons/satellites/README.md).
- **New page What happened,** in place of Warnings: one list with the newest on top, and what is wrong now above it. It tells when a node or the WiFi was gone and came back, when the power was too low or the computer too hot, when it started again, which version was installed, and which stations are new. It works in all three ways, over the network, USB and OpenClaw, and there is nothing to switch on. The radio warnings of OpenClaw are in the same list.
- The list goes back 30 days and survives a restart. The names of new stations are in memory only, so after a restart you see how many there were, but not who. For the first day the station only learns who is there. Through OpenClaw, new stations need the switch **List of stations**.
- The page Live shows the newest message on top, like the page Messages. Until now it was at the bottom, like in a chat.
- **Too much noise is orange in the chart, too.** While a warning about noise is open, the page Radio shows its limit as a dotted line, and only what is over it is orange. The word next to the number says "too high". All else in the charts stays black and white. The line needs the skill `mesh-station-connect` of this version, and the warnings of the plugins. Without them, the charts look as before.
- **Satellite picture on the bright display:** stations, names and the home sign are light with a dark edge, as on the dark display. Until now the marks were dark on a dark picture, and stations of the last hour were hard to see.
- **A calmer start:** the name and one thin progress bar, white on black, from the first moment to the first page. It takes the place of the dots and of the start animation, so the numbers come about five seconds earlier. The switch **Start animation** is gone, because there is nothing left to switch off.
- **The satellite picture reaches as far as the map,** 1000 km to each side instead of 130, and ends softly. It is finer the nearer you look: 1 km, 250 m and 25 m per pixel. The gateway still loads about 100 MB once, now also from the Sentinel-2 mosaic of Sentinel Hub, and the station keeps a bit more than 1 MB. To get it, run `mesh-station.py map satellite on` again, or ask your agent. This needs version 1.5.0 of the skill `mesh-station-connect`.
- In trial, as an add-on: the page [Radio](addons/radio/README.md) has a page for each receiver now, with bigger numbers, a scale for the signal, the tone, the last calls, and all receivers in the line at the top with their activity of the last minute. A receiver can be switched off, too.
- In trial, as an add-on: the page [Radio](addons/radio/README.md) also lists the APRS stations that the radio has heard, with distance, direction, text and weather. It uses the same connection, so KISS stays off. A tap on a station shows its course, height, wind and rain, too, and **Mail** shows the APRS messages to and from the radio. The station can only read both lists: it cannot send a beacon or a message. Showing and tuning are now tried with a real radio, the APRS list only with a pretend one.
- The same add-on lists the messages of DAPNET, the paging network of the radio amateurs, while the radio decodes them. Pages of other networks never reach the display, and none is kept. And with your locator, a radio without GPS reception knows where it is, for the distances. It never sends this place.
- The same add-on can show the APRS stations and the channels with a place on the map, and a tap on such a channel tunes the radio. Off until you install it with the word `beside`.
- Its list of channels shows with arrows that there are more zones than fit into the line, and begins at the chosen one. With a mouse, a click on an arrow or the wheel moves the line. Until now a mouse could not reach the zones behind the edge.
- **With a mouse, hold and pull** moves every list and every line of keys, as a finger does. Until now that needed a wheel or the thin bar at the right.
- **With a keyboard, Tab stays where it is** when the page gets new numbers. Until now it went back to the first key every few seconds, or twice a second on the page Radio.
- The same add-on can tune one receiver along with an FM satellite while it passes, and bring it back at the end. It only listens. It needs a page that knows the passes, and starts only with a tap. Tried with a simulator only.
- The same add-on shows the pictures that the radio has received by SSTV, for example from the International Space Station, and keeps the last 20 until somebody deletes them. SSTV has to be opened on the radio. The station may read these pictures in the memory of the radio and nothing else there. Tried with a pretend radio only.
- **USB on a Raspberry Pi 3 or Zero 2 W:** the station switches off a fast mode of the USB driver that gave warnings with a node on USB, and that others blame for a computer that hangs or restarts again and again. Restart once after the update, **Restart** in the settings, so that it takes effect. Other models stay as they are. More in [When something fails](docs/ARCHITECTURE.md#when-something-fails).

## 2026.12.9

- **A new look.** Calmer keys, fewer colours, one typeface for buttons and numbers, and words in normal letters instead of capitals. Green is fine, orange needs your attention, yellow is the main action, and a dark key is what you have chosen. On the map, MeshCore stations are brown diamonds now.
- **Bright, dark or auto:** new page **Appearance** under **Display, restart**, and a step in the setup assistant. Auto is bright by day and dark at night, with the same times as **Brightness**. It also works with a display whose brightness the station cannot change. **After the update your display is on auto, so it is bright by day.** Choose Dark to keep it dark.
- **An envelope** at the top right shows how many messages are new, on every page with the clock. It never shows who wrote or what. A tap opens Messages.
- **What to show** is tidier: the choice of the first page says that the display returns to it after two minutes, and no line moves when you change it. **Hide the menu on Messages** is now further down, with the other settings of that page.
- **New message** on the page Messages: write first, without a message to answer. Choose a channel that is switched on for replies, or a person that your node knows. Your favourites come first with a star, then the last ones heard, and **Find** searches for a name. Only for a node that the station reads directly, not through OpenClaw.
- To channels it works at once where replies are on. To a person it is off at first: **What to show**, **Direct messages**, **Write to somebody first**, with the PIN before each message unless you switch that off. **This changes the security behaviour:** until now a direct message from the station could only answer another one. A message goes only to a station whose key your node knows, at most 3 to one that has not answered, and it counts for the same limit as the replies. When a name is used twice, the station warns you before you write.
- Write Chinese on the display: a globe key on the keyboard for messages. Type how it sounds in Latin letters (pinyin), and choose the characters in the row above. Works without internet. Off at first: **What to show**, **Chinese on the keyboard**. The switch is there once you can write messages.

## 2026.12.8

- Set up a new station without SSH and without a command line: write Raspberry Pi OS Lite to a card, copy the file `vendor-data` onto it, switch on. The display shows the installation, and it goes on after a power cut.
- You choose the PIN of the settings on the display. The installer no longer asks for it.
- A station update can also bring new system files and libraries, so later releases do not need `install.sh` by hand any more. In the night, such a version waits for your tap. **Earlier version** puts the old system files back, too. A station with 2026.12.7 or older has to tap **Station update** twice this one time: first for the program, then for the system files.
- Fixed: with a normal monitor and no mouse, the display stayed black. The station starts there now, and a mouse can be plugged in later.
- Fixed: after a station update, the security check could not compare the files of the station.
- The page STATIONS lists every station that your radio knows, not only the last 20: name, kind with a symbol, signal, battery, how many hops away, and when it was heard. It holds the 500 stations heard last, as many as the map. Buttons show only the last hour, only stations heard directly, or only routers and repeaters.
- The list also works through OpenClaw. It is off at first, with a switch on the gateway and one at the display: `mesh-station.py stations on`, or ask your agent, then **What to show**, **List of stations**. It sends names, also of stations without a position, but no ids, keys or positions. This needs version 1.4.0 of the skill `mesh-station-connect`, and no new version of the plugins.
- Reply on a channel from the display: tap **REPLY TO** on the page MESSAGES, then a quick answer or your own text. Only for a node that the station reads directly, not through OpenClaw. Off at first: **What to show**, **Replies**, with a switch for each channel, and with the PIN before each message if you want. At most 1 message in 30 seconds and 20 in an hour for each node. **This changes the security of the station:** until now it could send nothing on the radio. It still sends nothing by itself.
- Direct messages to a node that the station reads directly, on the page MESSAGES. Off at first: **What to show**, **Direct messages**. The text stays hidden until somebody enters the PIN, unless you switch that off. With a third switch you can answer. A message that others can read, too, is marked NOT PRIVATE and cannot be answered. Until now the station dropped all direct messages. Through OpenClaw they still never leave the gateway.
- The keyboard for messages has 40 emojis, behind the key 😀. One emoji counts 3 or 4 bytes of the text, and the line below the text counts them.
- The page MESSAGES has a choice at the top: **ALL**, **DIRECT** for the direct messages, and one button for each channel. It stays while you look at other pages, until you tap the home symbol or nobody has touched the display for two minutes. The others show the number of their new messages. With only one of them there is no choice, and the notice board without a menu stays as it was.
- New page **TOOLS** for a node that the station reads directly, not through OpenClaw. **Trace route** shows each radio on the way to a station and back, with its signal. **Who is around me** asks once who hears your node directly. **Signal finder** shows the signal of one station large while you move an antenna. The signal finder only listens. What sends is off at first: **What to show**, **Tools**, with the PIN each time if you want. At most 1 request in 35 seconds and 10 in an hour for each node. **This changes the security of the station:** it is a second way to send on the radio, next to replies.
- **strong**, **good** or **weak** stands next to the signal of a station that your radio hears directly. It says how much is left before the radio could no longer read it, and counts the settings of your mesh. Nothing to switch on. For a node behind OpenClaw this needs a later version of the plugins, too.
- Weather from the mesh: when stations with a sensor send temperature, humidity or air pressure, the page STATIONS has the button **WEATHER**, with the values of the last 24 hours. Only on Meshtastic. MeshCore tells them only when somebody asks over the radio, and the station does not do that. Through OpenClaw it comes along with the list of stations, with the same two switches, and needs a later version of the Meshtastic plugin.
- What fills the channel: the page TRAFFIC has the new choice **KINDS**. It shows how many messages, positions, telemetry and other packets your node heard in the last 24 hours, only as counts, without senders. For a node behind OpenClaw this needs a later version of the plugins.
- **Brighter for a new message**, a switch on the page **Brightness**: at night the display gets as bright as on the day for half a minute when a message arrives, at most once in two minutes. Off at first. It needs **Darker at night** and a display whose brightness the station can change.
- A page of the settings starts at its top. Before, it could open in the middle when you had scrolled down on the page before.
- The signal of a station is shown only when your radio hears it directly. With a hop in between, it was the signal of the last radio on the way.
- The map no longer shows the id of a Meshtastic station that has not told its name. Such a station has no name there now.
- A node of its own for one mesh, while the other one still comes through OpenClaw: `mesh-station.py mesh meshtastic off` on the gateway, or ask your agent. OpenClaw then sends nothing of that mesh, and you choose the node at the display under **Mesh setup**. Before, the station refused this as long as OpenClaw sent both. It must be another node than the one OpenClaw uses. This needs version 1.4.0 of the skill `mesh-station-connect`.
- A street map or satellite picture belongs to the mesh whose region it shows. When you leave that mesh out, it is deleted on the station, and a mesh that is left out no longer decides the region. This needs version 1.4.0 of the skill `mesh-station-connect`.
- Pairing OpenClaw with another station starts with everything off there: channels, the list of stations and the map. Before, it took over what you had allowed for the station before. The same station keeps it with a new code. This also needs version 1.4.0 of the skill.
- Loading a street map or a satellite picture leaves no `__pycache__` in the folder of the skill any more. OpenClaw took it for a local change and updated the skill only with `--force`. If that happens with version 1.3.0 or older, `--force` is safe: the pairing and the maps are not in that folder.
- The map says when a mesh is missing because nothing was heard: "MeshCore: last station 9 d ago", in the line below the map. Before, its stations were just not there.
- When the two maps can't be put together because one radio has no position, the map tells you to set its centre. Before, it always asked for a new skill.
- The map shows up to 500 stations of each mesh, the ones heard last. Before, it was 300. This needs version 1.4.0 of the skill `mesh-station-connect`. When a mesh has more, the line below the map says that some are left out. Before, it called them "without a usable position".
- The first channel of Meshtastic often has no name of its own. The display says "Primary channel" now instead of "Channel 0", or the name that the apps show, for example LongFast, when the plugin tells it. The channel stays switched on.
- The scroll bar is thin and dark, so that it suits the page.
- A node on USB connects within seconds after you plug it in. Before, it could take up to 10 minutes. A node that is plugged in but does not answer, and a node on the network, are still tried more and more slowly.
- **Shut down** next to **Restart** on the page **Display, restart**, with the PIN. Use it before you unplug the power, because that can damage the memory card. The display asks first, and says when you can unplug it and how to start the station again.
- The page MAP also works without OpenClaw, for a node that the station reads over the network or USB: names, distance and direction of the stations that share a position. Off at first: **What to show**, **Map**. The coordinates stay in the program that reads the node.
- The street map works for such a node, too: **What to show**, **Map**, **Street map**. The station loads about 10 MB once, only after you tap **LOAD IT**, and then needs no internet. The server of the map sees your internet address and the region. **This changes what the station loads from the internet:** until now only updates and firmware. The satellite picture still needs OpenClaw.
- If your node does not know its position, show it on the street map: **Centre of the map**, then **THIS IS MY PLACE**.
- The table "Three ways to get the numbers" in the README now has the map, and says why a way cannot do something.
- The README and the page **Help and about** say in plain words that the software comes without warranty. The licence is the same as before: MIT.
- The page MESSAGES without messages says that the station keeps them in memory only, and what a restart does. The choice at its top stays at the top then.
- In trial, as an add-on: the page [RADIO](addons/radio/README.md) shows the three receivers of a Radtel RT-950 Pro with the Ferrite firmware, tunes them, and lists who was heard in the last 24 hours. Not in the update, you install it from the source. Not tried with a real radio yet. **This changes the security of the station, only if you install it:** the station writes to the USB port of a radio. What it may say there is a short list, and nothing on it transmits.
- An add-on that root has installed can take taps from its own page. Without such an add-on the station refuses them.

## 2026.12.7

- Choose the channels at the station, also for a node behind OpenClaw: you permit it once on the gateway, and then every channel has its switch under **What to show**, **Channels**. Only the messages of channels that are switched on leave the gateway, and never direct messages. Off at first: `mesh-station.py channels station-on`, or ask your agent. This needs version 1.3.0 of the skill `mesh-station-connect`.
- The page **Channels** says for each mesh whether its node is read by the station or through OpenClaw, and what to do when OpenClaw does not store the messages of channels.
- A tap on the WiFi sign next to the time opens the page **Network**, after the PIN when the settings are locked.
- A network cable has its own sign next to the time. With a cable and WiFi together you see both.
- The page **Network** has two sections now, **Cable** and **WiFi**. Each one shows if it is connected and has its own address, from the router or entered by hand. With both connected it says which one the station uses. That is the cable, and the WiFi stands by.
- A new menu. At the top you choose the mesh: OVERVIEW, MESHTASTIC or MESHCORE, and the choice stays on every page: numbers, MESSAGES, MAP and WARNINGS. At the bottom you choose what you see. While you look at one mesh, the other one shows a number for new messages there and an orange dot for a warning.
- A home symbol at the lower left brings you to the overview from everywhere, also from the settings.
- The page MAP shows both meshes on one map, MeshCore as violet diamonds. A tap on **ALL** fits all stations of the first mesh into the picture, the next tap those of the second. This works with a street map or satellite picture, or with version 1.3.0 of the skill `mesh-station-connect`. The gateway then also sends how far the two radios are apart.
- **MAP** as the first page, a third choice under **What to show** once the map is on. The display then goes back to the map after two minutes without a touch, and to the numbers when no stations arrive.
- The button **ALL** on the page MAP shows every station now, also the far ones. Before, it left out the farthest fifth. The page still starts with the view near you, and **NEAR** brings you back to it.
- The street map and the satellite picture load on a Mac with the Python that comes with macOS, too. Before, the skill stopped there with `TypeError: zip() takes no keyword arguments`.
- After pairing, the skill guides you through what the display may show: messages, the map, and streets or a satellite picture. It asks before each one, and everything stays off without a yes.

## 2026.12.6

- A shorter menu: OVERVIEW, MESSAGES, MAP and WARNINGS. The two meshes have no button of their own any more. A tap on a mesh in the overview opens its pages, with a switch to the other mesh and BACK. The map shows the mesh that you chose there, and the other way round. All buttons fit on an upright display now, too.
- **Hide the menu**, a new switch under What to show for a display with MESSAGES as the first page: only the messages, READ and MENU are left. MENU brings the other pages back until nobody has touched the display for two minutes. It is off at first, and it is not a lock.
- **Numbers on the overview** has its own switches for each mesh now. Your choice from before counts for both until you change it.
- The page MESSAGES says when its mesh has no connection, and since when if that is known, because new messages may then be missing.
- A tap on the latest message in the overview opens the page MESSAGES.
- A street map behind the stations on the page MAP: main roads, waters, borders and towns from OpenStreetMap. Your gateway cuts out your region once, about 10 MB, and sends the station less than 1 MB. It then lies on the card and works without the internet. A button switches between MAP and RINGS. Off at first: ask your agent, or run `mesh-station.py map streets on`. With it, everybody at the display sees where you are. This needs version 1.2.0 of the skill `mesh-station-connect`.
- A satellite picture as a third choice of the same button, SAT: without clouds, from ESA WorldCover 2021. One pixel is about 25 m near you and 200 m further away. Your gateway loads about 100 MB once, and the station gets less than 1 MB. Off at first: `mesh-station.py map satellite on`.
- The station finds its way back into the WiFi. When a router refuses the login once, for example during its own restart, the system took the saved password for wrong and never tried again. Now the station tries the networks it knows after one minute and then every five minutes. It keeps the last lines of the log about it in `/var/lib/mesh-station-admin/wifi-lost.log`, for root only.
- A WiFi sign with three arcs next to the time, or CABLE. When the connection is gone, the light at the top says NO WIFI, and the overview says what to do.
- WiFi: a network that the station knows needs only a tap, without the password. The password you type is hidden, with the switch **Show password**.
- The page after an update closes by itself after a minute when all went well. A failure stays until you tap OK.
- The settings page WiFi is now **Network**, and has the new line **Address**: the address of the station comes from the router (DHCP), or you enter it with network mask, router and name server. When the router does not answer with the new settings, the old ones come back. Another WiFi starts with DHCP again.

## 2026.12.5

- Messages of channels through OpenClaw: you allow a channel on the gateway, public or private, and switch it on at the display. Both are off at first. Direct messages never leave the gateway. A new message takes about a minute. This needs version 1.1.0 of the skill `mesh-station-connect`, and no new version of the plugins. (#17)
- New page MESSAGES: the newest message large, the earlier ones below. New ones stay marked until somebody taps READ. As the first page it makes a notice board, for example for the family with a private channel.
- New settings page **What to show**: the first page, the numbers on the overview, the channels, and the channel of the page MESSAGES. The switches for the channels moved there from Mesh setup.
- New page MAP: the stations around your radio with distance rings. Zoom with two fingers, move with one, and tap a station for its name, distance, direction and when it was heard. Stations close together are one mark with a number. Off at first, with a switch on the gateway and one at the display. No coordinates are sent, and no map is loaded from the internet. Only for a mesh through OpenClaw.
- **Help and about** is now the button HELP at the top of the settings.
- Connect the station to OpenClaw by chat: you take a photo of the page with the code, send it to your agent, for example by WhatsApp, and the agent does the rest. It uses the new skill `mesh-station-connect`. The page says when a mesh is switched off on the display, and it closes by itself when the first numbers are here.
- One command instead of four: `mesh-station.py connect` checks everything before it uses the code, pairs, sends, and creates an automation in OpenClaw that sends every minute. New are also `check`, `status` and `disconnect`. On a Mac, no second permission for the local network is needed if the gateway already has it.
- The file `mesh-station.py` moved from `gateway/` to `skills/mesh-station-connect/`. A station that is already bound keeps working.
- LINK UNKNOWN: when a plugin does not tell whether its node is connected, the display says so, and the light at the top shows DATA OK instead of ALL OK.
- A mesh that is set to "No node" stays hidden, also when OpenClaw sends its numbers.

## 2026.12.4

- A tap on a mesh in the overview opens its new page LIVE: the numbers on the left, the messages on the right like in a chat. Without messages it shows the stations that were heard last. (#20)
- LOW POWER and TOO HOT: the light at the top and the overview warn when the power supply is too weak or the computer slows down because of heat. (#23)
- A node that refuses the network connection gets its own words, with the hint to use USB. (#24)
- New pages for nodes that the station reads directly over the network or USB: RADIO, TRAFFIC, STATIONS and NODE. They show what the small display of a node shows, with trends for packets, channel load and battery. Nothing goes on air for this.
- Messages on the display: the newest message of the channels you choose is at the bottom of the overview, and a tap shows the last 20. Off at first, with a switch per channel under Mesh setup. Direct messages are never shown, and nothing is stored on the card. Only for nodes that the station reads directly. This also needs `install.sh` once more. (#17)
- The name is written Mesh Monitor Station everywhere on the display.
- A calm start: a dark screen and one line of text instead of the messages of the system, the right way up also on a turned display. The messages of the display program go to the system log, and three dots fill the time until the browser is ready. This needs `install.sh` once more, see the README.
- With only one mesh, the overview uses the whole display: it adds the noise of the last 24 hours and the latest stations.
- Languages and emojis: the display shows messages and names in all common scripts, with new fonts. Persian, Indian languages, family emojis and the flags of regions are no longer broken up, and text from right to left does not mix up the line. This needs `install.sh` once more.
- Hostile text: signs that turn the direction of a line, invisible names and piles of accents are removed. Text from the gateway goes through the same check, and numbers that are not valid can no longer stop the display. Packets that the Meshtastic library prints no longer reach the system log.
- The list of licences also names the fonts, the browser and the firmware. New guides: the system architecture and the licences.

## 2026.12.3

- **Station update** shows the installed and the available version, what is new, and a button only when there is something to install.
- Updates show their steps and a progress bar instead of "Working…", and the result stays on the display until you tap OK.
- Every week the station looks for new versions of its own software, too. System updates and station updates each have a switch **Install automatically**. When it is off, a note at the top of the display tells you. It is off for station updates at first.
- Settings that are on or off have a real switch now.
- `docs/DESIGN.md` holds the rules for the look and the words of the display.
- After **Earlier version**, new station versions wait for your tap again, so that the version you left does not come back by itself.

## 2026.12.2

First release, an early version. It runs on a Raspberry Pi 3B with the official touch display, but it has not been tested with real nodes yet. Install it with `install.sh`, see the README.

What it does: overview, history and warnings for one Meshtastic and one MeshCore node, through OpenClaw, over the network or over USB, with a settings screen, pairing by code, a setup assistant, help, signed updates, a firewall, a weekly system update, a security check, a status light, a clock, a start animation, brightness and a picture that can be turned upside down. Optional: backup, approved firmware and restore for nodes on USB.
