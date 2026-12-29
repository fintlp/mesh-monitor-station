# Using the station

What the pages of the display can do, and what to switch on for them. How to build and install the station is in the [README](../README.md), and [What to switch on, and where](WHAT-TO-SWITCH-ON.md) has the switches in one table.

| You want to | Go to |
| --- | --- |
| connect your nodes | [Three ways to get the numbers](#three-ways-to-get-the-numbers), [Several nodes and radios](#several-nodes-and-radios) |
| read and write messages | [Messages on the display](#messages-on-the-display), [Reply](#reply-from-the-display), [Direct messages](#direct-messages), [New message](#new-message), [Write Chinese](#write-chinese) |
| have a notice board for the family | [A notice board at home](#a-notice-board-at-home) |
| check your mesh | [Tools](#tools) |
| keep it up to date | [Updates](#updates) |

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
| [An amateur radio](../addons/radio/README.md) | no: OpenClaw does not read this radio | no: the station reads the radio through its programming cable | yes, with a radio of its own |
| [Pages of the radio amateurs with an RTL-SDR stick](../addons/sdr/README.md), an add-on in beta | yes | yes | yes |
| [Passes of amateur radio satellites](../addons/satellites/README.md), an add-on | yes | yes | yes |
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
