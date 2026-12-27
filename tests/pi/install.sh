#!/bin/bash
# Runs inside the simulated computer: installs the station, looks at it, and installs it once more.
source /repository/tests/pi/common.sh
cd /root/station

echo "== First installation"
ANY_ARCH=yes bash install.sh
echo "== Does it work?"
look
check "a PIN can be set at the display" ask '{"action": "pin-first", "pin": "123456"}'
check "the calm start is in the options of the computer" grep -q "quiet" /boot/firmware/cmdline.txt

echo "== Second installation"
settings > /tmp/before
ANY_ARCH=yes bash install.sh
echo "== Does it still work?"
look
settings > /tmp/after
check "the PIN and all settings are as before" diff /tmp/before /tmp/after
finish
