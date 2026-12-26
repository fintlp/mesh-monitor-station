# The page Satellites

An add-on in trial. It shows when amateur radio satellites pass over your station, and where they stand in the sky at that moment. No radio is needed.

![The passes of the next 24 hours, and the way of the chosen one across the sky. The orbits are invented](../../docs/images/satellites.png)

**State:** for four invented orbits, the times agree with a second program, Skyfield, to less than a second. Not tried on a real Raspberry Pi yet. It is not part of a release.

## What it shows

- **The passes of the next 24 hours:** when each one begins, how high the satellite gets, and how long it lasts. Below 10° there are houses and hills, so those passes are left out.
- **The way across the sky** of the next pass, or of the one that you tap. The circle is the horizon with north above, and its middle is straight above you. The open dot is where it comes up, the full one where it goes down.
- **During a pass:** the green dot is the satellite, and the page counts down until it is gone.
- **Where to listen:** for FM satellites, the frequency moves with the Doppler shift during the pass, in steps of 5 kHz. For SSB, you see the band.

| Satellite | You hear | MHz |
| --- | --- | --- |
| ISS | FM | 437.800 |
| SO-50 | FM | 436.795 |
| IO-86 | FM | 435.880. It stays near the equator |
| AO-91 | FM | 145.960 |
| AO-123 | FM | 435.400 |
| AO-7 | SSB | 145.925 to 145.975 |
| FO-29 | SSB | 435.800 to 435.900 |
| AO-73 | SSB | 145.950 to 145.970 |
| JO-97 | SSB | 145.855 to 145.875 |
| RS-44 | SSB | 435.610 to 435.670 |

The frequencies are from the lists of AMSAT for [FM](https://www.amsat.org/live-fm-satellites/) (17 December 2026) and [SSB](https://www.amsat.org/live-linear-satellites/) (31 October 2026). Many of these satellites are old, and not each one is switched on all the time. AMSAT has a page with [who was heard lately](https://www.amsat.org/status/). What you may listen to is not the same in every country.

## What goes out, and what does not

- **Once a day** it loads the orbits of all amateur radio satellites from [CelesTrak](https://celestrak.org). The request is the same for everybody. If the server refuses, the add-on asks later and later, because CelesTrak blocks who asks too often.
- **Where the station is stays on the Raspberry Pi.** You give the installer a Maidenhead locator, which is a square of a few kilometres. Only root and the program can read it, and the display does not show it. From the times on the display, somebody could work out the region.
- **Without the internet** it goes on with the orbits it has. After 14 days the page says how old they are, and after 30 days it shows no times any more.
- It has no way to a radio, and nothing goes on air.

## Install

On the Raspberry Pi, in a copy of this repository, with your own locator. You need a Mesh Monitor Station 2026.12.10 or newer:

```bash
sudo bash addons/satellites/install.sh JJ00aa
```

To remove the page, the orbits and the locator:

```bash
sudo bash addons/satellites/install.sh remove
```

If the page stays empty, this says why: `journalctl -u mesh-station-satellites`

## Made with

[sgp4](https://pypi.org/project/sgp4/) by Brandon Rhodes (MIT licence) calculates the orbits. The installer loads it with a fixed version and checksums into a place of its own.
