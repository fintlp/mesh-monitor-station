# Backup, firmware and restore over USB

Optional. The station can save the full memory of a node, install a new firmware and go back to a backup. Only over a USB cable, only for nodes on its list, and never by itself.

It knows the Heltec V4 with the small display, for Meshtastic and for the MeshCore companion firmware. Tested with simulated nodes only so far.

**Never add a node that OpenClaw or anything else depends on.** Use this for spare and test nodes.

## Set it up

```sh
sudo bash install.sh --flash
```

Plug the node in with a cable that carries data. Then put it on the list:

```sh
sudo mesh-station-admin flash-node
```

It asks which USB device, a short name, the firmware, and whether the station may write to it. Without a clear `yes` it can only make backups. `sudo mesh-station-admin flash-forget NAME` takes a node off the list.

After that: cog wheel, **Flash nodes**.

![A node with its actions, and the progress of an installation](images/flash.png)

## What happens when you install a firmware

1. The station gets the file from the official release and compares its checksum with the approved list.
2. It reads the hardware address of the chip, so that a swapped cable does not hit the wrong node.
3. It saves the full memory and compares the copy with the chip.
4. It looks into the copy: the node must already run the same kind of firmware, made for the same board. Going from Meshtastic to MeshCore or to another board is refused.
5. It writes only the program. Settings, keys and contacts stay.
6. It compares the chip with the file, starts the node and asks it for its version. If anything is wrong, it writes the backup back.

The Bluetooth and WiFi build of MeshCore does not answer over USB. For that one the station checks that the file is on the chip and that the node keeps running. Look at the version in the app.

While it works, the display shows the progress and **Do not unplug**. The station does not read any node over the network or USB meanwhile. If the display asks for a hand, hold PRG, press RST, release PRG, and restore the last backup.

## Backups

They are in `/var/lib/mesh-flash/backups`, 16 MB each, and are never deleted by the station. A backup holds the private keys and the WiFi password of the node. Do not share it, and wipe the memory card before you give it away. A backup fits only the node it came from.

## The approved firmware list

[`station/firmware.json`](../station/firmware.json) names every version the station may install, with the checksum of the file. The list is part of the signed station update. Neither project signs its firmware, so the list protects against a file that is changed later, not against a release that was bad from the start. That is why a version is added only some time after its release:

1. Wait about a week and look for reports about problems.
2. Add the entry in a pull request. Take the checksum from the release page. `marker` is a text that is in the program for this board and in no other.
3. `python3 scripts/check-firmware.py` downloads each file and compares it with the list and with the checksum that GitHub publishes. CI does the same.
