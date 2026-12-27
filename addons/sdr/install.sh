#!/bin/bash
# Adds the page Pager to a mesh monitor station that is already installed. Safe to run again.
# Usage: sudo bash addons/sdr/install.sh 438.025              the paging network of the radio amateurs in Austria
#        sudo bash addons/sdr/install.sh 439.9875             and in most other countries
#        sudo bash addons/sdr/install.sh 438.025 name "Pages"   what the display calls it, at most 16 signs
#        sudo bash addons/sdr/install.sh remove
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PLACE=/opt/mesh-station/addons/sdr
PAGE=/etc/mesh-station/addons/sdr
SETTINGS=/etc/mesh-station/sdr.json
RUN=/run/mesh-station-sdr
UNIT=mesh-station-sdr.service
# Linux has a driver that makes a television receiver of the stick, and takes it first.
TV=/etc/modprobe.d/mesh-station-sdr.conf

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this with sudo."
  exit 1
fi

if [ "${1:-}" = "remove" ]; then
  systemctl disable --now "$UNIT" 2> /dev/null || true
  rm -rf "$PLACE" "$PAGE" /var/lib/mesh-station-sdr
  rm -f "/etc/systemd/system/$UNIT" "$SETTINGS" "$TV"
  systemctl daemon-reload
  echo "The page Pager is gone. The programs rtl-sdr and multimon-ng are still there. To remove them, too: sudo apt-get remove rtl-sdr multimon-ng"
  exit 0
fi

if [ ! -f /opt/mesh-station/current/plain.py ]; then
  echo "Install the mesh monitor station first."
  exit 1
fi
if ! grep -q "nameOf" /opt/mesh-station/current/panel.js; then
  echo "This station is too old for the page Pager. Update it first."
  exit 1
fi
case "${1:-}" in
  438.025) FREQUENCY=438025000 ;;
  439.9875) FREQUENCY=439987500 ;;
  *) echo "Run this again with the frequency of the network DAPNET in your country: 438.025 in Austria, 439.9875 in most others."; exit 1 ;;
esac
NAME=""
if [ "$#" -gt 1 ]; then
  NAME="${3:-}"
  if [ "$2" != "name" ] || [ "$#" -gt 3 ] || ! [[ "$NAME" =~ ^[A-Za-z0-9][A-Za-z0-9\ ._-]{0,15}$ ]]; then
    echo "Behind the frequency comes only the word name with 1 to 16 signs: letters, digits, spaces, dots and hyphens."
    exit 1
  fi
fi

if ! command -v rtl_fm > /dev/null || ! command -v multimon-ng > /dev/null; then
  apt-get update -q
  apt-get install -y -q --no-install-recommends rtl-sdr multimon-ng
fi
printf 'blacklist dvb_usb_rtl28xxu\n' > "$TV"
modprobe -r dvb_usb_rtl28xxu 2> /dev/null || true
# A stick that is plugged in already gets the rules of the new package now.
udevadm control --reload
udevadm trigger --action=add --subsystem-match=usb || true

install -d -m 755 /opt/mesh-station/addons "$PLACE" /etc/mesh-station/addons "$PAGE"
install -m 644 "$HERE/sdr.py" "$PLACE/"
printf '{"frequency": %s, "name": "%s"}\n' "$FREQUENCY" "$NAME" > "$SETTINGS"
chmod 644 "$SETTINGS"
install -m 644 "$HERE/$UNIT" /etc/systemd/system/
install -m 644 "$HERE/addon.js" "$PAGE/"
ln -sfn "$RUN/sdr.json" "$PAGE/addon.json"
ln -sfn "$RUN" "$PAGE/ask"
systemctl daemon-reload
systemctl enable "$UNIT"
systemctl restart "$UNIT"
systemctl restart mesh-station-kiosk.service
echo "Done. The page Pager is in the line at the top of the display. With nothing else on this station, it is the first page."
