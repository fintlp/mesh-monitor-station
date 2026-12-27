# The page Pager

An add-on in trial. It shows the pages of [DAPNET](https://hampager.de), the paging network of the radio amateurs, received with an RTL-SDR stick: a small USB receiver that was made for television.

**State:** tried only with made-up signals, not with a real stick, and not on a Raspberry Pi. How much of a Raspberry Pi 3 it needs is not measured yet. It is not part of a release.

![The page. All pages are invented](../../docs/images/sdr-pager.png)

## What it does

- **It lists the pages** of the last 24 hours, at most 50, newest on top, with the number that they are for. The same page from two transmitters counts once.
- **A source like a mesh:** it stands in the line at the top and has a card on the overview.
- **It finds its frequency by itself.** Cheap sticks are often some 10 kHz off. At first the station listens to a wider part of the band. With the first page that it can read, it knows how far off the stick is, stores that, and tunes it right. From then on it also hears weaker stations. **Adjust again** starts from the beginning, for example with another stick.
- **It stores no page.** The list is in memory and gone after a restart.

## What it does not do

- Transmit. The stick cannot.
- Receive other paging networks. Only 438.025 and 439.9875 MHz can be chosen. Pages elsewhere are not meant for you, and in many countries nobody may pass them on or keep them.
- Two things at once. A stick hears a part of 2.4 MHz, so APRS on 144.800 MHz and these pages need two receivers, for example a [radio](../radio/README.md) on APRS and the stick on pages.
- Use a second stick. It takes the first one.

## What you need

- An installed Mesh Monitor Station, 2026.12.10 or newer, with the internet for the installation.
- A stick with the chip RTL2832U, and an antenna for 70 cm. The antenna that comes with a stick for television is a poor one.
- Power: such a stick takes about 0.3 A, and a Raspberry Pi 3 gives 1.2 A for all its USB sockets together. If the station shows **Low power**, use a hub with a power supply of its own.

## Install

On the Raspberry Pi, in a copy of this repository. DAPNET is on [438.025 MHz in Austria and 439.9875 MHz in most other countries](https://hampager.de/dokuwiki/doku.php?id=dapnetfrq):

```bash
sudo bash addons/sdr/install.sh 438.025
```

With a name of your own for the display, at most 16 signs:

```bash
sudo bash addons/sdr/install.sh 438.025 name "Pages 70 cm"
```

The installer also gets two programs from Debian, and switches off the driver of Linux that makes a television receiver of the stick. If the page still says that it cannot read the stick, pull it out and plug it in again.

To remove the page and its settings:

```bash
sudo bash addons/sdr/install.sh remove
```

## The two programs

[rtl_fm](https://github.com/osmocom/rtl-sdr) reads the stick and [multimon-ng](https://github.com/EliasOenal/multimon-ng) finds the pages. Both are under the GPL. They come from Debian as packages of their own and run as processes of their own. Nothing of them is in this repository.

## If no page comes

1. Wait half an hour. There are quiet times.
2. The word at the top right is **Receives** while a transmitter is on the frequency. If it never says so, no transmitter reaches the antenna.
3. If it often says so and no page comes, the station could be too weak for the first search, which needs a clear signal, or the stick more than 35 kHz off. A better antenna or a place at the window helps.
