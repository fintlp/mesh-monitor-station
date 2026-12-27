#!/bin/bash
# Adds the page Radio to a mesh monitor station that is already installed. Safe to run again.
# Usage: sudo bash addons/radio/install.sh                     lists the USB devices
#        sudo bash addons/radio/install.sh usb-NAME            shows the radio, and tunes it
#        sudo bash addons/radio/install.sh usb-NAME show       shows the radio only
#        More words behind the name, in any order:
#          locator IO91WM     your square, for a radio whose GPS hears nothing
#          beside             the radio stands beside the node of the first mesh, so its stations can go on the map
#        sudo bash addons/radio/install.sh remove
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PLACE=/opt/mesh-station/addons/radio
PAGE=/etc/mesh-station/addon
SETTINGS=/etc/mesh-station/radio.json
RUN=/run/mesh-station-radio
ALBUM=/var/lib/mesh-station-radio
UNIT=mesh-station-radio.service
# The only driver so far: Ferrite on the Radtel RT-950 Pro, link protocol 1.
DRIVER=ferrite1

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this with sudo."
  exit 1
fi
if [ ! -f /opt/mesh-station/current/plain.py ]; then
  echo "Install the mesh monitor station first."
  exit 1
fi
if [ -e "$PAGE/addon.js" ] && ! grep -qi "The page Radio" "$PAGE/addon.js"; then
  echo "The station has another add-on without a name, and there is room for one of these."
  exit 1
fi

if [ "${1:-}" = "remove" ]; then
  systemctl disable --now "$UNIT" 2> /dev/null || true
  rm -rf "$PLACE"
  rm -f "/etc/systemd/system/$UNIT" "$SETTINGS" /etc/mesh-station/radio-place.json "$PAGE/addon.js" "$PAGE/addon.json" "$PAGE/ask" "$PAGE/pictures"
  rm -rf "$ALBUM"
  systemctl daemon-reload
  systemctl restart mesh-station-kiosk.service
  echo "The page Radio is gone."
  exit 0
fi

DEVICE="${1:-}"
TUNE=true
LOCATOR=""
BESIDE=false
shift || true
while [ "$#" -gt 0 ]; do
  case "$1" in
    show) TUNE=false ;;
    beside) BESIDE=true ;;
    locator)
      LOCATOR="${2:-}"
      if ! [[ "$LOCATOR" =~ ^[A-R]{2}[0-9]{2}[A-X]{2}$ ]]; then
        echo "The locator has six signs in capitals, like IO91WM."
        exit 1
      fi
      shift ;;
    *) echo "After the name come only the words show, beside, or locator with your square."; exit 1 ;;
  esac
  shift
done
if ! grep -q "def ask_addon" /opt/mesh-station/current/server.py; then
  echo "This station is too old for the page Radio. Update it first."
  exit 1
fi
if [ -z "$DEVICE" ]; then
  echo "Connect the radio and run this again with its name:"
  ls /dev/serial/by-id 2> /dev/null || echo "(no USB device found)"
  exit 1
fi
if ! [[ "$DEVICE" =~ ^usb-[A-Za-z0-9_.:+-]{1,200}$ ]] || [ ! -e "/dev/serial/by-id/$DEVICE" ]; then
  echo "This USB device is not connected."
  exit 1
fi
# A mesh would talk to the radio in another language.
if grep -qF "\"$DEVICE\"" /etc/mesh-station/sources.json 2> /dev/null; then
  echo "A mesh uses this USB device. Choose another one under Mesh setup first."
  exit 1
fi

install -d -m 755 /opt/mesh-station/addons "$PLACE"
install -m 644 "$HERE/radio.py" "$HERE/aprs.py" "$HERE/pictures.py" "$PLACE/"
install -d -m 755 "$PLACE/drivers"
install -m 644 "$HERE"/drivers/*.py "$PLACE/drivers/"
printf '{"device": "%s", "driver": "%s", "tune": %s, "locator": "%s", "here": %s}\n' "$DEVICE" "$DRIVER" "$TUNE" "$LOCATOR" "$BESIDE" > "$SETTINGS"
chmod 644 "$SETTINGS"
install -m 644 "$HERE/addon.js" "$PAGE/"
ln -sfn "$RUN/radio.json" "$PAGE/addon.json"
# This link is the only way from the page to the program. Without it, the station takes no wish.
ln -sfn "$RUN" "$PAGE/ask"
# The pictures that the radio has received by SSTV. An older station does not hand them to the page.
ln -sfn "$ALBUM" "$PAGE/pictures"
install -m 644 "$HERE/$UNIT" /etc/systemd/system/
systemctl daemon-reload
systemctl enable "$UNIT"
systemctl restart "$UNIT"
systemctl restart mesh-station-kiosk.service
echo "Done. The page Radio is in the bar at the bottom of the display."
