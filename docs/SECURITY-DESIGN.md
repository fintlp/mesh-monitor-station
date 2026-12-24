# Security design

How the parts work together is in [ARCHITECTURE.md](ARCHITECTURE.md).

| Part | Runs as | Can do |
| --- | --- | --- |
| `server.py serve` | `mesh-station` | serve the screen to this computer only (127.0.0.1) |
| `server.py receive` | `mesh-station`, over SSH | store one checked JSON file |
| `direct.py` | `mesh-station`, sandboxed by systemd | read a node, write numbers |
| `flash.py`, only with `--flash` | `mesh-flash`, sandboxed by systemd | read and write a node on the USB port |
| Chromium | `mesh-kiosk` | open the station's own page, everything else is blocked |
| `admin.py` | root, through one sudo rule | the settings, after it has checked the PIN itself |

- **PIN:** stored as a salted scrypt hash. Five wrong tries lock it for five minutes. The PIN protects against people who can touch the display. It does not protect against someone who takes the memory card.
- **Binding:** the code has 59 random bits, works once, for five minutes and three tries. Both sides prove that they know it, so neither can be replaced by another device in the network. After that, SSH accepts only the exchanged keys, and sshd allows that key exactly one command. You may send the code to your agent in a chat: somebody who reads it there must also be in your network, within the five minutes and before your agent. That person could show wrong numbers on the display or, with more effort, receive the numbers meant for it. The code gives no access to OpenClaw, to the nodes or to the settings of the station.
- **Names on the display:** for nodes that the station reads directly, the overview and the pages LIVE and STATIONS show the names of the stations that the node knows, as they announce them on the radio, with their kind, signal, battery and hops. Names come from strangers, so they are shown as plain text and cut. They are not kept in the history. Only the latest 20 are in the file with the current numbers on the card, the whole list is in memory only (`/run`). Node ids and keys are never shown or stored, and positions only as described for the map.
- **The list of stations through OpenClaw:** off until the owner switches it on twice: at the gateway (`mesh-station.py stations on`) and at the display with the PIN (**What to show**, **List of stations**). It tells more than the map, because stations without a position are in it, too. The weather that sensors send comes along. No ids, keys, positions or distances. The rows are checked one by one, kept in memory only, and forgotten 15 minutes after the gateway stops sending them.
- **Messages on the display:** off until you switch on a channel under **What to show**, **Channels**. Through OpenClaw, the owner of the gateway must also allow the channel there. That list is on the gateway, and the station has no way to change it. It can ask for other channels only after the owner has permitted that once (`mesh-station.py channels station-on`). Then everybody with the PIN can choose every channel, also private ones, and so could somebody who takes over the station. The gateway sends the names of the channels, reads from the answer only numbers that it has offered, and sends the messages of these, at most 8 channels. Direct messages are dropped until they are switched on, see below, and through OpenClaw they never leave the gateway. Messages are plain text, cut, without control characters or signs that turn the direction of a line, at most 5 per sender and 20 in all, or 20 per channel through OpenClaw. They are in memory only (`/run`), not on the card, and gone after a restart. A channel that gets another name or key is off again.
- **Replies from the display:** the only way from the station to the radio. Off until somebody with the PIN switches on **Replies** and then each channel to write on. Only for a node that the station reads itself, never through OpenClaw. After that, everybody who can touch the display can send on these channels under the name of the node, unless **Ask for the PIN each time** is on. The rules are in a file that only root can write. `admin.py` checks them, and `direct.py` checks them again before it sends: the switch, the channel with its name and kind, the length, at most 1 message in 30 seconds and 20 in an hour for each node, and not while the radio channel is very busy. A reply is taken once and never repeated, and it is forgotten when the node does not take it in time. A channel that gets another name or key, or another node, is off again. What this does not stop: a program that runs as the user `mesh-station` talks to the node itself, as before, and could send without these rules.
- **Direct messages:** only for a node that the station reads itself, with three switches behind the PIN: show them (off), hide the text (on), answer them (off). While the text is hidden, `server.py` does not give it to the page. The page asks `admin.py` for the text of one message, and `admin.py` checks the PIN, with the same limit for wrong ones as in the settings. The name of the sender and the time are always shown. The page forgets the PIN when the message is closed, or after two minutes without a touch. An answer goes only to the sender of a message that the station still has: the receiver comes from the message and not from the request. For Meshtastic it is sent with the key that the message came with, and the node refuses it when it cannot encrypt it so. A message without this protection is marked NOT PRIVATE and cannot be answered. The texts are in memory only (`/run`, readable for the user `mesh-station` and root), at most 20 for each node and one day. Switching it off deletes them. Names can be chosen freely in both networks: a name on the display does not prove who wrote.
- **The map:** off until the owner switches it on twice: at the gateway (`mesh-station.py map on`) and at the display with the PIN (**What to show**, **Map**). The gateway then sends the names of the stations that share a position, with distance and direction from the own radio in steps of 100 m. It sends no coordinates, also not its own. This is less than a real map, but it is not a secret: who knows where two of the stations are can work out where the radio is. The rows are checked one by one, kept in memory only (`/run`), and forgotten 15 minutes after the gateway stops sending them. The display loads no map from the internet.
- **The street map:** a third step, off until the owner runs `mesh-station.py map streets on`. The gateway loads parts of one public file over HTTPS, with limits for their size, and sends lines and names of towns, no coordinates. Still, it shows where the station is, to everybody at the display and to whoever holds the card, because it is stored there. The station takes at most 2 MB, checks every line, and cleans the names like all other text. `map streets off`, `map off` and UNBIND delete it. The server of the map learns the internet address of the gateway and the region, exact to a few kilometres.
- **The satellite picture:** the same rules as for the street map, with `map satellite on`. The station gets two JPEG files, checks their form and size without unpacking them, and only the browser opens them. The gateway makes them itself, so no picture from the internet reaches the station unchanged.
- **Hostile text:** everything that comes from the mesh or the gateway is cleaned before the display gets it (`station/plain.py`) and is shown only as text, never as HTML. The page allows no inline script, loads nothing from outside and has no links to tap. Broken packets are dropped, and what the libraries print does not reach the system log.
- **Open ports:** SSH, the name service for `mesh-station.local` (UDP 5353), and port 8138 only while a code is on the display. A firewall drops everything else that comes in.
- **Unused services:** the installer switches off Bluetooth, ModemManager and Raspberry Pi Connect, and nothing can start them again.
- **Kernel and SSH:** a few stricter settings, see `system/sysctl.conf` and `system/sshd.conf`. The user root cannot log in over SSH.
- **Updates:** only from the published releases of this repository, over HTTPS, never to an older version. The address is fixed in the program. The list of files with their checksums must be signed with the maintainer's release key, which is not on GitHub. The signature covers the version, so an old release cannot return under a new number. Somebody who takes over the repository can therefore not send an update to stations that are already running. The first installation trusts the copy you download. The station looks for a new version every week and only tells you, unless you switch on **Install automatically** under **Station update**. The signature is checked in both cases. The text "What is new" comes from the release page and is not signed, so it is only shown, as plain text.
- **Nodes on USB:** a node can be written only when somebody with root rights has put it on the list and allowed it, and then only with the PIN. Firmware comes only from the two official repositories, whose names are fixed in the program, and must match a checksum in the signed station update. A verified full backup comes first. See [FLASHING.md](FLASHING.md).
- **System updates:** Debian's security updates install themselves every day. In the night to Sunday the station installs all updates of the system, also those from Raspberry Pi, and restarts if packages changed since the last start. With **Install automatically** switched off under **System update**, it only tells you.
- **Progress:** the display shows the steps of a running update without the PIN. This file holds no private data.
- **Libraries:** pinned by version and checksum. A station update does not change them, `install.sh` does.
- **Before the PIN:** the station's version, the help, the licences and the progress of a job on a node can be seen without the PIN. They hold nothing private.
- **Brighter for a new message:** works without the PIN and takes no input. It does nothing unless the owner has switched it on, and only at night. The step back to dark is arranged before the display gets brighter. Everybody on a channel that is switched on can cause it, so it happens at most once in two minutes.
- **WiFi that is gone:** the station connects again without the PIN, because nobody may be there to enter it. This action only tries networks that are already saved, takes no input and does nothing while the WiFi works. Anybody at the display could ask for it, and gains nothing.
- **Jobs:** updates, WiFi changes and restarts never run at the same time.

## Your own login

Best from the start: choose public-key authentication for SSH in Raspberry Pi Imager when you write the card. Otherwise copy your key to the station with `ssh-copy-id`, log in with it and switch password login off:

```sh
sudo mesh-station-admin ssh-keys-only
```

The command refuses if your login has no key on the station. Keep the open session until a second login with the key has worked. Your user name and password are not on the settings screen on purpose.

If you change the port of SSH, run `install.sh` again before you log out, so that the firewall knows the new port.

## Security check

**Settings, Security check** on the display, or on the command line:

```sh
sudo mesh-station-admin security-check
```

![The security check](images/security.png)

It looks at password login, root login, accounts, root rights, the firewall, open ports, unused services, updates, the files of the station, the rights on private files and the pairing. It changes nothing. **FIX** is a weak point and comes with the way to close it, **TIP** is your choice.

It finds settings that were forgotten or changed. It does not find malware, and somebody with root rights could change the check too. Whoever takes the memory card can read everything on it: the card is not encrypted.
