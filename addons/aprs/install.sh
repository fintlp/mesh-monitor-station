#!/bin/bash
# Adds the page APRS to a mesh monitor station that is already installed. Safe to run again.
# Usage: sudo bash addons/aprs/install.sh                       lists the USB devices
#        sudo bash addons/aprs/install.sh usb-NAME [LOCATOR]    LOCATOR like IO91WM, for distance and direction
#        sudo bash addons/aprs/install.sh remove
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PLACE=/opt/mesh-station/addons/aprs
PAGE=/etc/mesh-station/addon
SETTINGS=/etc/mesh-station/aprs.json
UNIT=mesh-station-aprs.service

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this with sudo."
  exit 1
fi
if [ ! -f /opt/mesh-station/current/plain.py ]; then
  echo "Install the mesh monitor station first."
  exit 1
fi
if [ -e "$PAGE/addon.js" ] && ! grep -q "The page APRS" "$PAGE/addon.js"; then
  echo "The station has another add-on, and there is room for one."
  exit 1
fi

if [ "${1:-}" = "remove" ]; then
  systemctl disable --now "$UNIT" 2> /dev/null || true
  rm -rf "$PLACE"
  rm -f "/etc/systemd/system/$UNIT" "$SETTINGS" "$PAGE/addon.js" "$PAGE/addon.json"
  systemctl daemon-reload
  systemctl restart mesh-station-kiosk.service
  echo "The page APRS is gone."
  exit 0
fi

DEVICE="${1:-}"
LOCATOR="$(printf '%s' "${2:-}" | tr '[:lower:]' '[:upper:]')"
if [ -z "$DEVICE" ]; then
  echo "Connect the radio and run this again with its name:"
  ls /dev/serial/by-id 2> /dev/null || echo "(no USB device found)"
  exit 1
fi
if ! [[ "$DEVICE" =~ ^usb-[A-Za-z0-9_.:+-]{1,200}$ ]] || [ ! -e "/dev/serial/by-id/$DEVICE" ]; then
  echo "This USB device is not connected."
  exit 1
fi
if [ -n "$LOCATOR" ] && ! [[ "$LOCATOR" =~ ^[A-R]{2}[0-9]{2}[A-X]{2}$ ]]; then
  echo "The locator needs six characters, like IO91WM."
  exit 1
fi
# The station writes to the node of a mesh, and the radio could put that on air.
if grep -qF "\"$DEVICE\"" /etc/mesh-station/sources.json 2> /dev/null; then
  echo "A mesh uses this USB device. Choose another one under Mesh setup first."
  exit 1
fi

install -d -m 755 /opt/mesh-station/addons "$PLACE"
install -m 644 "$HERE/aprs.py" "$PLACE/"
printf '{"device": "%s", "locator": "%s"}\n' "$DEVICE" "$LOCATOR" > "$SETTINGS"
chmod 644 "$SETTINGS"
install -m 644 "$HERE/addon.js" "$PAGE/"
ln -sfn /run/mesh-station-aprs/aprs.json "$PAGE/addon.json"
install -m 644 "$HERE/$UNIT" /etc/systemd/system/
systemctl daemon-reload
systemctl enable "$UNIT"
systemctl restart "$UNIT"
systemctl restart mesh-station-kiosk.service
echo "Done. The page APRS is in the bar at the bottom of the display."
