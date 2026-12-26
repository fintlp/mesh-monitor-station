#!/usr/bin/env python3
"""A calm start of the Raspberry Pi: no colour picture, no raspberries and no lines of text.

Programs such as cloud-init write to the console during the start. That goes to the third screen now, which a
keyboard shows with Alt and F3. The first one belongs to the station.

install.sh runs this. To get the text back: sudo python3 system/quiet-start.py --undo, then restart.

It also sets an option for the USB driver of the Raspberry Pi 3 and Zero 2 W, see USB below. --undo leaves that one.
"""
import os
import sys
from pathlib import Path

BOOT = Path("/boot/firmware")
WORDS = ("quiet", "loglevel=3", "logo.nologo", "vt.global_cursor_default=0")
SCREEN = ("console=tty1", "console=tty3")
# The USB driver of these computers (dwc_otg) hands transfers to a fast interrupt. When it takes one back that has not
# ended, it only warns ("Timed out waiting for FSM NP transfer to complete") and goes on. With a node on USB, a station
# had 58 such warnings in 15 hours and none in 23 hours with this option. Others report a computer that hangs or starts
# again and again. Whoever writes the option with =1 keeps the fast way.
USB = "dwc_otg.fiq_fsm_enable=0"
USB_CHIP = b"brcm,bcm2837"
COMPUTER = Path("/proc/device-tree/compatible")
MARK = "# Mesh Monitor Station: no colour picture at the start"
LINES = f"\n{MARK}\n[all]\ndisable_splash=1\n"


def command_line(text, undo=False):
    """The options of the kernel are one line. A broken one means that the computer does not start, so anything odd is left alone."""
    lines = text.strip().splitlines()
    if len(lines) != 1 or not any(word.startswith("root=") for word in lines[0].split()):
        raise ValueError("the start options look unusual")
    words = lines[0].split()
    names = {word.partition("=")[0] for word in words}
    before, after = reversed(SCREEN) if undo else SCREEN
    words = [after if word == before else word for word in words]
    if undo:
        words = [word for word in words if word not in WORDS]
    else:
        words += [word for word in WORDS if word.partition("=")[0] not in names]  # a choice of yours stays
    return " ".join(words) + "\n"


def usb_option(text, computer):
    """Adds the option at the end, only on a computer with this driver, and changes nothing else in the line."""
    lines = text.strip().splitlines()
    if len(lines) != 1 or not any(word.startswith("root=") for word in lines[0].split()):
        raise ValueError("the start options look unusual")
    if USB_CHIP not in computer.split(b"\0") or any(word.startswith(USB.partition("=")[0] + "=") for word in lines[0].split()):
        return text
    return f"{lines[0].rstrip()} {USB}\n"


def firmware_settings(text, undo=False):
    if undo:
        return text.replace(LINES, "")
    return text if "disable_splash" in text else text.rstrip("\n") + "\n" + LINES


def change(path, new):
    old = path.read_text()
    text = new(old)
    if text == old:
        return False
    backup = path.with_name(path.name + ".before-station")
    if not backup.exists():
        backup.write_text(old)
    temp = path.with_name(path.name + ".new")
    with open(temp, "w") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temp, path)
    return True


def main(boot=BOOT, undo=False, computer=COMPUTER):
    for name, new in (("cmdline.txt", command_line), ("config.txt", firmware_settings)):
        try:
            change(boot / name, lambda text, new=new: new(text, undo))
        except (OSError, ValueError) as error:
            print(f"{name} stays as it is: {error}. The station works, only the start shows more text.")
    if undo:
        return
    try:
        if change(boot / "cmdline.txt", lambda text: usb_option(text, computer.read_bytes())):
            print("The USB driver of this Raspberry Pi gets a safer setting. It works from the next restart on.")
    except (OSError, ValueError) as error:
        print(f"The setting for USB is missing: {error}. The station works without it.")


if __name__ == "__main__":
    main(undo=sys.argv[1:] == ["--undo"])
