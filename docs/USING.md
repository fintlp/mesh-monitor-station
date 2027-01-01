# Using the station

What the pages of the display can do, and what to switch on for them. How to build and install the station is in the [README](../README.md), and [What to switch on, and where](WHAT-TO-SWITCH-ON.md) has the switches in one table.

| You want to | Go to |
| --- | --- |
| connect your nodes | [Three ways to get the numbers](#three-ways-to-get-the-numbers), [Several nodes and radios](#several-nodes-and-radios) |
| read and write messages | [Messages on the display](#messages-on-the-display), [Reply](#reply-from-the-display), [Direct messages](#direct-messages), [New message](#new-message), [Write Chinese](#write-chinese) |
| have a notice board for the family | [A notice board at home](#a-notice-board-at-home) |
| check your mesh | [Tools](#tools) |
| change the radio preset of a node, or add a channel | [Radio preset](#danger-zone-the-radio-preset), [channels](#danger-zone-the-channels-of-the-node) |
| keep it up to date | [Updates](#updates) |
| be ready for a broken memory card | [Save and load the settings](#save-and-load-the-settings) |

## Three ways to get the numbers

You choose per network, on the display under **Mesh setup**. What must be switched on for each page, in the plugin, at the gateway and at the display, is in [What to switch on, and where](WHAT-TO-SWITCH-ON.md).

| | Through OpenClaw | Network (WiFi or cable) | USB cable |
| --- | --- | --- | --- |
| Use it when | [openclaw-meshtastic](https://github.com/fintlp/openclaw-meshtastic) or [openclaw-meshcore](https://github.com/fintlp/openclaw-meshcore) uses the node | nothing else uses the node | nothing else uses the node |
| You need | [pairing with a code](OPENCLAW.md) | IP address and port of the node (Meshtastic 4403, MeshCore 5000) | the node plugged into the Raspberry Pi. MeshCore only with the USB build of its firmware |
| [Map with distance rings](OPENCLAW.md#the-map) | yes, off at first | yes, off at first | yes, off at first |
| [Street map](OPENCLAW.md#a-street-map-behind-it) | yes, off at first, your gateway loads it once | yes, off at first, the station loads it once | yes, off at first, the station loads it once |
| [Satellite picture](OPENCLAW.md#a-satellite-picture) | yes, off at first, your gateway loads it once | not yet: making it needs too much memory for a small Raspberry Pi | not yet: making it needs too much memory for a small Raspberry Pi |
| [What happened](DESIGN.md#what-happened) | yes, new stations once the [list of stations](OPENCLAW.md#the-list-of-stations) is on | yes | yes |
| Radio warnings, on the page What happened | yes, if [radio warnings](OPENCLAW.md#history-and-warnings) are on | not yet: the plugin works them out | not yet: the plugin works them out |
| Other node pages | no: the plugin sends only the main numbers | yes | yes |
| Page GPS of a node | yes, [off at first](OPENCLAW.md#the-gps-of-your-nodes), exact to about 10 m | yes | yes |
| Messages on the display | yes, off at first, [allow a channel](OPENCLAW.md#messages-of-a-channel) | yes, off at first | yes, off at first |
| [Reply on a channel](#reply-from-the-display) | no: the station has no way to send through OpenClaw, on purpose | yes, off at first | yes, off at first |
| [Direct messages](#direct-messages), also [written first](#new-message) | no: they never leave the gateway | yes, off at first | yes, off at first |
| [Tools](#tools) | no: the station has no way to send through OpenClaw, on purpose | yes, sending off at first | yes, sending off at first |
| [Change the radio preset](#danger-zone-the-radio-preset) | no: the station has no way to send through OpenClaw, on purpose | no: the node could get lost, and only the cable is sure to reach it afterwards | Meshtastic only, with the PIN each time |
| [Add a public channel](#danger-zone-the-channels-of-the-node) | no: the station has no way to send through OpenClaw, on purpose | no: the station cannot tell yet if OpenClaw uses the node | Meshtastic only, with the PIN each time |
| [An amateur radio](../addons/radio/README.md) | no: OpenClaw does not read this radio | no: the station reads the radio through its programming cable | yes, with a radio of its own |
| [Pages of the radio amateurs with an RTL-SDR stick](../addons/sdr/README.md), an add-on in beta | yes | yes | yes |
| [Passes of amateur radio satellites](../addons/satellites/README.md), an add-on | yes | yes | yes |
| [Saved settings](#save-and-load-the-settings) | yes, but pair the station again on a new card | yes | yes, with the same node plugged in |
| History | yes, if the station history of the plugin is on | yes, starts with the first full hour | yes, starts with the first full hour |

**A node serves one connection at a time.** Over the network the station never changes a node. If it reads a node over the network or USB while an app or program uses it, they push each other off. The station refuses this for a network that OpenClaw reports ([how to give it a node of its own](OPENCLAW.md#a-node-of-its-own-for-one-mesh)), and it tries again only slowly when it loses a node.

Several nodes of one network are possible: **Mesh setup**, **Add**. One of each network can come through OpenClaw, and the station reads the others itself. What two of them hear appears once: a message says **Heard by** and the names of the nodes, and a station has one mark on the map.

Meshtastic devices with the colour screen, for example a T-Deck, refuse the network connection. USB works, but the screen and the station share the messages, so some are missing on the screen.

## Several nodes and radios

Up to six sources stand side by side in the line at the top: nodes, radios and sticks together. A tap on one shows only this one.

- **One more node:** **Mesh setup**, **Add**. Choose the network, then network or USB, then a name. An amateur radio is in the same list.
- **Each by itself:** every node has its own numbers, history, channels, stations and warnings.
- **What two of them hear appears once:** a message says **Heard by** and the names of the nodes, and a station has one mark on the map.
- **Together with OpenClaw:** it delivers one node of each network, and the station reads the others itself.
- **Two USB cables with the same name** are told apart by their socket.
- **More names than fit:** pull the line at the top with a finger.

With little free memory, the station adds no more sources. A Raspberry Pi 3 gives 1.2 A for all its USB sockets together, so several devices need a hub with its own supply.

## Messages on the display

**Messages on the display** shows the newest message of the channels you choose at the bottom of the overview, and all of them on the page Live of the mesh, next to the numbers. The page Messages shows the newest one large. There is a switch per channel under **What to show**, **Channels**, and all are off at first, because everybody in the room can read the display. Direct messages have [their own switches](#direct-messages). A MeshCore node that the station reads itself hands out each message only once. If you switch a channel on, the station takes them all, and an app that you connect later does not get them.

## Reply from the display

![Reply on a channel: four quick answers and Write your own](images/reply.png)

![The keyboard with its 40 emojis](images/emojis.png)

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

### Write Chinese

![The Chinese keys: the letters jintiantianqi, and the characters for them in the row above the keys](images/chinese.png)

Switch on **What to show**, **Chinese on the keyboard**. The keyboard for messages then has a globe key.

- Type how it sounds in Latin letters (pinyin), without tones: `nihao` for 你好. For ü type `v`.
- **Space** takes the first suggestion. A tap takes another one, and **›** shows more. The first letters of a word are often enough: `nh`.
- The globe leads back to the Latin letters and the numbers.
- A Chinese character counts 3 bytes, so a message has room for a third of the characters.
- Simplified characters only. The 40,000 words are on the station, and nothing you type goes to the internet.

## Direct messages

![A direct message after the PIN, with Reply to](images/direct-message.png)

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

## New message

![Choose who gets the message: a channel, a favourite with a star, or another person](images/new-message.png)

**New message** on the page Messages starts a message without one to answer, for a node that the station reads directly. Choose who gets it, write the text, and tap **Send**.

- **A channel** is on the list when you may [reply](#reply-from-the-display) on it. It needs no other switch.
- **A person** is on the list when **Write to somebody first** is on under **What to show**, **Direct messages**. This needs the switches to show direct messages and to reply to them, because otherwise you would not see the answer. The station asks for the PIN before each message, unless you switch that off.
- **Favourites** of your node come first and have a star. You mark them in the app of the node. Everybody can give a node any name, so this star is the best sign that you write to the right one. When a name is used twice, the station says so before you write.
- **No key yet** means that your node does not know the key of this station. The message would not be private, so the station does not send it. Meshtastic nodes send their key along with their name, so it often comes by itself after some time.
- **MeshCore:** the list shows the contacts of your node. The other node must have yours as a contact, too. Otherwise it cannot read the message, and you see Not confirmed.
- Repeaters, routers, rooms and sensors are not on the list, and neither are Meshtastic nodes that were heard over the internet.
- The [limits of the replies](#reply-from-the-display) count here, too: together at most 1 message in 30 seconds and 20 in an hour. To a person who has not answered you can send 3 messages in a day.

**When your agent has a node of its own** in the mesh, you can write to it like to a person. The agent sees only which node writes, not who stands at the display. So leave the PIN on, and do not make the node of the station an owner of the agent.

## Tools

![Trace route: each radio on the way there and back, with its signal](images/trace.png)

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

## Danger zone: the radio preset

All nodes of a Meshtastic network need the same radio preset to hear each other. The page Node shows the one of your node. If your region moves to another one, you can change a node at the display: **Settings**, **Mesh setup**, the node, **Danger zone**, **Radio preset**. This works only for a Meshtastic node on the USB cable of the station.

![The five presets, with the time that a message needs](images/radio-preset.png)

A faster preset needs less time on the air for each message, and reaches less far. The list has the five presets that are common in most regions.

![Before the change, the display says who is lost and asks for the PIN](images/radio-preset-pin.png)

- **You lose everybody who stays on the old preset,** also your own other nodes. Change those that are hard to reach first.
- **The node may restart.** Some versions of the firmware do, others change it at once. The station lets go of the node for half a minute and then asks what it is set to. Only when the node itself reports the new preset does the display say so.
- **A node that does not come back** within three minutes gets a page of its own with what to do. A restart needs more current for a moment, so a weak power supply can be the reason.
- **The way back** is a key on the last page, and it asks for the PIN again.
- **Channels stay switched on.** A first channel without a name is called after the preset, for example LongFast, so it gets another name. What you had switched on for it under Channels and Replies goes along.
- **Sometimes the station does not change it** and says why: the node has no region, radio values of its own, a fixed frequency or slot, is locked by an administrator, or its public channel has the name of a preset typed in. Then use the app.

Tried with pretend nodes only so far.

## Danger zone: the channels of the node

Many regions have a public channel of their own beside the first one. You can add it at the display: **Settings**, **Mesh setup**, the node, **Danger zone**, **Channels of the node**, **Add a public channel**. This works only for a Meshtastic node on the USB cable of the station.

![The channels of the node, and the key to add one](images/node-channels.png)

- **The name must be exactly the same** as the others have it, also capital letters. 11 bytes fit, and letters like ä need two.
- **Everybody can read and write there.** The channel gets the standard key of Meshtastic. For a private channel, use the app.
- **The new channel comes last.** The station never writes another channel. It does not share your position on the new one, and does not pass it on to the internet (MQTT).
- **All channels of a node share one radio preset.** So you hear only nodes with the same preset there, too.
- **The display shows its messages only when you want it.** After the change, the station asks.
- **Remove:** tap a channel that this station has added. This works while it is the last one. For all others, use the app.

![Before the change, the display says what it means and asks for the PIN](images/node-channels-pin.png)

Tried with pretend nodes only so far.

## A notice board at home

1. Make a channel with its own key on your nodes, for example "Family", also on the node that the station or OpenClaw uses.
2. Let the station see it: through OpenClaw, [allow the channel](OPENCLAW.md#messages-of-a-channel) first, or [let the station choose](OPENCLAW.md#choose-the-channels-at-the-station).
3. On the display: **What to show**, **Channels**, switch it on. Then choose it as the channel of the page Messages, and Messages as the first page. With **Hide the menu on Messages**, only the messages, Read and Menu are left. That is not a lock: Menu opens the other pages.

   ![The notice board without a menu: a large message, a key for the answer, Read and Menu](images/messages-only.png)

What somebody sends on that channel then appears large, and stays marked as new until somebody taps Read. Only people with the key can write there. The station does not tell the sender that the message was read. If it reads the node directly, you can [reply from the display](#reply-from-the-display).

With the menu, the page has a choice at the top as soon as there is more than one kind of message: All, Direct for the direct messages, and each channel. A number shows new messages in the others.

![The choice at the top of Messages: All, Direct and three channels](images/messages-choice.png)

The station keeps the messages for 24 hours, in memory only. After a restart, the page starts empty for a node that the station reads itself. Messages of channels through OpenClaw come back in about a minute.

![Messages without messages, right after a restart](images/messages-empty.png)

If the display gets darker at night, a new message can make it bright for half a minute: **Display**, **Brightness**, **Brighter for a new message**. This is off at first.

## Updates

- **Station update** shows the installed and the latest version and what is new. It gets the published release of this repository, checks its signature and files, and goes back by itself if the new version does not start. If a version also needs new system files, the update runs its installer, which takes a few minutes longer. **Earlier version** undoes it.
- **System update** installs all waiting updates of the operating system. Debian's security updates install themselves every day.
- **Every week**, in the night to Sunday, the station looks for both kinds of updates. Each kind has a switch **Install automatically**. When it is on, the station installs what it finds, with a restart if the system needs one. When it is off, a note at the top of the display tells you. At first it is on for system updates and off for station updates.
- On a node, nothing is ever installed by itself.

## Save and load the settings

A memory card can break. With a file of your settings, a new one is soon as the old one was: cog wheel, PIN, **Save and load**.

![The page Save and load: save on a USB stick, load from a USB stick, and what is not in the file](images/save-and-load.png)

**Save on a USB stick** writes one file, for example `mesh-station-settings-20261229-0630.json`. The stick needs the format FAT32 or exFAT, as most have it. Leave only one stick plugged in. The station deletes and changes nothing else on it, and lets it go by itself, so you can pull it out when the display says so. Save again after you have changed something.

**Load from a USB stick** shows the files on the stick, the newest first. Choose one and confirm. On a new station, **Load saved settings** is on the first page of the setup assistant, after you have chosen a PIN and before anything else.

The file is text, and you can read it in any text editor. A part of it:

```json
{
  "file": "Settings of a Mesh Monitor Station",
  "format": 1,
  "nodes": {
    "meshtastic": {
      "name": "Rooftop",
      "from": "network",
      "address": "192.0.2.10",
      "port": 4403,
      "channelsShown": [
        { "slot": 0, "name": "LongFast", "kind": "public" }
      ]
    }
  },
  "switchOnAgain": ["Replies on channels"],
  "enterAgain": ["PIN of the station"]
}
```

- **In it:** nodes with their names and addresses, channels to show, what each page shows, radios, the middle of the map, brightness, time zone, updates, quick answers.
- **Not in it:** the PIN, WiFi passwords, the pairing with OpenClaw, the keys of AI apps, the DuckDNS name and its token, a fixed address of the station, add-ons, messages, history, and the street map itself. `enterAgain` names those that the station had.
- **After loading, nothing sends:** replies, direct messages and requests on the air are off, also if they were on before. **Save and load** lists what was on, so that you can switch it on again.
- **AI apps** stay as they are on the station that loads the file.
- **USB devices** are found by their name. A radio that is not plugged in is not added, and the list says so. A radio that is already there and is not in the file stays.
- **The file can tell where you live**, by the middle of the map and the names. Keep the stick in a safe place.

You can change the file yourself. The station checks all of it first. If something is wrong, it says what, and changes nothing. A part that you leave out stays as it is on the station. If there are `nodes`, they take the place of all nodes of the station. A node that you have added and that is not in the file goes, with its history. The question before says so.
