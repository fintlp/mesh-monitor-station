# Connect the station to OpenClaw

The computer that runs OpenClaw sends a few numbers to the station every minute. The station cannot reach OpenClaw or your nodes, it only receives. After that, [What to switch on, and where](WHAT-TO-SWITCH-ON.md) shows what each page of the display needs.

You need [openclaw-meshtastic](https://github.com/fintlp/openclaw-meshtastic) or [openclaw-meshcore](https://github.com/fintlp/openclaw-meshcore), version 2026.12.9 or newer.

Your agent is not on the mesh yet? Write to it: "Install the skill @fintlp/meshtastic-connect and connect my Meshtastic node." For MeshCore the skill is `@fintlp/meshcore-connect`.

## By chat

You stand at the display with your phone and write to your agent, for example by WhatsApp. No terminal is needed.

1. Write to your agent:

   > Install the skill @fintlp/mesh-station-connect and check if you can connect my mesh station.

2. On the display: cog wheel, PIN, **Mesh setup**, **OpenClaw**. It shows a code that is valid once, for five minutes.

   ![The code on the display](images/bind.png)

3. Take a photo of that page and send it to your agent. If your agent cannot see pictures, type the code and the address. It pairs, sends the first numbers and tells you when it is done.

Your agent must be allowed to run commands on the computer of the gateway. If it asks for an approval, you answer it in the chat, when [approvals are set up for your channel](https://docs.openclaw.ai/tools/exec-approvals).

The [skill](../skills/mesh-station-connect/SKILL.md) tells the agent to act only for you in a direct chat, never for a group or a message from the mesh. That is a rule for the agent and not a lock: a chat that other people can write to should have no access to commands at all, with or without this skill.

## With a terminal

On the computer that runs OpenClaw, in the folder `skills/mesh-station-connect` of this repository:

```sh
python3 mesh-station.py check
python3 mesh-station.py connect K7QM-2XPA-9RTD 192.0.2.20
```

`check` changes nothing. `connect` takes the code and the address from the display. `show` prints what is sent, `status` tells whether it works. If you use a named plugin account, add `--account meshtastic=NAME`. If the `openclaw` command is not found, add `--openclaw` with its full path.

## How the numbers get out

`connect` creates one automation in OpenClaw, **Mesh Monitor Station: send numbers**. OpenClaw starts the sender every minute, without a model. You see it under Automations, and you can pause it there.

**On a Mac:** macOS lets a background program reach devices in your network only after a person has allowed it at the screen. The automation runs as a part of the OpenClaw gateway. A gateway that reaches your node over the network already has this permission. Otherwise the check says "No route to host". Then allow it once under System Settings, Privacy & Security, Local Network, often the entry `node`.

**Without the automation:** `python3 mesh-station.py bind ADDRESS CODE` and `python3 mesh-station.py service install` start a background service of its own (LaunchAgent on macOS, user service on Linux). On macOS, Python then needs the permission above. On Linux, `loginctl enable-linger` keeps the service running while you are logged out.

To pair another station, get a new code there. It starts with everything off, also what you allowed for the station before. Then **Unbind** on the old one.

To stop: ask your agent to disconnect the station, or run `python3 mesh-station.py disconnect`. Then **Unbind** on the display.

## What is sent

Per network: stations heard in 1 h and 24 h, noise floor, channel load, the bot's airtime, battery, link state, hourly and daily history, and your radio warnings. Node ids and keys are never sent, and coordinates only of your own nodes, if you switch on [their GPS](#the-gps-of-your-nodes). The only names are the labels on your own warning list. Messages are sent only from channels that you allow, and names of stations only after you switch on the list or the map, see below.

It reads the gateway method `<plugin>.dashboard.snapshot` (read-only). Nothing goes on air and no model is called.

## Messages of a channel

Off at first, and with two locks: you allow a channel on the gateway, and somebody with the PIN switches it on at the display. The display cannot ask for a channel that you did not allow, unless you let it choose, see [below](#choose-the-channels-at-the-station). It needs station 2026.12.5 or newer and the skill in version 1.1.0 or newer.

Write to your agent: "Show the messages of the channel Family on my mesh station." Or in a terminal, with the number of the channel on the node:

```sh
python3 mesh-station.py channels list
python3 mesh-station.py channels allow meshtastic 1 --name Family
python3 mesh-station.py channels remove meshtastic 1
```

Then on the display: **What to show**, **Channels**.

- **Where the texts come from:** the group log of the plugin on your gateway. The plugin writes it only when `groupPolicy` admits the channel and `groupMonitorMode` is `digest`, see GROUP-LOG.md in the [Meshtastic](https://github.com/fintlp/openclaw-meshtastic/blob/main/docs/GROUP-LOG.md) or [MeshCore](https://github.com/fintlp/openclaw-meshcore/blob/main/docs/GROUP-LOG.md) plugin. Both plugins leave it off at first. Direct messages are never in it.
- **What is sent:** per allowed channel at most 20 messages of the last day, at most 5 per sender, each with the name of the sender, the time and the text. This includes messages from before you allowed the channel. No node ids and no reactions.
- **How long it takes:** the automation runs every minute, so a message appears after about a minute.
- **The number counts, not the name.** If you put another channel in the same place on your node, its messages are sent, too. So remove the permission first.
- **An older station** refuses the messages as a whole and shows the numbers as before.
- After `channels remove`, the display forgets the messages at once. If the station is off at that moment, it forgets them with the restart, because it keeps them in memory only.

### Choose the channels at the station

A node that the station reads itself (network or USB) shows all its channels under **What to show**, **Channels**, and everybody with the PIN can switch them on. For a node behind OpenClaw you decide on the gateway first. If you do not want to do that for every single channel, permit it once. Write to your agent: "Let me choose the channels at my mesh station." Or in a terminal:

```sh
python3 mesh-station.py channels station-on
python3 mesh-station.py channels station-off
```

It needs station 2026.12.7 or newer and the skill in version 1.3.0 or newer.

- **What you permit:** everybody with the PIN can put any channel on the display, also private ones, and channels that you add later.
- **What is sent:** the names of all channels, and the messages of those that are switched on, at most 8. The station answers with the numbers of these channels. That is the only thing it can tell the gateway, and the gateway accepts only numbers of channels that it has offered.
- **Names:** Meshtastic tells the names of its channels. Its first channel often has none, and the apps show the name of the radio preset, for example LongFast. The station shows that name when the plugin tells it, and "Primary channel" until then. MeshCore does not, so there you see "Channel 2", and only channels with stored messages. `channels allow meshcore 2 --name Family` gives one a name.
- **Another channel in the same place** starts off again if its name is different.
- **No messages?** The page says when the plugin does not store them. Your agent can explain the setting and change it after your yes. The station itself cannot change it.
- `station-off` ends it. Channels that you allowed one by one stay allowed.

## The list of stations

Every station that your radio knows, the latest one first: name, kind (client, router, repeater, room, tracker, sensor), signal, battery, how many hops away, and when it was heard. On the display, tap a mesh and then **Stations**. The buttons above the list show only those of the last hour, only those heard directly, or only routers and repeaters.

A node that the station reads itself shows this list without any switch. Through OpenClaw it is off at first, with the same two locks as the messages. It needs station 2026.12.8 or newer and the skill in version 1.4.0 or newer. Write to your agent: "Show the list of stations on my mesh station." Or in a terminal:

```sh
python3 mesh-station.py stations on
python3 mesh-station.py stations
python3 mesh-station.py stations off
```

Then on the display: **What to show**, **List of stations**.

![The list of stations](images/stations.png)

![Weather from stations with a sensor](images/weather.png)

- **Where it comes from:** the list that the plugin keeps on your gateway, the same one as for the map. Nothing goes on air for it, and no plugin update is needed.
- **What is sent:** the lines above, for at most 500 stations per mesh. No ids, no keys, no positions and no distances. Unlike the map, it also names the stations that do not share a position.
- **Signal** only for a station that your radio hears directly. With a hop in between, the value would be that of the last radio on the way. MeshCore tells neither signal nor battery, so these columns are missing there.
- **Weather:** with version 2026.12.16 of the Meshtastic plugin or later, the temperature, humidity and air pressure that sensors sent in the last 24 hours come along, with their names. The page then has the button **Weather**.
- **After `stations off`**, the display forgets the list at once, or after 15 minutes if it could not be reached.

## The GPS of your nodes

The page **GPS** of a mesh shows where your own node is, its locator and height, and with Meshtastic satellites, speed and direction. A node that the station reads itself has this page anyway. Through OpenClaw it is off until you switch it on twice. Write to your agent: "Show the GPS of my nodes on my mesh station." Or in a terminal:

```
python3 mesh-station.py gps on
python3 mesh-station.py gps
python3 mesh-station.py gps off
```

Then on the display: **What to show**, **GPS of the nodes**.

- **What is sent:** the position of your own nodes, exact to about 10 m, height, and what the node tells about satellites and movement. This is the only switch that sends coordinates. Those of other stations never leave the gateway.
- **Where it comes from:** files that the plugins keep on your gateway. Nothing goes on air for it. Meshtastic tells satellites, speed and direction only with a position that the node sends to the mesh, MeshCore not at all.
- **Which plugin:** position and height come with every version. Whether the GPS is on, satellites and movement need a later version of the plugins than 2026.12.16.
- **After `gps off`**, the display forgets the position at once, or after 15 minutes if it could not be reached.

## A node of its own for one mesh

OpenClaw sends both meshes, and the station refuses to read a mesh itself while OpenClaw sends it. If you give the station a node of its own, for example on USB, leave that mesh out first. The other one still comes through OpenClaw. Write to your agent: "Leave Meshtastic out, my mesh station gets a node of its own." Or in a terminal:

```sh
python3 mesh-station.py mesh meshtastic off
python3 mesh-station.py mesh
python3 mesh-station.py mesh meshtastic on
```

Then on the display: **Mesh setup**, the mesh, **USB cable** or **Network**.

- **Another node than the one OpenClaw uses.** A node serves one connection. The station cannot know the address of the node behind OpenClaw, so it cannot warn you. If you choose that one, OpenClaw loses it.
- **What stops:** numbers, warnings, messages, the list of stations and the map of this mesh. OpenClaw itself keeps its node and works as before.
- **What the own node does not have:** warnings and the satellite picture. They exist only through OpenClaw. The map with rings and streets [works for it, too](#a-node-that-the-station-reads-itself). The history starts again.
- **Back again:** `mesh meshtastic on`. Channels, list and map that you allowed before are then sent again. Set the display back to **Through OpenClaw**.
- With only one plugin, there is nothing left to send. Then use `disconnect`, and **Unbind** on the display.
- It needs the skill in version 1.4.0 or newer. If you use the background service instead of the automation, run `service install` once more after the update of the skill.

## The map

Off at first, with the same two locks: you switch it on at the gateway, and somebody with the PIN at the display. Write to your agent: "Show the map on my mesh station." Or in a terminal:

```sh
python3 mesh-station.py map on
python3 mesh-station.py map
python3 mesh-station.py map off
```

Then on the display: **What to show**, **Map**.

- **Where it comes from:** the list of stations that the plugin keeps on your gateway. Nothing goes on air for it, and no plugin update is needed.
- **What is sent:** of each station that shares a position, its name, how many km east and north of your radio it is, when it was heard, its hops, and how rough the position is. At most 500 per mesh, within 1000 km. No coordinates, also not yours. With two meshes, also how far your two radios are apart, so that both fit on one map. Who knows where two of these stations are can still work out where your radio is.
- **A mesh is missing on the map:** the map shows the last hour, 24 hours or 7 days. When a mesh was silent for longer, the line below the map says when its last station was heard, for example "MeshCore: last station 9 d ago". Then look at the antenna and the place of that radio, not at the station.
- **The centre:** the position of your own radio, or one that you saved with `station-map.py --set-center` of the plugin. Without both, distances count from the middle of all stations, and the display says so.
- **After an update of the skill**, run `map on` once more, or ask your agent to. The program that runs every minute is a copy, and this renews it. The street map stays.
- **After `map off`**, the display forgets the map at once, or after 15 minutes if it could not be reached.

![A station on the map](images/map-station.png)

### A node that the station reads itself

Over the network or USB, the map needs no gateway and only one switch: **What to show**, **Map**. It follows the same rules as above, and nothing goes on air for it.

- **Where the positions stay:** the node hands the coordinates of the stations to the station. The program that reads the node turns them into km at once. Only names, distance and direction go further, in memory and not on the card, and only while the map is switched on.
- **The centre** is the position of your node. If it has none, km count from the middle of all stations, and the display says so. Then choose the middle yourself: **Map**, **Centre of the map**, **Search by name**. First a town, then a street of it if you want, or your square of the Maidenhead locator. Or move the street map until your place is under a cross, **Show it on the map**. The place stays on the card of the station until you tap **Forget**.
- **The street map:** **Map**, **Street map**, **Load it**. The station then loads 10 to 15 MB once, with every street within 5 km and its name, from the same source as [below](#a-street-map-behind-it), and never by itself. It needs the internet only for that. The server of the map sees your internet address and the region, exact to about 2 km. **Delete** is in the same place.
- **The search asks no address service.** The list of towns is part of the station (GeoNames, about 235,000 places). The names of the streets within 5 km come from the same file as the street map, 1 to 3 MB, only when you tap **Choose a street, too**, and stay in memory. Its server learns the region of the town, not what you type.
- **A station with only a radio:** the same works without any node, with the page [Radio](../addons/radio/README.md) and its switch **It stands beside this station**. The GPS of the radio is the middle. Without reception, the place that you have chosen counts, then the locator of the installation.
- **After a move** the street map stays at its true place, and the display says that it belongs to another place as soon as its middle is more than 10 km away. **Load again** gets the one of the new place.
- **No satellite picture yet:** making it needs too much memory for a small Raspberry Pi.

![Show where your node is](images/map-place.png)

- **Two nodes read by the station** are on one map when they are less than 50 km apart. If one mesh comes through OpenClaw and the other does not, each has a map of its own, because nobody knows how far the two radios are apart.

### A street map behind it

Off at first. Write to your agent: "Show streets on the map of my mesh station." Or in a terminal, in the folder of the skill:

```sh
python3 mesh-station.py map streets on
python3 mesh-station.py map streets off
```

- **What you get:** main roads, waters, borders and the names of towns, up to 500 km around you and in more detail up to 16 km. A button on the page switches between Map and Rings.
- **Where it comes from:** OpenStreetMap, in the form of Protomaps, from the public copy at Source Cooperative. Your gateway loads about 10 MB, once. It has the larger roads only. Every street around the station comes only with the map that the station loads itself. The station gets less than 1 MB, keeps it on its card and loads nothing from the internet. So it still works when the source is gone. To get newer roads, run the command again.
- **What it tells others:** the display then shows where you are, to everybody in the room, and the region is on the card of the station. The server of the map sees the internet address of your gateway and which region it loads, exact to a few kilometres.
- **Your own source:** `--source` takes another PMTiles file with the layers of Protomaps, as an https address or as a file on the gateway.
- **To delete it:** `map streets off`, `map off`, or Unbind at the display.

### A satellite picture

Also off at first, with or without the street map: "Show the satellite picture on my mesh station", or `python3 mesh-station.py map satellite on`. The button on the page then has Sat, too, and draws the roads and towns of the street map over it.

- **What you get:** three pictures that lie on each other: up to 20 km around you with 25 m per pixel, up to 200 km with 250 m, and up to 1000 km with about 1 km. That is as far as the map goes. You see woods, fields, lakes and towns, but no houses.
- **Where it comes from:** the finest one from the public files of ESA WorldCover, made from all Sentinel-2 images of the year 2021. The two others from the Sentinel-2 mosaic of Sentinel Hub, summer 2020. Clouds are taken out of both, though a few can remain, and mountains can show snow. The sea far from land has one colour. The gateway loads about 100 MB, once, and works on it for one to three minutes. The station gets a bit more than 1 MB and keeps it on its card.
- **From before version 1.5.0 of the skill?** That picture ends after 130 km. Run the command again to get the large one.
- **What it tells others:** the same as the street map, see above.

## History and warnings

Both are off by default in the plugins, and the station says so where they would appear. Ask your agent "Turn on the station history" and "Set up radio warnings". With version 2026.12.14 of the plugins, the station history gives the display one value per day for 30 days. The curves for the last 24 hours and the radio warnings need version 2026.12.16 or later.
