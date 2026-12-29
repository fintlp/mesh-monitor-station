# Licences

The station's own code is under the [MIT licence](../LICENSE), the case in the folder [housing](../housing/README.md) under [CC BY-SA 4.0](../housing/LICENSE). This page lists everything it uses. The display shows the same list under **Settings, Help and about, Licences**. A test compares this page with the pinned libraries, so a new one cannot be forgotten.

## In this repository

| Name | Licence |
| --- | --- |
| Inter (font) | SIL OFL 1.1, [text](../station/ofl-inter.txt) |
| JetBrains Mono (font) | SIL OFL 1.1, [text](../station/ofl-jetbrains-mono.txt) |
| jieba 0.42.1 (words of the Chinese keys, and how often they are used) | MIT, [text](../station/chinese-licence.txt) |
| pypinyin 0.56.0 (how these words are pronounced) | MIT, [text](../station/chinese-licence.txt) |
| GeoNames (towns for the search of the map) | CC BY 4.0, geonames.org, shortened |

The towns are from [GeoNames](https://www.geonames.org), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). They are changed: `station/towns-1.xz` to `towns-3.xz` hold only names, places to 0.01 degrees and a rough size. They are made by `scripts/make-towns.py` from geonamescache 3.0.2 (MIT) and cities.json 1.1.67 (CC BY 4.0), which carry the data of GeoNames. `station/chinese.txt` is made from jieba and pypinyin by `scripts/make-chinese.py`. There is no other code from third parties in it. The panel uses no JavaScript library.

## The street map and the satellite picture, only after you ask for them

Nothing of them is in this repository, except in the example pictures of the guides. The station loads the street map of one region itself, or your gateway does with `mesh-station.py map streets on`. The satellite picture comes only from the gateway, with `map satellite on`. Both are stored on your station. The names of streets for the search come from the same file. It is made smaller and darker there.

| Name | Licence |
| --- | --- |
| OpenStreetMap (map data) | ODbL 1.0, © OpenStreetMap contributors, openstreetmap.org/copyright |
| ESA WorldCover (satellite picture) | CC BY 4.0, © ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium |
| Sentinel-2 L2A 120m Mosaic (satellite picture) | CC BY 4.0, contains modified Copernicus data 2020 processed by Sentinel Hub |
| Protomaps (form of the map data) | ODbL 1.0 |

The page Map shows "© OpenStreetMap" as long as the street map is visible, and "ESA WorldCover, Sentinel Hub" with the satellite picture. If you publish a picture of the page, keep this line. The tiles of openstreetmap.org are not used, because their rules forbid to store them for use without a connection.

## Python libraries, installed from PyPI

`install.sh` downloads them, with the versions and checksums in `requirements-direct.txt`. Some of the packages contain other libraries, for example PyYAML has LibYAML (MIT). Their licence files are in `/opt/mesh-station/venv`.

| Name | Licence |
| --- | --- |
| bleak | MIT |
| certifi | MPL-2.0 |
| charset-normalizer | MIT |
| dbus-fast | MIT |
| idna | BSD-3-Clause |
| meshcore | MIT |
| meshtastic | GPL-3.0-only |
| packaging | Apache-2.0 or BSD-2-Clause |
| protobuf | BSD-3-Clause |
| pycayennelpp | MIT |
| pycryptodome | BSD-2-Clause, Unlicense, MIT |
| pypubsub | BSD-2-Clause |
| pyserial | BSD-3-Clause |
| pyserial-asyncio-fast | BSD-3-Clause |
| pyyaml | MIT |
| requests | Apache-2.0 |
| tabulate | MIT |
| urllib3 | MIT |

Only with `install.sh --flash`:

| Name | Licence |
| --- | --- |
| cffi | MIT-0 |
| click | BSD-3-Clause |
| cryptography | Apache-2.0 or BSD-3-Clause |
| esp-pylib | Apache-2.0 |
| esptool | GPL-2.0-or-later |
| intelhex | BSD-3-Clause |
| markdown-it-py | MIT |
| mdurl | MIT |
| pycparser | BSD-3-Clause |
| pygments | BSD-2-Clause |
| reedsolo | Unlicense or MIT-0 |
| rich | MIT |
| rich-click | MIT |
| setuptools | MIT |
| websockets | BSD-3-Clause |

## Add-ons, only if you install them

| Name | Licence |
| --- | --- |
| sgp4 (orbits, only with the add-on Satellites) | MIT |
| rtl-sdr (receives, only with the add-on Pager) | GPL-2.0-or-later |
| multimon-ng (reads the pages, only with the add-on Pager) | GPL-2.0-or-later |

- **Satellites:** the orbits come from [CelesTrak](https://celestrak.org) once a day, under its [usage policy](https://celestrak.org/usage-policy.php). They are not in this repository. The frequencies are taken from the lists of [AMSAT](https://www.amsat.org).
- **Radio:** it uses no library. It is written from the published description of the protocol of [Ferrite](https://github.com/FerriteFW/ferrite), a firmware by its own project under the PolyForm Noncommercial License 1.0.0. No code of Ferrite is in this repository, and the station does not install it. If you use Ferrite, its terms apply to you: they allow only noncommercial use.
- **Pager:** its installer gets [rtl-sdr](https://github.com/osmocom/rtl-sdr) and [multimon-ng](https://github.com/EliasOenal/multimon-ng) from Debian. They run as programs of their own, and nothing of them is in this repository.

## System packages

`install.sh` installs them from Debian and Raspberry Pi. The most visible ones:

| Name | Licence |
| --- | --- |
| Chromium | BSD-3-Clause and others |
| Noto CJK (font) | SIL OFL 1.1 |
| Noto Color Emoji (font) | SIL OFL 1.1, Apache-2.0 |
| Noto Sans and other scripts (fonts) | SIL OFL 1.1 |
| alsa-utils (plays the sound of a radio) | GPL-2.0-or-later |
| cage | MIT |
| dehydrated | MIT |

The rest, such as Python, systemd, OpenSSH, NetworkManager, nftables and sudo, is part of the operating system. The licence of every package is on the station in `/usr/share/doc`.

## Firmware for nodes

Not in this repository. With `--flash`, the station downloads it from the official releases when you ask for it.

| Name | Licence |
| --- | --- |
| MeshCore firmware | MIT |
| Meshtastic firmware | GPL-3.0 |

## What the GPL means here

The Meshtastic library is under GPL-3.0, and `direct.py` and `flash.py` load it. MIT code may be combined with it, so this repository stays under MIT and does not contain the library.

- **You install the station for yourself, also with the file for a new card:** there is nothing to do. That file only downloads, it contains no library.
- **You pass on a finished station, a memory card or an image:** then you pass on the combination with the library. The GPL-3.0 applies to it as a whole, so offer the source code of all of it, including the library. For `esptool` (GPL-2.0 or later) and the system packages, their own terms apply as well.

`esptool` runs as a separate program. This page is not legal advice.

## Only for development

pytest, ruff, iniconfig, pluggy (MIT), packaging (Apache-2.0 or BSD-2-Clause) and Pygments (BSD-2-Clause). They are not installed on the station.

## Names

This is an independent project, not made or endorsed by Meshtastic, MeshCore, OpenClaw, Raspberry Pi, Radtel, Ferrite, DAPNET, AMSAT or CelesTrak. These names, and also APRS, belong to their owners, and are used here only to say what the station works with.

Meshtastic® is a registered trademark of Meshtastic LLC. Meshtastic software components are released under various licenses, see GitHub for details. No warranty is provided - use at your own risk. More at [meshtastic.org](https://meshtastic.org).
