# The page APRS

An add-on in trial. It lists the APRS stations that an amateur radio hears, on the display of the Mesh Monitor Station. The radio is connected with its USB cable and hands over each packet it receives.

![The page APRS with invented stations](../../docs/images/aprs.png)

**State:** tested with invented packets only, not with a real radio. It is not part of a release.

## What it shows

- Name, kind, text, and how long ago the station was heard, for 24 hours, at most 200 stations.
- **Via:** `direct`, the last digipeater that passed the packet on, or `internet`.
- **Away:** km and direction, only if you give the locator of your place when you install it. The place is the middle of a square about 5 km wide, so short distances are rough. The display gets no coordinates.
- Weather, when a station sends it.
- Messages from one station to another are not shown, only that the station was heard.

All of it is in memory only, and gone after a restart.

## What you need

- An installed Mesh Monitor Station.
- A radio that speaks **KISS** over a USB cable with a serial chip, at 115200 baud. The add-on was written for the Radtel RT-950 Pro with the [Ferrite](https://github.com/FerriteFW/ferrite) firmware: KISS on, and its port set to the cable. Nothing of that firmware is in this repository.

## It never sends

A radio in KISS mode puts every packet on air that it gets over the cable. So nothing may go that way:

- The port is opened for reading only. `aprs.py` has no code that writes to it.
- systemd gives the program the right to read USB serial devices, and none to write.
- A serial port of Linux repeats what it receives until a program switches that off. The program does this before it reads, checks it, and otherwise closes the port. In the moment before, the port still runs at another speed, so what it repeats is not a packet.
- While it runs, the port is locked for the other programs of the station.
- A test with a pretend radio checks that no byte comes back.

**Two things to know:**

- Never choose the radio under **Mesh setup**. There the station writes to the device.
- When a program opens a serial port, Linux raises two control lines for a moment. Some radio cables use them as the transmit key. The program lowers them at once. Look at the radio when you connect it for the first time, with the lowest power and an antenna or a dummy load. If its transmit light comes on, pull the cable and tell us.

## Install

On the Raspberry Pi, in a copy of this repository. Without a name, the script lists the USB devices:

```bash
sudo bash addons/aprs/install.sh
sudo bash addons/aprs/install.sh usb-NAME IO91WM
```

`IO91WM` stands for the locator of your place. Leave it out to see no distances. Everybody in the room can read the display, and from the distances somebody can work out roughly where you are.

To remove the page and its settings:

```bash
sudo bash addons/aprs/install.sh remove
```

## Later

- The stations on the page MAP.
- A setting on the display instead of the command.
- Sending is another decision. It needs a licence and rules of its own, and is not planned here.
