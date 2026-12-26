# The page Satellites

An add-on in trial. It shows when amateur radio satellites pass over your station, and where they stand in the sky at that moment. No radio is needed.

![The passes of the next 24 hours, and the way of the chosen one across the sky. The orbits are invented](../../docs/images/satellites.png)

**State:** for four invented orbits, the times agree with a second program, Skyfield, to less than a second. Not tried on a real Raspberry Pi yet. It is not part of a release.

## What it shows

- **The passes of the next 24 hours:** when each one begins, how high the satellite gets, and how long it lasts. Below 10° there are houses and hills, so those passes are left out.
- **The way across the sky** of the next pass, or of the one that you tap. The circle is the horizon with north above, and its middle is straight above you. The open dot is where it comes up, the full one where it goes down.
- **During a pass:** the green dot is the satellite, and the page counts down until it is gone.
- **What to set on your radio:** the frequency to listen on and the one to send on, both with the Doppler shift of this moment. Before a pass you see the ones to begin with.
  - **FM:** in steps of 5 kHz, with the tone that the satellite wants to hear.
  - **SSB:** to 100 Hz. The satellite turns the band around, so when you go up on one side, you go down on the other. **–** and **+** choose the place in the band, and the page keeps both sides together. You begin in the middle.

You tune by hand, or let a receiver follow the pass.

## A receiver that follows

With the page [Radio](../radio/README.md) installed and its radio connected, an FM satellite has the key **Tune radio**, from ten minutes before the pass until its end. Tap it and choose a receiver. It then follows the Doppler shift by itself, also while the display shows another page, and goes back to its channel after the pass. **Stop** ends it at once.

- **It only listens.** What you send, you still set by hand, and the station never transmits.
- Nothing follows until somebody has tapped, and only for this one pass.
- Tuning at the display or at the radio ends it, too. Then the receiver stays where you have put it.
- If the receiver is set to a tone, it can stay silent. The page tells you.
- The receiver must be on FM for this band. If it is not, it goes back, and the page says so.
- Not for SSB: the RT-950 Pro receives no SSB on these bands.

**State:** a calculated pass of the ISS was followed from the tap to the way back, with a pretend radio. Not tried with a real one.

| Satellite | You listen, MHz | You send, MHz | Good to know |
| --- | --- | --- | --- |
| ISS | 437.800 FM | 145.990 FM | tone 67 Hz |
| SO-50 | 436.795 FM | 145.850 FM | tone 67 Hz. If it is silent, two seconds with 74.4 Hz switch it on for a while |
| IO-86 | 435.880 FM | 145.880 FM | tone 88.5 Hz. It stays near the equator |
| AO-91 | 145.960 FM | 435.250 FM | only while the satellite is in sunlight, its battery is weak |
| AO-123 | 435.400 FM | 145.850 FM | tone 67 Hz |
| AO-7 | 145.925 to 145.975 USB | 432.125 to 432.175 LSB | works in sunlight only, and changes to another band by itself, which is not on the page |
| FO-29 | 435.800 to 435.900 USB | 145.900 to 146.000 LSB | switched on by a schedule |
| AO-73 | 145.950 to 145.970 USB | 435.130 to 435.150 LSB | |
| JO-97 | 145.855 to 145.875 USB | 435.100 to 435.120 LSB | |
| RS-44 | 435.610 to 435.670 USB | 145.935 to 145.995 LSB | |

**How exact it is:** the calculation agrees with Skyfield to less than 100 Hz. A locator of six signs adds about 100 Hz at most, one of four signs up to 2 kHz: enough for FM, not for SSB. Orbits that are some days old, the satellite and your radio have errors of their own, so for SSB tune the rest by ear.

Sending needs an amateur radio licence.

The frequencies are from the lists of AMSAT for [FM](https://www.amsat.org/live-fm-satellites/) (17 December 2026) and [SSB](https://www.amsat.org/live-linear-satellites/) (31 October 2026). Many of these satellites are old, and not each one is switched on all the time. AMSAT has a page with [who was heard lately](https://www.amsat.org/status/). What you may listen to is not the same in every country.

## What goes out, and what does not

- **Once a day** it loads the orbits of all amateur radio satellites from [CelesTrak](https://celestrak.org). The request is the same for everybody. If the server refuses, the add-on asks later and later, because CelesTrak blocks who asks too often.
- **Where the station is stays on the Raspberry Pi.** You give the installer a Maidenhead locator, which is a square of a few kilometres. Only root and the program can read it, and the display does not show it. From the times on the display, somebody could work out the region.
- **Without the internet** it goes on with the orbits it has. After 14 days the page says how old they are, and after 30 days it shows no times any more.
- Nothing goes on air. The one thing that the page can ask for is that a receiver of the page Radio follows a pass.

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
