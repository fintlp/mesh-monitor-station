# Changelog

## Unreleased

- **Station update** shows the installed and the available version, what is new, and a button only when there is something to install.
- Updates show their steps and a progress bar instead of "Working…", and the result stays on the display until you tap OK.
- Every week the station looks for new versions of its own software, too. For system updates and for station updates you choose whether they install by themselves or only show a note at the top of the display. Station updates wait for your tap unless you change that.
- After **Earlier version**, new station versions wait for your tap again, so that the version you left does not come back by itself.

## 2026.12.2

First release, an early version. It runs on a Raspberry Pi 3B with the official touch display, but it has not been tested with real nodes yet. Install it with `install.sh`, see the README.

What it does: overview, history and warnings for one Meshtastic and one MeshCore node, through OpenClaw, over the network or over USB, with a settings screen, pairing by code, a setup assistant, help, signed updates, a firewall, a weekly system update, a security check, a status light, a clock, a start animation, brightness and a picture that can be turned upside down. Optional: backup, approved firmware and restore for nodes on USB.
