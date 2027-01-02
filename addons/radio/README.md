# The page Radio

This page shows the receivers of an amateur radio on the display of the Mesh Monitor Station, tunes them, and remembers who was heard. It also lists the APRS stations. The radio is connected with its programming cable.

![The page of receiver A. All names are invented](../../docs/images/radio.png)

**State:** in use with a real RT-950 Pro on a Raspberry Pi 3. Since 2026.12.10 its files come with the station, and nothing of it runs until you add a radio.

## What it does

- **A source like a mesh:** the radio is in the line at the top, beside the meshes, and has a card on the overview. While it is chosen, **Messages** shows its APRS messages and pages, and **Map** what it has heard. With only a radio, there is no such line, and its page is the first page. On a station before 2026.12.10, the page has a key at the bottom.
- **A page for each receiver:** frequency, name of the channel, zone, mode, tone, signal, and the activity of the last minute. The line at the top always shows all of them, with a green light on the one that receives right now. A tap goes to another one.
- **Who was heard:** the last three calls of this receiver, and behind a tap the last 24 hours of all, with name, signal and length. So you see what happened while nobody was in the room. No sound is recorded, also not while you listen, and the list is gone after a restart.
- **Tuning:** one channel or step up or down, another zone or band, scanning, muting, switching a receiver off, a channel from the list, or type a frequency.
- **The saved name of a frequency:** if you type a frequency on which the radio has a channel, its name appears in italics. Then you know what you hear, but the channel is not loaded: the receiver keeps its own offset and tone, so a repeater may not hear you. **Load channel** shows where the receiver sends now and where the channel would send, each with the tone, and a tap loads it. If several channels have this frequency, the name is the one with the same mode that stands nearest to you, and **+2** says that there are two more. The station cannot know which one you hear. A name in normal letters is a channel that is loaded. The names come when the list of channels has been read completely. Reverse, set by hand on the radio, is not in what the radio tells about a typed frequency.
- **Listen:** the key with the loudspeaker plays what the receivers hear on a headphone or a speaker of the station. See [Listen](#listen).
- **Scope:** the key **Scope** shows how strong everything around a frequency is, as bars and as a waterfall. See [Scope](#scope).
- **Mode:** the key with FM, NFM, AM or NAM beside the frequency changes it. A stored channel is never changed: the receiver leaves the channel and stays on its frequency, in the new mode. Look at the radio before you transmit afterwards, because a frequency without its channel has another tone and offset.
- **Squelch:** the key beside the mode, or beside **Use** on the page of C, shows the level, 0 to 9, and a tap changes it, also while C is used for APRS. While the page is open, you also see the noise floor and the signal below the squelch, so you can look for the source of a noise. The radio tells all this only on its own squelch page, so the station opens that one meanwhile: it holds the key SIDE1 and turns the knob, one step up and back at once. You may hear that for a moment. A stored channel can keep a squelch of its own in the radio. Then the page shows that one and says so: a new level is stored in the channel, just as when you turn the knob. Only looking changes nothing, with one exception: if the connection breaks between the step up and the step back, the squelch stays one step higher, also the one that is stored in a channel. That can happen in the first one to two seconds and again for a moment about every 25 seconds, because the radio lets go of SIDE1 after 30 seconds and the station presses it again before. The same can happen without a broken connection, when an answer of the radio gets lost. The page then says which receiver to look at, or which channel and the level it had, until somebody has opened **Squelch** there. It forgets that when the program of the radio starts again, so after a power failure nothing tells you: look at the squelch yourself then. When the station only stops or restarts its program, it takes the step back first. A channel without one stays as it is, and the level belongs to the receiver. The receiver is the active one of the radio until you leave the page, then the old one is it again. If the cable is pulled out meanwhile, the radio lets go of SIDE1 by itself within 30 seconds, but the receiver stays the active one: look before you transmit. At 8 or 9, the radio does not tell which of the two it was, so the page asks you to choose. If a channel has a squelch of its own in the radio, that one counts. Firmware 0.9.18 or 0.9.21.
- **Low Power Mode:** with a battery below 20 %, the radio goes into it by itself. Then only the active receiver works, in short bursts. The other receivers, APRS, broadcast stations, scanning and GPS are off. The page of the radio says so, a few seconds later. It ends by itself when the battery is at 80 %, or when you hold SIDE1 and SIDE2 on the radio for one second. When it begins is set under Menu 0 7 7.
- **Battery of the radio:** before that, the station warns, 10 points above the level that is set on the radio, so at 30 % if you have changed nothing. The light at the top says it on every page, and the page of the radio says at which level the mode begins. With a firmware that the station does not know, or with the mode not on Auto, it warns at 30 %. The radio does not tell whether it is being charged, so the station looks for a level that rises: the warning goes away when it has risen by one point, which can take 20 minutes or more. If it stays longer, look at the charger. It comes back when the level falls again. In the Low Power Mode, the light at the top goes out in the same way, and the page goes on saying that only one receiver works.
- **If no APRS station comes in any more:** look at the first page of the radio. With the layout **Single + scope** (Menu 0 7 2), its small spectrum uses the receiver while A or B is the active one, and APRS waits: the radio then says "paused" at C. Choose the layout **Watch**, or press # there to pause the spectrum.
- **APRS:** while the radio uses a receiver for APRS, its page lists the stations that the radio has heard in the last 24 hours, at most 50: name, kind, how far away and in which direction, over which digipeater, and its text or weather. The radio does the decoding, so switch on APRS there. The distance needs a position in the radio. A tap on a station shows all that it has told: speed and course, height, wind and rain, too. **Mail** lists the last 50 APRS messages to and from the radio, and tells how many are new. It is only for reading: answer on the radio, and a message stays new until you open it there. Everybody at the display can read them, but on air they were public anyway.
- **What receiver C is used for:** the key **Use** on the page of C makes it a channel that you tune like A and B, or uses it for APRS or as a pager. The radio does one of them at a time. Channel and pager never send by themselves. APRS can, so a question comes first: it shows what the radio is set to send, for example beacons with your position and how often, and only **Yes, APRS** and then the PIN of the station switch it on. `admin.py` checks the PIN, and the program of the radio takes this one wish from nobody else. Your yes counts only for what the page has shown: if the radio is set to send something else by then, nothing changes, and the page asks you to look again. Sending needs a licence. The other settings of the radio stay as they are. This works with Ferrite 0.9.18 and 0.9.21 only, because another version can keep its settings elsewhere. With any other version, the key does not appear.
- **Pager:** while the radio decodes POCSAG (its Pager mode), the page lists the messages of DAPNET, the paging network of the radio amateurs, on [438.025 MHz in Austria and 439.9875 MHz in most other countries](https://hampager.de/dokuwiki/doku.php?id=dapnetfrq). Ferrite begins with 439.9875 MHz, so choose yours with the key **Tune** on the page of the pager, or on the radio under Menu 0 4 2. A third key takes another frequency in the 70 cm band of the radio amateurs, 430 to 440 MHz, but none from 433.05 to 434.79 MHz: small transmitters of everybody are allowed there, so there can be pagers of other people. Pages on any other frequency are dropped before they reach the page, also when somebody has chosen one on the radio, because they are not meant for you, and in many countries nobody may pass them on or keep them. The station keeps no page: the list is gone with the program. APRS pauses in that mode.
- **Broadcast stations:** while a receiver is on one, its page shows in place of the signal scale and the calls whether it comes in stereo, the signal-to-noise ratio, the signal, and the text that the station sends along (RDS), for example the title of the song. The radio tells this only while it shows its first page. The station keeps none of it.
- **Pictures (SSTV):** the radio decodes pictures that radio amateurs, and at times the International Space Station, send as sound. Behind the key **Pictures**, the station shows them with time, frequency and mode, and keeps the last 20, because the radio keeps only the newest. Reading one over the cable takes about half a minute. **Open SSTV** opens that page on the radio, and **Leave SSTV** goes back (by hand: Menu 0 3 7). SSTV listens to the active receiver, so the one on the display becomes that. Leaving while a picture comes in ends that picture. While that page is open, the other receivers of the radio pause and it cannot be tuned from the display. For a satellite with SSTV, use the satellite page of the radio: it follows the Doppler shift and decodes at the same time. Needs station 2026.12.10 or newer.
- **GPS:** its own page, with a key beside **Pictures**. The position, the locator, the age of the position, the kind of fix and the number of satellites come all the time. Accuracy, height, speed and direction come only while the radio shows its own GPS page, and the sky with each satellite and its signal from the next page there. The keys **Open on the radio**, **Satellites** and **Leave GPS** do that (by hand: Menu 0 6 2, then right arrow). The station keeps the last ones for an hour and says how old they are. The radio receives GPS and BeiDou. Of a satellite that it does not use, it does not say which system it is, and sometimes not where it stands.
- **On the map:** the APRS stations as blue triangles, and the channels whose place is stored in the radio as grey squares, each with a key that switches them on and off. A tap on a square tunes a receiver to that channel. It needs a station with layers on the map, and the switch **It stands beside this station**, because only you know that the radio stands where the node of the first mesh stands.
- **Along with a satellite:** an add-on that knows the passes can hand over a plan for one receiver, a few frequencies with their times, because the frequency of a satellite drifts while it passes (Doppler). The station then tunes that receiver step by step, also when the display shows another page, and brings it back to its old channel or frequency at the end. It only listens. Off until somebody taps, and only for FM: this radio has no SSB on 2 m and 70 cm. The rules are in [DRIVERS.md](DRIVERS.md#along-with-a-satellite).
- **ACARS:** the messages between aircraft and their airlines. Off at first, see [ACARS](#acars).
- **Let go:** while the station is connected, the radio itself refuses its own transmit key. **Let go** ends the connection, and 10 seconds later the key works again. It then sends where the radio is tuned, also when somebody has tuned it at the display. Look at the radio first. While a receiver goes along with a satellite, or hears a signal from the scope, **Let go** first brings it back. That takes a second or two, and at most 14 if the radio does not take it at once. If it does not work, the page says which receiver may still be on the frequency of the satellite. The station does the same when it shuts down, restarts or updates itself. If the cable is pulled out or the power fails during a pass, the receiver stays on the frequency of the satellite, so look before you transmit.
- **Dry TX, for tests:** the key beside **Let go** switches Dry TX of the radio on, after a page that says what it does. The radio then does everything as if it were sending, but with the power stage of its transmitter off. **A very weak signal can still go out,** so use a dummy load, and do not take it as a lock against sending. The key is dark while it is on. **Only the radio can switch it off again:** Menu 0 8 8 5, or switch it off and on. The station can neither switch it off nor switch it on by itself, so look at the key again after the radio was off. It believes what the radio says and measures nothing. With Dry TX on, the transmit key of the radio works while the station is connected, which it does not do otherwise, but without the power stage.

![The radio beside two meshes on the overview. All values are invented](../../docs/images/radio-overview.png)

![The map with APRS stations and repeaters. All of them are invented](../../docs/images/radio-map.png)

![The channels of one zone](../../docs/images/radio-tune.png)

![A typed frequency with the saved name in italics](../../docs/images/radio-saved-name.png)

![The channels that are saved on this frequency](../../docs/images/radio-saved-load.png)

![The APRS stations. All of them are invented](../../docs/images/radio-aprs.png)

![The APRS messages. All of them are invented](../../docs/images/radio-aprs-messages.png)

![A received picture. It is drawn for this guide](../../docs/images/radio-pictures.png)

## What you need

- An installed Mesh Monitor Station, 2026.12.10 or newer.
- A Radtel RT-950 Pro with the [Ferrite](https://github.com/FerriteFW/ferrite) firmware, and its cable with a serial chip. KISS must be off, or not on the cable. This part of the station is written from the published description of the protocol, and nothing of that firmware is in this repository.
- Or, in trial, a radio of the MD-UV380 family with the RadioFoundry firmware, see [RadioFoundry](#radiofoundry).
- Other radios need [a driver of their own](DRIVERS.md).

## RadioFoundry

A radio of the MD-UV380 family with the [RadioFoundry](https://github.com/RadioFoundry/RadioFoundry) firmware can stand on the page Radio, too, over its USB programming cable.

**In trial:** the reading was tried for a minute with one real radio, a Retevis RT3S on a Mac: channels, modes and the display came. Nobody was on the air, so signal, callers and the warning below are tried with a pretend radio only. With a real radio on a station, nothing is tried yet.

You see:

- frequency, channel, zone, mode with colour code and time slot, tone, signal, and the activity of the last minute,
- who was heard, and who calls or called last: name, number, and to which talk group,
- the display of the radio, behind the key **Display**. The station asks for it only while that page is open.
- And you hear it, behind the key with the loudspeaker, when the radio is a [network adapter](#with-sound-the-radio-as-a-network-adapter) on USB.

**It reads, with one exception.** Over the serial port, three requests read: its version, five of its lists, and a picture of its display. The exception is the key [APRS](#set-it-to-aprs-from-the-station), only with **Show and tune**: seven fixed requests, compared byte for byte, and the first one takes from the radio that it can send. Keys, the transmit key, other frequencies and everything else are not in the list, so they do not leave the program.

- The firmware can tell where a caller is. The station drops that at once.
- The names of callers are what they send or what stands in the list of the radio. Nobody checks them.
- If the radio says that the firmware may be for its other version, 5 W or 10 W, the page **Display** shows a warning. That does not catch every wrong file, so look at the label of the radio.
- A version of its language that the station does not know is left alone, and the page says so.
- Only one program can use the cable. Remove the radio from the station, or pull the cable, before you use a program for its channels.

The display cannot add this radio yet, because the station never tries several languages on one cable. So say with the script which one it is:

```bash
sudo bash addons/radio/install.sh usb-NAME driver rfoundry1
```

That stays until the radio is removed. **Earlier version** goes back to a station that does not know this radio: its page is then empty until the next update.

### With sound: the radio as a network adapter

On USB, this radio is either a serial port or a network adapter, and it hands out its sound only as a network adapter. The station takes both, and everything else on the page is the same.

**In trial:** with a real radio, the sound over USB was heard on a computer, on the web page of the radio itself. On a station, state and display of a real radio work this way. Its sound was played there only from the network code of the firmware, running on a computer.

1. Add the radio while it is a serial port, as above.
2. On the radio: **Settings**, **Connections**, **USB network at start**. Then switch it off and on.
3. On the page Radio, tap the key with the loudspeaker, then **Listen**. How to connect a headphone or a speaker stands under [Listen](#listen).

- The volume knob of the radio counts here, too. At zero, nothing comes.
- You hear it while the squelch is open, FM and DMR. DMR sound over USB is not tried yet.
- One program can listen at a time. While the web page of the radio is open somewhere with its sound, the station says so.
- After a new DMR number, or another **USB link address** than **By DMR ID**, the station does not find the radio any more. Leave the setting on **By DMR ID**, and pull the cable once after a new number.
- To remove the radio, switch it off first. If you remove it while it is a network adapter, its page goes, and the lock described below stays until the next update of the station without the radio.
- To go back, switch **USB network at start** off again. Without sound, the serial port is all that the station needs.

### APRS with this radio

While the radio is a network adapter and stands on a frequency of APRS, on FM, its page lists the APRS stations, and the map shows them. The firmware does not hand out what it has heard itself, so the station decodes it from the sound. It knows the frequencies of the firmware: 144.800 MHz in Europe, 144.390 in North America, 145.175 in Australia, 144.575 in New Zealand, 144.660 in Japan and 144.640 in China. On every other one, nothing is decoded.

**In trial:** it reads packets that the code of the firmware and our own test program have made, also with noise, hum and a weak high tone. Not tried with a real radio yet.

1. Put the radio on a channel with this frequency, in FM. Or let the station do it, see [below](#set-it-to-aprs-from-the-station).
2. Turn the volume knob up a little: at zero, the radio hands out no sound. Nobody has to hear it, and the speaker of the station stays quiet until you tap **Listen**.
3. Set the squelch low. What does not open it is not heard.

- You see who was heard, over which station, how far away, and what they send: weather, speed, height and a short text, for 24 hours. Messages between other people are left out.
- While the radio stands there, the station listens all the time, so the sound on the web page of the radio is busy.
- **The station only listens, but the radio can answer.** With your callsign as its name, the firmware confirms APRS messages to you by itself, and it sends your position when you have switched that on. Without a callsign at the start of the name of the radio, it sends nothing of this, says its manual.

### Set it to APRS from the station

With **Show and tune**, and while the radio is a serial port, its page has the key **APRS**. It explains what happens, and the next tap does it:

1. The station looks: the radio must not transmit, scan or be a hotspot.
2. It **forbids the radio to send**, with the test limit of the firmware. That holds for everything: the transmit key, confirmations of APRS, a beacon.
3. It asks the radio whether that holds. Without a clear yes, it stops here and does not tune.
4. It tunes the radio by frequency: 144.800 MHz, FM, 25 kHz, no tone. No other frequency is possible.
5. It looks at both once more, and makes the radio a network adapter, for the sound.

**In trial:** tried with a pretend radio only, not with a real one.

- **Nobody can send with this radio then,** also not in an emergency, until it is switched off and on.
- **After that it can send again at once,** and it may still be on 144.800 MHz, because the radio remembers the last frequency. So choose another channel on the radio before you switch it off.
- The station has no way to lift the block or to go back to a channel. Both are done at the radio.
- While the radio is a network adapter already, the key is not there: the station gets no right to change anything over that way. Switch the radio off and on first. With **USB network at start**, it never is a serial port, so tune it by hand.
- The page says under the list whether the radio can send.

### Why the station locks this adapter away

**In short:** As a network adapter, the radio passes packets for most addresses on over the air, on a DMR channel, and a program at the address that it hands out may press its transmit key. So the adapter never becomes a network of the station:

- As soon as it is plugged in, before any other program hears of it, `radio-link.py` puts it into a closed network in which only the program of the radio lives. The browser, OpenClaw and all other programs cannot reach it. If that ever fails, the adapter is switched off.
- This network is there before the station looks for devices, and it stays while the program of the radio starts again. A radio that nobody has added goes into another closed one, and stays off.
- In there, one address can be reached, and it is the radio itself. It is made from the DMR number in the radio, and `radio-link.py` asks the radio for it. There is no way to any other address, and no IPv6.
- The station does not take the address that the radio hands out. From any other one, the radio itself refuses keys, the transmit key and tuning, and sends nothing on. The station looks at this before it listens: if the radio would take keys, it hangs up.
- The list of requests holds eight addresses of the radio to read, the word for sound on, and the two answers that keep a connection alive or end it. The words for keys, the knob, tuning and a new firmware are not in it.

## Listen

The station can play what the receivers of the radio hear. The sound comes over the same cable as everything else, so the radio needs no other one.

**In trial:** built and tried with a pretend radio and with the simulator of Ferrite 0.9.19, not yet with a real radio and a real speaker.

1. Plug a headphone or a speaker with its own amplifier into the round socket of the Raspberry Pi, or a headphone or a speaker with a USB plug into USB. A Raspberry Pi 5 and a Zero have no round socket. The sound of a display or a television on HDMI is not in the list.
2. Turn the volume of the speaker down, and do not put the headphone on yet.
3. On the page Radio, tap the key with the loudspeaker, right beside the receivers, then **Listen**. While it plays, that key is dark.
4. **−** and **+** change the volume. With more than one output, choose it under **Where**. A USB one comes first.

![The page Listen. All values are invented](../../docs/images/radio-listen.png)

- You hear one receiver at a time, the first one with an open squelch, and the page says which one. Broadcast stations are heard, too. The radio chooses this, not the station.
- The volume of the radio does not matter. The radio sends its sound with an automatic level of its own.
- It is off until somebody taps, and off again after a restart, after **Let go**, and when the cable was pulled out. After a short break of the connection it goes on by itself, at most once in a minute. The volume and the output are remembered.
- Tuning works as before while you listen, and also with **Only show**.
- Everybody in the room hears it. What you may let others hear is not the same in every country.
- Nothing is recorded. Less than a second of sound waits in memory, and then it is gone. It leaves the station only through the speaker.
- While you listen, the cable works at 230400 instead of 115200 baud. Some cables or long extensions may not manage that. The station then goes back to the old speed, and the page shows everything else as before.
- It needs a firmware that offers sound over the cable. If the key is missing, the radio has not offered it.

## Scope

In trial, tried with a pretend radio and the simulator of the firmware. It needs Ferrite 0.9.21 on the radio. With an older firmware, there is no such key.

1. On the page of a receiver, tap **Scope**. It begins at the frequency of that receiver.
2. Above is the last sweep, in dBm, and a thin line for the highest level of each frequency so far. **Peaks** switches that line off, and on again from the beginning. What is above the dashed line, 10 dB over the noise, counts as a signal. Below is the waterfall: a line for each sweep, the newest at the top, with marks for how long ago it was. The stronger a signal, the darker it is by day, and the brighter at night.
3. Tap a signal. You see its frequency, its level, and the name if it is one of your channels. **Tap it again**, or tap **Hear it**, and you hear it: receiver A goes there, and this page stays. The radio cannot listen and measure at the same time, so the scope pauses and keeps its last picture. One more tap on the signal, or **Go on**, and it measures again. When you leave the page, A goes back to where it was. **Tune A** goes there for good, and **Scope** then brings you back to the same part of the band.
4. In the waterfall, you can tap a signal that is already gone, too.
5. **Strongest** marks the strongest signal, and **Next signal** the one after it.
6. Swipe sideways to move along the band, and pinch with two fingers to zoom. A swipe never tunes. **Lower** and **Higher** move by half the width, and **Narrower** and **Wider** change it: 0.6, 1.5, 3 or 6 MHz. **Back** ends the scope.

![The scope. All signals are invented](../../docs/images/radio-scope.png)

![The scope pauses while you hear a signal. All signals are invented](../../docs/images/radio-scope-hear.png)

- While the scope runs, the radio only measures, one frequency after the other. You hear nothing, and APRS and the other receivers pause. While you hear a signal, they work. A few seconds after the page is gone, they go on by themselves.
- A receives it in the mode that it has there, for example FM. In the airband it has to be AM: **Tune A**, then choose the mode.
- **While you hear a signal, receiver A really is on that frequency,** without the tone and the offset of its channel. While the station is connected, the radio refuses its own transmit key, and **Let go** first brings A back, as does a normal shutdown or restart of the station. But if the cable is pulled out or the power fails in that moment, A stays on the frequency of the signal, and the transmit key works again after 10 seconds. So look at the radio before you transmit.
- One sweep has 120 steps and takes a bit more than a second, so a short signal can be missed.
- A signal shows with the width of the filter of the radio. With **Wider**, the steps are larger, and a narrow signal between two of them can look weaker or be missing.
- A signal beside your channels is as exact as the steps: 5, 12.5, 25 or 50 kHz. Tap **Narrower** before you tune to it.
- The dotted line with the letter shows where the receiver is tuned to, and the small marks at the lower edge are your channels.
- The radio can refuse it and then says why, for example while it scans, transmits or is in its Low Power Mode.
- The scope only receives. The waterfall is kept nowhere and is gone with the page.

## ACARS

Aircraft and their airlines exchange short messages on VHF: times, positions, weather, notes of the crew. The radio can decode them, and the station can show them.

**At your own risk.** These messages are not meant for you. In many countries you may not listen to them, write them down, pass them on or use them, and a display that others can see may count as passing on. Look up the rules of your country before you switch this on.

1. On the station: cog wheel, PIN, **Extended functionality** (in 2026.12.10 it is called **Experimental**), **ACARS**. Read the note and confirm it. This is for all radios of the station.
2. On the page of receiver C: **Use**, **ACARS**, **Open ACARS**. Or on the radio: Menu 0 3 8. The left and right arrows of the radio choose the frequency there.
3. The page Radio then shows ACARS in the place of receiver C, with its frequency, and A and B are grey, because they pause. A tap on a message shows all of it. **APRS list** shows the stations heard before.
4. To end it, tap **Leave ACARS**, or press Back on the radio. C is then what it was before.

The key **Use** on the page of C lists ACARS, too, with the way to open it. **Messages** has a key **ACARS** of its own: these messages are never among those for you, and they are not counted as new.

![Messages of aircraft. All of them are invented](../../docs/images/radio-acars.png)

- While ACARS is open on the radio, the receivers A, B and C pause, and with them APRS.
- The list is the one of the radio: the last 16 messages, gone when it is switched off. The station stores none of them, writes none into a log, and shows them only on these two pages.
- While the switch is off, the station does not ask the radio for them. When you switch it off, they are gone from the display within seconds.
- **Damaged on the way** means that the check of the message failed, so its text can be wrong. **Not complete** means that a part is missing.
- It needs Ferrite 0.9.15 or newer, and station 2026.12.10 or newer. An update of the station brings the page for the radio along.

## It presses no transmit key

Over the same cable, a program could also press the transmit key. So this page is different from one that only reads, and it has these locks:

- A list of the few requests that may go to the radio, each with a check of its whole content. All others do not leave the program: every other key, every other command, beacons, messages, writing the memory, and writing any setting but one, see the next line. One place in the program writes to the port, and it looks at the list first. A test tries all 256 kinds of request. Before each tuning, the station looks at what the radio is doing. If that look is more than a second old when its turn comes, it looks again. The same holds for SIDE1, also each time it is pressed again. Settings are written only within two seconds after the look. If that takes longer, nothing is changed, because the radio takes them only with the last part.
- **Two keys, for the squelch only:** SIDE1, and the knob while SIDE1 is held. The transmit key would go over the same kind of request, so the list compares each byte, and a test tries every key with every action. Before the first key, the radio must show its first page with nothing over it, and must not transmit. Its own quick menu, for example, gives SIDE1 another meaning: the GPS. No setting of the firmware 0.9.18 or 0.9.21 makes SIDE1 a transmit key. After each step, the station reads the page of the radio, and lets go if it is not the one for the squelch.
- **A few keys to open GPS, ACARS and SSTV, and to go back:** MENU, some digits, the right arrow and Back held. The station reads the page of the radio before every key, and each key may go out only on the one page where it belongs. It begins only on the first page, in all three layouts, when nothing lies over it and a receiver is active for which MENU opens the menu there, and not while the radio transmits, works as a repeater or has its keys locked. When another page than expected comes, it stops and says so. A lost key is not sent again. The transmit key, # and * are not among them. One risk remains: if somebody presses a key on the radio in the same moment, between the look and our key, that key can land on another page. The worst case: MENU also means OK, and OK on a finished APRS message, on **Beacon now** or on **Send** in the DTMF dialer transmits. The look is at most one second old, and from the first page it takes several keys to get there, so this is very unlikely, but not impossible. The other keys send nothing by themselves, and the radio takes no key from the station while it transmits. So do not use the radio while the station opens a page. Firmware 0.9.18 or 0.9.21.
- **The scope only receives.** The request takes four widths, the bands that the radio can measure, and the end of it. All else is refused.
- **One command in words, for Dry TX:** `set 0 8 8 5 On`. It can only take power away from the transmitter. Some builds of the firmware take many more of such commands, and a few of those transmit, so the list compares this one byte for byte and refuses all others, `Off` too. An installed firmware takes no other one anyway, and it refuses `Off` from a computer in every build. No key is pressed for it. It goes out only after a tap, not while the radio transmits, and with **Only show** not at all. That it is on, the page takes from the state of the radio. If that does not come within 5 seconds, the page says so.
- **The one thing that can make the radio send is receiver C for APRS,** see below. With **Only show**, the station cannot do that either.
- It can write two settings: what receiver C is used for, and the frequency of the pager, on which the radio only receives. The radio takes its settings only as a whole, so the station reads them, changes these four switches, or the frequency too, and writes them back at once. The list compares every other byte with what the radio has just told, takes only a frequency in the band of the radio amateurs for the pager, and refuses the rest. Afterwards the station reads all of them back and says so if any other byte is different. The two uses of C that hand the transmitter to an app or always send beacons, KISS and Tracker, cannot be switched on from here. The settings are in memory for that moment only. While the question about APRS is open, somebody can change the settings on the radio: then the station switches nothing, and you look again.
- **After Yes, APRS, the radio itself transmits what you have set on it:** a receipt for each message to you, and beacons, if they are on. The station does not press the transmit key for that, but without your tap it would not happen. Whoever can touch the display can tap it. To prevent that, choose **Only show**.
- Before each tuning, the station looks at the radio. It does not tune while the radio transmits, works as a repeater, or somebody is in its menu.
- The firmware says about these requests that they never press the transmit key.
- If the cable is set to KISS, a radio puts on air what it gets between two certain bytes. Until the radio has answered in the right language, nothing that the station sends has such a byte.
- When the connection begins, it asks once what the radio is: firmware, call sign, and the number of its processor. That only reads, too.
- For APRS it asks for two things: the list of the stations and the list of the messages. Both requests change nothing in the radio. It does not take over the APRS of the radio and cannot send a beacon or a message. What the radio sends on its own, for example a beacon, is a setting of the radio.
- For ACARS it asks for the list of the messages, and only while you have switched that on. This changes nothing in the radio either.
- If you give it your locator, the radio gets the middle of that square as its place, every 30 seconds while its GPS has none. The radio forgets it after 2 minutes and uses it only for itself. The firmware can also put such a place into its beacons, but only with one byte more, and the list refuses that.
- The places of the radio, the APRS stations and the channels do not go to the page with the map, only the distances, for the map in steps of 100 m. With the word `beside`, that is no secret: the places of repeaters are public, and a few distances tell where the radio stands.
- With `beside`, the program also leaves the place of the radio, exact to 100 m, in memory for the station, which needs it to load the right street map. Only the user of the station can read it. The other way round, the station gives it the place that you have chosen on the display. The radio gets that one like a locator, for itself only.
- Every 5 seconds it asks how good the position is and how old. This is one fixed request that only reads.
- The page **GPS** shows where the radio is, exact to about 10 m, to everybody at the display. It asks for it only while it is open.
- The radio can tell what stands on its screen. The station asks for that only after the radio has said that its GPS page is open. If another page has come in between, for example a message, the text is dropped unread. Nothing of it is stored.
- For the pictures, it may read the memory of the radio, but only the two places where received pictures lie. The rest of that memory, with messages and keys, is refused, and so is every way to write there.
- A picture comes from strangers. The station takes it only in the exact form and size, stores its plain points, and draws them one by one. No program for picture files opens it. Whoever sends a picture on the frequency decides what is on it, so look before you leave it on a display for the family. **Delete** removes it for good from the station.
- For **Listen**, two more requests may go out: the speed of the cable, one of two values, and the sound on or off. Sound comes only from the radio to the station. The firmware has no request for the other way, and the list would refuse it.
- The program runs without a network, and with the rights to USB serial devices and the sound devices of the Raspberry Pi, no others. A microphone on a USB headphone would be one of them. The program never opens one: it starts only the player `aplay`, with fixed words.

**Two things to know:**

- Never choose the cable of the radio for a node of Meshtastic or MeshCore. There the station speaks another language to the device.
- When a program opens a serial port, Linux raises two control lines for a moment. Some radio cables use them as the transmit key. The program lowers them at once. Only for RadioFoundry they stay raised, because that radio needs them, and only if the device speaks USB itself. Behind a serial adapter (`ttyUSB`) they go down for every radio. Look at the radio when you connect it for the first time, with the lowest power and an antenna or a dummy load. If its transmit light comes on, pull the cable and tell us.

Everybody at the display can tune the radio and use receiver C as a channel or as a pager, without the PIN. Only APRS needs it. If you do not want that, choose **Only show**, or install it with the word `show`.

What you may listen to is not the same in every country.

## Keep the settings of the radio before the first change

The station changes only four switches, and looks afterwards whether the radio has taken them. If you still want a way back to all settings, keep them in a file on the Raspberry Pi. Reading changes nothing:

```bash
sudo python3 -I /opt/mesh-station/addons/radio/radio-settings.py keep
```

It says the name of the file. To put these settings back, type that name behind `back`:

```bash
sudo python3 -I /opt/mesh-station/addons/radio/radio-settings.py back /root/radio-settings/settings-DATE.json
```

`back` puts all of these settings back, also the switches for APRS, KISS and Tracker. If one of them is on in the file, the radio can then transmit by itself or for an app. The program says so and asks first.

The file has your call sign, so only root can read it, and it never leaves the Raspberry Pi. It holds the general settings of the first radio, the ones that the choice for C writes. Channels, messages and the settings of APRS are not in it, because the station never writes them. For these, use the program of the firmware on a computer. It works with firmware 0.9.18 and 0.9.21, and a file goes back only to a radio whose settings are as long as in the file. If the cable is pulled in the middle, the radio changes nothing: it takes the settings only when the last part has arrived.

## Add it on the display

Nothing has to be installed. Connect the radio with its cable, then:

1. Cog wheel, PIN, **Mesh setup**, **Add**, **Amateur radio**.
2. Choose the cable. The list has only what the station has found itself, and a cable that something uses already cannot be chosen.
3. **Show and tune**: everybody at the display can tune the radio. **Only show**: nobody can change it from here.

After a few seconds, the radio is in the line at the top. The radio then has a line under **Mesh setup**. Behind it you change both later: whether the display may tune, and whether the radio stands beside this station, so that its stations go on the map. **Remove** takes away the page, its settings and the pictures. What you have chosen as the middle of the map stays.

Many programming cables have no serial number. The station then knows the cable by its USB socket, and the page says so. Leave it in this socket.

An update of the station renews the page and the program of each radio, also of one that was installed with the script. **Earlier version** leaves them as they are when that version does not have them yet, and the radio goes on working.

**For the security:** who knows the PIN can add a radio. Before 2026.12.10, that needed SSH and `sudo`. The display can say only which cable, which radio, and yes or no for these two switches, and `admin.py` checks each of them. The files come from the signed release.

## Install it with the script

The script can do two things more: a name for the radio, and a locator. It needs SSH and a copy of this repository on the Raspberry Pi, of the version that the station has. Without a name of a device, it lists them:

```bash
sudo bash addons/radio/install.sh
sudo bash addons/radio/install.sh usb-NAME
```

The script says when it knows the cable only by its USB socket. After you have moved it, run the script again. If two cables have the same name, the script lists both, each with its socket.

To show the radio only, and never tune it:

```bash
sudo bash addons/radio/install.sh usb-NAME show
```

A radio on a shelf often hears no GPS. Give your square of the [Maidenhead locator](https://en.wikipedia.org/wiki/Maidenhead_Locator_System), about 5 km wide, and the distances work, too. It stays on the station and in the radio:

```bash
sudo bash addons/radio/install.sh usb-NAME locator IO91WM
```

Show the APRS stations and the channels with a place on the map, if the radio stands beside the node of the first mesh, or if there is no mesh at all. **Show the map** must be on, too, under **Settings**, **What to show**, **Map**:

```bash
sudo bash addons/radio/install.sh usb-NAME beside
```

On that map you can also have streets: **Map**, **Street map**, **Load it**. The middle is where the GPS of the radio says. Without reception, choose it under **Middle of the map**: by the name of the town and the street, or with your locator. What you choose there counts more than the word `locator`.

The same page shows live what the radio says: whether it answers, whether its GPS is off, still looks for satellites or has a fix, how many satellites it uses, and the position with its age. So you see at which step it hangs. On **Auto**, the GPS sleeps while the radio does not need it, and then it counts as off: Menu 0 6 1 on the radio.

The words can stand together, like `usb-NAME show beside locator IO91WM`. With a locator, a mark can be some km off, and its card says so.

To remove the page, its settings and the pictures (of the first radio, if there are several):

```bash
sudo bash addons/radio/install.sh remove
```

## Several radios

A second and a third radio get a page, settings and a program of their own. The first one goes on as it is. Add them on the display like the first one, or with the script, if you want to give them a name:

```bash
sudo bash addons/radio/install.sh usb-NAME number 2 name "Shack"
```

- `name` is what the display calls the radio, at most 16 letters, digits, spaces, dots and hyphens. It works for the first one, too. Without it, they are called Radio, Radio 2 and Radio 3.
- Run the script again to change something, with the same number and all the words, because it forgets the old ones.
- All of them can work at the same time, for example one on APRS and one on the pager.
- **Changed cables:** the station remembers which radio was on which cable. If two have changed places, both pages say so, and nothing is tuned until you put the cables back or tap **It belongs here**. For this, the program asks the radio for the number of its processor. It stores only a mark made of it. The answer holds your call sign, too, and that is dropped.
- With two radios on the map, a station that both hear has a mark from each.
- The page Satellites follows a pass with the first radio only.
- Each radio needs some 15 MB of memory. The script adds no other one when less than 150 MB are free. A Raspberry Pi 3 gives 1.2 A for all its USB sockets together, so use a hub with a power supply of its own when the radios also charge from them.

To remove one of them: `sudo bash addons/radio/install.sh remove 2`

## Later

- The name and the locator of a radio on the display.
- Transmitting is another decision, with rules of its own, and is not planned here.
