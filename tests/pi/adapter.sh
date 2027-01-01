#!/bin/bash
# Runs inside the simulated computer: a radio that is a network adapter on USB, with the real udev and the real NetworkManager. It must never be a network
# of this computer: not when it is plugged in, not when its program starts again, not after a start of the computer, and not when its page is removed.
# Only one thing is pretended here: there is no USB, so the adapter is known by its name.
source /repository/tests/pi/common.sh
install=/opt/mesh-station/current/radio-install.sh
place=/opt/mesh-station/addons/radio
rules=/etc/udev/rules.d/91-mesh-station-radio.rules
room=mesh-station-radio
way="12.0.39.21 dev radio0 scope link src 192.0.2.1"  # privacy-guard: allow

plug() { python3 -I /root/station/tests/pi/far.py >> /var/tmp/far 2>&1 & far=$!; }
unplug() { kill "$far"; wait "$far" 2> /dev/null || true; }
# From here on, each change of a network of this computer is written down.
watch() { ip monitor link address route > /var/tmp/seen & watcher=$!; sleep 0.5; }
here() { [ -e /sys/class/net/rfusb0 ]; }
was_here() { grep -q "Deleted .*rfusb0" /var/tmp/seen; }  # else the test has looked at nothing
# It must not be switched on, have an address, or be a way to somewhere.
never() { kill "$watcher"; if here || grep -E "rfusb0.*[<,]UP[,>]|inet.* rfusb0|dev rfusb0" /var/tmp/seen; then return 1; fi; }
silent() { ! grep -v "^kind 0806" /var/tmp/far; }  # nothing but ARP, and the questions for an address that far.py does not write down
within() { timeout 30 sh -c "until $1; do sleep 0.2; done"; }
in_room() { within "ip -n $room-$1 link | grep -q '$2'"; }
connected() { within "ip -n $room-2 route | grep -q '$way'" && [ "$(ip -n $room-2 route | wc -l)" = 1 ] && [ -z "$(ip -n $room-2 -6 address)" ]; }
off() { ! ip -n "$room-$1" link | grep -v "lo:" | grep -q "[<,]UP[,>]"; }
nobody() { [ ! -e $rules ] && [ ! -e $place ] && [ -z "$(ip netns list)" ] && [ -z "$(ls /etc/systemd/system/$room* 2> /dev/null)" ]; }

if [ "${1:-}" != again ]; then
  echo "== A station, and a computer that uses each adapter it gets"
  (cd /root/station && ANY_ARCH=yes bash install.sh) > /tmp/setup 2>&1 || { tail -n 40 /tmp/setup; exit 1; }
  python3 - <<'END'
import re
from pathlib import Path
for name, old, new in (("radio-link.py", r"(?s)def about\(name\):.*?\n\n\n", 'def about(name):\n    return "ABCDEF0123456789" if name == "rfusb0" and (NET / name).exists() else None\n\n\n'),
                       ("radio-link.rules", r'ATTRS\{idVendor\}=="1fc9", ATTRS\{idProduct\}=="0096"', 'KERNEL=="rfusb0"')):
    file = Path("/opt/mesh-station/current", name)
    text, times = re.subn(old, lambda found, new=new: new, file.read_text())
    assert times == (1 if name.endswith("py") else 2), name
    file.write_text(text)
END
  # Raspberry Pi OS has this from netplan, and it overrules a rule of udev that asks NetworkManager to leave an adapter alone.
  printf '[device-ethernet]\nmatch-device=type:ethernet\nmanaged=1\n' > /etc/NetworkManager/conf.d/90-all.conf
  printf '[connection]\nid=wired\ntype=ethernet\n[ipv4]\nmethod=auto\n[ipv6]\nmethod=auto\n' > /etc/NetworkManager/system-connections/wired.nmconnection
  chmod 600 /etc/NetworkManager/system-connections/wired.nmconnection
  # Where /sys is only to read, as in a container, NetworkManager takes it that there is no udev, and does not wait for it as on a real computer.
  bash /root/station/tests/pi/writable.sh
  systemctl restart NetworkManager

  echo "== Without the lock, this computer takes the radio as a network, although a rule asks it not to"
  grep NM_UNMANAGED /opt/mesh-station/current/radio-link.rules > $rules
  udevadm control --reload
  plug
  check "this test can see the fault" within "ip route | grep -q 'dev rfusb0'"

  echo "== The radio is added while it is a network already"
  echo '{"device": "usb-Example_ABCDEF0123456789-if00", "driver": "rfoundry1", "tune": false, "locator": "", "here": false, "name": ""}' > /etc/mesh-station/radio-2.json
  check "the installer" bash $install refresh quiet
  check "it is in its room" connected
  check "and not here" sh -c "! ip link show rfusb0"
  unplug
  : > /var/tmp/far

  echo "== The cable in and out"
  watch
  for _ in 1 2 3; do
    plug
    check "it is in its room" connected
    unplug
    sleep 0.5
  done
  check "it was seen on its way" was_here
  check "it was never a network of this computer" never

  echo "== Its program starts again"
  plug
  check "it is in its room" connected
  watch
  check "the program stops" systemctl stop $room-2
  sleep 1
  check "it is still in its room" connected
  check "the program starts" systemctl start $room-2
  # systemd calls it started a moment before its process is in there and the program begins.
  check "it lives in this room" within "grep -q radio0 /proc/\$(systemctl show --property MainPID --value $room-2)/net/dev"
  check "it was never a network of this computer" never
  check "nothing went to the radio that could go on air" silent

  # Now a start of the computer with the radio on its cable. This comes before everything that looks for devices.
  cat > /etc/systemd/system/test-cable.service <<'END'
[Unit]
DefaultDependencies=no
Before=systemd-udevd.service mesh-station-radio-room.service NetworkManager.service
[Service]
Type=forking
ExecStart=/bin/sh -c 'bash /root/station/tests/pi/writable.sh; ip monitor link address route > /var/tmp/seen & sleep 0.5; python3 -I /root/station/tests/pi/far.py > /var/tmp/far 2>&1 & until [ -e /sys/class/net/rfusb0 ]; do sleep 0.1; done'
[Install]
WantedBy=sysinit.target
END
  systemctl enable --quiet test-cable.service
  # Nobody gives this computer an address on its own cable, and a start would wait a minute for that.
  systemctl mask --quiet NetworkManager-wait-online.service
  finish
  exit 0
fi

echo "== After a start of the computer with the radio on its cable"
watcher=$(pgrep -f "ip monitor")
far=$(pgrep -f far.py)
check "it is in its room" connected
check "the program runs" within "systemctl is-active $room-2"
check "it was seen on its way" was_here
check "it was never a network of this computer" never
check "nothing went to the radio that could go on air" silent

echo "== Its page is removed while it is a network"
watch
check "the installer says that the lock stays" sh -c "bash $install remove 2 quiet | grep -q 'the lock around it stays'"
check "it is still in its room" in_room 2 radio0
check "and switched off" off 2
unplug
plug
check "on its cable again, it goes into the closed room" in_room 0 rf
check "and is switched off there" off 0
check "an update does not open the lock" sh -c "bash $install refresh quiet | grep -q 'the lock around it stays'"
check "it was seen on its way" was_here
check "it was never a network of this computer" never
check "nothing went to the radio that could go on air" silent
unplug
sleep 1
check "without the radio, an update takes the lock away" bash $install refresh quiet
check "nothing of a radio is left" nobody
finish
