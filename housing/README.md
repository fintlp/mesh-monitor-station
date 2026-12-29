# A case for the Mesh Monitor Station

A 3D-printable desk case for a Raspberry Pi 3 with the first official 7 inch touch display. It leans back by 12 degrees and seems to float above a flat foot.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/images/station-night.jpg">
  <img src="../docs/images/station-day.jpg" alt="The station in this case on its foot, between a handheld amateur radio and a small Meshtastic node. A rendered picture with example values">
</picture>

- **Size:** 207 x 135 x 56 mm without the foot
- **Fits:** the first Raspberry Pi Touch Display (800 x 480 pixels, glass 192.96 x 110.76 mm) with a Raspberry Pi 3 screwed to its back. The newer Touch Display 2 (720 x 1280) does not fit.
- **Same family:** the [Heltec V4 mesh cases](https://github.com/fintlp/heltec-v4-mesh-cases) for small nodes have the same look.

## Parts

![The parts from behind: housing, display with the Raspberry Pi, inner frame, back cover, and the foot below](images/parts.jpg)

| File | Quantity | Colour | On the plate |
| --- | --- | --- | --- |
| `housing.stl` | 1 | black | front face down |
| `lettering-white.stl` | 1 | white | load together with the housing, see below |
| `inner-frame.stl` | 1 | black | flat back down, narrow rim up |
| `back-cover.stl` | 1 | black | flat, outside down |
| `foot-105mm.stl` or `foot-90mm-steel.stl` | 1 | black | standing on its front face |

The STL files are in print orientation. Do not rotate them, and never move the lettering apart from the housing.

| Folder | Contents |
| --- | --- |
| [`stl/`](stl/) | ready to print |
| [`step/`](step/) | the same parts as solids, for changes in a CAD program |
| [`source/`](source/) | the parametric source in Partdown, the text format of Claude's 3D Builds. It includes simplified models of the display and the Raspberry Pi |

### Choose a foot

Both feet are as wide as the case and 7 mm high, and both slide into the same grooves.

| | `foot-105mm` | `foot-90mm-steel` |
| --- | --- | --- |
| Depth | 105 mm | 90 mm |
| Weight | about 150 g of PETG | about 100 g of PETG and 225 g of steel |
| Also needed | nothing | flat steel, 20 x 4 mm, two pieces of 180 mm |
| Force that tips the station back, at the top edge of the screen (calculated) | about 4 N | about 4 N |

![Both feet from below. The shorter one has two flat steel bars in its compartment](images/feet-from-below.jpg)

For the steel, lay the two pieces side by side and hold them together with tape. Push the front edge under the lip of the compartment, then press the rear edge in until the two hooks catch it. One piece of 180 x 40 x 4 mm fits, too.

## Screws and small parts

| Part | Quantity | Used for |
| --- | --- | --- |
| Screw M3 x 8, socket head | 4 | inner frame to the display |
| Screw M3 x 12, socket head | 4 | inner frame to the housing |
| Heat-set insert M3, 6 mm long, 5 mm outside | 4 | two in the housing, two in the inner frame. The holes are 4.4 mm |
| Rubber pad, 8 mm round, 1.5 to 2.5 mm thick | 4 | under the foot |
| Small cable tie, at most 3.5 mm wide | 2 | the cables |

**Do not use longer screws for the display.** M3 x 8 goes 2 mm into its threads. A longer screw can press on the panel and break it.

## Print settings

Settings for an Anycubic Kobra S1 Max with ACE 2 Pro, 0.4 mm nozzle, textured PEI plate. The housing needs a bed of at least 210 x 140 mm.

- Material: PETG for all parts, about 300 g for the case and the foot on top of that
- Layer height 0.2 mm, first layer 0.2 mm
- 4 walls, 5 top and 5 bottom layers, 25 % gyroid infill, 40 % for the inner frame and the foot
- Nozzle 240 °C (245 °C first layer), bed 75 to 80 °C
- Outer walls about 50 mm/s, seam at the back
- Supports off for all parts
- Elephant foot compensation 0, otherwise the white letters get thin

Extra settings per part:

- Housing: 0.12 mm layers above the first 0.6 mm make the sides finer. It takes some hours longer.
- Foot: 5 mm brim, because it stands tall on a narrow face.
- Inner frame: print it in black, also for a white case, so that the gap around the glass looks dark.

### White lettering (multi-colour printer)

1. Import `housing.stl` and `lettering-white.stl` in one go.
2. Confirm "load as a single object with multiple parts". Both keep their exact position.
3. Give white to the lettering and black to the housing. **White prints first** in each of the first three layers.
4. Check the slice preview: layers 1 to 3 show white letters in the black front, layer 4 is all black.

Use a prime tower and a generous flush from black to white, otherwise the letters turn grey. Without a multi-colour printer, print the housing alone. The letters are then engraved 0.6 mm deep.

## How it goes together

1. **Inserts:** melt two into the posts inside the housing and two into the bottom edge of the inner frame, until they are flush. Start at about 250 °C and let the heat do the work. A slim tip helps, because there is little room below the top wall.
2. **Display:** lay it on a soft cloth, glass down. The Raspberry Pi stays screwed on.
3. **Inner frame:** put it on with its two long tabs towards the HDMI and power sockets. Keep the flat cables at the edge of the glass free. Put in the four M3 x 8 screws lightly, make the edge even all around the glass, then tighten them gently.
4. **Cables:** plug them in, lead them to the lower corners, and tie each one through its pair of slots, so that a pull does not reach the sockets.
5. **Housing:** lower it over the display, with the name on the side of the long tabs.
6. **Fix the frame:** two M3 x 12 screws from behind at the top, two from below through the bottom. Stop as soon as they are snug.
7. **Back cover:** slide it in from the top until it clicks. The cables leave through the two notches.
8. **Foot:** stick on the four rubber pads, then slide the foot in from behind until it stops. Its springy sides hold it. To take it off, pull firmly.

If the picture is upside down, the station can turn it, and touch follows: in the settings under **Display, restart**, **Turn the picture**.

## Licence

This folder, with the models, source files and images in it, is under [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](LICENSE), apart from the MIT licence of the software. You may print, remix and sell the case, as long as you credit this repository and share remixes under the same licence. The case comes as it is, without any warranty.

The licence does not cover the names of others. Raspberry Pi is a trademark of Raspberry Pi Ltd, and Heltec, Anycubic and Radtel belong to their owners. This project is not affiliated with or endorsed by them. The lettering is drawn with the font [Inter](https://rsms.me/inter/), which is under the SIL Open Font License.
