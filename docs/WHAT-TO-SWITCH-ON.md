# What to switch on, and where

Something is missing on the display, or you do not know where its switch is? This page shows, for everything the station can show, what must be on and in which place.

![Through OpenClaw there are three switches: the plugin stores, the gateway sends, the display shows. A node that the station reads itself needs only the display.](images/switches.svg)

First look which way each mesh takes. It is on the display: cog wheel, PIN, **Mesh setup**. The two meshes can take different ways.

- **Through OpenClaw:** a plugin on your gateway uses the node. Then there are [three switches](#through-openclaw).
- **Network or USB cable:** the station reads the node itself. Then there is [only the display](#directly-from-the-node), and nothing in OpenClaw matters for this mesh. If OpenClaw has a node for the same mesh, [leave the mesh out there](OPENCLAW.md#a-node-of-its-own-for-one-mesh) first.

## Through OpenClaw

| | Switch | Where | Who can change it |
| --- | --- | --- | --- |
| 1 | **STORE** | the plugin [openclaw-meshtastic](https://github.com/fintlp/openclaw-meshtastic) or [openclaw-meshcore](https://github.com/fintlp/openclaw-meshcore), in the settings of OpenClaw | you, by asking your agent |
| 2 | **Send** | the skill `mesh-station-connect` on the same computer | you, by asking your agent |
| 3 | **Show** | the display, under **What to show** | anybody with the PIN |

All three must be on. Each plugin has its own settings, so do step 1 for Meshtastic and for MeshCore if you want something from both. The station cannot switch anything on in OpenClaw. If you permit it, it can choose which channels it gets.

To begin with, connect the station once: [Connect the station to OpenClaw](OPENCLAW.md#by-chat). The numbers then arrive without any other switch. Everything else is off at first:

| You want to see | 1. The plugin stores | 2. The gateway sends | 3. The display shows |
| --- | --- | --- | --- |
| Stations heard, noise, channel load, airtime, battery | always | as soon as the station is connected | on, except the battery on the overview. Choose under **Numbers on the overview** |
| Curves for 30 days | **station history** | by itself | by itself |
| Curves for 24 hours | **station history**, plugin 2026.12.16 or later | by itself | by itself |
| Page What happened: node, WiFi, power, heat, restart, update | nothing | by itself | by itself, once something has happened |
| New stations on the page What happened | always | **stations on** | **List of stations**, switch it on |
| Radio warnings on the page What happened | **radio warnings**, plugin 2026.12.16 or later. Warnings about noise and reception also need 14 days or more of station history | by itself | by itself |
| Messages of a channel | **group log** for this channel | allow the channel, or **permit once** that you choose at the station | **Channels**, switch it on |
| List of all stations | always | **stations on** | **List of stations**, switch it on |
| Page GPS of your own node | position and height always. Satellites, speed and direction need a later plugin version than 2026.12.16 | **gps on** | **GPS of the nodes**, switch it on |
| Page Map with distance rings | always | **map on** | **Map**, switch it on |
| Streets behind the map | nothing | map on, then **streets on** | with the map, button Map |
| Satellite picture behind the map | nothing | map on, then **satellite on** | with the map, button Sat |

The noise of a Meshtastic node, and whether it is connected, need version 2026.12.16 of the plugin or later, too.

### What to say to your agent

You can also do all of this [in a terminal](OPENCLAW.md#with-a-terminal). The agent asks for your yes before it changes a setting.

| Switch | Say | Setting or command behind it |
| --- | --- | --- |
| 1, station history | "Turn on the station history." | `stationHistoryDays`, for example 90 |
| 1, radio warnings | "Set up radio warnings." | `radioAlerts` |
| 1, group log | "Store the Meshtastic channel messages for my mesh station." The same for MeshCore | `groupPolicy` must let the channel in, and `groupMonitorMode` must be `digest`, as it is at first. See GROUP-LOG.md for [Meshtastic](https://github.com/fintlp/openclaw-meshtastic/blob/main/docs/GROUP-LOG.md) or [MeshCore](https://github.com/fintlp/openclaw-meshcore/blob/main/docs/GROUP-LOG.md) |
| 2, messages, once for all channels | "Let me choose the channels at my mesh station." | [Choose the channels at the station](OPENCLAW.md#choose-the-channels-at-the-station). Everybody with the PIN can then show every channel, also private ones. Needs station 2026.12.7 and skill 1.3.0 |
| 2, messages, one channel | "Show the messages of the channel Family on my mesh station." | [Messages of a channel](OPENCLAW.md#messages-of-a-channel) |
| 2, list of stations | "Show the list of stations on my mesh station." | [The list of stations](OPENCLAW.md#the-list-of-stations) |
| 2, GPS of your nodes | "Show the GPS of my nodes on my mesh station." | [The GPS of your nodes](OPENCLAW.md#the-gps-of-your-nodes). Needs station 2026.12.11 and skill 1.6.0 |
| 2, map | "Show the map on my mesh station." | [The map](OPENCLAW.md#the-map) |
| 2, streets | "Show streets on the map of my mesh station." | [A street map behind it](OPENCLAW.md#a-street-map-behind-it) |
| 2, satellite picture | "Show the satellite picture on my mesh station." | [A satellite picture](OPENCLAW.md#a-satellite-picture) |

### Example: the messages of the channel Family

1. **On your nodes:** the channel is also on the node that the plugin uses. Otherwise nobody can read it there.
2. **STORE:** the plugin writes the messages of this channel into its group log. From then on they are on your gateway as text. Messages from before are not there.
3. **Send:** you allow this channel for the station, or you permit once that you choose the channels there.
4. **Show:** cog wheel, PIN, **What to show**, **Channels**, switch on Family.

Then send a message on the channel. It appears after about a minute. For a [notice board](USING.md#a-notice-board-at-home), also choose Messages as the first page.

## Directly from the node

OpenClaw is not involved, and none of its settings change anything here.

| You want to see | On the display |
| --- | --- |
| Stations heard, noise, channel load, battery | **Mesh setup**, the mesh, **Network** or **USB cable**. Then choose under **What to show**, **Numbers on the overview** |
| Curves for 24 hours and 30 days | nothing to do, they start with the first full hour |
| Node pages: radio, traffic, stations, node | nothing to do |
| Page What happened, also with new stations | nothing to do, it comes with the first event. New stations count after a day |
| Messages of a channel | **What to show**, **Channels**, switch it on. For MeshCore, read [what this means for your app](USING.md#three-ways-to-get-the-numbers) first |
| [Reply on a channel](USING.md#reply-from-the-display) | first the channel as above, then **What to show**, **Replies**: switch it on, and the channel to write on. This is not possible through OpenClaw |
| [Direct messages](USING.md#direct-messages) | **What to show**, **Direct messages**, switch it on. This is not possible through OpenClaw either |
| [New message](USING.md#new-message) | on a channel: as for a reply. To a person: **What to show**, **Direct messages**, switch on **Reply to direct messages**, then **Write to somebody first**. This is not possible through OpenClaw either |
| [Chinese on the keyboard](USING.md#write-chinese) | first a way to write, as in the rows above, then **What to show**, **Chinese on the keyboard** |
| [Trace route, Who is around me](USING.md#tools) | **What to show**, **Tools**, **Send requests on the air**. The signal finder needs no switch. This is not possible through OpenClaw |
| Page Map with distance rings | **What to show**, **Map**, switch it on |
| Streets behind the map | first the map, then **Map**, **Street map**, **Load it**. The station needs the internet once for it |
| Satellite picture, radio warnings, airtime of the bot | not possible, these come only through OpenClaw |

## Which switch is missing?

For a mesh through OpenClaw, the display tells you:

| The display says | Missing |
| --- | --- |
| "History is off" | 1, station history |
| "Radio warnings are off" | 1, radio warnings |
| A channel is on, but its messages never come | 1, the group log does not let this channel in. Or nobody has written on it since |
| "OpenClaw does not store the messages of channels" | 1, group log |
| "OpenClaw sends no channel yet", or "OpenClaw sends only the channels above" | 2, messages |
| **List of stations**: "on, nothing sent" | 2, list of stations |
| **Map**: "on, nothing sent" | 2, map |
| The page Map or Messages is not in the menu | 3, or 2. Open **What to show**: the pages **Map** and **Channels** tell you which |
| No page What happened | nothing: nothing has happened yet, and the plugin sends no radio warnings |
| Old data | none of the three: no numbers have come for five minutes. Ask your agent: "Check the connection of my mesh station." |

## Switching off again

- **Show off** hides something on the display. The gateway still sends it.
- **Send off** keeps it on your gateway. The station forgets messages, the list of stations and the map.
- **STORE off** ends the recording in the plugin. What it has stored so far is a file on your gateway, see the guides of the plugins.

If you do not want messages of strangers stored at all, leave the group log off. No switch on the display can turn it on.
